"""Comprehensive API and live E2E tests for Task 2.6."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
from llama_index.core.schema import NodeWithScore, TextNode
from pymongo.errors import PyMongoError

from app.api.deps import (
    get_auth_service,
    get_current_user,
    get_mongo_service,
    get_notification_service,
    get_task_service,
    get_vector_service,
)
from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser
from app.main import create_app
from app.services.auth_service import AuthService
from app.services.llm_service import GeminiService
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService
from app.services.query_router import RoutePlan
from app.services.task_service import TaskService
from app.services.vector_store import QdrantVectorStoreService

CEO_CTX = AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive")
SALES_MGR = AuthenticatedUser(id="2", username="sales_mgr", role="manager", department="sales")
ALICE_EMP = AuthenticatedUser(
    id="3",
    username="alice",
    role="employee",
    department="sales",
    manager_id="sales_mgr",
)


def test_day2_routes_require_authentication() -> None:
    app = create_app()
    with TestClient(app) as client:
        assert client.post("/ingest/text", json={"text": "hi"}).status_code == 401
        assert (
            client.post(
                "/ingest/file",
                files={"file": ("doc.txt", b"hello", "text/plain")},
            ).status_code
            == 401
        )
        assert client.get("/documents").status_code == 401
        assert client.post("/retrieve", json={"query": "holiday"}).status_code == 401
        assert client.get("/notifications").status_code == 401
        assert client.patch("/notifications/abc/read").status_code == 401
        assert client.get("/tasks").status_code == 401
        assert client.patch("/tasks/TASK-0001", json={"status": "in_progress"}).status_code == 401


def test_ingest_retrieve_notifications_and_tasks_error_and_happy_paths() -> None:
    app = create_app()
    mock_mongo = MagicMock()
    mock_vector = MagicMock()
    mock_notif = MagicMock()
    mock_task = MagicMock()

    app.dependency_overrides[get_mongo_service] = lambda: mock_mongo
    app.dependency_overrides[get_vector_service] = lambda: mock_vector
    app.dependency_overrides[get_notification_service] = lambda: mock_notif
    app.dependency_overrides[get_task_service] = lambda: mock_task
    try:
        with TestClient(app) as client:
            # Employee blocked from department-wide sales ingest -> 403
            app.dependency_overrides[get_current_user] = lambda: ALICE_EMP
            assert (
                client.post(
                    "/ingest/text",
                    json={
                        "text": "Q4 deals",
                        "source": "deals.txt",
                        "department": "sales",
                        "access_level": "department",
                    },
                ).status_code
                == 403
            )

            # File upload validation: bad extension & empty file -> 400
            app.dependency_overrides[get_current_user] = lambda: SALES_MGR
            assert (
                client.post(
                    "/ingest/file",
                    files={"file": ("bad.exe", b"bin", "application/octet-stream")},
                    data={"department": "sales", "access_level": "department"},
                ).status_code
                == 400
            )
            assert (
                client.post(
                    "/ingest/file",
                    files={"file": ("empty.txt", b"", "text/plain")},
                    data={"department": "sales", "access_level": "department"},
                ).status_code
                == 400
            )

            # Happy /ingest/text with Sales Manager (cannot assign owner_id to someone else)
            mock_vector.ingest_text.return_value = (1, 2)
            mock_mongo.save_document.return_value = "doc_101"
            ing = client.post(
                "/ingest/text",
                json={
                    "text": "Enterprise sales playbook.",
                    "source": "playbook.txt",
                    "department": "sales",
                    "access_level": "department",
                    "owner_id": "someone_else",
                },
            )
            assert ing.status_code == 201
            assert ing.json()["owner_id"] == "sales_mgr"
            assert ing.json()["document_id"] == "doc_101"

            # Unconfigured Gemini key -> 503 on /retrieve
            mock_vector.search = AsyncMock(side_effect=ValueError("GOOGLE_API_KEY missing"))
            assert client.post("/retrieve", json={"query": "playbook"}).status_code == 503

            # Happy /retrieve
            mock_vector.search = AsyncMock(
                return_value=([
                    NodeWithScore(
                        node=TextNode(
                            text="Enterprise sales playbook.",
                            metadata={"source": "playbook.txt", "department": "sales"},
                        ),
                        score=0.94,
                    )
                ], RoutePlan("hybrid", ["playbook"], "default"))
            )
            ret = client.post("/api/v1/retrieve", json={"query": "playbook", "top_k": 3})
            assert ret.status_code == 200
            assert len(ret.json()["results"]) == 1
            assert ret.json()["plan"]["strategy"] == "hybrid"
            assert mock_vector.search.await_args.kwargs["filters"] is not None

            # Notifications error mapping (403, 404, 503)
            mock_notif.mark_as_read.side_effect = PermissionError("Denied")
            assert client.patch("/notifications/123/read").status_code == 403
            mock_notif.mark_as_read.side_effect = LookupError("Missing")
            assert client.patch("/notifications/123/read").status_code == 404
            mock_notif.list_inbox.side_effect = PyMongoError("DB down")
            assert client.get("/notifications").status_code == 503

            # Tasks error mapping (400 invalid transition, 403, 404)
            mock_task.update_task_status.side_effect = ValueError("Invalid status transition")
            assert (
                client.patch("/tasks/TASK-0001", json={"status": "open"}).status_code == 400
            )
            mock_task.update_task_status.side_effect = PermissionError("Denied")
            assert (
                client.patch("/tasks/TASK-0001", json={"status": "in_progress"}).status_code
                == 403
            )
            mock_task.update_task_status.side_effect = LookupError("Missing")
            assert (
                client.patch("/tasks/TASK-9999", json={"status": "in_progress"}).status_code
                == 404
            )
    finally:
        app.dependency_overrides.clear()


def test_live_e2e_day2_ingestion_retrieval_and_bus_apis() -> None:
    collection_name = "test_task2_6_e2e_chunks"
    db_name = "test_task2_6_e2e_db"
    live_settings = Settings(
        mongo_db_name=db_name,
        qdrant_url="http://localhost:6333",
        qdrant_collection_name=collection_name,
        jwt_secret_key="task2_6-e2e-secret-key-at-least-32-bytes",
    )
    # Qdrant cleanup must target the collection the retrieval mode really uses.
    collection_name = live_settings.active_qdrant_collection
    assert live_settings.is_gemini_configured is True

    app = create_app()
    gemini_svc = GeminiService(live_settings)
    mongo_svc = MongoDataService(live_settings)
    assert mongo_svc.ping() is True, "Local MongoDB must be running."
    auth_svc = AuthService(live_settings, mongo_svc)
    vector_svc = QdrantVectorStoreService(live_settings, gemini_svc)
    assert vector_svc.is_ready() is True, "Local Qdrant must be running."
    notif_svc = NotificationService(live_settings, mongo_svc)
    task_svc = TaskService(live_settings, mongo_svc)

    q_client, _ = vector_svc._get_clients()

    app.dependency_overrides[get_settings] = lambda: live_settings
    app.dependency_overrides[get_mongo_service] = lambda: mongo_svc
    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_vector_service] = lambda: vector_svc
    app.dependency_overrides[get_notification_service] = lambda: notif_svc
    app.dependency_overrides[get_task_service] = lambda: task_svc

    try:
        mongo_svc.client.drop_database(db_name)
        if q_client.collection_exists(collection_name):
            q_client.delete_collection(collection_name)

        with TestClient(app) as client:
            # 1. Bootstrap CEO, create Sales Manager & Alice Employee, log all 3 in
            assert (
                client.post(
                    "/auth/bootstrap-admin",
                    json={"username": "ceo", "password": "Password!123", "role": "ceo"},
                ).status_code
                == 201
            )
            ceo_tok = client.post(
                "/auth/login",
                data={"username": "ceo", "password": "Password!123"},
            ).json()["access_token"]
            ceo_h = {"Authorization": f"Bearer {ceo_tok}"}

            assert (
                client.post(
                    "/auth/users",
                    headers=ceo_h,
                    json={
                        "username": "sales_mgr",
                        "password": "Password!123",
                        "role": "manager",
                        "department": "sales",
                    },
                ).status_code
                == 201
            )
            assert (
                client.post(
                    "/auth/users",
                    headers=ceo_h,
                    json={
                        "username": "alice",
                        "password": "Password!123",
                        "role": "employee",
                        "department": "sales",
                        "manager_id": "sales_mgr",
                    },
                ).status_code
                == 201
            )

            mgr_tok = client.post(
                "/auth/login",
                data={"username": "sales_mgr", "password": "Password!123"},
            ).json()["access_token"]
            mgr_h = {"Authorization": f"Bearer {mgr_tok}"}

            alice_tok = client.post(
                "/auth/login",
                data={"username": "alice", "password": "Password!123"},
            ).json()["access_token"]
            alice_h = {"Authorization": f"Bearer {alice_tok}"}

            # 2. Ingest public, executive, sales file, and Alice private docs
            assert (
                client.post(
                    "/ingest/text",
                    headers=ceo_h,
                    json={
                        "text": "2026 Company Holiday Calendar: Jan 1, Jul 4, Dec 25.",
                        "source": "holidays.txt",
                        "department": "general",
                        "access_level": "public",
                    },
                ).status_code
                == 201
            )
            assert (
                client.post(
                    "/ingest/text",
                    headers=ceo_h,
                    json={
                        "text": "Confidential CEO board acquisition plan for Project Horizon.",
                        "source": "exec_memo.txt",
                        "department": "executive",
                        "access_level": "executive",
                    },
                ).status_code
                == 201
            )
            file_resp = client.post(
                "/ingest/file",
                headers=mgr_h,
                files={
                    "file": (
                        "sales_playbook.md",
                        b"# Enterprise Sales Playbook\nOffer annual billing discounts up to 15%.",
                        "text/markdown",
                    )
                },
                data={"department": "sales", "access_level": "department"},
            )
            assert file_resp.status_code == 201
            assert file_resp.json()["source"] == "sales_playbook.md"

            assert (
                client.post(
                    "/ingest/text",
                    headers=alice_h,
                    json={
                        "text": "Alice private call notes with Acme procurement lead.",
                        "source": "alice_notes.txt",
                        "department": "sales",
                        "access_level": "private",
                    },
                ).status_code
                == 201
            )

            # 3. Verify GET /documents and POST /retrieve RBAC isolation
            ceo_docs = client.get("/documents", headers=ceo_h).json()
            mgr_docs = client.get("/documents", headers=mgr_h).json()
            alice_docs = client.get("/documents", headers=alice_h).json()

            assert ceo_docs["accessible_documents"] == 4
            assert ceo_docs["total_vectors_in_collection"] == 4
            assert set(mgr_docs["sources"]) == {"holidays.txt", "sales_playbook.md"}
            assert set(alice_docs["sources"]) == {"holidays.txt", "alice_notes.txt"}

            ceo_hits = {
                r["metadata"]["source"]
                for r in client.post(
                    "/retrieve",
                    headers=ceo_h,
                    json={"query": "holiday acquisition sales Acme", "top_k": 10},
                ).json()["results"]
            }
            mgr_hits = {
                r["metadata"]["source"]
                for r in client.post(
                    "/retrieve",
                    headers=mgr_h,
                    json={"query": "holiday acquisition sales Acme", "top_k": 10},
                ).json()["results"]
            }
            alice_hits = {
                r["metadata"]["source"]
                for r in client.post(
                    "/retrieve",
                    headers=alice_h,
                    json={"query": "holiday acquisition sales Acme", "top_k": 10},
                ).json()["results"]
            }

            assert ceo_hits == {"holidays.txt", "exec_memo.txt", "sales_playbook.md", "alice_notes.txt"}
            assert mgr_hits == {"holidays.txt", "sales_playbook.md"}
            assert alice_hits == {"holidays.txt", "alice_notes.txt"}

            # 4. Verify GET /notifications, PATCH /notifications/{id}/read, GET /tasks, PATCH /tasks/{id}
            sales_notif = notif_svc.notify_department(
                department="sales",
                sender_agent="SalesAgent",
                title="Playbook Indexed",
                message="sales_playbook.md is ready.",
            )
            alice_notif = notif_svc.notify_user(
                recipient_username="alice",
                sender_agent="HRAgent",
                title="Welcome Alice",
                message="Your account is verified.",
            )

            alice_inbox = client.get("/notifications", headers=alice_h).json()
            assert alice_inbox["total"] == 1
            assert alice_inbox["unread_count"] == 1
            assert alice_inbox["notifications"][0]["id"] == alice_notif["id"]

            # Alice cannot mark Sales dept notification read
            assert (
                client.patch(
                    f"/notifications/{sales_notif['id']}/read",
                    headers=alice_h,
                ).status_code
                == 403
            )
            # Sales Manager marks it read
            read_mgr = client.patch(
                f"/notifications/{sales_notif['id']}/read",
                headers=mgr_h,
            )
            assert read_mgr.status_code == 200
            assert read_mgr.json()["is_read"] is True

            # Task endpoints
            created_task = task_svc.create_task(
                from_agent="SalesAgent",
                to_agent="LegalAgent",
                requested_by_user="sales_mgr",
                department="sales",
                title="Review Acme Corp MSA",
            )
            mgr_tasks = client.get("/tasks", headers=mgr_h).json()
            assert mgr_tasks["total"] == 1
            assert mgr_tasks["tasks"][0]["task_code"] == created_task["task_code"]
            assert client.get("/tasks", headers=alice_h).json()["total"] == 0

            updated_task = client.patch(
                f"/tasks/{created_task['task_code']}",
                headers=mgr_h,
                json={"status": "completed", "result": "MSA approved"},
            )
            assert updated_task.status_code == 200
            assert updated_task.json()["status"] == "completed"
            assert updated_task.json()["result"] == "MSA approved"
    finally:
        app.dependency_overrides.clear()
        mongo_svc.client.drop_database(db_name)
        if q_client.collection_exists(collection_name):
            q_client.delete_collection(collection_name)
        mongo_svc.close()
        asyncio.run(vector_svc.aclose())
