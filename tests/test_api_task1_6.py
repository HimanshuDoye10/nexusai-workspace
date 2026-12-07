"""Comprehensive API and live E2E tests for Task 1.6."""

from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from pymongo.errors import PyMongoError

from app.api.deps import get_auth_service, get_current_user, get_mongo_service
from app.core.config import Settings, get_settings
from app.core.constants import DEFAULT_LEAVE_BALANCE
from app.core.security import AuthenticatedUser
from app.main import create_app
from app.services.auth_service import AccountStatusError, AuthService
from app.services.mongo_service import MongoDataService

CEO_CTX = AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive")
MGR_CTX = AuthenticatedUser(id="2", username="sales_mgr", role="manager", department="sales")
EMP_CTX = AuthenticatedUser(
    id="3",
    username="alice",
    role="employee",
    department="sales",
    manager_id="sales_mgr",
)


def _sample_user(
    *,
    user_id: str = "3",
    username: str = "alice",
    role: str | None = "employee",
    department: str | None = "sales",
    status: str = "active",
    manager_id: str | None = "sales_mgr",
    full_name: str = "Alice Smith",
    email: str = "alice@company.com",
) -> dict:
    return {
        "id": user_id,
        "username": username,
        "full_name": full_name,
        "email": email,
        "role": role,
        "department": department,
        "requested_department": department or "sales",
        "manager_id": manager_id,
        "status": status,
        "leave_balance": dict(DEFAULT_LEAVE_BALANCE),
        "verified_by": "ceo" if status == "active" else None,
        "rejection_reason": None,
        "created_at": "2026-12-07T00:00:00+00:00",
    }


def test_health_routes_unconfigured(tmp_path: Path) -> None:
    app = create_app()
    unconfigured = Settings(
        _env_file=None,
        google_api_key="",
        mongo_uri="",
        qdrant_path=str(tmp_path / "qdrant"),
        qdrant_url="",
    )
    (tmp_path / "qdrant").mkdir(parents=True, exist_ok=True)
    app.dependency_overrides[get_settings] = lambda: unconfigured
    app.dependency_overrides[get_mongo_service] = lambda: MongoDataService(unconfigured)
    try:
        with TestClient(app) as client:
            r1 = client.get("/health")
            r2 = client.get("/api/v1/health")
    finally:
        app.dependency_overrides.clear()

    assert r1.status_code == 200
    assert r2.status_code == 200
    data = r1.json()
    assert data["status"] == "ok"
    assert data["gemini_configured"] is False
    assert data["mongo_configured"] is False
    assert data["mongo_connected"] is False
    assert data["qdrant_mode"] == "local_disk"
    assert data["qdrant_ready"] is True


