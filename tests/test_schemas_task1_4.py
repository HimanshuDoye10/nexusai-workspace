"""Comprehensive tests for Task 1.4 (app/models/schemas.py)."""

import pytest
from pydantic import ValidationError

from app.models.schemas import (
    AdminCreateUserRequest,
    BootstrapAdminRequest,
    DepartmentBudgetResponse,
    ExpenseCreateRequest,
    ExpenseDecisionRequest,
    ExpenseItem,
    ExpenseListResponse,
    HealthResponse,
    PendingUsersResponse,
    RequestAccessPayload,
    TicketCreateRequest,
    TicketItem,
    TicketListResponse,
    TicketUpdateRequest,
    TokenResponse,
    UpdateProfileRequest,
    UserResponse,
    VerifyUserRequest,
)


def test_health_response_schema() -> None:
    health = HealthResponse(
        status="ok",
        app_name="LlamaIndex Multi-Agent RAG API",
        environment="development",
        gemini_configured=True,
        mongo_configured=True,
        mongo_connected=True,
        qdrant_mode="server",
        qdrant_ready=True,
        gemini_model="gemini-3.7-flash",
        embedding_model="gemini-embedding-001",
    )
    assert health.mongo_connected is True
    assert health.qdrant_ready is True


def test_bootstrap_admin_request_validation() -> None:
    req = BootstrapAdminRequest(
        username="  CEO_User ",
        password="securePassword1",
        full_name="Chief Executive",
        email="ceo@company.com",
        role="cto",
    )
    assert req.username == "ceo_user"
    assert req.role == "cto"

    with pytest.raises(ValidationError):
        BootstrapAdminRequest(username="   ", password="securePassword1")

    with pytest.raises(ValidationError):
        BootstrapAdminRequest(username="admin", password="      ")

    with pytest.raises(ValidationError):
        BootstrapAdminRequest(username="admin", password="securePassword1", role="manager")  # type: ignore[arg-type]


def test_request_access_payload_normalization_and_validation() -> None:
    payload = RequestAccessPayload(
        username="  Alice.Smith ",
        password="password123",
        full_name="Alice Smith",
        email="alice@company.com",
        requested_department="  Sales ",
        reason="Joining enterprise sales",
    )
    assert payload.username == "alice.smith"
    assert payload.requested_department == "sales"

    with pytest.raises(ValidationError, match="Invalid department"):
        RequestAccessPayload(
            username="alice",
            password="password123",
            requested_department="nonexistent_dept",
        )


def test_verify_user_request_approval_and_rejection_rules() -> None:
    approve = VerifyUserRequest(
        decision="approve",
        role="employee",
        department="  HR ",
        manager_id="  HR_Mgr ",
        leave_balance={"casual": 10, "sick": 6, "earned": 15},
    )
    assert approve.department == "hr"
    assert approve.manager_id == "hr_mgr"

    reject = VerifyUserRequest(
        decision="reject",
        rejection_reason="External vendor not authorized",
    )
    assert reject.role is None
    assert reject.department is None

    with pytest.raises(ValidationError, match="Both 'role' and 'department' are required"):
        VerifyUserRequest(decision="approve", role="employee")

    with pytest.raises(ValidationError, match="Invalid department"):
        VerifyUserRequest(decision="approve", role="employee", department="invalid")

    with pytest.raises(ValidationError, match="cannot be negative"):
        VerifyUserRequest(
            decision="approve",
            role="employee",
            department="hr",
            leave_balance={"casual": -1},
        )


def test_admin_create_user_request_validation() -> None:
    req = AdminCreateUserRequest(
        username="  Sales_Mgr ",
        password="password123",
        role="manager",
        department="  SALES ",
        manager_id="ceo",
        leave_balance={"casual": 12, "sick": 8},
    )
    assert req.username == "sales_mgr"
    assert req.department == "sales"

    with pytest.raises(ValidationError, match="cannot be negative"):
        AdminCreateUserRequest(
            username="bob",
            password="password123",
            role="employee",
            department="sales",
            leave_balance={"sick": -2},
        )


