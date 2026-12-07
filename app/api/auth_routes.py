"""Authentication, Admin-verified onboarding, and user profile endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pymongo.errors import PyMongoError

from app.api.deps import get_auth_service, get_current_user, require_admin
from app.core.security import AuthenticatedUser
from app.models.schemas import (
    AdminCreateUserRequest,
    BootstrapAdminRequest,
    PendingUsersResponse,
    RequestAccessPayload,
    TokenResponse,
    UpdateProfileRequest,
    UserResponse,
    VerifyUserRequest,
)
from app.services.auth_service import AccountStatusError, AuthService

auth_router = APIRouter(prefix="/auth", tags=["Authentication & Onboarding"])


def _value_error_to_http_exception(exc: ValueError) -> HTTPException:
    msg = str(exc)
    if "already exists" in msg:
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=msg)
    if "MONGO_URI" in msg:
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=msg)
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)


@auth_router.post(
    "/bootstrap-admin",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def bootstrap_admin(
    payload: BootstrapAdminRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Create the initial Admin account (CEO or CTO) when no users exist."""
    try:
        user = auth_service.bootstrap_admin(
            username=payload.username,
            password=payload.password,
            full_name=payload.full_name,
            email=payload.email,
            role=payload.role,
        )
        return UserResponse(**user)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@auth_router.post(
    "/request-access",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def request_access(
    payload: RequestAccessPayload,
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Submit an employee onboarding request (pending Admin verification before login)."""
    try:
        user = auth_service.request_access(
            username=payload.username,
            password=payload.password,
            full_name=payload.full_name,
            email=payload.email,
            requested_department=payload.requested_department,
            reason=payload.reason,
        )
        return UserResponse(**user)
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@auth_router.get("/pending-users", response_model=PendingUsersResponse)
def list_pending_users(
    _: AuthenticatedUser = Depends(require_admin),
    auth_service: AuthService = Depends(get_auth_service),
) -> PendingUsersResponse:
    """Admin-only queue of user accounts awaiting verification."""
    try:
        pending = auth_service.list_pending_users()
        return PendingUsersResponse(
            total=len(pending),
            users=[UserResponse(**u) for u in pending],
        )
    except (ValueError, PyMongoError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@auth_router.post("/verify-user/{user_id}", response_model=UserResponse)
def verify_user(
    user_id: str,
    payload: VerifyUserRequest,
    admin_user: AuthenticatedUser = Depends(require_admin),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Admin-only endpoint to approve/reject a pending user and assign role & department."""
    try:
        updated = auth_service.verify_user(
            user_id=user_id,
            admin_user=admin_user,
            decision=payload.decision,
            role=payload.role,
            department=payload.department,
            manager_id=payload.manager_id,
            leave_balance=payload.leave_balance,
            rejection_reason=payload.rejection_reason,
        )
        return UserResponse(**updated)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@auth_router.post(
    "/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_user_by_admin(
    payload: AdminCreateUserRequest,
    admin_user: AuthenticatedUser = Depends(require_admin),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Admin-only endpoint to directly provision an active user account."""
    try:
        user = auth_service.create_user_by_admin(
            username=payload.username,
            password=payload.password,
            role=payload.role,
            department=payload.department,
            admin_username=admin_user.username,
            full_name=payload.full_name,
            email=payload.email,
            manager_id=payload.manager_id,
            leave_balance=payload.leave_balance,
        )
        return UserResponse(**user)
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@auth_router.post("/login", response_model=TokenResponse)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """Authenticate an Admin-verified active user and return a Bearer JWT token."""
    try:
        user, token = auth_service.authenticate(
            username=form_data.username,
            password=form_data.password,
        )
        return TokenResponse(
            access_token=token,
            user=UserResponse(**user),
        )
    except AccountStatusError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except (ValueError, PyMongoError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@auth_router.get("/me", response_model=UserResponse)
def read_current_user(
    current_user: AuthenticatedUser = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Return the authenticated user's full profile, role, manager, and leave balance."""
    try:
        profile = auth_service.get_user_profile(current_user.username)
        return UserResponse(**profile)
    except LookupError:
        return UserResponse(**current_user.model_dump())
    except (ValueError, PyMongoError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@auth_router.patch("/profile", response_model=UserResponse)
def update_my_profile(
    payload: UpdateProfileRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Update safe self-service profile fields (full_name, email) for the active user."""
    try:
        updated = auth_service.update_profile(
            username=current_user.username,
            full_name=payload.full_name,
            email=payload.email,
        )
        return UserResponse(**updated)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (ValueError, PyMongoError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
