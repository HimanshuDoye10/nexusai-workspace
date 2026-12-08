"""Department workflow endpoints: HR leave, IT/Support tickets, and Finance expenses/budgets."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.errors import PyMongoError

from app.api.deps import (
    get_current_user,
    get_finance_service,
    get_hr_service,
    get_ticket_service,
)
from app.core.security import AuthenticatedUser
from app.models.schemas import (
    DepartmentBudgetResponse,
    ExpenseCreateRequest,
    ExpenseDecisionRequest,
    ExpenseItem,
    ExpenseListResponse,
    LeaveDecisionRequest,
    LeaveRequestCreate,
    LeaveRequestItem,
    LeaveRequestListResponse,
    TicketCreateRequest,
    TicketItem,
    TicketListResponse,
    TicketUpdateRequest,
)
from app.services.finance_service import FinanceService
from app.services.hr_service import HRService
from app.services.ticket_service import (
    TicketDepartmentType,
    TicketService,
    TicketStatusType,
)

department_router = APIRouter()


@contextmanager
def _http_errors() -> Generator[None]:
    """Translate domain service exceptions into HTTP status codes."""
    try:
        yield
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        code = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if "MONGO_URI" in str(exc)
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(code, detail=str(exc)) from exc
    except PyMongoError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


# ---------- HR Leave Endpoints (Day 3) ----------


@department_router.get("/hr/leaves", response_model=LeaveRequestListResponse, tags=["HR Leave"])
def list_leaves(
    status_filter: Literal["pending", "approved", "rejected"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_user),
    hr_service: HRService = Depends(get_hr_service),
) -> LeaveRequestListResponse:
    """List leave requests the signed-in user may see."""
    with _http_errors():
        requests = hr_service.list_leave_requests(current_user, status_filter, limit)
    return LeaveRequestListResponse(
        total=len(requests),
        requests=[LeaveRequestItem(**r) for r in requests],
    )


@department_router.post(
    "/hr/leaves",
    response_model=LeaveRequestItem,
    status_code=status.HTTP_201_CREATED,
    tags=["HR Leave"],
)
def submit_leave(
    payload: LeaveRequestCreate,
    current_user: AuthenticatedUser = Depends(get_current_user),
    hr_service: HRService = Depends(get_hr_service),
) -> LeaveRequestItem:
    """Submit a leave request for the signed-in user."""
    with _http_errors():
        request = hr_service.submit_leave(
            current_user,
            payload.leave_type,
            payload.start_date,
            payload.end_date,
            payload.reason,
        )
    return LeaveRequestItem(**request)


@department_router.patch(
    "/hr/leaves/{request_code}/decision",
    response_model=LeaveRequestItem,
    tags=["HR Leave"],
)
def decide_leave(
    request_code: str,
    payload: LeaveDecisionRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    hr_service: HRService = Depends(get_hr_service),
) -> LeaveRequestItem:
    """Approve or reject a pending leave request."""
    with _http_errors():
        request = hr_service.decide_leave(
            current_user, request_code, payload.decision, payload.comment
        )
    return LeaveRequestItem(**request)


# ---------- Ticket & Incident Endpoints (Day 4) ----------


@department_router.get("/tickets", response_model=TicketListResponse, tags=["Tickets"])
def list_tickets(
    department: TicketDepartmentType | None = Query(default=None),
    status_filter: TicketStatusType | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_user),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> TicketListResponse:
    """List IT, incident, support, or HR tickets visible to the signed-in user."""
    with _http_errors():
        items = ticket_service.list_tickets(
            current_user,
            department_filter=department,
            status_filter=status_filter,
            limit=limit,
        )
    return TicketListResponse(total=len(items), tickets=[TicketItem(**t) for t in items])


@department_router.post(
    "/tickets",
    response_model=TicketItem,
    status_code=status.HTTP_201_CREATED,
    tags=["Tickets"],
)
def create_ticket(
    payload: TicketCreateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> TicketItem:
    """Create a ticket and notify the responsible department (plus Admins if P0)."""
    with _http_errors():
        ticket = ticket_service.create_ticket(
            user=current_user,
            department=payload.department,
            ticket_type=payload.ticket_type,
            priority=payload.priority,
            title=payload.title,
            description=payload.description,
            assigned_agent=payload.assigned_agent,
            linked_ticket_id=payload.linked_ticket_id,
        )
    return TicketItem(**ticket)


@department_router.patch(
    "/tickets/{ticket_code}",
    response_model=TicketItem,
    tags=["Tickets"],
)
def update_ticket(
    ticket_code: str,
    payload: TicketUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    ticket_service: TicketService = Depends(get_ticket_service),
) -> TicketItem:
    """Update ticket status, resolution notes, linked ticket, or assignee."""
    with _http_errors():
        ticket = ticket_service.update_ticket(
            user=current_user,
            ticket_code=ticket_code,
            status=payload.status,
            resolution_note=payload.resolution_note,
            linked_ticket_id=payload.linked_ticket_id,
            assignee=payload.assignee,
        )
    return TicketItem(**ticket)


# ---------- Finance Expenses & Budget Endpoints (Day 4) ----------


@department_router.get(
    "/finance/expenses", response_model=ExpenseListResponse, tags=["Finance"]
)
def list_expenses(
    status_filter: Literal["pending", "approved", "rejected"] | None = Query(
        default=None, alias="status"
    ),
    department: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_user),
    finance_service: FinanceService = Depends(get_finance_service),
) -> ExpenseListResponse:
    """List expense claims scoped to the signed-in user's role."""
    with _http_errors():
        claims = finance_service.list_expenses(
            current_user,
            status_filter=status_filter,
            department_filter=department,
            limit=limit,
        )
    return ExpenseListResponse(total=len(claims), expenses=[ExpenseItem(**c) for c in claims])


@department_router.post(
    "/finance/expenses",
    response_model=ExpenseItem,
    status_code=status.HTTP_201_CREATED,
    tags=["Finance"],
)
def submit_expense(
    payload: ExpenseCreateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    finance_service: FinanceService = Depends(get_finance_service),
) -> ExpenseItem:
    """Submit a new expense claim and notify Finance."""
    with _http_errors():
        claim = finance_service.submit_expense(
            user=current_user,
            amount=payload.amount,
            currency=payload.currency,
            category=payload.category,
            description=payload.description,
            ticket_ref=payload.ticket_ref,
            department=payload.department,
        )
    return ExpenseItem(**claim)


@department_router.patch(
    "/finance/expenses/{claim_code}/decision",
    response_model=ExpenseItem,
    tags=["Finance"],
)
def decide_expense(
    claim_code: str,
    payload: ExpenseDecisionRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    finance_service: FinanceService = Depends(get_finance_service),
) -> ExpenseItem:
    """Approve or reject an expense claim (enforces $2,500 CEO/CTO approval threshold)."""
    with _http_errors():
        claim = finance_service.decide_expense(
            user=current_user,
            claim_code=claim_code,
            decision=payload.decision,
            comment=payload.comment,
        )
    return ExpenseItem(**claim)


@department_router.get(
    "/finance/budget", response_model=DepartmentBudgetResponse, tags=["Finance"]
)
def get_department_budget(
    department: str = Query(default=""),
    current_user: AuthenticatedUser = Depends(get_current_user),
    finance_service: FinanceService = Depends(get_finance_service),
) -> DepartmentBudgetResponse:
    """Return budget allocation, approved spend, and pending exposure for a department."""
    with _http_errors():
        summary = finance_service.get_department_budget(current_user, department=department)
    return DepartmentBudgetResponse(**summary)
