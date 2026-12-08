"""Unit and live MongoDB tests for Task 4.3 (app/services/finance_service.py)."""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import pytest
from bson import ObjectId

from app.core.config import Settings
from app.core.security import AuthenticatedUser
from app.services.finance_service import DEFAULT_DEPARTMENT_BUDGETS, FinanceService
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService

CEO = AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive")
CTO = AuthenticatedUser(id="2", username="cto", role="cto", department="executive")
FIN_MGR = AuthenticatedUser(id="3", username="fin_mgr", role="manager", department="finance")
SALES_MGR = AuthenticatedUser(id="4", username="sales_mgr", role="manager", department="sales")
ALICE = AuthenticatedUser(id="5", username="alice", role="employee", department="sales")
BOB = AuthenticatedUser(id="6", username="bob", role="employee", department="technology")


def test_finance_service_validation_and_error_paths() -> None:
    fake_col = MagicMock()
    fake_mongo = MagicMock()
    fake_mongo.collection.return_value = fake_col
    fake_notif = MagicMock()
    svc = FinanceService(Settings(_env_file=None), fake_mongo, fake_notif)
    svc._indexes_initialized = True

    with pytest.raises(ValueError, match="positive number"):
        svc.submit_expense(ALICE, 0, "USD", "travel", "Flight")
    with pytest.raises(ValueError, match="positive number"):
        svc.submit_expense(ALICE, -25.0, "USD", "travel", "Flight")
    with pytest.raises(ValueError, match="positive number"):
        svc.submit_expense(ALICE, float("nan"), "USD", "travel", "Flight")
    with pytest.raises(ValueError, match="positive number"):
        svc.submit_expense(ALICE, True, "USD", "travel", "Flight")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="Currency"):
        svc.submit_expense(ALICE, 50.0, "  ", "travel", "Flight")

    with pytest.raises(ValueError, match="Invalid expense category"):
        svc.submit_expense(ALICE, 50.0, "USD", "crypto", "Flight")

    with pytest.raises(ValueError, match="description cannot be empty"):
        svc.submit_expense(ALICE, 50.0, "USD", "travel", "   ")

    with pytest.raises(PermissionError, match="another department"):
        svc.submit_expense(ALICE, 50.0, "USD", "travel", "Flight", department="technology")

    with pytest.raises(ValueError, match="Invalid expense status"):
        svc.list_expenses(CEO, status_filter="paid")

    with pytest.raises(ValueError, match="Decision must be"):
        svc.decide_expense(FIN_MGR, "EXP-0001", "hold")

    with pytest.raises(ValueError, match="Invalid expense identifier"):
        svc.decide_expense(FIN_MGR, "bad-id", "approve")

    fake_col.find_one.return_value = None
    with pytest.raises(LookupError, match="not found"):
        svc.decide_expense(FIN_MGR, "EXP-9999", "approve")

    # Self-approval and unauthorized deciders blocked
    fake_col.find_one.return_value = {
        "_id": ObjectId(),
        "claim_code": "EXP-0001",
        "username": "fin_mgr",
        "department": "finance",
        "amount": 100.0,
        "status": "pending",
    }
    with pytest.raises(PermissionError, match="your own expense"):
        svc.decide_expense(FIN_MGR, "EXP-0001", "approve")

    fake_col.find_one.return_value["username"] = "alice"
    with pytest.raises(PermissionError, match="Finance Manager or an Admin"):
        svc.decide_expense(SALES_MGR, "EXP-0001", "approve")
    with pytest.raises(PermissionError, match="Finance Manager or an Admin"):
        svc.decide_expense(BOB, "EXP-0001", "approve")

    # Finance Manager cannot approve > $2,500
    fake_col.find_one.return_value["amount"] = 2600.0
    with pytest.raises(PermissionError, match="CEO or CTO"):
        svc.decide_expense(FIN_MGR, "EXP-0001", "approve")

    # Double decision fails when atomic find_one_and_update claims nothing
    fake_col.find_one.return_value["amount"] = 200.0
    fake_col.find_one_and_update.return_value = None
    fake_col.find_one.return_value["status"] = "approved"
    with pytest.raises(ValueError, match="already approved"):
        svc.decide_expense(FIN_MGR, "EXP-0001", "reject")

    # Budget authorization rules
    with pytest.raises(PermissionError, match="Employees cannot view"):
        svc.get_department_budget(ALICE)
    with pytest.raises(PermissionError, match="only inspect the 'sales'"):
        svc.get_department_budget(SALES_MGR, "finance")


