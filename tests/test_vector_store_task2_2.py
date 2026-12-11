"""Unit and live Qdrant + Gemini tests for Task 2.2 (vector_store.py)."""

import asyncio
from pathlib import Path
from unittest.mock import MagicMock

from llama_index.core.embeddings import MockEmbedding

from app.core.config import Settings
from app.core.security import AuthenticatedUser, build_qdrant_access_filter
from app.services.llm_service import GeminiService
from app.services.vector_store import PAYLOAD_INDEX_FIELDS, QdrantVectorStoreService

CEO = AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive")
CTO = AuthenticatedUser(id="2", username="cto", role="cto", department="executive")
SALES_MGR = AuthenticatedUser(id="3", username="sales_mgr", role="manager", department="sales")
MKT_MGR = AuthenticatedUser(id="4", username="mkt_mgr", role="manager", department="marketing")
ALICE = AuthenticatedUser(
    id="5",
    username="alice",
    role="employee",
    department="sales",
    manager_id="sales_mgr",
)


def test_local_disk_qdrant_ingest_file_chunking_and_cleanup(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        qdrant_url="",
        qdrant_path=str(tmp_path / "qdrant_local"),
        qdrant_collection_name="local_test_chunks",
        chunk_size=128,
        chunk_overlap=16,
    )
    mock_gemini = MagicMock()
    mock_gemini.embed_model = MockEmbedding(embed_dim=16)

    service = QdrantVectorStoreService(settings=settings, gemini_service=mock_gemini)
    try:
        assert service.is_ready() is True
        assert service.get_vector_count() == 0
        assert asyncio.run(service.retrieve("anything")) == []

        sample_file = tmp_path / "hr_handbook.md"
        sample_file.write_text(
            "Employees receive 12 casual leaves and 8 sick leaves per year.\n" * 15,
            encoding="utf-8",
        )
        docs, full_text = service.load_file_documents(
            file_path=sample_file,
            source_name="hr_handbook.md",
            department="HR",
            owner_id="HR_Admin",
            access_level="department",
        )
        assert len(docs) == 1
        assert "12 casual leaves" in full_text
        assert docs[0].metadata["department"] == "hr"
        assert docs[0].metadata["owner_id"] == "hr_admin"
        assert docs[0].metadata["access_level"] == "department"

        doc_count, chunk_count = service.index_documents(docs)
        assert doc_count == 1
        assert chunk_count >= 2
        assert service.get_vector_count() == chunk_count

        hits = asyncio.run(service.retrieve("casual leaves per year", top_k=2))
        assert len(hits) >= 1
        assert hits[0].node.metadata["source"] == "hr_handbook.md"
    finally:
        asyncio.run(service.aclose())


def test_live_qdrant_server_payload_indexes_and_rbac_with_gemini() -> None:
    collection_name = "test_task2_2_live_rbac"
    live_settings = Settings(
        qdrant_url="http://localhost:6333",
        qdrant_collection_name=collection_name,
    )
    # Qdrant cleanup must target the collection the retrieval mode really uses.
    collection_name = live_settings.active_qdrant_collection
    assert live_settings.is_gemini_configured is True, ".env GOOGLE_API_KEY must be set."

    gemini_service = GeminiService(live_settings)
    vector_service = QdrantVectorStoreService(
        settings=live_settings,
        gemini_service=gemini_service,
    )
    assert vector_service.is_ready() is True, "Local Qdrant server must be running on 6333."

    client, aclient = vector_service._get_clients()
    assert aclient is not None

    try:
        if client.collection_exists(collection_name):
            client.delete_collection(collection_name)

        corpus = [
            (
                "Enterprise Q4 sales targets are $5M ARR across North America.",
                "sales_q4.txt",
                "sales",
                "sales_mgr",
                "department",
            ),
            (
                "Q4 paid advertising budget for social campaigns is $250k.",
                "mkt_budget.txt",
                "marketing",
                "mkt_mgr",
                "department",
            ),
            (
                "Company employee directory lists department heads and office locations.",
                "users_dir.txt",
                "users",
                "ceo",
                "department",
            ),
            (
                "Confidential CEO board acquisition plan for Project Horizon.",
                "exec_acquisition.txt",
                "executive",
                "ceo",
                "executive",
            ),
            (
                "Alice personal client follow-up notes for Acme renewal.",
                "alice_notes.txt",
                "users",
                "alice",
                "private",
            ),
            (
                "Bob personal performance self-review notes.",
                "bob_notes.txt",
                "users",
                "bob",
                "private",
            ),
            (
                "2026 Company Holiday Calendar and office closure dates.",
                "holidays.txt",
                "general",
                "ceo",
                "public",
            ),
        ]

        for text, source, dept, owner, level in corpus:
            docs, chunks = vector_service.ingest_text(
                text=text,
                source=source,
                department=dept,
                owner_id=owner,
                access_level=level,  # type: ignore[arg-type]
            )
            assert docs == 1 and chunks == 1

        assert vector_service.get_vector_count() == len(corpus)

        # Verify Qdrant payload indexes were created on Qdrant Server
        info = client.get_collection(collection_name)
        for field in PAYLOAD_INDEX_FIELDS:
            assert field in (info.payload_schema or {}), f"Missing payload index for {field}"

        async def visible_sources(user: AuthenticatedUser) -> set[str]:
            nodes = await vector_service.retrieve(
                query="company targets budget holiday notes strategy",
                top_k=10,
                filters=build_qdrant_access_filter(user),
            )
            return {n.node.metadata["source"] for n in nodes}

        all_sources = {item[1] for item in corpus}
        assert asyncio.run(visible_sources(CEO)) == all_sources
        assert asyncio.run(visible_sources(CTO)) == all_sources
        assert asyncio.run(visible_sources(SALES_MGR)) == {
            "sales_q4.txt",
            "users_dir.txt",
            "holidays.txt",
        }
        assert asyncio.run(visible_sources(MKT_MGR)) == {
            "mkt_budget.txt",
            "users_dir.txt",
            "holidays.txt",
        }
        assert asyncio.run(visible_sources(ALICE)) == {
            "alice_notes.txt",
            "holidays.txt",
        }
    finally:
        if client.collection_exists(collection_name):
            client.delete_collection(collection_name)
        asyncio.run(vector_service.aclose())
