"""Persistent MongoDB cross-agent task bus for inter-department workflows."""

from datetime import datetime, timezone
from typing import Any, Literal

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.collection import Collection

from app.core.config import Settings
from app.core.constants import normalize_department
from app.core.security import AuthenticatedUser, is_admin_role
from app.services.mongo_service import MongoDataService

TASK_STATUSES: tuple[str, ...] = ("open", "in_progress", "completed", "blocked")
TaskStatusType = Literal["open", "in_progress", "completed", "blocked"]

ALLOWED_TASK_TRANSITIONS: dict[str, set[str]] = {
    "open": {"open", "in_progress", "completed", "blocked"},
    "in_progress": {"in_progress", "completed", "blocked", "open"},
    "blocked": {"blocked", "open", "in_progress", "completed"},
    "completed": {"completed"},
}


class TaskService:
    """Manages cross-agent tasks with RBAC visibility and status lifecycle."""

    def __init__(self, settings: Settings, mongo_service: MongoDataService) -> None:
        self._settings = settings
        self._mongo = mongo_service
        self._indexes_initialized = False

    def _tasks_collection(self) -> Collection:
        col = self._mongo.collection(self._settings.mongo_tasks_collection)
        if not self._indexes_initialized:
            col.create_index("task_code", unique=True)
            col.create_index([("to_agent", ASCENDING), ("status", ASCENDING)])
            col.create_index([("department", ASCENDING), ("created_at", DESCENDING)])
            col.create_index("requested_by_user")
            self._indexes_initialized = True
        return col

    def _next_task_code(self) -> str:
        counters = self._mongo.collection("counters")
        doc = counters.find_one_and_update(
            {"_id": "agent_task_seq"},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        seq = int((doc or {}).get("seq", 1))
        return f"TASK-{seq:04d}"

    @staticmethod
    def _to_task_dict(doc: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(doc["_id"]),
            "task_code": doc.get("task_code", ""),
            "from_agent": doc.get("from_agent", ""),
            "to_agent": doc.get("to_agent", ""),
            "requested_by_user": doc.get("requested_by_user", ""),
            "department": doc.get("department", ""),
            "title": doc.get("title", ""),
            "payload": dict(doc.get("payload") or {}),
            "status": doc.get("status", "open"),
            "result": doc.get("result"),
            "updated_by": doc.get("updated_by"),
            "created_at": doc.get("created_at", ""),
            "updated_at": doc.get("updated_at", ""),
        }

    def create_task(
        self,
        from_agent: str,
        to_agent: str,
        requested_by_user: str,
        department: str,
        title: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a new cross-agent task with an atomic TASK-XXXX code."""
        clean_from = from_agent.strip()
        clean_to = to_agent.strip()
        clean_user = requested_by_user.strip().lower()
        clean_title = title.strip()
        if not clean_from or not clean_to or not clean_user or not clean_title:
            raise ValueError(
                "from_agent, to_agent, requested_by_user, and title are required."
            )

        clean_dept = normalize_department(department)
        col = self._tasks_collection()
        now = datetime.now(timezone.utc).isoformat()
        record: dict[str, Any] = {
            "task_code": self._next_task_code(),
            "from_agent": clean_from,
            "to_agent": clean_to,
            "requested_by_user": clean_user,
            "department": clean_dept,
            "title": clean_title,
            "payload": dict(payload or {}),
            "status": "open",
            "result": None,
            "updated_by": clean_user,
            "created_at": now,
            "updated_at": now,
        }
        inserted = col.insert_one(record)
        record["_id"] = inserted.inserted_id
        return self._to_task_dict(record)

    @staticmethod
    def _build_visibility_filter(
        user: AuthenticatedUser,
        status_filter: str | None = None,
    ) -> dict[str, Any]:
        if status_filter is not None and status_filter not in TASK_STATUSES:
            raise ValueError(
                f"Invalid status '{status_filter}'. Allowed: {', '.join(TASK_STATUSES)}"
            )

        if is_admin_role(user.role):
            scope: dict[str, Any] = {}
        elif user.role == "manager":
            scope = {
                "$or": [
                    {"requested_by_user": user.username},
                    {"department": user.department.strip().lower()},
                ]
            }
        else:
            scope = {"requested_by_user": user.username}

        if status_filter is None:
            return scope
        if not scope:
            return {"status": status_filter}
        return {"$and": [scope, {"status": status_filter}]}

    def list_tasks(
        self,
        user: AuthenticatedUser,
        status_filter: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List cross-agent tasks visible to the authenticated user."""
        col = self._tasks_collection()
        query = self._build_visibility_filter(user, status_filter=status_filter)
        cursor = col.find(query).sort("created_at", DESCENDING).limit(limit)
        return [self._to_task_dict(doc) for doc in cursor]

    @staticmethod
    def _can_manage_task(user: AuthenticatedUser, doc: dict[str, Any]) -> bool:
        if is_admin_role(user.role):
            return True
        if doc.get("requested_by_user") == user.username:
            return True
        if user.role == "manager" and doc.get("department") == user.department.strip().lower():
            return True
        return False

    @staticmethod
    def _build_lookup_query(task_id: str) -> dict[str, Any]:
        cleaned = task_id.strip()
        if cleaned.upper().startswith("TASK-"):
            return {"task_code": cleaned.upper()}
        try:
            return {"_id": ObjectId(cleaned)}
        except InvalidId as exc:
            raise ValueError(
                "Invalid task_id format. Provide a MongoDB ObjectId or TASK-XXXX code."
            ) from exc

    def update_task_status(
        self,
        user: AuthenticatedUser,
        task_id: str,
        status: TaskStatusType,
        result: str | None = None,
    ) -> dict[str, Any]:
        """Update task status and optional result after checking permissions & transitions."""
        if status not in TASK_STATUSES:
            raise ValueError(
                f"Invalid status '{status}'. Allowed: {', '.join(TASK_STATUSES)}"
            )

        lookup = self._build_lookup_query(task_id)
        col = self._tasks_collection()
        doc = col.find_one(lookup)
        if not doc:
            raise LookupError(f"Task '{task_id}' not found.")

        if not self._can_manage_task(user, doc):
            raise PermissionError("You are not authorized to update this task.")

        current_status = doc.get("status", "open")
        allowed_next = ALLOWED_TASK_TRANSITIONS.get(current_status, set(TASK_STATUSES))
        if status not in allowed_next:
            raise ValueError(
                f"Invalid status transition from '{current_status}' to '{status}'."
            )

        now = datetime.now(timezone.utc).isoformat()
        updates: dict[str, Any] = {
            "status": status,
            "updated_by": user.username,
            "updated_at": now,
        }
        if result is not None:
            updates["result"] = result.strip()

        col.update_one({"_id": doc["_id"]}, {"$set": updates})
        updated = col.find_one({"_id": doc["_id"]})
        if not updated:
            raise LookupError(f"Task '{task_id}' not found.")
        return self._to_task_dict(updated)
