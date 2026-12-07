"""Comprehensive unit and live MongoDB tests for Task 1.5."""

from unittest.mock import MagicMock

import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings
from app.core.security import AuthenticatedUser, decode_access_token, hash_password
from app.services.auth_service import AccountStatusError, AuthService
from app.services.mongo_service import MongoDataService

TEST_JWT_SECRET = "task1_5-test-secret-key-at-least-32-bytes"


def test_mongo_service_unconfigured_and_close() -> None:
    unconfigured = Settings(_env_file=None, mongo_uri="")
    svc = MongoDataService(unconfigured)
    assert svc.ping() is False
    with pytest.raises(ValueError, match="MONGO_URI"):
        _ = svc.client

    placeholder = Settings(_env_file=None, mongo_uri="mongodb+srv://<username>:<password>@host")
    svc_placeholder = MongoDataService(placeholder)
    assert svc_placeholder.ping() is False

    # Close safely closes mocked client and clears state
    mock_client = MagicMock()
    svc._client = mock_client
    svc.close()
    mock_client.close.assert_called_once()
    assert svc._client is None


def test_auth_service_unit_edge_cases() -> None:
    fake_col = MagicMock()
    fake_mongo = MagicMock()
    fake_mongo.collection.return_value = fake_col
    settings = Settings(_env_file=None, jwt_secret_key=TEST_JWT_SECRET)
    auth = AuthService(settings=settings, mongo_service=fake_mongo)
    auth._indexes_initialized = True

    # Non-admin bootstrap role rejected
    fake_col.count_documents.return_value = 0
    with pytest.raises(ValueError, match="ceo"):
        auth.bootstrap_admin("bob", "password123", role="manager")  # type: ignore[arg-type]

    # Duplicate bootstrap blocked
    fake_col.count_documents.return_value = 1
    with pytest.raises(PermissionError, match="Bootstrap is disabled"):
        auth.bootstrap_admin("ceo", "password123", role="ceo")

    # Duplicate username raises clean ValueError
    fake_col.insert_one.side_effect = DuplicateKeyError("dup")
    with pytest.raises(ValueError, match="already exists"):
        auth.request_access("alice", "password123", requested_department="sales")
    fake_col.insert_one.side_effect = None

    admin = AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive")

    # Invalid ObjectId & missing user
    with pytest.raises(ValueError, match="Invalid user_id"):
        auth.verify_user("not-an-object-id", admin, "approve", role="employee", department="sales")

    fake_col.find_one.return_value = None
    with pytest.raises(LookupError, match="not found"):
        auth.verify_user(str(ObjectId()), admin, "approve", role="employee", department="sales")

    # Missing role/department on approve & invalid decision
    fake_col.find_one.return_value = {"_id": ObjectId(), "username": "alice"}
    with pytest.raises(ValueError, match="Both 'role' and 'department'"):
        auth.verify_user(str(ObjectId()), admin, "approve")

    with pytest.raises(ValueError, match="Decision must be"):
        auth.verify_user(str(ObjectId()), admin, "maybe")

    # Wrong password -> PermissionError
    fake_col.find_one.return_value = {
        "_id": ObjectId(),
        "username": "alice",
        "password_hash": hash_password("correct123"),
        "status": "active",
    }
    with pytest.raises(PermissionError, match="Invalid username or password"):
        auth.authenticate("alice", "wrongpass")


