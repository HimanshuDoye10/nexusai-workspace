"""Core system routes (health check)."""

from pathlib import Path

from fastapi import APIRouter, Depends
from qdrant_client import QdrantClient

from app.api.deps import get_mongo_service
from app.core.config import Settings, get_settings
from app.models.schemas import HealthResponse
from app.services.mongo_service import MongoDataService

router = APIRouter()


def check_qdrant_ready(settings: Settings) -> bool:
    """Check whether configured Qdrant server or local storage path is ready."""
    if settings.qdrant_url:
        client: QdrantClient | None = None
        try:
            client = QdrantClient(
                url=settings.qdrant_url,
                api_key=settings.qdrant_api_key or None,
                timeout=2,
            )
            client.get_collections()
            return True
        except Exception:
            return False
        finally:
            if client is not None:
                client.close()
    try:
        storage = Path(settings.qdrant_path)
        return storage.exists() or storage.parent.exists()
    except Exception:
        return False


@router.get("/health", response_model=HealthResponse, tags=["System"])
def health_check(
    settings: Settings = Depends(get_settings),
    mongo_service: MongoDataService = Depends(get_mongo_service),
) -> HealthResponse:
    """Report service health, MongoDB connectivity, and Qdrant readiness."""
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        environment=settings.app_env,
        gemini_configured=settings.is_gemini_configured,
        mongo_configured=settings.is_mongo_configured,
        mongo_connected=mongo_service.ping(),
        qdrant_mode=settings.qdrant_mode,
        qdrant_ready=check_qdrant_ready(settings),
        gemini_model=settings.gemini_model,
        embedding_model=settings.gemini_embedding_model,
    )
