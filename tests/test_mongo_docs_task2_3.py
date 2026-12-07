"""Unit and live MongoDB tests for Task 2.3 (3-tier operational documents)."""

from unittest.mock import MagicMock

from app.core.config import Settings
from app.core.security import AuthenticatedUser
from app.services.mongo_service import MongoDataService

CEO = AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive")
CTO = AuthenticatedUser(id="2", username="cto", role="cto", department="executive")
SALES_MGR = AuthenticatedUser(id="3", username="sales_mgr", role="manager", department="sales")
MKT_MGR = AuthenticatedUser(id="4", username="mkt_mgr", role="manager", department="marketing")
ALICE = AuthenticatedUser(id="5", username="alice", role="employee", department="sales")
BOB = AuthenticatedUser(id="6", username="bob", role="employee", department="hr")


def test_list_documents_preview_truncation_and_close_resets_index_flag() -> None:
    settings = Settings(_env_file=None, mongo_uri="mongodb://localhost:27017")
    svc = MongoDataService(settings)

    long_content = "A" * 250
    fake_col = MagicMock()
    fake_cursor = MagicMock()
    fake_cursor.sort.return_value = fake_cursor
    fake_cursor.limit.return_value = [
        {
            "_id": "doc123",
            "source": "policy.md",
            "department": "general",
            "owner_id": "ceo",
            "access_level": "public",
            "chunks_created": 4,
            "content": long_content,
            "created_at": "2026-12-07T00:00:00+00:00",
        }
    ]
    fake_col.find.return_value = fake_cursor

    mock_client = MagicMock()
    mock_client.__getitem__.return_value.__getitem__.return_value = fake_col
    svc._client = mock_client

    docs = svc.list_documents(ALICE, limit=10, preview_chars=50)
    assert len(docs) == 1
    assert docs[0]["id"] == "doc123"
    assert docs[0]["preview"] == ("A" * 50) + "..."
    assert fake_col.create_index.call_count == 3

    # Second call reuses initialized indexes
    svc.list_documents(ALICE, limit=10, preview_chars=50)
    assert fake_col.create_index.call_count == 3

    svc.close()
    assert svc._doc_indexes_initialized is False
    mock_client.close.assert_called_once()


def test_live_mongodb_3tier_document_storage_indexes_and_rbac() -> None:
    live_settings = Settings(mongo_db_name="test_task2_3_docs_db")
    svc = MongoDataService(live_settings)
    assert svc.ping() is True, "Local MongoDB container must be running for Task 2.3 live test."

    try:
        svc.client.drop_database("test_task2_3_docs_db")

        entries = [
            ("Sales Q4 targets and forecast", "sales_q4.txt", "Sales", "Sales_Mgr", "department", 3),
            ("Marketing Q4 ad spend plan", "mkt_plan.txt", "Marketing", "Mkt_Mgr", "department", 2),
            ("Employee office directory", "users_dir.txt", "users", "ceo", "department", 1),
            ("Confidential board acquisition memo", "exec_memo.txt", "executive", "ceo", "executive", 2),
            ("Alice personal deal notes", "alice_notes.txt", "users", "Alice", "private", 1),
            ("Bob personal HR review", "bob_notes.txt", "users", "bob", "private", 1),
            ("2026 Company Holiday Calendar", "holidays.txt", "general", "ceo", "public", 1),
        ]
        inserted_ids: list[str] = []
        for content, source, dept, owner, level, chunks in entries:
            doc_id = svc.save_document(
                source=source,
                content=content,
                department=dept,
                owner_id=owner,
                access_level=level,  # type: ignore[arg-type]
                metadata={"tag": "seed"},
                chunks_created=chunks,
            )
            assert doc_id
            inserted_ids.append(doc_id)

        assert len(inserted_ids) == len(entries)

        # Verify MongoDB indexes created on documents collection
        indexes = svc.collection(live_settings.mongo_documents_collection).index_information()
        assert "department_1_access_level_1" in indexes
        assert "owner_id_1" in indexes
        assert "source_1_created_at_-1" in indexes

        # CEO & CTO see all 7 documents
        ceo_stats = svc.get_document_stats(CEO)
        assert ceo_stats["accessible_documents"] == 7
        assert set(ceo_stats["sources"]) == {item[1] for item in entries}
        assert len(svc.list_documents(CTO)) == 7

        # Sales Manager sees sales + users + public (3 docs)
        sales_stats = svc.get_document_stats(SALES_MGR)
        assert sales_stats["accessible_documents"] == 3
        assert set(sales_stats["sources"]) == {"sales_q4.txt", "users_dir.txt", "holidays.txt"}
        assert {d["source"] for d in svc.list_documents(SALES_MGR)} == {
            "sales_q4.txt",
            "users_dir.txt",
            "holidays.txt",
        }

        # Marketing Manager sees marketing + users + public (3 docs)
        mkt_stats = svc.get_document_stats(MKT_MGR)
        assert mkt_stats["accessible_documents"] == 3
        assert set(mkt_stats["sources"]) == {"mkt_plan.txt", "users_dir.txt", "holidays.txt"}

        # Alice sees only her private notes + public holidays
        alice_stats = svc.get_document_stats(ALICE)
        assert alice_stats["accessible_documents"] == 2
        assert set(alice_stats["sources"]) == {"alice_notes.txt", "holidays.txt"}

        # Bob sees only his private notes + public holidays
        bob_stats = svc.get_document_stats(BOB)
        assert bob_stats["accessible_documents"] == 2
        assert set(bob_stats["sources"]) == {"bob_notes.txt", "holidays.txt"}

        # Limit & newest-first ordering
        limited = svc.list_documents(CEO, limit=2)
        assert len(limited) == 2
        assert limited[0]["source"] == "holidays.txt"
        assert limited[1]["source"] == "bob_notes.txt"
    finally:
        svc.client.drop_database("test_task2_3_docs_db")
        svc.close()
