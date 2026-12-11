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
SUPPORT_MGR = AuthenticatedUser(
    id="5", username="support_mgr", role="manager", department="support"
)


def test_seed_knowledge_base_is_idempotent_and_rbac_isolated() -> None:
    db_name = "test_task2_7_seed_db"
    collection_name = "test_task2_7_seed_chunks"
    settings = Settings(
        mongo_db_name=db_name,
        qdrant_url="http://localhost:6333",
        qdrant_collection_name=collection_name,
    )
    # Qdrant cleanup must target the collection the retrieval mode really uses.
    collection_name = settings.active_qdrant_collection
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
        # The leave policy is company-wide: other departments can read it
        assert "hr_leave_policy.md" in sales_sources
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
        assert "hr_leave_policy.md" in alice_sources
        assert "sales_enterprise_playbook.md" not in alice_sources
        assert "executive_q4_board_memo.md" not in alice_sources
        assert "support_refund_sla_kb.md" not in alice_sources

        support_sources = asyncio.run(
            retrieve_sources(SUPPORT_MGR, "Platinum SLA refund escalation FinanceAgent TechAgent")
        )
        assert "support_refund_sla_kb.md" in support_sources
        assert "sales_enterprise_playbook.md" not in support_sources
        assert "executive_q4_board_memo.md" not in support_sources
    finally:
        mongo_svc.client.drop_database(db_name)
        if q_client.collection_exists(collection_name):
            q_client.delete_collection(collection_name)
        mongo_svc.close()
        asyncio.run(vector_svc.aclose())


def test_reseed_replaces_outdated_seed_copy_but_keeps_user_uploads() -> None:
    db_name = "test_task3_1_reseed_db"
    collection_name = "test_task3_1_reseed_chunks"
    settings = Settings(
        mongo_db_name=db_name,
        qdrant_url="http://localhost:6333",
        qdrant_collection_name=collection_name,
    )
    # Qdrant cleanup must target the collection the retrieval mode really uses.
    collection_name = settings.active_qdrant_collection
    mongo_svc = MongoDataService(settings)
    vector_svc = QdrantVectorStoreService(settings, GeminiService(settings))
    q_client, _ = vector_svc._get_clients()

    def drop() -> None:
        mongo_svc.client.drop_database(db_name)
        if q_client.collection_exists(collection_name):
            q_client.delete_collection(collection_name)

    try:
        drop()
        old = {
            "source": "hr_leave_policy.md",
            "department": "hr",
            "owner_id": "hr_mgr",
            "access_level": "department",
        }
        # The previous seeder's department-only copy, plus a user upload with the same name
        for text, extra in (("Old seeded policy.", {"seeded": True}), ("My own notes.", {})):
            _, chunks = vector_svc.ingest_text(text=text, metadata=extra, **old)
            mongo_svc.save_document(content=text, metadata=extra, chunks_created=chunks, **old)

        seed_knowledge_base(settings=settings)

        docs = list(mongo_svc.collection(settings.mongo_documents_collection).find(
            {"source": "hr_leave_policy.md"}
        ))
        seeded = [d for d in docs if d["metadata"].get("seeded")]
        assert len(seeded) == 1
        assert (seeded[0]["department"], seeded[0]["access_level"]) == ("general", "public")
        assert [d["content"] for d in docs if not d["metadata"].get("seeded")] == ["My own notes."]

        points, _ = q_client.scroll(collection_name, limit=100, with_payload=True)
        policy_texts = sorted(
            p.payload.get("_node_content", "")
            for p in points
            if p.payload.get("source") == "hr_leave_policy.md"
        )
        assert len(policy_texts) == 2
        assert not any("Old seeded policy." in t for t in policy_texts)
        assert any("My own notes." in t for t in policy_texts)
    finally:
        drop()
        mongo_svc.close()
        asyncio.run(vector_svc.aclose())
