"""MongoDB connection lifecycle and database access service."""

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from app.core.config import Settings


class MongoDataService:
    """Manages PyMongo client lifecycle, health checks, and collection access."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: MongoClient | None = None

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
