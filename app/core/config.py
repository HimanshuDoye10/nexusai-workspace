"""Application settings loaded from environment variables and .env."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration settings for the Enterprise Multi-Agent RAG API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "LlamaIndex Multi-Agent RAG API"
    app_env: str = "development"
    host: str = "0.0.0.0"
    port: int = 8000

    # Security / JWT RBAC
    jwt_secret_key: str = "change-me-in-production-use-a-long-random-secret"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 120

    # Google Gemini
    google_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_temperature: float = 0.2

    # MongoDB (Operational Data, Users, Onboarding & Query Logs)
    mongo_uri: str = ""
    mongo_db_name: str = "rag_multi_agent"
    mongo_documents_collection: str = "documents"
    mongo_query_logs_collection: str = "query_logs"
    mongo_users_collection: str = "users"
    mongo_notifications_collection: str = "notifications"
    mongo_tasks_collection: str = "agent_tasks"
    mongo_leave_requests_collection: str = "leave_requests"
    mongo_tickets_collection: str = "tickets"
    mongo_expenses_collection: str = "expenses"

    # Agents
    agent_max_iterations: int = 15
    agent_timeout_seconds: float = 90.0

    # Qdrant (Dedicated Vector Database for LlamaIndex)
    qdrant_path: str = "./data/qdrant"
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    qdrant_collection_name: str = "rag_chunks"
    embedding_dimensions: int = 3072

    # Chunking & Retrieval
    chunk_size: int = 1024
    chunk_overlap: int = 128
    similarity_top_k: int = 5

    @property
    def is_gemini_configured(self) -> bool:
        """Return True if a non-placeholder Google API key is configured."""
        return bool(
            self.google_api_key
            and not self.google_api_key.startswith("your_")
        )

    @property
    def is_mongo_configured(self) -> bool:
        """Return True if a non-placeholder MongoDB URI is configured."""
        return bool(
            self.mongo_uri
            and "<username>" not in self.mongo_uri
            and "<password>" not in self.mongo_uri
        )

    @property
    def is_jwt_configured(self) -> bool:
        """Return True if a non-placeholder JWT secret key is configured."""
        return bool(
            self.jwt_secret_key
            and not self.jwt_secret_key.startswith("change-me")
            and not self.jwt_secret_key.startswith("replace_with")
            and len(self.jwt_secret_key) >= 16
        )

    @property
    def qdrant_mode(self) -> str:
        """Return whether Qdrant connects to a server URL or local disk storage."""
        return "server" if self.qdrant_url else "local_disk"


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
