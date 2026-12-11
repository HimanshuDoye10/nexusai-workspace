"""Tests for BM25 sparse encoding, RRF fusion and hybrid retrieval in Qdrant."""

import asyncio
from pathlib import Path
from unittest.mock import MagicMock

from llama_index.core.embeddings import BaseEmbedding, MockEmbedding
from llama_index.core.schema import TextNode
from llama_index.core.vector_stores.types import VectorStoreQueryResult

from app.core.config import Settings
from app.core.security import AuthenticatedUser, build_qdrant_access_filter
from app.services.sparse_encoder import encode_document, encode_query, token_index, tokenize
from app.services.vector_store import QdrantVectorStoreService, make_rrf_fusion

ALICE = AuthenticatedUser(id="5", username="alice", role="employee", department="sales")


def test_tokenize_keeps_identifiers_and_drops_stopwords() -> None:
    tokens = tokenize("What is the status of LR-0002 and policy PUB-POL-002?")
    assert "lr-0002" in tokens
    assert "pub-pol-002" in tokens
    assert {"lr", "0002", "status", "policy"} <= set(tokens)
    assert not {"what", "is", "the", "of", "and"} & set(tokens)


def test_bm25_weights_saturate_and_queries_weigh_each_term_once() -> None:
    once_idx, once_val = encode_document("vpn certificate")
    many_idx, many_val = encode_document("vpn vpn vpn vpn certificate")
    vpn = token_index("vpn")
    once = once_val[once_idx.index(vpn)]
    many = many_val[many_idx.index(vpn)]
    # More occurrences score higher, but with diminishing returns (BM25 k1 saturation).
    assert once < many < 4 * once

    q_idx, q_val = encode_query("vpn VPN certificate")
    assert sorted(q_idx) == sorted({token_index("vpn"), token_index("certificate")})
    assert q_val == [1.0, 1.0]
    assert encode_query("what is the") == ([], [])
    assert encode_document("") == ([], [])


def _result(ids: list[str]) -> VectorStoreQueryResult:
    nodes = [TextNode(id_=i, text=i) for i in ids]
    return VectorStoreQueryResult(nodes=nodes, similarities=[0.0] * len(ids), ids=ids)


def test_rrf_fusion_rewards_agreement_and_normalizes_scores() -> None:
    fuse = make_rrf_fusion(rrf_k=60)
    fused = fuse(_result(["a", "b", "c"]), _result(["b", "d"]), top_k=3)
    # "b" is in both lists, so it beats "a", which ranks first in only one.
    assert fused.ids[:2] == ["b", "a"]
    assert len(fused.ids) == 3
    assert all(0 < s <= 1 for s in fused.similarities)

    top_in_both = fuse(_result(["x"]), _result(["x"]), top_k=1)
    assert top_in_both.similarities == [1.0]
    assert fuse(_result([]), _result([]), top_k=3).nodes is None


class MisleadingEmbedding(BaseEmbedding):
    """Dense vectors that point every query at the holidays document.

    Dense search alone therefore ranks the wrong chunk first, so a correct top hit
    can only come from the BM25 branch.
    """

    def _vector(self, text: str) -> list[float]:
        return [1.0, 0.0] if "holidays" in text.lower() else [0.0, 1.0]

    def _get_query_embedding(self, query: str) -> list[float]:
        return [1.0, 0.0]

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return [1.0, 0.0]

    def _get_text_embedding(self, text: str) -> list[float]:
        return self._vector(text)


def _hybrid_service(tmp_path: Path, embed_model: BaseEmbedding | None = None) -> QdrantVectorStoreService:
    settings = Settings(
        _env_file=None,
        qdrant_url="",
        qdrant_path=str(tmp_path / "qdrant_hybrid"),
        qdrant_hybrid_collection_name="hybrid_test_chunks",
        retrieval_mode="hybrid",
        rerank_enabled=False,  # reranking and Gemini routing have their own tests;
        llm_routing_enabled=False,  # keep these deterministic
        chunk_size=256,
        chunk_overlap=0,
    )
    gemini = MagicMock()
    gemini.embed_model = embed_model or MockEmbedding(embed_dim=16)
    return QdrantVectorStoreService(settings=settings, gemini_service=gemini)


def test_local_qdrant_hybrid_search_finds_keywords_within_rbac(tmp_path: Path) -> None:
    service = _hybrid_service(tmp_path, MisleadingEmbedding())
    try:
        assert service.collection_name == "hybrid_test_chunks"
        docs = [
            ("Office holidays include Republic Day and Gandhi Jayanti.", "public"),
            ("Hybrid work needs manager approval for remote days.", "public"),
            ("Expense claim EXP-0001 covers a client onsite flight.", "public"),
            ("Leave request LR-0002 for casual leave was approved by the manager.", "public"),
            ("Private salary notes mention LR-0002 bonus details.", "private"),
        ]
        for i, (text, level) in enumerate(docs):
            service.ingest_text(
                text,
                source=f"doc_{i}.md",
                department="general",
                owner_id="bob" if level == "private" else "ceo",
                access_level=level,
            )

        alice_filter = build_qdrant_access_filter(ALICE)

        dense = asyncio.run(
            service.retrieve("status of LR-0002", top_k=2, filters=alice_filter, mode="dense")
        )
        assert dense[0].node.metadata["source"] == "doc_0.md"  # dense alone is fooled

        for mode in ("sparse", "hybrid"):
            hits = asyncio.run(
                service.retrieve("status of LR-0002", top_k=2, filters=alice_filter, mode=mode)
            )
            assert hits, mode
            assert hits[0].node.metadata["source"] == "doc_3.md", mode
            # Bob's private note matches the keyword but Alice may not see it.
            assert all(h.node.metadata["access_level"] == "public" for h in hits), mode

        expense = asyncio.run(service.retrieve("EXP-0001 flight", top_k=1, filters=alice_filter))
        assert expense[0].node.metadata["source"] == "doc_2.md"

        # A query with no keywords falls back to dense search instead of failing.
        assert service.resolve_mode("what is the") == "dense"
        assert asyncio.run(service.retrieve("what is the", top_k=2, filters=alice_filter))
    finally:
        asyncio.run(service.aclose())


def test_dense_mode_keeps_the_original_collection() -> None:
    settings = Settings(_env_file=None, retrieval_mode="dense", qdrant_collection_name="old")
    service = QdrantVectorStoreService(settings=settings, gemini_service=MagicMock())
    assert service.collection_name == "old"
    assert service.resolve_mode("LR-0002", "sparse") == "dense"
