"""Unit and live Gemini verification tests for Task 2.1 (llm_service.py)."""

from unittest.mock import patch

import pytest
from llama_index.core import Settings as LlamaSettings
from llama_index.core.embeddings import MockEmbedding
from llama_index.core.llms.mock import MockLLM

from app.core.config import Settings, get_settings
from app.services.llm_service import GeminiService


def test_gemini_service_rejects_missing_or_placeholder_key() -> None:
    empty_service = GeminiService(Settings(_env_file=None, google_api_key=""))
    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        _ = empty_service.llm
    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        _ = empty_service.embed_model

    placeholder_service = GeminiService(
        Settings(_env_file=None, google_api_key="your_google_api_key_here")
    )
    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        _ = placeholder_service.llm
    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        _ = placeholder_service.embed_model


def test_gemini_service_lazy_init_caching_and_llama_settings_sync() -> None:
    settings = Settings(
        _env_file=None,
        google_api_key="AIzaSyFakeUnitTestKey123",
        gemini_model="gemini-3.5-flash-lite",
        gemini_embedding_model="gemini-embedding-001",
        gemini_temperature=0.15,
        chunk_size=512,
        chunk_overlap=64,
    )
    service = GeminiService(settings)

    mock_llm_instance = MockLLM()
    mock_embed_instance = MockEmbedding(embed_dim=8)
    prev_llm = LlamaSettings._llm
    prev_embed = LlamaSettings._embed_model
    prev_chunk_size = LlamaSettings.chunk_size
    prev_chunk_overlap = LlamaSettings.chunk_overlap

    try:
        with (
            patch("app.services.llm_service.GoogleGenAI", return_value=mock_llm_instance) as llm_cls,
            patch(
                "app.services.llm_service.GoogleGenAIEmbedding",
                return_value=mock_embed_instance,
            ) as embed_cls,
        ):
            llm_first = service.llm
            llm_second = service.llm
            embed_first = service.embed_model
            embed_second = service.embed_model

        assert llm_first is mock_llm_instance
        assert llm_second is mock_llm_instance
        assert embed_first is mock_embed_instance
        assert embed_second is mock_embed_instance
        llm_cls.assert_called_once_with(
            model="gemini-3.5-flash-lite",
            api_key="AIzaSyFakeUnitTestKey123",
            temperature=0.15,
        )
        embed_cls.assert_called_once_with(
            model_name="gemini-embedding-001",
            api_key="AIzaSyFakeUnitTestKey123",
        )
        assert LlamaSettings._llm is mock_llm_instance
        assert LlamaSettings._embed_model is mock_embed_instance
        assert LlamaSettings.chunk_size == 512
        assert LlamaSettings.chunk_overlap == 64
    finally:
        LlamaSettings._llm = prev_llm
        LlamaSettings._embed_model = prev_embed
        LlamaSettings._chunk_size = prev_chunk_size
        LlamaSettings._chunk_overlap = prev_chunk_overlap


def test_live_gemini_llm_and_embeddings() -> None:
    get_settings.cache_clear()
    settings = Settings()
    assert settings.is_gemini_configured is True, ".env GOOGLE_API_KEY must be set."

    service = GeminiService(settings)
    embedding = service.embed_model.get_text_embedding(
        "Enterprise HR leave policy and onboarding verification."
    )
    assert isinstance(embedding, list)
    assert len(embedding) == settings.embedding_dimensions

    completion = service.llm.complete("Reply with exactly: OK")
    assert "OK" in completion.text.upper()
