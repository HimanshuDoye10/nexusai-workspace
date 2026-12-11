"""Qdrant vector database service for LlamaIndex embeddings and RBAC-filtered search."""

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

from llama_index.core import Document, SimpleDirectoryReader, StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.schema import NodeWithScore
from llama_index.core.vector_stores.types import MetadataFilters, VectorStoreQueryResult
from llama_index.vector_stores.qdrant import QdrantVectorStore
from qdrant_client import AsyncQdrantClient, QdrantClient, models

from app.core.config import Settings
from app.core.constants import AccessLevelType
from app.services.llm_service import GeminiService
from app.services.llm_router import GeminiQueryRouter
from app.services.query_router import RoutePlan, route_query
from app.services.reranker import GeminiReranker
from app.services.sparse_encoder import encode_query, sparse_doc_fn, sparse_query_fn

PAYLOAD_INDEX_FIELDS: tuple[str, ...] = (
    "department",
    "owner_id",
    "access_level",
    "source",
)

SearchMode = Literal["dense", "sparse", "hybrid"]
_LLAMA_QUERY_MODE: dict[str, str] = {"dense": "default", "sparse": "sparse", "hybrid": "hybrid"}


def interleave_merge(ranked_lists: list[list[NodeWithScore]], top_k: int = 5) -> list[NodeWithScore]:
    """Round-robin merge: each list's best result, then each list's second best, and so on.

    Used for multi-part questions, where every part must get its own answer. RRF
    would instead favour a chunk that is a weak match for all parts over the
    strong match for one part. Duplicates keep their first (best) position.
    """
    merged: list[NodeWithScore] = []
    seen: set[str] = set()
    depth = max((len(r) for r in ranked_lists), default=0)
    for rank in range(depth):
        for results in ranked_lists:
            if rank < len(results) and results[rank].node.node_id not in seen:
                seen.add(results[rank].node.node_id)
                merged.append(results[rank])
                if len(merged) == top_k:
                    return merged
    return merged


def make_rrf_fusion(rrf_k: int = 60):
    """Build a Reciprocal Rank Fusion function for LlamaIndex's hybrid query path.

    Each result list adds 1 / (rrf_k + rank) for the chunks it returns. Ranks are
    used instead of raw scores because cosine and BM25 scores are not comparable.
    Fused scores are divided by the best possible score (rank 1 in both lists),
    so a chunk at the top of both lists scores 1.0.
    """

    def fuse(
        dense_result: VectorStoreQueryResult,
        sparse_result: VectorStoreQueryResult,
        alpha: float = 0.5,  # noqa: ARG001 - part of LlamaIndex's fusion signature
        top_k: int = 5,
    ) -> VectorStoreQueryResult:
        scores: dict[str, float] = {}
        nodes: dict[str, Any] = {}
        for result in (dense_result, sparse_result):
            for rank, node in enumerate(result.nodes or [], start=1):
                scores[node.node_id] = scores.get(node.node_id, 0.0) + 1.0 / (rrf_k + rank)
                nodes.setdefault(node.node_id, node)
        if not scores:
            return VectorStoreQueryResult(nodes=None, similarities=None, ids=None)
        best_possible = 2.0 / (rrf_k + 1)
        ranked = sorted(scores, key=scores.__getitem__, reverse=True)[:top_k]
        return VectorStoreQueryResult(
            nodes=[nodes[i] for i in ranked],
            similarities=[scores[i] / best_possible for i in ranked],
            ids=ranked,
        )

    return fuse


