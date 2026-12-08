"""API route tests for Task 4.4 (/tickets, /finance/expenses, /finance/budget)."""

from collections.abc import Iterator
from dataclasses import dataclass
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import PyMongoError

from app.api.deps import (
    get_current_user,
    get_finance_service,
    get_ticket_service,
)
from app.core.config import Settings
from app.core.security import AuthenticatedUser
from app.main import create_app
from app.services.finance_service import FinanceService
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService
from app.services.ticket_service import TicketService

USERS: dict[str, AuthenticatedUser] = {
    "ceo": AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive"),
    "tech_mgr": AuthenticatedUser(
        id="2", username="tech_mgr", role="manager", department="technology"
    ),
    "fin_mgr": AuthenticatedUser(
        id="3", username="fin_mgr", role="manager", department="finance"
    ),
    "sales_mgr": AuthenticatedUser(
        id="4", username="sales_mgr", role="manager", department="sales"
    ),
    "alice": AuthenticatedUser(id="5", username="alice", role="employee", department="sales"),
    "bob": AuthenticatedUser(id="6", username="bob", role="employee", department="technology"),
}


@dataclass
class Day4Env:
    settings: Settings
    mongo: MongoDataService
    tickets: TicketService
    finance: FinanceService


@pytest.fixture
def ops_api() -> Iterator[tuple[TestClient, callable, Day4Env]]:
    settings = Settings(mongo_db_name=f"test_day4_routes_{uuid4().hex[:10]}")
    mongo = MongoDataService(settings)
    assert mongo.ping() is True, "Local MongoDB must be running for Task 4.4 route tests."
    notifications = NotificationService(settings, mongo)
    tickets = TicketService(settings, mongo, notifications)
    finance = FinanceService(settings, mongo, notifications)
    env = Day4Env(settings=settings, mongo=mongo, tickets=tickets, finance=finance)

    app = create_app()
    app.dependency_overrides[get_ticket_service] = lambda: tickets
    app.dependency_overrides[get_finance_service] = lambda: finance

    def sign_in(username: str) -> None:
        app.dependency_overrides[get_current_user] = lambda: USERS[username]

    try:
        with TestClient(app) as client:
            yield client, sign_in, env
    finally:
        app.dependency_overrides.clear()
        mongo.client.drop_database(settings.mongo_db_name)
        mongo.close()


def test_day4_routes_require_authentication() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/tickets").status_code == 401
        assert (
            client.post(
                "/tickets",
                json={"title": "VPN issue", "description": "Cannot connect"},
            ).status_code
            == 401
        )
        assert (
            client.patch("/tickets/TKT-0001", json={"status": "in_progress"}).status_code == 401
        )
        assert client.get("/finance/expenses").status_code == 401
        assert (
            client.post(
                "/finance/expenses",
                json={"amount": 50, "description": "Lunch"},
            ).status_code
            == 401
        )
        assert (
            client.patch(
                "/finance/expenses/EXP-0001/decision", json={"decision": "approve"}
            ).status_code
            == 401
        )
        assert client.get("/finance/budget").status_code == 401


