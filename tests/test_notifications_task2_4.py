"""Unit and live MongoDB tests for Task 2.4 (notification_service.py)."""

from unittest.mock import MagicMock

import pytest
from bson import ObjectId

from app.core.config import Settings
from app.core.security import AuthenticatedUser
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService

CEO = AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive")
CTO = AuthenticatedUser(id="2", username="cto", role="cto", department="executive")
HR_MGR = AuthenticatedUser(id="3", username="hr_mgr", role="manager", department="hr")
SALES_MGR = AuthenticatedUser(id="4", username="sales_mgr", role="manager", department="sales")
ALICE = AuthenticatedUser(id="5", username="alice", role="employee", department="sales")
BOB = AuthenticatedUser(id="6", username="bob", role="employee", department="hr")


def test_notification_service_validation_and_error_paths() -> None:
    fake_col = MagicMock()
    fake_mongo = MagicMock()
    fake_mongo.collection.return_value = fake_col
    svc = NotificationService(Settings(_env_file=None), fake_mongo)
    svc._indexes_initialized = True

    with pytest.raises(ValueError, match="recipient_username"):
        svc.notify_user("   ", "HRAgent", "Title", "Body")

    with pytest.raises(ValueError, match="Invalid department"):
        svc.notify_department("nonexistent", "HRAgent", "Title", "Body")

    with pytest.raises(ValueError, match="required"):
        svc.notify_user("alice", "HRAgent", "   ", "Body")

    with pytest.raises(ValueError, match="Invalid notification_id"):
        svc.mark_as_read(ALICE, "not-an-object-id")

    fake_col.find_one.return_value = None
    with pytest.raises(LookupError, match="not found"):
        svc.mark_as_read(ALICE, str(ObjectId()))

    # Employee cannot mark another user's or department's notification as read
    fake_col.find_one.return_value = {
        "_id": ObjectId(),
        "recipient_user_id": "bob",
        "recipient_department": None,
    }
    with pytest.raises(PermissionError, match="not authorized"):
        svc.mark_as_read(ALICE, str(ObjectId()))


def test_delete_notification_rbac_and_clear_read_scope() -> None:
    fake_col = MagicMock()
    fake_mongo = MagicMock()
    fake_mongo.collection.return_value = fake_col
    svc = NotificationService(Settings(_env_file=None), fake_mongo)
    svc._indexes_initialized = True

    with pytest.raises(ValueError, match="Invalid notification_id"):
        svc.delete_notification(ALICE, "bad-id")

    fake_col.find_one.return_value = None
    with pytest.raises(LookupError, match="not found"):
        svc.delete_notification(ALICE, str(ObjectId()))

    fake_col.find_one.return_value = {"_id": ObjectId(), "recipient_user_id": "bob"}
    with pytest.raises(PermissionError, match="not authorized"):
        svc.delete_notification(ALICE, str(ObjectId()))
    fake_col.delete_one.assert_not_called()

    own_id = ObjectId()
    fake_col.find_one.return_value = {"_id": own_id, "recipient_user_id": "alice"}
    svc.delete_notification(ALICE, str(own_id))
    fake_col.delete_one.assert_called_once_with({"_id": own_id})

    # Clearing read notifications only touches the caller's personal inbox, even for admins.
    fake_col.delete_many.return_value.deleted_count = 4
    assert svc.clear_read(CEO) == 4
    fake_col.delete_many.assert_called_once_with({"recipient_user_id": "ceo", "is_read": True})


def test_live_mongodb_notification_bus_isolation_and_read_flow() -> None:
    live_settings = Settings(mongo_db_name="test_task2_4_notifications_db")
    mongo_svc = MongoDataService(live_settings)
    assert mongo_svc.ping() is True, "Local MongoDB container must be running for Task 2.4 live test."

    notif_svc = NotificationService(live_settings, mongo_svc)
    try:
        mongo_svc.client.drop_database("test_task2_4_notifications_db")

        n_alice = notif_svc.notify_user(
            recipient_username="Alice",
            sender_agent="HRAgent",
            title="Leave Submitted",
            message="Your 3-day leave request LR-001 was logged.",
            ref_collection="leave_requests",
            ref_id="LR-001",
        )
        n_bob = notif_svc.notify_user(
            recipient_username="bob",
            sender_agent="FinanceAgent",
            title="Expense Approved",
            message="Claim EXP-012 has been reimbursed.",
            ref_collection="expenses",
            ref_id="EXP-012",
        )
        n_hr = notif_svc.notify_department(
            department="HR",
            sender_agent="HRAgent",
            title="Leave Approval Needed",
            message="Alice requested 3 days leave.",
            ref_collection="leave_requests",
            ref_id="LR-001",
        )
        n_sales = notif_svc.notify_department(
            department="Sales",
            sender_agent="SalesAgent",
            title="New Enterprise Deal",
            message="Acme Corp $50k opportunity assigned.",
            ref_collection="deals",
            ref_id="DEAL-009",
        )

        # Verify MongoDB indexes created on notifications collection
        indexes = mongo_svc.collection(
            live_settings.mongo_notifications_collection
        ).index_information()
        assert "recipient_user_id_1_is_read_1_created_at_-1" in indexes
        assert "recipient_department_1_created_at_-1" in indexes

        # CEO & CTO see all 4 notifications
        assert len(notif_svc.list_inbox(CEO)) == 4
        assert notif_svc.unread_count(CTO) == 4

        # Managers see own + own department only
        hr_inbox = notif_svc.list_inbox(HR_MGR)
        assert {n["id"] for n in hr_inbox} == {n_hr["id"]}
        assert notif_svc.unread_count(HR_MGR) == 1

        sales_inbox = notif_svc.list_inbox(SALES_MGR)
        assert {n["id"] for n in sales_inbox} == {n_sales["id"]}
        assert notif_svc.unread_count(SALES_MGR) == 1

        # Employees see only their own personal notifications (even in same department)
        alice_inbox = notif_svc.list_inbox(ALICE)
        assert {n["id"] for n in alice_inbox} == {n_alice["id"]}
        assert notif_svc.unread_count(ALICE) == 1

        bob_inbox = notif_svc.list_inbox(BOB)
        assert {n["id"] for n in bob_inbox} == {n_bob["id"]}

        # Authorization checks on mark_as_read
        with pytest.raises(PermissionError):
            notif_svc.mark_as_read(ALICE, n_sales["id"])
        with pytest.raises(PermissionError):
            notif_svc.mark_as_read(SALES_MGR, n_hr["id"])

        # Alice marks her own notification read
        read_alice = notif_svc.mark_as_read(ALICE, n_alice["id"])
        assert read_alice["is_read"] is True
        assert read_alice["read_by"] == "alice"
        assert notif_svc.unread_count(ALICE) == 0
        assert notif_svc.list_inbox(ALICE, unread_only=True) == []

        # Sales manager marks sales department notification read
        read_sales = notif_svc.mark_as_read(SALES_MGR, n_sales["id"])
        assert read_sales["is_read"] is True
        assert read_sales["read_by"] == "sales_mgr"
        assert notif_svc.unread_count(SALES_MGR) == 0
        assert notif_svc.unread_count(CEO) == 2
    finally:
        mongo_svc.client.drop_database("test_task2_4_notifications_db")
        mongo_svc.close()
