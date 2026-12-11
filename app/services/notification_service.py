"""Persistent MongoDB notification bus for users and departments."""

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING
from pymongo.collection import Collection

from app.core.config import Settings
from app.core.constants import normalize_department
from app.core.security import AuthenticatedUser, is_admin_role
from app.services.mongo_service import MongoDataService


class NotificationService:
    """Manages RBAC-scoped personal and departmental notifications in MongoDB."""

    def __init__(self, settings: Settings, mongo_service: MongoDataService) -> None:
        self._settings = settings
        self._mongo = mongo_service
        self._indexes_initialized = False

    def _notifications_collection(self) -> Collection:
        col = self._mongo.collection(self._settings.mongo_notifications_collection)
        if not self._indexes_initialized:
            col.create_index(
                [
                    ("recipient_user_id", ASCENDING),
                    ("is_read", ASCENDING),
                    ("created_at", DESCENDING),
                ]
            )
            col.create_index(
                [("recipient_department", ASCENDING), ("created_at", DESCENDING)]
            )
            self._indexes_initialized = True
        return col

    @staticmethod
    def _to_notification_dict(doc: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(doc["_id"]),
            "recipient_user_id": doc.get("recipient_user_id"),
            "recipient_department": doc.get("recipient_department"),
            "sender_agent": doc.get("sender_agent", ""),
            "title": doc.get("title", ""),
            "message": doc.get("message", ""),
            "ref_collection": doc.get("ref_collection"),
            "ref_id": doc.get("ref_id"),
            "is_read": bool(doc.get("is_read", False)),
            "read_by": doc.get("read_by"),
            "read_at": doc.get("read_at"),
            "created_at": doc.get("created_at", ""),
        }

    def _insert_notification(
        self,
        *,
        recipient_user_id: str | None,
        recipient_department: str | None,
        sender_agent: str,
        title: str,
        message: str,
        ref_collection: str | None = None,
        ref_id: str | None = None,
    ) -> dict[str, Any]:
        clean_agent = sender_agent.strip()
        clean_title = title.strip()
        clean_message = message.strip()
        if not clean_agent or not clean_title or not clean_message:
            raise ValueError("sender_agent, title, and message are required.")

        col = self._notifications_collection()
        now = datetime.now(timezone.utc).isoformat()
        record: dict[str, Any] = {
            "recipient_user_id": recipient_user_id,
            "recipient_department": recipient_department,
            "sender_agent": clean_agent,
            "title": clean_title,
            "message": clean_message,
            "ref_collection": ref_collection.strip() if ref_collection else None,
            "ref_id": ref_id.strip() if ref_id else None,
            "is_read": False,
            "read_by": None,
            "read_at": None,
            "created_at": now,
        }
        result = col.insert_one(record)
        record["_id"] = result.inserted_id
        return self._to_notification_dict(record)

    def notify_user(
        self,
        recipient_username: str,
        sender_agent: str,
        title: str,
        message: str,
        ref_collection: str | None = None,
        ref_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a notification addressed to a specific user."""
        clean_user = recipient_username.strip().lower()
        if not clean_user:
            raise ValueError("recipient_username cannot be empty.")
        return self._insert_notification(
            recipient_user_id=clean_user,
            recipient_department=None,
            sender_agent=sender_agent,
            title=title,
            message=message,
            ref_collection=ref_collection,
            ref_id=ref_id,
        )

    def notify_department(
        self,
        department: str,
        sender_agent: str,
        title: str,
        message: str,
        ref_collection: str | None = None,
        ref_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a notification addressed to a canonical department."""
        clean_dept = normalize_department(department)
        return self._insert_notification(
            recipient_user_id=None,
            recipient_department=clean_dept,
            sender_agent=sender_agent,
            title=title,
            message=message,
            ref_collection=ref_collection,
            ref_id=ref_id,
        )

    @staticmethod
    def _build_inbox_filter(
        user: AuthenticatedUser,
        unread_only: bool = False,
    ) -> dict[str, Any]:
        if is_admin_role(user.role):
            scope_filter: dict[str, Any] = {}
        elif user.role == "manager":
            scope_filter = {
                "$or": [
                    {"recipient_user_id": user.username},
                    {"recipient_department": user.department.strip().lower()},
                ]
            }
        else:
            scope_filter = {"recipient_user_id": user.username}

        if not unread_only:
            return scope_filter
        if not scope_filter:
            return {"is_read": False}
        return {"$and": [scope_filter, {"is_read": False}]}

    def list_inbox(
        self,
        user: AuthenticatedUser,
        unread_only: bool = False,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Return notifications visible to the user, sorted newest-first."""
        col = self._notifications_collection()
        query = self._build_inbox_filter(user, unread_only=unread_only)
        cursor = col.find(query).sort("created_at", DESCENDING).limit(limit)
        return [self._to_notification_dict(doc) for doc in cursor]

    def unread_count(self, user: AuthenticatedUser) -> int:
        """Return count of unread notifications visible to the user."""
        col = self._notifications_collection()
        return int(col.count_documents(self._build_inbox_filter(user, unread_only=True)))

    @staticmethod
    def _can_access_notification(
        user: AuthenticatedUser,
        doc: dict[str, Any],
    ) -> bool:
        if is_admin_role(user.role):
            return True
        if doc.get("recipient_user_id") == user.username:
            return True
        if user.role == "manager" and doc.get("recipient_department") == user.department.strip().lower():
            return True
        return False

    def mark_as_read(
        self,
        user: AuthenticatedUser,
        notification_id: str,
    ) -> dict[str, Any]:
        """Mark a notification as read after verifying RBAC ownership/department access."""
        try:
            object_id = ObjectId(notification_id)
        except InvalidId as exc:
            raise ValueError("Invalid notification_id format.") from exc

        col = self._notifications_collection()
        doc = col.find_one({"_id": object_id})
        if not doc:
            raise LookupError(f"Notification '{notification_id}' not found.")

        if not self._can_access_notification(user, doc):
            raise PermissionError("You are not authorized to access this notification.")

        now = datetime.now(timezone.utc).isoformat()
        col.update_one(
            {"_id": object_id},
            {"$set": {"is_read": True, "read_by": user.username, "read_at": now}},
        )
        updated = col.find_one({"_id": object_id})
        if not updated:
            raise LookupError(f"Notification '{notification_id}' not found.")
        return self._to_notification_dict(updated)

    def delete_notification(
        self,
        user: AuthenticatedUser,
        notification_id: str,
    ) -> None:
        """Delete a notification after verifying RBAC ownership/department access."""
        try:
            object_id = ObjectId(notification_id)
        except InvalidId as exc:
            raise ValueError("Invalid notification_id format.") from exc

        col = self._notifications_collection()
        doc = col.find_one({"_id": object_id})
        if not doc:
            raise LookupError(f"Notification '{notification_id}' not found.")

        if not self._can_access_notification(user, doc):
            raise PermissionError("You are not authorized to access this notification.")

        col.delete_one({"_id": object_id})

    def clear_read(self, user: AuthenticatedUser) -> int:
        """Delete the user's own read notifications; shared department alerts are kept."""
        col = self._notifications_collection()
        result = col.delete_many({"recipient_user_id": user.username, "is_read": True})
        return int(result.deleted_count)
