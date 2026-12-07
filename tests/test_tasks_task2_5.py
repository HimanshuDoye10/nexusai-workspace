"""Unit and live MongoDB tests for Task 2.5 (task_service.py)."""

from unittest.mock import MagicMock

import pytest
from bson import ObjectId

from app.core.config import Settings
from app.core.security import AuthenticatedUser
from app.services.mongo_service import MongoDataService
from app.services.task_service import TaskService

CEO = AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive")
CTO = AuthenticatedUser(id="2", username="cto", role="cto", department="executive")
TECH_MGR = AuthenticatedUser(id="3", username="tech_mgr", role="manager", department="technology")
SALES_MGR = AuthenticatedUser(id="4", username="sales_mgr", role="manager", department="sales")
ALICE = AuthenticatedUser(id="5", username="alice", role="employee", department="hr")
BOB = AuthenticatedUser(id="6", username="bob", role="employee", department="support")


def test_task_service_validation_and_error_paths() -> None:
    fake_col = MagicMock()
    fake_mongo = MagicMock()
    fake_mongo.collection.return_value = fake_col
    svc = TaskService(Settings(_env_file=None), fake_mongo)
    svc._indexes_initialized = True

    with pytest.raises(ValueError, match="required"):
        svc.create_task("HRAgent", "TechAgent", "alice", "technology", "   ")

    with pytest.raises(ValueError, match="Invalid department"):
        svc.create_task("HRAgent", "TechAgent", "alice", "unknown_dept", "Laptop setup")

    with pytest.raises(ValueError, match="Invalid status"):
        svc.list_tasks(CEO, status_filter="archived")

    with pytest.raises(ValueError, match="Invalid status"):
        svc.update_task_status(CEO, str(ObjectId()), "done")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="Invalid task_id"):
        svc.update_task_status(CEO, "bad-id", "in_progress")

    fake_col.find_one.return_value = None
    with pytest.raises(LookupError, match="not found"):
        svc.update_task_status(CEO, "TASK-9999", "in_progress")

    # Completed task cannot reopen
    fake_col.find_one.return_value = {
        "_id": ObjectId(),
        "task_code": "TASK-0001",
        "department": "technology",
        "requested_by_user": "alice",
        "status": "completed",
    }
    with pytest.raises(ValueError, match="Invalid status transition"):
        svc.update_task_status(CEO, "TASK-0001", "open")

    # Unauthorized employee or cross-department manager blocked
    fake_col.find_one.return_value = {
        "_id": ObjectId(),
        "task_code": "TASK-0002",
        "department": "technology",
        "requested_by_user": "alice",
        "status": "open",
    }
    with pytest.raises(PermissionError, match="not authorized"):
        svc.update_task_status(BOB, "TASK-0002", "in_progress")
    with pytest.raises(PermissionError, match="not authorized"):
        svc.update_task_status(SALES_MGR, "TASK-0002", "in_progress")


def test_live_mongodb_cross_agent_task_bus_lifecycle() -> None:
    live_settings = Settings(mongo_db_name="test_task2_5_tasks_db")
    mongo_svc = MongoDataService(live_settings)
    assert mongo_svc.ping() is True, "Local MongoDB container must be running for Task 2.5 live test."

    task_svc = TaskService(live_settings, mongo_svc)
    try:
        mongo_svc.client.drop_database("test_task2_5_tasks_db")

        t1 = task_svc.create_task(
            from_agent="HRAgent",
            to_agent="TechAgent",
            requested_by_user="Alice",
            department="Technology",
            title="Provision laptop and GitHub access for Alice",
            payload={"start_date": "2026-12-10"},
        )
        t2 = task_svc.create_task(
            from_agent="SupportAgent",
            to_agent="FinanceAgent",
            requested_by_user="bob",
            department="finance",
            title="Issue duplicate charge refund #441",
            payload={"amount": 199.0},
        )
        t3 = task_svc.create_task(
            from_agent="SalesAgent",
            to_agent="LegalAgent",
            requested_by_user="sales_mgr",
            department="sales",
            title="Review Acme Corp net-60 MSA",
            payload={"deal_value": 50000},
        )

        assert t1["task_code"] == "TASK-0001"
        assert t2["task_code"] == "TASK-0002"
        assert t3["task_code"] == "TASK-0003"
        assert t1["status"] == "open"

        # Verify MongoDB indexes created
        indexes = mongo_svc.collection(live_settings.mongo_tasks_collection).index_information()
        assert "task_code_1" in indexes
        assert indexes["task_code_1"]["unique"] is True
        assert "to_agent_1_status_1" in indexes
        assert "department_1_created_at_-1" in indexes
        assert "requested_by_user_1" in indexes

        # RBAC visibility
        assert len(task_svc.list_tasks(CEO)) == 3
        assert len(task_svc.list_tasks(CTO)) == 3
        assert {t["task_code"] for t in task_svc.list_tasks(TECH_MGR)} == {"TASK-0001"}
        assert {t["task_code"] for t in task_svc.list_tasks(SALES_MGR)} == {"TASK-0003"}
        assert {t["task_code"] for t in task_svc.list_tasks(ALICE)} == {"TASK-0001"}
        assert {t["task_code"] for t in task_svc.list_tasks(BOB)} == {"TASK-0002"}

        # Tech manager updates TASK-0001 by task_code -> in_progress -> completed
        in_prog = task_svc.update_task_status(
            TECH_MGR,
            "TASK-0001",
            "in_progress",
            result="Laptop ordered",
        )
        assert in_prog["status"] == "in_progress"
        assert in_prog["result"] == "Laptop ordered"

        completed = task_svc.update_task_status(
            TECH_MGR,
            t1["id"],
            "completed",
            result="Laptop & GitHub provisioned",
        )
        assert completed["status"] == "completed"
        assert completed["updated_by"] == "tech_mgr"

        # Filter by status
        assert {t["task_code"] for t in task_svc.list_tasks(CEO, status_filter="completed")} == {
            "TASK-0001"
        }
        assert {t["task_code"] for t in task_svc.list_tasks(CEO, status_filter="open")} == {
            "TASK-0002",
            "TASK-0003",
        }

        # Unauthorized update rejected
        with pytest.raises(PermissionError):
            task_svc.update_task_status(ALICE, "TASK-0002", "completed")
    finally:
        mongo_svc.client.drop_database("test_task2_5_tasks_db")
        mongo_svc.close()
