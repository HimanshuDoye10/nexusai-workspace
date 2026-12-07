"""Audit trail of chat runs in the `query_logs` collection."""

from datetime import datetime, timezone
from typing import Any

from pymongo import DESCENDING
from pymongo.collection import Collection

from app.core.config import Settings
from app.services.mongo_service import MongoDataService


class AuditService:
    """Records who asked what, which agents ran, and what they changed."""

    def __init__(self, settings: Settings, mongo_service: MongoDataService) -> None:
        self._settings = settings
        self._mongo = mongo_service
        self._indexes_initialized = False

    def _logs(self) -> Collection:
        col = self._mongo.collection(self._settings.mongo_query_logs_collection)
        if not self._indexes_initialized:
            col.create_index([("created_at", DESCENDING)])
            self._indexes_initialized = True
        return col

    def log_query(
        self,
        username: str,
        role: str,
        message: str,
        reply: str,
        agents_involved: list[str],
        actions: list[dict[str, Any]],
        error: str | None = None,
    ) -> None:
        self._logs().insert_one(
            {
                "username": username,
                "role": role,
                "message": message,
                "reply": reply,
                "agents_involved": list(agents_involved),
                "actions": list(actions),
                "error": error,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    def list_recent(self, limit: int = 20) -> list[dict[str, Any]]:
        cursor = (
            self._logs()
            .find({}, {"_id": 0})
            .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
            .limit(limit)
        )
        return list(cursor)
