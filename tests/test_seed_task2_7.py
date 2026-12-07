"""Tests for Task 2.7 (scripts/seed_knowledge_base.py)."""

import asyncio

from app.core.config import Settings
from app.core.security import AuthenticatedUser, build_qdrant_access_filter
from app.services.llm_service import GeminiService
from app.services.mongo_service import MongoDataService
from app.services.vector_store import QdrantVectorStoreService
from scripts.seed_knowledge_base import SEED_DOCUMENTS, seed_knowledge_base

CEO = AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive")
SALES_MGR = AuthenticatedUser(id="2", username="sales_mgr", role="manager", department="sales")
HR_MGR = AuthenticatedUser(id="3", username="hr_mgr", role="manager", department="hr")
ALICE = AuthenticatedUser(id="4", username="alice", role="employee", department="sales")


def test_seed_knowledge_base_is_idempotent_and_rbac_isolated() -> None:
    db_name = "test_task2_7_seed_db"
    collection_name = "test_task2_7_seed_chunks"
    settings = Settings(
        mongo_db_name=db_name,
        qdrant_url="http://localhost:6333",
        qdrant_collection_name=collection_name,
    )
    assert settings.is_gemini_configured is True

    mongo_svc = MongoDataService(settings)
    vector_svc = QdrantVectorStoreService(settings, GeminiService(settings))
    q_client, _ = vector_svc._get_clients()

    try:
        mongo_svc.client.drop_database(db_name)
        if q_client.collection_exists(collection_name):
            q_client.delete_collection(collection_name)

        # First seed inserts all documents
        first = seed_knowledge_base(settings=settings)
        assert first["total_seed_docs"] == len(SEED_DOCUMENTS)
        assert first["inserted"] == len(SEED_DOCUMENTS)
        assert first["skipped"] == 0
        assert first["mongo_documents"] == len(SEED_DOCUMENTS)
        assert first["qdrant_vectors"] >= len(SEED_DOCUMENTS)

        # Second seed skips everything (idempotent)
        second = seed_knowledge_base(settings=settings)
        assert second["inserted"] == 0
        assert second["skipped"] == len(SEED_DOCUMENTS)
        assert second["mongo_documents"] == len(SEED_DOCUMENTS)
        assert second["qdrant_vectors"] == first["qdrant_vectors"]

        # Verify RBAC isolation across seeded corpus
        async def retrieve_sources(user: AuthenticatedUser, query: str) -> set[str]:
            nodes = await vector_svc.retrieve(
                query=query,
                top_k=15,
                filters=build_qdrant_access_filter(user),
            )
            return {n.node.metadata["source"] for n in nodes}

        ceo_sources = asyncio.run(retrieve_sources(CEO, "Project Horizon holiday leave pricing"))
        assert "executive_q4_board_memo.md" in ceo_sources
        assert "sales_enterprise_playbook.md" in ceo_sources
        assert "hr_leave_policy.md" in ceo_sources

        sales_sources = asyncio.run(
            retrieve_sources(SALES_MGR, "Project Horizon holiday leave pricing")
        )
        assert "sales_enterprise_playbook.md" in sales_sources
        assert "company_holidays_2026.md" in sales_sources
        assert "executive_q4_board_memo.md" not in sales_sources
        assert "hr_leave_policy.md" not in sales_sources
        assert "alice_personal_notes.md" not in sales_sources

        hr_sources = asyncio.run(retrieve_sources(HR_MGR, "casual leave holiday Project Horizon"))
        assert "hr_leave_policy.md" in hr_sources
        assert "executive_q4_board_memo.md" not in hr_sources
        assert "sales_enterprise_playbook.md" not in hr_sources

        alice_sources = asyncio.run(
            retrieve_sources(ALICE, "Acme pilot holiday Project Horizon pricing")
        )
        assert "alice_personal_notes.md" in alice_sources
        assert "company_holidays_2026.md" in alice_sources
        assert "sales_enterprise_playbook.md" not in alice_sources
        assert "executive_q4_board_memo.md" not in alice_sources
    finally:
        mongo_svc.client.drop_database(db_name)
        if q_client.collection_exists(collection_name):
            q_client.delete_collection(collection_name)
        mongo_svc.close()
        asyncio.run(vector_svc.aclose())