def test_tickets_rest_lifecycle_and_errors(ops_api) -> None:
    client, sign_in, _ = ops_api

    sign_in("alice")
    created = client.post(
        "/tickets",
        json={
            "department": "technology",
            "ticket_type": "it",
            "priority": "P2",
            "title": "Laptop Docker daemon error",
            "description": "Docker Desktop fails on WSL2 mount.",
        },
    )
    assert created.status_code == 201
    assert created.json()["ticket_code"] == "TKT-0001"
    assert created.json()["status"] == "open"
    assert client.get("/api/v1/tickets").json()["total"] == 1

    # Validation checks
    assert (
        client.post(
            "/tickets",
            json={"priority": "P9", "title": "Bad priority", "description": "desc"},
        ).status_code
        == 422
    )
    assert client.patch("/tickets/TKT-0001", json={}).status_code == 422

    # Unrelated employee bob cannot update before assignment
    sign_in("bob")
    assert client.patch("/tickets/TKT-0001", json={"status": "in_progress"}).status_code == 403

    # Tech manager assigns to bob, then bob resolves
    sign_in("tech_mgr")
    assert client.get("/tickets?department=technology&status=open").json()["total"] == 1
    assert client.patch("/tickets/TKT-0001", json={"assignee": "bob"}).status_code == 200
    assert (
        client.patch("/tickets/TKT-9999", json={"status": "in_progress"}).status_code == 404
    )

    sign_in("bob")
    resolved = client.patch(
        "/api/v1/tickets/TKT-0001",
        json={"status": "resolved", "resolution_note": "Reset WSL2 distro"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"


def test_finance_expenses_and_budget_rest_lifecycle(ops_api) -> None:
    client, sign_in, _ = ops_api

    sign_in("alice")
    c1 = client.post(
        "/finance/expenses",
        json={"amount": 350.0, "category": "travel", "description": "Client onsite cab & flight"},
    )
    c2 = client.post(
        "/finance/expenses",
        json={"amount": 3100.0, "category": "equipment", "description": "Enterprise test server"},
    )
    assert c1.status_code == 201 and c1.json()["claim_code"] == "EXP-0001"
    assert c2.status_code == 201 and c2.json()["requires_executive_approval"] is True
    assert (
        client.post(
            "/finance/expenses", json={"amount": -10, "description": "Invalid"}
        ).status_code
        == 422
    )

    # Employee cannot approve or inspect budgets
    assert (
        client.patch("/finance/expenses/EXP-0001/decision", json={"decision": "approve"}).status_code
        == 403
    )
    assert client.get("/finance/budget").status_code == 403

    # Finance Manager approves EXP-0001, blocked on double decision and > $2,500
    sign_in("fin_mgr")
    assert client.get("/api/v1/finance/expenses").json()["total"] == 2
    dec1 = client.patch(
        "/finance/expenses/EXP-0001/decision",
        json={"decision": "approve", "comment": "Valid receipts"},
    )
    assert dec1.status_code == 200 and dec1.json()["status"] == "approved"
    assert (
        client.patch("/finance/expenses/EXP-0001/decision", json={"decision": "reject"}).status_code
        == 400
    )
    assert (
        client.patch("/finance/expenses/EXP-0002/decision", json={"decision": "approve"}).status_code
        == 403
    )
    assert (
        client.patch("/finance/expenses/EXP-9999/decision", json={"decision": "approve"}).status_code
        == 404
    )

    # CEO approves > $2,500 claim and inspects budget
    sign_in("ceo")
    dec2 = client.patch("/finance/expenses/EXP-0002/decision", json={"decision": "approve"})
    assert dec2.status_code == 200 and dec2.json()["status"] == "approved"

    budget = client.get("/api/v1/finance/budget?department=sales")
    assert budget.status_code == 200
    assert budget.json()["approved_spend"] == 3450.0
    assert client.get("/finance/budget?department=unknown").status_code == 400

    # Sales manager sees own budget, blocked from technology budget
    sign_in("sales_mgr")
    assert client.get("/finance/budget").status_code == 200
    assert client.get("/finance/budget?department=technology").status_code == 403


def test_day4_database_outage_maps_to_503() -> None:
    app = create_app()
    broken_tickets = MagicMock()
    broken_tickets.list_tickets.side_effect = PyMongoError("tickets down")
    broken_finance = MagicMock()
    broken_finance.list_expenses.side_effect = PyMongoError("finance down")
    broken_finance.get_department_budget.side_effect = PyMongoError("budget down")

    app.dependency_overrides[get_ticket_service] = lambda: broken_tickets
    app.dependency_overrides[get_finance_service] = lambda: broken_finance
    app.dependency_overrides[get_current_user] = lambda: USERS["ceo"]

    try:
        with TestClient(app) as client:
            assert client.get("/tickets").status_code == 503
            assert client.get("/finance/expenses").status_code == 503
            assert client.get("/finance/budget").status_code == 503
    finally:
        app.dependency_overrides.clear()
