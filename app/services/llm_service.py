"""Google Gemini LLM and embedding configuration for LlamaIndex."""

from llama_index.core import Settings as LlamaSettings
from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
from llama_index.llms.google_genai import GoogleGenAI

from app.core.config import Settings


class GeminiService:
    """Manages lazily initialized Gemini LLM and embedding instances."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._llm: GoogleGenAI | None = None
        self._embed_model: GoogleGenAIEmbedding | None = None

    def _ensure_configured(self) -> None:
        if not self._settings.is_gemini_configured:
            raise ValueError(
                "GOOGLE_API_KEY is missing or still set to a placeholder. "
                "Update your .env file before calling Gemini services."
            )

    def _sync_chunk_settings(self) -> None:
        LlamaSettings.chunk_size = self._settings.chunk_size
        LlamaSettings.chunk_overlap = self._settings.chunk_overlap

    @property
    def llm(self) -> GoogleGenAI:
        """Return a lazily initialized GoogleGenAI LLM instance."""
        self._ensure_configured()
        if self._llm is None:
            self._llm = GoogleGenAI(
                model=self._settings.gemini_model,
                api_key=self._settings.google_api_key,
                temperature=self._settings.gemini_temperature,
            )
            LlamaSettings.llm = self._llm
            self._sync_chunk_settings()
        return self._llm

    @property
    def embed_model(self) -> GoogleGenAIEmbedding:
        """Return a lazily initialized GoogleGenAIEmbedding instance."""
        self._ensure_configured()
        if self._embed_model is None:
            self._embed_model = GoogleGenAIEmbedding(
                model_name=self._settings.gemini_embedding_model,
                api_key=self._settings.google_api_key,
            )
            LlamaSettings.embed_model = self._embed_model
            self._sync_chunk_settings()
        return self._embed_model