def test_live_mongodb_onboarding_and_profile_lifecycle() -> None:
    live_settings = Settings(
        mongo_db_name="test_task1_5_onboarding_db",
        jwt_secret_key=TEST_JWT_SECRET,
    )
    mongo_svc = MongoDataService(live_settings)
    assert mongo_svc.ping() is True, "Local MongoDB container must be running for Task 1.5 live test."

    auth_svc = AuthService(live_settings, mongo_svc)
    try:
        mongo_svc.client.drop_database("test_task1_5_onboarding_db")

        # 1. Bootstrap CEO & verify MongoDB indexes created
        ceo = auth_svc.bootstrap_admin(
            username="CEO_Main",
            password="CeoPassword!123",
            full_name="Chief Executive",
            email="ceo@company.com",
            role="ceo",
        )
        assert ceo["username"] == "ceo_main"
        assert ceo["status"] == "active"
        assert ceo["role"] == "ceo"
        assert ceo["department"] == "executive"

        indexes = mongo_svc.collection(live_settings.mongo_users_collection).index_information()
        assert "username_1" in indexes
        assert indexes["username_1"]["unique"] is True
        assert "status_1_created_at_1" in indexes

        # Second bootstrap fails
        with pytest.raises(PermissionError):
            auth_svc.bootstrap_admin("cto", "CtoPassword!123", role="cto")

        # 2. Employee requests access -> pending_verification
        alice_req = auth_svc.request_access(
            username="Alice",
            password="AlicePass!123",
            full_name="Alice Smith",
            email="ALICE@Company.com",
            requested_department="Sales",
            reason="New enterprise AE",
        )
        assert alice_req["username"] == "alice"
        assert alice_req["status"] == "pending_verification"
        assert alice_req["role"] is None
        assert alice_req["department"] is None
        assert alice_req["requested_department"] == "sales"

        # Duplicate access request blocked
        with pytest.raises(ValueError, match="already exists"):
            auth_svc.request_access("alice", "AlicePass!123", requested_department="sales")

        # 3. Pending user cannot log in
        with pytest.raises(AccountStatusError, match="pending Admin verification"):
            auth_svc.authenticate("alice", "AlicePass!123")

        # Pending user appears in queue
        pending = auth_svc.list_pending_users()
        assert [u["username"] for u in pending] == ["alice"]

        # 4. Admin approves Alice and assigns role, department, manager, leave balance
        admin_ctx = AuthenticatedUser(
            id=ceo["id"],
            username=ceo["username"],
            role="ceo",
            department="executive",
        )
        verified_alice = auth_svc.verify_user(
            user_id=alice_req["id"],
            admin_user=admin_ctx,
            decision="approve",
            role="employee",
            department="sales",
            manager_id="Sales_Mgr",
            leave_balance={"casual": 14, "sick": 8, "earned": 15},
        )
        assert verified_alice["status"] == "active"
        assert verified_alice["role"] == "employee"
        assert verified_alice["department"] == "sales"
        assert verified_alice["manager_id"] == "sales_mgr"
        assert verified_alice["verified_by"] == "ceo_main"
        assert verified_alice["leave_balance"]["casual"] == 14
        assert auth_svc.list_pending_users() == []

        # 5. Verified Alice logs in and gets valid JWT
        auth_user_dict, token = auth_svc.authenticate("alice", "AlicePass!123")
        assert auth_user_dict["status"] == "active"
        decoded = decode_access_token(token, TEST_JWT_SECRET)
        assert decoded.username == "alice"
        assert decoded.role == "employee"
        assert decoded.department == "sales"
        assert decoded.manager_id == "sales_mgr"

        # 6. Profile fetch and update persist to MongoDB
        updated = auth_svc.update_profile(
            username="alice",
            full_name="Alice Johnson",
            email="alice.j@company.com",
        )
        assert updated["full_name"] == "Alice Johnson"
        assert updated["email"] == "alice.j@company.com"
        fetched = auth_svc.get_user_profile("alice")
        assert fetched["full_name"] == "Alice Johnson"

        # 7. Rejected user cannot log in
        eve_req = auth_svc.request_access("eve", "EvePass!123", requested_department="finance")
        rejected = auth_svc.verify_user(
            user_id=eve_req["id"],
            admin_user=admin_ctx,
            decision="reject",
            rejection_reason="Unverified contractor",
        )
        assert rejected["status"] == "rejected"
        with pytest.raises(AccountStatusError, match="Unverified contractor"):
            auth_svc.authenticate("eve", "EvePass!123")

        # 8. Admin direct provisioning creates active manager immediately
        mgr = auth_svc.create_user_by_admin(
            username="sales_mgr",
            password="MgrPass!123",
            role="manager",
            department="Sales",
            admin_username="ceo_main",
            full_name="Sales Lead",
        )
        assert mgr["status"] == "active"
        assert mgr["role"] == "manager"
        _, mgr_token = auth_svc.authenticate("sales_mgr", "MgrPass!123")
        assert decode_access_token(mgr_token, TEST_JWT_SECRET).role == "manager"
    finally:
        mongo_svc.client.drop_database("test_task1_5_onboarding_db")
        mongo_svc.close()
