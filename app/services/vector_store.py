"""Qdrant vector database service for LlamaIndex embeddings and RBAC-filtered search."""

import asyncio
from pathlib import Path
from typing import Any

from llama_index.core import Document, SimpleDirectoryReader, StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.schema import NodeWithScore
from llama_index.core.vector_stores.types import MetadataFilters
from llama_index.vector_stores.qdrant import QdrantVectorStore
from qdrant_client import AsyncQdrantClient, QdrantClient, models

from app.core.config import Settings
from app.core.constants import AccessLevelType
from app.services.llm_service import GeminiService

PAYLOAD_INDEX_FIELDS: tuple[str, ...] = (
    "department",
    "owner_id",
    "access_level",
    "source",
)


class QdrantVectorStoreService:
    """Manages Qdrant vector indexing, payload indexes, and RBAC-filtered retrieval."""

    def __init__(self, settings: Settings, gemini_service: GeminiService) -> None:
        self._settings = settings
        self._gemini = gemini_service
        self._client: QdrantClient | None = None
        self._aclient: AsyncQdrantClient | None = None
        self._vector_store: QdrantVectorStore | None = None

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
    def vector_store(self) -> QdrantVectorStore:
        """Return a lazily initialized QdrantVectorStore."""
        if self._vector_store is None:
            client, aclient = self._get_clients()
            self._vector_store = QdrantVectorStore(
                collection_name=self._settings.qdrant_collection_name,
                client=client,
                aclient=aclient,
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
        collection_name = self._settings.qdrant_collection_name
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

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        filters: MetadataFilters | None = None,
    ) -> list[NodeWithScore]:
        """Perform permission-filtered vector similarity search in Qdrant."""
        k = top_k or self._settings.similarity_top_k
        client, aclient = self._get_clients()
        if not client.collection_exists(self._settings.qdrant_collection_name):
            return []

        retriever = self.get_index().as_retriever(
            similarity_top_k=k,
            filters=filters,
        )
        if aclient is not None:
            return await retriever.aretrieve(query)
        return await asyncio.to_thread(retriever.retrieve, query)

    def get_vector_count(self) -> int:
        """Return total number of vector points stored in the Qdrant collection."""
        client, _ = self._get_clients()
        if not client.collection_exists(self._settings.qdrant_collection_name):
            return 0
        info = client.get_collection(self._settings.qdrant_collection_name)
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