def test_live_mongodb_finance_expenses_and_budgets() -> None:
    db_name = "test_task4_3_finance_db"
    settings = Settings(mongo_db_name=db_name)
    mongo_svc = MongoDataService(settings)
    assert mongo_svc.ping() is True, "Local MongoDB must be running for Task 4.3 live test."

    notif_svc = NotificationService(settings, mongo_svc)
    fin_svc = FinanceService(settings, mongo_svc, notif_svc)

    try:
        mongo_svc.client.drop_database(db_name)

        e1 = fin_svc.submit_expense(
            ALICE,
            amount=450.0,
            currency="usd",
            category="travel",
            description="Customer QBR round-trip flight",
        )
        e2 = fin_svc.submit_expense(
            BOB,
            amount=3200.0,
            currency="USD",
            category="equipment",
            description="High-memory workstation for load tests",
            ticket_ref="tkt-0004",
        )
        e3 = fin_svc.submit_expense(
            FIN_MGR,
            amount=120.0,
            category="meals",
            description="Month-end close team lunch",
        )
        e4 = fin_svc.submit_expense(
            ALICE,
            amount=310.0,
            category="software",
            description="Annual analytics plugin license",
        )

        assert [e1["claim_code"], e2["claim_code"], e3["claim_code"], e4["claim_code"]] == [
            "EXP-0001",
            "EXP-0002",
            "EXP-0003",
            "EXP-0004",
        ]
        assert e1["department"] == "sales"
        assert e1["requires_executive_approval"] is False
        assert e2["requires_executive_approval"] is True
        assert e2["ticket_ref"] == "TKT-0004"

        # Indexes initialized cleanly
        indexes = fin_svc._expenses().index_information()
        assert any("claim_code" in idx["key"][0] for idx in indexes.values())

        # Notification targeting checks
        assert {n["recipient_department"] for n in e1["notifications"]} == {"finance"}
        assert {n["recipient_department"] for n in e2["notifications"]} == {"finance", "executive"}

        # RBAC listing checks
        assert {e["claim_code"] for e in fin_svc.list_expenses(ALICE)} == {"EXP-0001", "EXP-0004"}
        assert {e["claim_code"] for e in fin_svc.list_expenses(BOB)} == {"EXP-0002"}
        assert {e["claim_code"] for e in fin_svc.list_expenses(SALES_MGR)} == {"EXP-0001", "EXP-0004"}
        assert len(fin_svc.list_expenses(FIN_MGR)) == 4
        assert len(fin_svc.list_expenses(CEO, department_filter="technology")) == 1

        # Threshold & self-approval enforcement
        with pytest.raises(PermissionError, match="your own expense"):
            fin_svc.decide_expense(FIN_MGR, "EXP-0003", "approve")
        with pytest.raises(PermissionError, match="CEO or CTO"):
            fin_svc.decide_expense(FIN_MGR, "EXP-0002", "approve")

        approved_e1 = fin_svc.decide_expense(FIN_MGR, "exp-0001", "approve", comment="Receipts valid")
        assert approved_e1["status"] == "approved"
        assert approved_e1["reviewed_by"] == "fin_mgr"
        assert any("EXP-0001 approved" in n["title"] for n in notif_svc.list_inbox(ALICE))

        approved_e2 = fin_svc.decide_expense(CTO, "EXP-0002", "approve", comment="Approved for Q4 tests")
        assert approved_e2["status"] == "approved"
        assert approved_e2["reviewed_by"] == "cto"
        assert any("EXP-0002 approved" in n["title"] for n in notif_svc.list_inbox(BOB))

        # Concurrent double decision guard on EXP-0004: exactly one succeeds
        def race_decide(actor: AuthenticatedUser, decision: str) -> str:
            try:
                fin_svc.decide_expense(actor, "EXP-0004", decision)
                return "ok"
            except ValueError:
                return "duplicate"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = sorted(
                pool.map(lambda args: race_decide(*args), [(FIN_MGR, "approve"), (CEO, "reject")])
            )
        assert outcomes == ["duplicate", "ok"]

        # Budget aggregation & RBAC check
        sales_budget = fin_svc.get_department_budget(SALES_MGR)
        assert sales_budget["department"] == "sales"
        assert sales_budget["allocated_budget"] == DEFAULT_DEPARTMENT_BUDGETS["sales"]
        assert sales_budget["approved_spend"] >= 450.0
        assert sales_budget["remaining_budget"] == round(
            sales_budget["allocated_budget"] - sales_budget["approved_spend"], 2
        )

        tech_budget = fin_svc.get_department_budget(FIN_MGR, "technology")
        assert tech_budget["approved_spend"] == 3200.0
        assert tech_budget["approved_claims_count"] == 1
        assert tech_budget["pending_exposure"] == 0.0
    finally:
        mongo_svc.client.drop_database(db_name)
        mongo_svc.close()
