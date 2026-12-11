"""FastAPI dependencies for services and JWT/RBAC authentication."""

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer

from app.agents.orchestrator import ChatService
from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser, decode_access_token, is_admin_role
from app.services.auth_service import AuthService
from app.services.candidate_service import CandidateService
from app.services.finance_service import FinanceService
from app.services.hr_service import HRService
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService
from app.services.task_service import TaskService
from app.services.ticket_service import TicketService
from app.services.vector_store import QdrantVectorStoreService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_mongo_service(request: Request) -> MongoDataService:
    """Return the app's MongoDataService."""
    return request.app.state.mongo_service


def get_auth_service(request: Request) -> AuthService:
    """Return the app's AuthService."""
    return request.app.state.auth_service


def get_vector_service(request: Request) -> QdrantVectorStoreService:
    """Return the app's QdrantVectorStoreService."""
    return request.app.state.vector_service


def get_notification_service(request: Request) -> NotificationService:
    """Return the app's NotificationService."""
    return request.app.state.notification_service


def get_task_service(request: Request) -> TaskService:
    """Return the app's TaskService."""
    return request.app.state.task_service


def get_hr_service(request: Request) -> HRService:
    """Return the app's HRService."""
    return request.app.state.hr_service


def get_ticket_service(request: Request) -> TicketService:
    """Return the app's TicketService."""
    return request.app.state.ticket_service


def get_finance_service(request: Request) -> FinanceService:
    """Return the app's FinanceService."""
    return request.app.state.finance_service


def get_candidate_service(request: Request) -> CandidateService:
    """Return the shared CandidateService instance."""
    return request.app.state.candidate_service


def get_chat_service(request: Request) -> ChatService:
    """Return the app's multi-agent ChatService."""
    return request.app.state.chat_service


def get_current_user(
    token: str = Depends(oauth2_scheme),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Validate the Bearer JWT token and enforce active account status."""
    try:
        user = decode_access_token(
            token=token,
            secret_key=settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Account status is '{user.status}'. Admin verification is required.",
        )
    return user


def require_admin(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """Ensure the authenticated user holds an enterprise Admin role (CEO or CTO)."""
    if not is_admin_role(current_user.role):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an Admin (CEO or CTO) can perform this action.",
        )
    return current_user
