"""Canonical departments, roles, account statuses, access levels, and defaults."""

from typing import Literal

MANDATORY_DEPARTMENTS: tuple[str, ...] = (
    "technology",
    "hr",
    "sales",
    "marketing",
    "finance",
    "operations",
    "product",
    "support",
    "business",
    "legal",
)

DEPARTMENTS: tuple[str, ...] = (
    "executive",
    *MANDATORY_DEPARTMENTS,
    "general",
)

DepartmentType = Literal[
    "executive",
    "technology",
    "hr",
    "sales",
    "marketing",
    "finance",
    "operations",
    "product",
    "support",
    "business",
    "legal",
    "general",
]

ADMIN_ROLES: frozenset[str] = frozenset({"ceo", "cto"})

ALL_ROLES: tuple[str, ...] = (
    "ceo",
    "cto",
    "manager",
    "employee",
    "user",
)

RoleType = Literal["ceo", "cto", "manager", "employee", "user"]

ACCOUNT_STATUSES: tuple[str, ...] = (
    "pending_verification",
    "active",
    "rejected",
)

AccountStatusType = Literal["pending_verification", "active", "rejected"]

ACCESS_LEVELS: tuple[str, ...] = (
    "public",
    "department",
    "private",
    "executive",
)

AccessLevelType = Literal["public", "department", "private", "executive"]

DEFAULT_LEAVE_BALANCE: dict[str, int] = {
    "casual": 12,
    "sick": 8,
    "earned": 15,
}


def normalize_department(department: str) -> str:
    """Normalize and validate a department name against canonical DEPARTMENTS."""
    cleaned = department.strip().lower()
    if cleaned not in DEPARTMENTS:
        raise ValueError(
            f"Invalid department '{department}'. Allowed: {', '.join(DEPARTMENTS)}"
        )
    return cleaned


def default_leave_balance() -> dict[str, int]:
    """Return a fresh copy of the default annual leave balance."""
    return dict(DEFAULT_LEAVE_BALANCE)
