"""MongoDB connection lifecycle and 3-tier operational document storage."""

from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from app.core.config import Settings
from app.core.constants import AccessLevelType
from app.core.security import AuthenticatedUser, build_mongo_access_filter


class MongoDataService:
    """Manages PyMongo client lifecycle, health checks, and document persistence."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: MongoClient | None = None
        self._doc_indexes_initialized = False

    def _ensure_configured(self) -> None:
        if not self._settings.is_mongo_configured:
            raise ValueError(
                "MONGO_URI is missing or still set to a placeholder. "
                "Update your .env file before calling MongoDB services."
            )

    @property
    def client(self) -> MongoClient:
        """Return a lazily initialized PyMongo client."""
        self._ensure_configured()
        if self._client is None:
            self._client = MongoClient(
                self._settings.mongo_uri,
                serverSelectionTimeoutMS=3000,
            )
        return self._client

    @property
    def database(self) -> Database:
        """Return the configured MongoDB database."""
        return self.client[self._settings.mongo_db_name]

    def collection(self, name: str) -> Collection:
        """Return a named collection inside the configured MongoDB database."""
        return self.database[name]

    def _documents_collection(self) -> Collection:
        col = self.collection(self._settings.mongo_documents_collection)
        if not self._doc_indexes_initialized:
            col.create_index([("department", ASCENDING), ("access_level", ASCENDING)])
            col.create_index("owner_id")
            col.create_index([("source", ASCENDING), ("created_at", DESCENDING)])
            self._doc_indexes_initialized = True
        return col

    def save_document(
        self,
        source: str,
        content: str,
        department: str,
        owner_id: str,
        access_level: AccessLevelType,
        metadata: dict[str, Any] | None = None,
        chunks_created: int = 0,
    ) -> str:
        """Persist an ingested document record with RBAC fields in MongoDB."""
        col = self._documents_collection()
        now = datetime.now(timezone.utc).isoformat()
        clean_dept = department.strip().lower()
        clean_owner = owner_id.strip().lower()
        record = {
            "source": source,
            "department": clean_dept,
            "owner_id": clean_owner,
            "access_level": access_level,
            "content": content,
            "metadata": {
                **(metadata or {}),
                "source": source,
                "department": clean_dept,
                "owner_id": clean_owner,
                "access_level": access_level,
            },
            "chunks_created": chunks_created,
            "created_at": now,
        }
        result = col.insert_one(record)
        return str(result.inserted_id)

    def get_document_stats(self, user: AuthenticatedUser) -> dict[str, Any]:
        """Return accessible document count and sources in MongoDB for the user."""
        col = self._documents_collection()
        access_filter = build_mongo_access_filter(user)
        accessible_documents = col.count_documents(access_filter)
        sources = sorted(
            str(src)
            for src in col.distinct("source", filter=access_filter)
            if src is not None
        )
        return {
            "database": self._settings.mongo_db_name,
            "documents_collection": self._settings.mongo_documents_collection,
            "accessible_documents": accessible_documents,
            "sources": sources,
        }

    def list_documents(
        self,
        user: AuthenticatedUser,
        limit: int = 50,
        preview_chars: int = 200,
    ) -> list[dict[str, Any]]:
        """Return RBAC-filtered document summaries sorted newest-first."""
        col = self._documents_collection()
        access_filter = build_mongo_access_filter(user)
        cursor = (
            col.find(
                access_filter,
                {
                    "source": 1,
                    "department": 1,
                    "owner_id": 1,
                    "access_level": 1,
                    "chunks_created": 1,
                    "content": 1,
                    "created_at": 1,
                },
            )
            .sort("created_at", DESCENDING)
            .limit(limit)
        )

        items: list[dict[str, Any]] = []
        for doc in cursor:
            raw_content = doc.get("content", "")
            preview = (
                f"{raw_content[:preview_chars]}..."
                if len(raw_content) > preview_chars
                else raw_content
            )
            items.append(
                {
                    "id": str(doc["_id"]),
                    "source": doc.get("source", ""),
                    "department": doc.get("department", ""),
                    "owner_id": doc.get("owner_id", ""),
                    "access_level": doc.get("access_level", "department"),
                    "chunks_created": int(doc.get("chunks_created", 0)),
                    "preview": preview,
                    "created_at": doc.get("created_at", ""),
                }
            )
        return items

    def ping(self) -> bool:
        """Check whether MongoDB is configured and reachable."""
        if not self._settings.is_mongo_configured:
            return False
        try:
            self.client.admin.command("ping")
            return True
        except Exception:
            return False

    def close(self) -> None:
        """Close the MongoDB client if initialized."""
        if self._client is not None:
            self._client.close()
            self._client = None
        self._doc_indexes_initialized = False
