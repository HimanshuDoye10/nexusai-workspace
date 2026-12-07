"""Department workflow endpoints. Day 3: HR leave requests."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.errors import PyMongoError

from app.api.deps import get_current_user, get_hr_service
from app.core.security import AuthenticatedUser
from app.models.schemas import (
    LeaveDecisionRequest,
    LeaveRequestCreate,
    LeaveRequestItem,
    LeaveRequestListResponse,
)
from app.services.hr_service import HRService

department_router = APIRouter(prefix="/hr", tags=["HR Leave"])


@contextmanager
def _http_errors() -> Generator[None]:
    """Translate service errors into HTTP status codes."""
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


@department_router.get("/leaves", response_model=LeaveRequestListResponse)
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
    "/leaves", response_model=LeaveRequestItem, status_code=status.HTTP_201_CREATED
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


@department_router.patch("/leaves/{request_code}/decision", response_model=LeaveRequestItem)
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
