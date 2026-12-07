"""Comprehensive tests for Task 1.3 (security.py and deps.py)."""

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from llama_index.core.schema import TextNode
from llama_index.core.vector_stores.types import VectorStoreQuery
from llama_index.vector_stores.qdrant import QdrantVectorStore
from qdrant_client import QdrantClient

from app.api.deps import get_current_user, require_admin
from app.core.config import Settings, get_settings
from app.core.security import (
    AuthenticatedUser,
    allowed_manager_departments,
    build_mongo_access_filter,
    build_qdrant_access_filter,
    create_access_token,
    decode_access_token,
    hash_password,
    is_admin_role,
    validate_ingest_permission,
    verify_password,
)

TEST_SECRET = "test-secret-key-at-least-32-characters-long"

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


def test_password_hashing_and_edge_cases() -> None:
    hashed = hash_password("StrongPass!123")
    assert hashed != "StrongPass!123"
    assert verify_password("StrongPass!123", hashed) is True
    assert verify_password("WrongPass", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password("StrongPass!123", "") is False
    assert verify_password("StrongPass!123", "not-a-valid-bcrypt-hash") is False

    with pytest.raises(ValueError, match="Password cannot be empty"):
        hash_password("")


def test_jwt_create_decode_and_expiration() -> None:
    token = create_access_token(
        user=ALICE,
        secret_key=TEST_SECRET,
        expire_minutes=60,
    )
    decoded = decode_access_token(token=token, secret_key=TEST_SECRET)
    assert decoded == ALICE
    assert decoded.manager_id == "sales_mgr"
    assert decoded.status == "active"

    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(token=token, secret_key="wrong-secret-key-at-least-32-bytes")

    expired_token = create_access_token(
        user=ALICE,
        secret_key=TEST_SECRET,
        expire_minutes=-1,
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token=expired_token, secret_key=TEST_SECRET)


def test_admin_role_and_manager_department_helpers() -> None:
    assert is_admin_role("ceo") is True
    assert is_admin_role("cto") is True
    assert is_admin_role("manager") is False
    assert is_admin_role("employee") is False
    assert is_admin_role("user") is False
    assert is_admin_role(None) is False

    assert allowed_manager_departments(" Sales ") == ["general", "sales", "users"]
    assert allowed_manager_departments("marketing") == ["general", "marketing", "users"]


def test_qdrant_access_filter_isolation_across_roles() -> None:
    assert build_qdrant_access_filter(CEO) is None
    assert build_qdrant_access_filter(CTO) is None

    client = QdrantClient(":memory:")
    try:
        vs = QdrantVectorStore(collection_name="rbac_test", client=client)
        vs.add(
            [
                TextNode(
                    text="Sales pipeline Q4",
                    embedding=[1.0, 0.0, 0.0, 0.0],
                    metadata={"source": "sales_q4", "department": "sales", "owner_id": "sales_mgr", "access_level": "department"},
                ),
                TextNode(
                    text="Marketing ad spend",
                    embedding=[1.0, 0.0, 0.0, 0.0],
                    metadata={"source": "mkt_ads", "department": "marketing", "owner_id": "mkt_mgr", "access_level": "department"},
                ),
                TextNode(
                    text="Employee directory",
                    embedding=[1.0, 0.0, 0.0, 0.0],
                    metadata={"source": "users_dir", "department": "users", "owner_id": "ceo", "access_level": "department"},
                ),
                TextNode(
                    text="CEO board memo",
                    embedding=[1.0, 0.0, 0.0, 0.0],
                    metadata={"source": "exec_memo", "department": "executive", "owner_id": "ceo", "access_level": "executive"},
                ),
                TextNode(
                    text="Alice personal leave note",
                    embedding=[1.0, 0.0, 0.0, 0.0],
                    metadata={"source": "alice_private", "department": "users", "owner_id": "alice", "access_level": "private"},
                ),
                TextNode(
                    text="Bob personal note",
                    embedding=[1.0, 0.0, 0.0, 0.0],
                    metadata={"source": "bob_private", "department": "users", "owner_id": "bob", "access_level": "private"},
                ),
                TextNode(
                    text="Company holiday policy",
                    embedding=[1.0, 0.0, 0.0, 0.0],
                    metadata={"source": "public_policy", "department": "general", "owner_id": "ceo", "access_level": "public"},
                ),
            ]
        )

        def visible_sources(user: AuthenticatedUser) -> set[str]:
            res = vs.query(
                VectorStoreQuery(
                    query_embedding=[1.0, 0.0, 0.0, 0.0],
                    similarity_top_k=10,
                    filters=build_qdrant_access_filter(user),
                )
            )
            return {node.metadata["source"] for node in res.nodes}

        all_sources = {
            "sales_q4",
            "mkt_ads",
            "users_dir",
            "exec_memo",
            "alice_private",
            "bob_private",
            "public_policy",
        }
        assert visible_sources(CEO) == all_sources
        assert visible_sources(CTO) == all_sources
        assert visible_sources(SALES_MGR) == {"sales_q4", "users_dir", "public_policy"}
        assert visible_sources(MKT_MGR) == {"mkt_ads", "users_dir", "public_policy"}
        assert visible_sources(ALICE) == {"alice_private", "public_policy"}
    finally:
        client.close()


def test_mongo_access_filter_structure() -> None:
    assert build_mongo_access_filter(CEO) == {}
    assert build_mongo_access_filter(CTO) == {}

    sales_filter = build_mongo_access_filter(SALES_MGR)
    assert sales_filter["$or"][0] == {
        "department": {"$in": ["general", "sales", "users"]},
        "access_level": {"$in": ["public", "department"]},
    }
    assert sales_filter["$or"][1] == {"owner_id": "sales_mgr"}

    assert build_mongo_access_filter(ALICE) == {
        "$or": [{"owner_id": "alice"}, {"access_level": "public"}]
    }


def test_validate_ingest_permission_matrix() -> None:
    # CEO & CTO can ingest anywhere including executive
    validate_ingest_permission(CEO, "executive", "executive")
    validate_ingest_permission(CTO, "marketing", "department")

    # Manager can ingest into own department, users, or general (not executive or other dept)
    validate_ingest_permission(SALES_MGR, "sales", "department")
    validate_ingest_permission(SALES_MGR, "users", "department")
    validate_ingest_permission(SALES_MGR, "general", "public")

    with pytest.raises(PermissionError, match="executive"):
        validate_ingest_permission(SALES_MGR, "sales", "executive")

    with pytest.raises(PermissionError, match="marketing"):
        validate_ingest_permission(SALES_MGR, "marketing", "department")

    # Employees can only ingest private documents under users or own department
    validate_ingest_permission(ALICE, "users", "private")
    validate_ingest_permission(ALICE, "sales", "private")

    with pytest.raises(PermissionError):
        validate_ingest_permission(ALICE, "sales", "department")

    with pytest.raises(PermissionError):
        validate_ingest_permission(ALICE, "general", "public")

    with pytest.raises(PermissionError):
        validate_ingest_permission(ALICE, "marketing", "private")


def test_fastapi_deps_get_current_user_and_require_admin() -> None:
    test_app = FastAPI()
    test_settings = Settings(_env_file=None, jwt_secret_key=TEST_SECRET)
    test_app.dependency_overrides[get_settings] = lambda: test_settings

    @test_app.get("/protected")
    def protected_route(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
        return user.model_dump()

    @test_app.get("/admin-only")
    def admin_route(admin: AuthenticatedUser = Depends(require_admin)) -> dict:
        return {"admin": admin.username, "role": admin.role}

    with TestClient(test_app) as client:
        # Missing or invalid token -> 401
        assert client.get("/protected").status_code == 401
        assert client.get("/protected", headers={"Authorization": "Bearer bad.token"}).status_code == 401

        # Pending or rejected status -> 403
        pending_tok = create_access_token(
            AuthenticatedUser(
                id="10",
                username="pending_u",
                role="employee",
                department="sales",
                status="pending_verification",
            ),
            secret_key=TEST_SECRET,
        )
        rejected_tok = create_access_token(
            AuthenticatedUser(
                id="11",
                username="rejected_u",
                role="employee",
                department="sales",
                status="rejected",
            ),
            secret_key=TEST_SECRET,
        )
        assert client.get("/protected", headers={"Authorization": f"Bearer {pending_tok}"}).status_code == 403
        assert client.get("/protected", headers={"Authorization": f"Bearer {rejected_tok}"}).status_code == 403

        # Active employee -> 200 on /protected, 403 on /admin-only
        alice_tok = create_access_token(ALICE, secret_key=TEST_SECRET)
        ok_resp = client.get("/protected", headers={"Authorization": f"Bearer {alice_tok}"})
        assert ok_resp.status_code == 200
        assert ok_resp.json()["username"] == "alice"
        assert client.get("/admin-only", headers={"Authorization": f"Bearer {alice_tok}"}).status_code == 403

        # Active manager -> 403 on /admin-only
        mgr_tok = create_access_token(SALES_MGR, secret_key=TEST_SECRET)
        assert client.get("/admin-only", headers={"Authorization": f"Bearer {mgr_tok}"}).status_code == 403

        # CEO & CTO -> 200 on /admin-only
        ceo_tok = create_access_token(CEO, secret_key=TEST_SECRET)
        cto_tok = create_access_token(CTO, secret_key=TEST_SECRET)
        assert client.get("/admin-only", headers={"Authorization": f"Bearer {ceo_tok}"}).status_code == 200
        assert client.get("/admin-only", headers={"Authorization": f"Bearer {cto_tok}"}).status_code == 200