def test_auth_routes_error_codes_and_guards() -> None:
    app = create_app()
    mock_auth = MagicMock()
    app.dependency_overrides[get_auth_service] = lambda: mock_auth
    try:
        with TestClient(app) as client:
            # Bootstrap conflict (409) and DB down (503)
            mock_auth.bootstrap_admin.side_effect = PermissionError("Bootstrap disabled")
            assert (
                client.post(
                    "/auth/bootstrap-admin",
                    json={"username": "ceo", "password": "password123"},
                ).status_code
                == 409
            )

            mock_auth.bootstrap_admin.side_effect = PyMongoError("Mongo down")
            assert (
                client.post(
                    "/auth/bootstrap-admin",
                    json={"username": "ceo", "password": "password123"},
                ).status_code
                == 503
            )

            # Request access duplicate username -> 409
            mock_auth.request_access.side_effect = ValueError("Username 'alice' already exists.")
            assert (
                client.post(
                    "/auth/request-access",
                    json={"username": "alice", "password": "password123"},
                ).status_code
                == 409
            )

            # Login errors: 401 bad creds, 403 pending/rejected, 503 DB error
            mock_auth.authenticate.side_effect = PermissionError("Invalid username or password.")
            assert (
                client.post("/auth/login", data={"username": "a", "password": "b"}).status_code
                == 401
            )

            mock_auth.authenticate.side_effect = AccountStatusError("Pending verification")
            assert (
                client.post("/auth/login", data={"username": "a", "password": "b"}).status_code
                == 403
            )

            mock_auth.authenticate.side_effect = ValueError("MONGO_URI missing")
            assert (
                client.post("/auth/login", data={"username": "a", "password": "b"}).status_code
                == 503
            )

            # Unauthenticated protected calls -> 401
            assert client.get("/auth/pending-users").status_code == 401
            assert client.get("/auth/me").status_code == 401

            # Non-admin blocked from admin endpoints -> 403
            app.dependency_overrides[get_current_user] = lambda: MGR_CTX
            assert client.get("/auth/pending-users").status_code == 403
            assert (
                client.post(
                    "/auth/verify-user/507f1f77bcf86cd799439011",
                    json={"decision": "reject"},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    "/auth/users",
                    json={
                        "username": "bob",
                        "password": "password123",
                        "role": "employee",
                        "department": "hr",
                    },
                ).status_code
                == 403
            )

            # Admin verify errors: 404 not found, 400 invalid id
            app.dependency_overrides[get_current_user] = lambda: CEO_CTX
            mock_auth.verify_user.side_effect = LookupError("User not found")
            assert (
                client.post(
                    "/auth/verify-user/507f1f77bcf86cd799439011",
                    json={"decision": "reject"},
                ).status_code
                == 404
            )
            mock_auth.verify_user.side_effect = ValueError("Invalid user_id format.")
            assert (
                client.post(
                    "/auth/verify-user/bad-id",
                    json={"decision": "reject"},
                ).status_code
                == 400
            )

            # /auth/me fallback if LookupError occurs
            app.dependency_overrides[get_current_user] = lambda: EMP_CTX
            mock_auth.get_user_profile.side_effect = LookupError("missing")
            me_fallback = client.get("/auth/me")
            assert me_fallback.status_code == 200
            assert me_fallback.json()["username"] == "alice"

            # /auth/profile 404 when user missing
            mock_auth.update_profile.side_effect = LookupError("missing")
            assert client.patch("/auth/profile", json={"full_name": "New"}).status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_live_e2e_fastapi_onboarding_flow_with_docker_mongo_and_qdrant() -> None:
    live_settings = Settings(
        mongo_db_name="test_task1_6_e2e_db",
        jwt_secret_key="task1_6-e2e-secret-key-at-least-32-bytes",
    )
    app = create_app()
    mongo_svc = MongoDataService(live_settings)
    assert mongo_svc.ping() is True, "Local MongoDB container must be running."

    auth_svc = AuthService(live_settings, mongo_svc)
    app.dependency_overrides[get_settings] = lambda: live_settings
    app.dependency_overrides[get_mongo_service] = lambda: mongo_svc
    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    try:
        mongo_svc.client.drop_database("test_task1_6_e2e_db")
        with TestClient(app) as client:
            # 1. Health check verifies live MongoDB + Qdrant + Gemini config
            health = client.get("/health")
            assert health.status_code == 200
            h_data = health.json()
            assert h_data["mongo_connected"] is True
            assert h_data["qdrant_mode"] == "server"
            assert h_data["qdrant_ready"] is True
            assert h_data["gemini_configured"] is True

            # 2. Bootstrap initial CEO admin
            boot = client.post(
                "/auth/bootstrap-admin",
                json={
                    "username": "ceo",
                    "password": "CeoPassword!123",
                    "full_name": "Chief Executive",
                    "email": "ceo@company.com",
                    "role": "ceo",
                },
            )
            assert boot.status_code == 201
            assert boot.json()["status"] == "active"

            # 3. Employee Alice requests access -> pending_verification
            req = client.post(
                "/auth/request-access",
                json={
                    "username": "alice",
                    "password": "AlicePassword!123",
                    "full_name": "Alice Smith",
                    "email": "alice@company.com",
                    "requested_department": "sales",
                    "reason": "Enterprise AE onboarding",
                },
            )
            assert req.status_code == 201
            alice_id = req.json()["id"]
            assert req.json()["status"] == "pending_verification"

            # 4. Pending Alice cannot log in yet
            blocked = client.post(
                "/auth/login",
                data={"username": "alice", "password": "AlicePassword!123"},
            )
            assert blocked.status_code == 403

            # 5. CEO logs in and checks pending queue
            ceo_login = client.post(
                "/auth/login",
                data={"username": "ceo", "password": "CeoPassword!123"},
            )
            assert ceo_login.status_code == 200
            ceo_headers = {"Authorization": f"Bearer {ceo_login.json()['access_token']}"}

            pending = client.get("/auth/pending-users", headers=ceo_headers)
            assert pending.status_code == 200
            assert pending.json()["total"] == 1
            assert pending.json()["users"][0]["username"] == "alice"

            # 6. CEO directly creates Sales Manager and approves Alice
            mgr = client.post(
                "/auth/users",
                headers=ceo_headers,
                json={
                    "username": "sales_mgr",
                    "password": "MgrPassword!123",
                    "role": "manager",
                    "department": "sales",
                    "full_name": "Sales Manager",
                },
            )
            assert mgr.status_code == 201

            verify = client.post(
                f"/auth/verify-user/{alice_id}",
                headers=ceo_headers,
                json={
                    "decision": "approve",
                    "role": "employee",
                    "department": "sales",
                    "manager_id": "sales_mgr",
                },
            )
            assert verify.status_code == 200
            assert verify.json()["status"] == "active"
            assert verify.json()["manager_id"] == "sales_mgr"

            # 7. Approved Alice logs in, reads /auth/me, and updates /auth/profile
            alice_login = client.post(
                "/auth/login",
                data={"username": "alice", "password": "AlicePassword!123"},
            )
            assert alice_login.status_code == 200
            alice_headers = {"Authorization": f"Bearer {alice_login.json()['access_token']}"}

            me = client.get("/auth/me", headers=alice_headers)
            assert me.status_code == 200
            assert me.json()["department"] == "sales"
            assert me.json()["leave_balance"]["casual"] == 12

            patched = client.patch(
                "/auth/profile",
                headers=alice_headers,
                json={"full_name": "Alice Johnson", "email": "alice.j@company.com"},
            )
            assert patched.status_code == 200
            assert patched.json()["full_name"] == "Alice Johnson"
            assert patched.json()["email"] == "alice.j@company.com"
    finally:
        app.dependency_overrides.clear()
        mongo_svc.client.drop_database("test_task1_6_e2e_db")
        mongo_svc.close()
