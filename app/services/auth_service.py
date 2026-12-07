"""Authentication, Admin-verified onboarding, and user profiles backed by MongoDB."""

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings
from app.core.constants import (
    ADMIN_ROLES,
    AccountStatusType,
    RoleType,
    default_leave_balance,
    normalize_department,
)
from app.core.security import (
    AuthenticatedUser,
    create_access_token,
    hash_password,
    verify_password,
)
from app.services.mongo_service import MongoDataService


class AccountStatusError(PermissionError):
    """Raised when an account is pending Admin verification or rejected."""


class AuthService:
    """Handles onboarding requests, Admin verification, profiles, and JWT issuance."""

    def __init__(self, settings: Settings, mongo_service: MongoDataService) -> None:
        self._settings = settings
        self._mongo = mongo_service
        self._indexes_initialized = False

    def _users_collection(self) -> Collection:
        collection = self._mongo.collection(self._settings.mongo_users_collection)
        if not self._indexes_initialized:
            collection.create_index("username", unique=True)
            collection.create_index([("status", ASCENDING), ("created_at", ASCENDING)])
            self._indexes_initialized = True
        return collection

    @staticmethod
    def _validate_leave_balance(balance: dict[str, int] | None) -> dict[str, int]:
        if balance is None:
            return default_leave_balance()
        for leave_type, days in balance.items():
            if days < 0:
                raise ValueError(f"Leave balance for '{leave_type}' cannot be negative.")
        return dict(balance)

    @staticmethod
    def _to_user_dict(doc: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(doc["_id"]),
            "username": doc["username"],
            "full_name": doc.get("full_name", ""),
            "email": doc.get("email", ""),
            "role": doc.get("role"),
            "department": doc.get("department"),
            "requested_department": doc.get("requested_department"),
            "manager_id": doc.get("manager_id"),
            "status": doc.get("status", "active"),
            "leave_balance": dict(doc.get("leave_balance") or default_leave_balance()),
            "verified_by": doc.get("verified_by"),
            "rejection_reason": doc.get("rejection_reason"),
            "created_at": doc.get("created_at", ""),
        }

    def _insert_user(
        self,
        *,
        username: str,
        password: str,
        status: AccountStatusType,
        role: RoleType | None,
        department: str | None,
        requested_department: str | None = None,
        full_name: str = "",
        email: str = "",
        manager_id: str | None = None,
        leave_balance: dict[str, int] | None = None,
        reason: str = "",
        verified_by: str | None = None,
    ) -> dict[str, Any]:
        collection = self._users_collection()
        clean_username = username.strip().lower()
        if not clean_username:
            raise ValueError("Username cannot be empty.")

        now = datetime.now(timezone.utc).isoformat()
        doc: dict[str, Any] = {
            "username": clean_username,
            "password_hash": hash_password(password),
            "full_name": full_name.strip(),
            "email": email.strip().lower(),
            "role": role,
            "department": department,
            "requested_department": requested_department,
            "manager_id": manager_id.strip().lower() if manager_id else None,
            "status": status,
            "leave_balance": self._validate_leave_balance(leave_balance),
            "onboarding_reason": reason.strip(),
            "verified_by": verified_by,
            "verified_at": now if verified_by else None,
            "rejection_reason": None,
            "created_at": now,
        }
        try:
            result = collection.insert_one(doc)
        except DuplicateKeyError as exc:
            raise ValueError(f"Username '{clean_username}' already exists.") from exc

        doc["_id"] = result.inserted_id
        return self._to_user_dict(doc)

    def bootstrap_admin(
        self,
        username: str,
        password: str,
        full_name: str = "",
        email: str = "",
        role: RoleType = "ceo",
    ) -> dict[str, Any]:
        """Create the initial active CEO/CTO account when no users exist."""
        collection = self._users_collection()
        if collection.count_documents({}) > 0:
            raise PermissionError(
                "Bootstrap is disabled because users already exist. "
                "Ask an Admin (CEO or CTO) to verify or provision accounts."
            )
        if role not in ADMIN_ROLES:
            raise ValueError("Bootstrap admin role must be 'ceo' or 'cto'.")

        return self._insert_user(
            username=username,
            password=password,
            status="active",
            role=role,
            department="executive",
            requested_department="executive",
            full_name=full_name,
            email=email,
            verified_by="system_bootstrap",
        )

    def request_access(
        self,
        username: str,
        password: str,
        full_name: str = "",
        email: str = "",
        requested_department: str = "general",
        reason: str = "",
    ) -> dict[str, Any]:
        """Create a pending onboarding request awaiting Admin verification."""
        clean_req_dept = normalize_department(requested_department)
        return self._insert_user(
            username=username,
            password=password,
            status="pending_verification",
            role=None,
            department=None,
            requested_department=clean_req_dept,
            full_name=full_name,
            email=email,
            reason=reason,
        )

    def list_pending_users(self) -> list[dict[str, Any]]:
        """Return all user accounts awaiting Admin verification."""
        collection = self._users_collection()
        cursor = collection.find({"status": "pending_verification"}).sort(
            "created_at", ASCENDING
        )
        return [self._to_user_dict(doc) for doc in cursor]

    def verify_user(
        self,
        user_id: str,
        admin_user: AuthenticatedUser,
        decision: str,
        role: RoleType | None = None,
        department: str | None = None,
        manager_id: str | None = None,
        leave_balance: dict[str, int] | None = None,
        rejection_reason: str | None = None,
    ) -> dict[str, Any]:
        """Approve or reject a pending onboarding request and assign role/department."""
        try:
            object_id = ObjectId(user_id)
        except InvalidId as exc:
            raise ValueError("Invalid user_id format.") from exc

        collection = self._users_collection()
        target = collection.find_one({"_id": object_id})
        if not target:
            raise LookupError(f"User '{user_id}' not found.")

        now = datetime.now(timezone.utc).isoformat()
        if decision == "approve":
            if not role or not department:
                raise ValueError(
                    "Both 'role' and 'department' are required when approving a user."
                )
            clean_dept = normalize_department(department)
            update_fields: dict[str, Any] = {
                "status": "active",
                "role": role,
                "department": clean_dept,
                "manager_id": manager_id.strip().lower() if manager_id else None,
                "verified_by": admin_user.username,
                "verified_at": now,
                "rejection_reason": None,
            }
            if leave_balance is not None:
                update_fields["leave_balance"] = self._validate_leave_balance(leave_balance)
        elif decision == "reject":
            update_fields = {
                "status": "rejected",
                "verified_by": admin_user.username,
                "verified_at": now,
                "rejection_reason": (
                    rejection_reason or "Access request declined by Admin."
                ).strip(),
            }
        else:
            raise ValueError("Decision must be 'approve' or 'reject'.")

        collection.update_one({"_id": object_id}, {"$set": update_fields})
        updated = collection.find_one({"_id": object_id})
        if not updated:
            raise LookupError(f"User '{user_id}' not found.")
        return self._to_user_dict(updated)

    def create_user_by_admin(
        self,
        username: str,
        password: str,
        role: RoleType,
        department: str,
        admin_username: str,
        full_name: str = "",
        email: str = "",
        manager_id: str | None = None,
        leave_balance: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """Directly provision an active user account as Admin."""
        clean_dept = normalize_department(department)
        return self._insert_user(
            username=username,
            password=password,
            status="active",
            role=role,
            department=clean_dept,
            requested_department=clean_dept,
            full_name=full_name,
            email=email,
            manager_id=manager_id,
            leave_balance=leave_balance,
            verified_by=admin_username,
        )

    def authenticate(self, username: str, password: str) -> tuple[dict[str, Any], str]:
        """Verify credentials + active status and return (user_dict, jwt_token)."""
        collection = self._users_collection()
        clean_username = username.strip().lower()
        doc = collection.find_one({"username": clean_username})
        if not doc or not verify_password(password, doc["password_hash"]):
            raise PermissionError("Invalid username or password.")

        status_val = doc.get("status", "active")
        if status_val == "pending_verification":
            raise AccountStatusError(
                "Account is pending Admin verification. Please wait for approval."
            )
        if status_val == "rejected":
            reason = doc.get("rejection_reason") or "Contact an administrator."
            raise AccountStatusError(f"Account access was rejected: {reason}")
        if status_val != "active" or not doc.get("role") or not doc.get("department"):
            raise AccountStatusError("Account is not active.")

        auth_user = AuthenticatedUser(
            id=str(doc["_id"]),
            username=doc["username"],
            role=doc["role"],
            department=doc["department"],
            status="active",
            manager_id=doc.get("manager_id"),
        )
        token = create_access_token(
            user=auth_user,
            secret_key=self._settings.jwt_secret_key,
            algorithm=self._settings.jwt_algorithm,
            expire_minutes=self._settings.jwt_expire_minutes,
        )
        return self._to_user_dict(doc), token

    def get_user_profile(self, username: str) -> dict[str, Any]:
        """Return full user profile from MongoDB."""
        collection = self._users_collection()
        doc = collection.find_one({"username": username.strip().lower()})
        if not doc:
            raise LookupError(f"User '{username}' not found.")
        return self._to_user_dict(doc)

    def update_profile(
        self,
        username: str,
        full_name: str | None = None,
        email: str | None = None,
    ) -> dict[str, Any]:
        """Update safe self-service profile fields for an existing user."""
        collection = self._users_collection()
        clean_username = username.strip().lower()
        updates: dict[str, Any] = {}
        if full_name is not None:
            updates["full_name"] = full_name.strip()
        if email is not None:
            updates["email"] = email.strip().lower()

        if updates:
            result = collection.update_one({"username": clean_username}, {"$set": updates})
            if result.matched_count == 0:
                raise LookupError(f"User '{username}' not found.")
        return self.get_user_profile(clean_username)
