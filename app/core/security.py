"""JWT security utilities, password hashing, and RBAC filter builders."""

from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from llama_index.core.vector_stores.types import (
    FilterCondition,
    FilterOperator,
    MetadataFilter,
    MetadataFilters,
)
from pydantic import BaseModel

from app.core.constants import (
    ADMIN_ROLES,
    AccessLevelType,
    AccountStatusType,
    RoleType,
)


class AuthenticatedUser(BaseModel):
    """Verified user identity extracted from a JWT access token."""

    id: str
    username: str
    role: RoleType
    department: str
    status: AccountStatusType = "active"
    manager_id: str | None = None


def is_admin_role(role: str | None) -> bool:
    """Return True if the role carries enterprise Admin privileges (CEO/CTO)."""
    return bool(role and role in ADMIN_ROLES)


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    if not password:
        raise ValueError("Password cannot be empty.")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(
            password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(
    user: AuthenticatedUser,
    secret_key: str,
    algorithm: str = "HS256",
    expire_minutes: int = 120,
) -> str:
    """Create a signed JWT token containing identity, role, status, and manager."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.username,
        "uid": user.id,
        "role": user.role,
        "department": user.department,
        "status": user.status,
        "manager_id": user.manager_id,
        "iat": now,
        "exp": now + timedelta(minutes=expire_minutes),
    }
    return jwt.encode(payload, secret_key, algorithm=algorithm)


def decode_access_token(
    token: str,
    secret_key: str,
    algorithm: str = "HS256",
) -> AuthenticatedUser:
    """Validate and decode a JWT token into an AuthenticatedUser."""
    payload = jwt.decode(token, secret_key, algorithms=[algorithm])
    return AuthenticatedUser(
        id=str(payload["uid"]),
        username=str(payload["sub"]),
        role=payload["role"],
        department=str(payload["department"]),
        status=payload.get("status", "active"),
        manager_id=payload.get("manager_id"),
    )


def allowed_manager_departments(department: str) -> list[str]:
    """Return departments visible to a manager (own department + users + general)."""
    depts = {department.strip().lower(), "users", "general"}
    return sorted(depts)


def build_qdrant_access_filter(user: AuthenticatedUser) -> MetadataFilters | None:
    """Build LlamaIndex MetadataFilters enforced inside Qdrant for the user."""
    if is_admin_role(user.role):
        return None

    if user.role == "manager":
        return MetadataFilters(
            condition=FilterCondition.OR,
            filters=[
                MetadataFilters(
                    condition=FilterCondition.AND,
                    filters=[
                        MetadataFilter(
                            key="department",
                            value=allowed_manager_departments(user.department),
                            operator=FilterOperator.IN,
                        ),
                        MetadataFilter(
                            key="access_level",
                            value=["public", "department"],
                            operator=FilterOperator.IN,
                        ),
                    ],
                ),
                MetadataFilter(
                    key="owner_id",
                    value=user.username,
                    operator=FilterOperator.EQ,
                ),
            ],
        )

    # Standard employee/user: only own private records or public company documents
    return MetadataFilters(
        condition=FilterCondition.OR,
        filters=[
            MetadataFilter(
                key="owner_id",
                value=user.username,
                operator=FilterOperator.EQ,
            ),
            MetadataFilter(
                key="access_level",
                value="public",
                operator=FilterOperator.EQ,
            ),
        ],
    )


def build_mongo_access_filter(user: AuthenticatedUser) -> dict[str, Any]:
    """Build a MongoDB query filter matching the user's RBAC scope."""
    if is_admin_role(user.role):
        return {}

    if user.role == "manager":
        return {
            "$or": [
                {
                    "department": {"$in": allowed_manager_departments(user.department)},
                    "access_level": {"$in": ["public", "department"]},
                },
                {"owner_id": user.username},
            ]
        }

    return {
        "$or": [
            {"owner_id": user.username},
            {"access_level": "public"},
        ]
    }


def validate_ingest_permission(
    user: AuthenticatedUser,
    department: str,
    access_level: AccessLevelType,
) -> None:
    """Ensure the authenticated user is allowed to ingest into the target scope."""
    dept = department.strip().lower()
    if is_admin_role(user.role):
        return

    if access_level == "executive":
        raise PermissionError(
            "Only an Admin (CEO or CTO) can ingest executive-level documents."
        )

    if user.role == "manager":
        allowed = allowed_manager_departments(user.department)
        if dept not in allowed:
            raise PermissionError(
                f"Manager in '{user.department}' cannot ingest data into '{dept}'."
            )
        return

    if access_level != "private" or dept not in {"users", user.department.strip().lower()}:
        raise PermissionError(
            "Employees can only ingest personal ('private') documents under their own scope."
        )