def test_update_profile_and_response_schemas() -> None:
    patch = UpdateProfileRequest(full_name="  Alice Updated  ", email="  ALICE@COMPANY.COM ")
    assert patch.full_name == "Alice Updated"
    assert patch.email == "alice@company.com"

    user = UserResponse(
        id="507f1f77bcf86cd799439011",
        username="alice",
        full_name="Alice Updated",
        email="alice@company.com",
        role="employee",
        department="sales",
        requested_department="sales",
        manager_id="sales_mgr",
        status="active",
        leave_balance={"casual": 12, "sick": 8, "earned": 15},
        verified_by="ceo",
    )
    pending_list = PendingUsersResponse(total=1, users=[user])
    token_resp = TokenResponse(access_token="jwt.token.value", user=user)

    assert pending_list.total == 1
    assert token_resp.token_type == "bearer"
    assert token_resp.user.leave_balance["earned"] == 15


def test_day4_ticket_and_expense_schemas() -> None:
    ticket_req = TicketCreateRequest(
        department="technology",
        ticket_type="incident",
        priority="P0",
        title="  Auth gateway 504 outage  ",
        description="  Production gateway returning 504  ",
        assigned_agent=" TechAgent ",
        linked_ticket_id=" tkt-0001 ",
    )
    assert ticket_req.title == "Auth gateway 504 outage"
    assert ticket_req.description == "Production gateway returning 504"
    assert ticket_req.assigned_agent == "TechAgent"
    assert ticket_req.linked_ticket_id == "TKT-0001"

    with pytest.raises(ValidationError):
        TicketCreateRequest(title="   ", description="Valid")

    with pytest.raises(ValidationError):
        TicketUpdateRequest()

    ticket_patch = TicketUpdateRequest(
        status="resolved",
        resolution_note="  Restarted gateway workers  ",
        linked_ticket_id=" tkt-0002 ",
        assignee=" Bob ",
    )
    assert ticket_patch.resolution_note == "Restarted gateway workers"
    assert ticket_patch.linked_ticket_id == "TKT-0002"
    assert ticket_patch.assignee == "bob"

    expense_req = ExpenseCreateRequest(
        amount=425.50,
        currency=" usd ",
        category="travel",
        description="  Client flight ticket  ",
        department=" Sales ",
        ticket_ref=" tkt-0009 ",
    )
    assert expense_req.currency == "USD"
    assert expense_req.department == "sales"
    assert expense_req.ticket_ref == "TKT-0009"

    with pytest.raises(ValidationError):
        ExpenseCreateRequest(amount=0, description="Invalid zero amount")

    with pytest.raises(ValidationError, match="Invalid department"):
        ExpenseCreateRequest(amount=50, description="Bad dept", department="nonexistent")

    decision = ExpenseDecisionRequest(decision="approve", comment="Approved within cap")
    assert decision.decision == "approve"

    ticket_item = TicketItem(
        id="1",
        ticket_code="TKT-0001",
        department="technology",
        ticket_type="incident",
        priority="P0",
        title="Outage",
        description="Details",
        status="open",
        created_by="alice",
        created_at="2026-12-07T00:00:00Z",
        updated_at="2026-12-07T00:00:00Z",
    )
    expense_item = ExpenseItem(
        id="2",
        claim_code="EXP-0001",
        user_id="u1",
        username="alice",
        department="sales",
        amount=425.5,
        currency="USD",
        category="travel",
        description="Flight",
        status="pending",
        created_at="2026-12-07T00:00:00Z",
    )
    budget = DepartmentBudgetResponse(
        department="sales",
        allocated_budget=50000.0,
        approved_spend=1200.0,
        pending_exposure=425.5,
        remaining_budget=48800.0,
    )
    assert TicketListResponse(total=1, tickets=[ticket_item]).total == 1
    assert ExpenseListResponse(total=1, expenses=[expense_item]).total == 1
    assert budget.remaining_budget == 48800.0
