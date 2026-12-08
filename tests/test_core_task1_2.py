"""Comprehensive tests for Task 1.2 (config.py and constants.py)."""

import pytest

from app.core.config import Settings, get_settings
from app.core.constants import (
    ACCESS_LEVELS,
    ACCOUNT_STATUSES,
    ADMIN_ROLES,
    ALL_ROLES,
    DEFAULT_LEAVE_BALANCE,
    DEPARTMENTS,
    MANDATORY_DEPARTMENTS,
    default_leave_balance,
    normalize_department,
)


def test_settings_defaults_without_env_file() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_name == "LlamaIndex Multi-Agent RAG API"
    assert settings.gemini_model == "gemini-3.5-flash-lite"
    assert settings.gemini_embedding_model == "gemini-embedding-001"
    assert settings.embedding_dimensions == 3072
    assert settings.mongo_db_name == "rag_multi_agent"
    assert settings.mongo_users_collection == "users"
    assert settings.mongo_tickets_collection == "tickets"
    assert settings.mongo_expenses_collection == "expenses"
    assert settings.qdrant_collection_name == "rag_chunks"
    assert settings.is_gemini_configured is False
    assert settings.is_mongo_configured is False
    assert settings.is_jwt_configured is False
    assert settings.qdrant_mode == "local_disk"


def test_settings_placeholder_and_valid_flags() -> None:
    placeholder = Settings(
        _env_file=None,
        google_api_key="your_google_api_key_here",
        mongo_uri="mongodb+srv://<username>:<password>@cluster.mongodb.net/",
        jwt_secret_key="replace_with_a_long_random_secret_key",
        qdrant_url="",
    )
    assert placeholder.is_gemini_configured is False
    assert placeholder.is_mongo_configured is False
    assert placeholder.is_jwt_configured is False
    assert placeholder.qdrant_mode == "local_disk"

    short_jwt = Settings(
        _env_file=None,
        jwt_secret_key="too-short",
    )
    assert short_jwt.is_jwt_configured is False

    valid = Settings(
        _env_file=None,
        google_api_key="AIzaSyRealKeyExample123",
        mongo_uri="mongodb://localhost:27017",
        jwt_secret_key="0123456789abcdef0123456789abcdef",
        qdrant_url="http://localhost:6333",
    )
    assert valid.is_gemini_configured is True
    assert valid.is_mongo_configured is True
    assert valid.is_jwt_configured is True
    assert valid.qdrant_mode == "server"


def test_settings_loads_from_project_env_and_caches(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    try:
        loaded = get_settings()
        assert loaded.is_gemini_configured is True
        assert loaded.is_mongo_configured is True
        assert loaded.is_jwt_configured is True
        assert loaded.qdrant_mode == "server"
        assert loaded.qdrant_url == "http://localhost:6333"
        assert get_settings() is loaded

        get_settings.cache_clear()
        monkeypatch.setenv("PORT", "9001")
        overridden = get_settings()
        assert overridden.port == 9001
    finally:
        get_settings.cache_clear()


def test_mandatory_departments_and_canonical_lists() -> None:
    expected_mandatory = {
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
    }
    assert set(MANDATORY_DEPARTMENTS) == expected_mandatory
    assert len(MANDATORY_DEPARTMENTS) == 10
    assert "executive" in DEPARTMENTS
    assert "general" in DEPARTMENTS
    assert expected_mandatory.issubset(set(DEPARTMENTS))

    assert ADMIN_ROLES == frozenset({"ceo", "cto"})
    assert set(ALL_ROLES) == {"ceo", "cto", "manager", "employee", "user"}
    assert set(ACCOUNT_STATUSES) == {"pending_verification", "active", "rejected"}
    assert set(ACCESS_LEVELS) == {"public", "department", "private", "executive"}


def test_normalize_department() -> None:
    assert normalize_department("HR") == "hr"
    assert normalize_department("  Sales  ") == "sales"
    assert normalize_department("Technology") == "technology"

    with pytest.raises(ValueError, match="Invalid department"):
        normalize_department("unknown_department")


def test_default_leave_balance_returns_fresh_copy() -> None:
    first = default_leave_balance()
    assert first == {"casual": 12, "sick": 8, "earned": 15}
    first["casual"] = 0

    second = default_leave_balance()
    assert second == {"casual": 12, "sick": 8, "earned": 15}
    assert DEFAULT_LEAVE_BALANCE["casual"] == 12