class QdrantVectorStoreService:
    """Manages Qdrant vector indexing, payload indexes, and RBAC-filtered retrieval."""

    def __init__(self, settings: Settings, gemini_service: GeminiService) -> None:
        self._settings = settings
        self._gemini = gemini_service
        self._client: QdrantClient | None = None
        self._aclient: AsyncQdrantClient | None = None
        self._vector_store: QdrantVectorStore | None = None
        self._reranker = GeminiReranker(
            lambda: self._gemini.search_llm,
            timeout_seconds=settings.rerank_timeout_seconds,
            passage_chars=settings.rerank_passage_chars,
        )
        self._llm_router = GeminiQueryRouter(
            lambda: self._gemini.search_llm,
            timeout_seconds=settings.llm_routing_timeout_seconds,
        )

    def _get_clients(self) -> tuple[QdrantClient, AsyncQdrantClient | None]:
        if self._client is None:
            if self._settings.qdrant_url:
                api_key = self._settings.qdrant_api_key or None
                self._client = QdrantClient(
                    url=self._settings.qdrant_url,
                    api_key=api_key,
                )
                self._aclient = AsyncQdrantClient(
                    url=self._settings.qdrant_url,
                    api_key=api_key,
                )
            else:
                storage_path = Path(self._settings.qdrant_path)
                storage_path.mkdir(parents=True, exist_ok=True)
                self._client = QdrantClient(path=str(storage_path))
                # Local disk mode holds a single process lock, so async queries use threadpool.
                self._aclient = None
        return self._client, self._aclient

    @property
    def hybrid_enabled(self) -> bool:
        """Return True when chunks carry BM25 sparse vectors next to dense ones."""
        return self._settings.retrieval_mode == "hybrid"

    @property
    def collection_name(self) -> str:
        """Return the Qdrant collection for the configured retrieval mode."""
        return self._settings.active_qdrant_collection

    @property
    def vector_store(self) -> QdrantVectorStore:
        """Return a lazily initialized QdrantVectorStore."""
        if self._vector_store is None:
            client, aclient = self._get_clients()
            hybrid_kwargs: dict[str, Any] = {}
            if self.hybrid_enabled:
                hybrid_kwargs = {
                    "enable_hybrid": True,
                    "sparse_doc_fn": sparse_doc_fn,
                    "sparse_query_fn": sparse_query_fn,
                    "hybrid_fusion_fn": make_rrf_fusion(self._settings.rrf_k),
                    # Qdrant adds the IDF half of BM25 at query time.
                    "sparse_config": models.SparseVectorParams(
                        index=models.SparseIndexParams(),
                        modifier=models.Modifier.IDF,
                    ),
                }
            self._vector_store = QdrantVectorStore(
                collection_name=self.collection_name,
                client=client,
                aclient=aclient,
                **hybrid_kwargs,
            )
        return self._vector_store

    def is_ready(self) -> bool:
        """Return True if the Qdrant server or local storage initializes cleanly."""
        try:
            client, _ = self._get_clients()
            client.get_collections()
            return True
        except Exception:
            return False

    def ensure_payload_indexes(self) -> list[str]:
        """Ensure RBAC keyword payload indexes exist on Qdrant Server collections."""
        if not self._settings.qdrant_url:
            return []

        client, _ = self._get_clients()
        collection_name = self.collection_name
        if not client.collection_exists(collection_name):
            return []

        existing_schema = client.get_collection(collection_name).payload_schema or {}
        created_or_existing: list[str] = []
        for field in PAYLOAD_INDEX_FIELDS:
            if field not in existing_schema:
                client.create_payload_index(
                    collection_name=collection_name,
                    field_name=field,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                    wait=True,
                )
            created_or_existing.append(field)
        return created_or_existing

    def get_index(self) -> VectorStoreIndex:
        """Build a LlamaIndex VectorStoreIndex backed by Qdrant."""
        return VectorStoreIndex.from_vector_store(
            vector_store=self.vector_store,
            embed_model=self._gemini.embed_model,
        )

    @staticmethod
    def _build_rbac_metadata(
        *,
        source: str,
        department: str,
        owner_id: str,
        access_level: AccessLevelType,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            **(extra_metadata or {}),
            "source": source,
            "department": department.strip().lower(),
            "owner_id": owner_id.strip().lower(),
            "access_level": access_level,
        }

    def _index_documents(self, documents: list[Document]) -> tuple[int, int]:
        """Split documents into chunks and persist Gemini embeddings into Qdrant."""
        splitter = SentenceSplitter(
            chunk_size=self._settings.chunk_size,
            chunk_overlap=self._settings.chunk_overlap,
        )
        nodes = splitter.get_nodes_from_documents(documents)
        if not nodes:
            return len(documents), 0

        storage_context = StorageContext.from_defaults(vector_store=self.vector_store)
        VectorStoreIndex(
            nodes,
            storage_context=storage_context,
            embed_model=self._gemini.embed_model,
        )
        self.ensure_payload_indexes()
        return len(documents), len(nodes)

    def ingest_text(
        self,
        text: str,
        source: str = "api_text",
        department: str = "general",
        owner_id: str = "system",
        access_level: AccessLevelType = "department",
        metadata: dict[str, Any] | None = None,
    ) -> tuple[int, int]:
        """Chunk, embed, and index raw text with RBAC metadata into Qdrant."""
        doc_metadata = self._build_rbac_metadata(
            source=source,
            department=department,
            owner_id=owner_id,
            access_level=access_level,
            extra_metadata=metadata,
        )
        document = Document(text=text, metadata=doc_metadata)
        return self._index_documents([document])

    def load_file_documents(
        self,
        file_path: Path,
        source_name: str,
        department: str = "general",
        owner_id: str = "system",
        access_level: AccessLevelType = "department",
    ) -> tuple[list[Document], str]:
        """Parse an uploaded file into LlamaIndex Documents tagged with RBAC metadata."""
        reader = SimpleDirectoryReader(input_files=[str(file_path)])
        documents = reader.load_data()
        for doc in documents:
            doc.metadata = self._build_rbac_metadata(
                source=source_name,
                department=department,
                owner_id=owner_id,
                access_level=access_level,
                extra_metadata=dict(doc.metadata or {}),
            )
        full_text = "\n\n".join(doc.get_content() for doc in documents)
        return documents, full_text

    def index_documents(self, documents: list[Document]) -> tuple[int, int]:
        """Index pre-parsed LlamaIndex Documents into Qdrant."""
        return self._index_documents(documents)

    def resolve_mode(self, query: str, mode: SearchMode | None = None) -> SearchMode:
        """Pick the search mode, falling back to dense when keyword search cannot run."""
        if not self.hybrid_enabled:
            return "dense"
        chosen = mode or "hybrid"
        # A query of only stopwords has no keyword terms to match.
        if chosen != "dense" and not encode_query(query)[0]:
            return "dense"
        return chosen

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        filters: MetadataFilters | None = None,
        mode: SearchMode | None = None,
    ) -> list[NodeWithScore]:
        """Permission-filtered search in Qdrant: dense, BM25 sparse, or hybrid (RRF).

        The RBAC filters apply to every branch, so no mode can return a chunk the
        user is not allowed to see.
        """
        k = top_k or self._settings.similarity_top_k
        client, aclient = self._get_clients()
        if not client.collection_exists(self.collection_name):
            return []

        chosen = self.resolve_mode(query, mode)
        retriever_kwargs: dict[str, Any] = {"similarity_top_k": k}
        if chosen == "hybrid":
            # Gather more candidates from each branch, then keep the top k after fusion.
            candidates = max(k, self._settings.hybrid_candidate_k)
            retriever_kwargs = {
                "similarity_top_k": candidates,
                "sparse_top_k": candidates,
                "hybrid_top_k": k,
            }
        elif chosen == "sparse":
            retriever_kwargs["sparse_top_k"] = k

        retriever = self.get_index().as_retriever(
            filters=filters,
            vector_store_query_mode=_LLAMA_QUERY_MODE[chosen],
            **retriever_kwargs,
        )
        if aclient is not None:
            return await retriever.aretrieve(query)
        return await asyncio.to_thread(retriever.retrieve, query)

    async def search(
        self,
        query: str,
        top_k: int | None = None,
        filters: MetadataFilters | None = None,
        rerank: bool | None = None,
        llm_routing: bool | None = None,
    ) -> tuple[list[NodeWithScore], RoutePlan]:
        """Route the query, run the chosen strategy, optionally rerank, and return the plan.

        With reranking, each query first gathers rerank_candidates chunks and Gemini
        keeps the best top_k. ID lookups (sparse) are not reranked: an exact
        keyword match needs no second opinion. When the rules are unsure, Gemini
        picks the plan (llm_router.py). Without hybrid indexing there is only
        dense search, so routing is skipped.
        """
        k = top_k or self._settings.similarity_top_k
        if not self.hybrid_enabled:
            plan = RoutePlan("hybrid", [query], "dense only: hybrid search is off")
            return await self.retrieve(query, top_k=k, filters=filters, mode="dense"), plan

        plan = route_query(query)
        use_llm_routing = self._settings.llm_routing_enabled if llm_routing is None else llm_routing
        if not plan.confident and use_llm_routing:
            plan = await self._llm_router.route(query, plan)
        if plan.strategy == "sparse":
            return await self.retrieve(query, top_k=k, filters=filters, mode="sparse"), plan

        use_rerank = self._settings.rerank_enabled if rerank is None else rerank
        pool = max(k, self._settings.rerank_candidates) if use_rerank else k

        async def run(sub_query: str) -> tuple[list[NodeWithScore], bool]:
            candidates = await self.retrieve(sub_query, top_k=pool, filters=filters, mode="hybrid")
            if not use_rerank:
                return candidates, False
            return await self._reranker.rerank(sub_query, candidates, k)

        _, aclient = self._get_clients()
        if aclient is not None:
            outcomes = list(await asyncio.gather(*(run(q) for q in plan.queries)))
        else:
            # Local disk mode shares one client, so sub-queries run one after another.
            outcomes = [await run(q) for q in plan.queries]

        plan = replace(plan, reranked=any(ok for _, ok in outcomes))
        ranked_lists = [nodes for nodes, _ in outcomes]
        if len(ranked_lists) == 1:
            return ranked_lists[0][:k], plan
        return interleave_merge(ranked_lists, top_k=k), plan

    def get_vector_count(self) -> int:
        """Return total number of vector points stored in the Qdrant collection."""
        client, _ = self._get_clients()
        if not client.collection_exists(self.collection_name):
            return 0
        info = client.get_collection(self.collection_name)
        return int(info.points_count or 0)

    async def aclose(self) -> None:
        """Close synchronous and asynchronous Qdrant clients."""
        if self._client is not None:
            self._client.close()
            self._client = None
        if self._aclient is not None:
            await self._aclient.close()
            self._aclient = None
        self._vector_store = None
