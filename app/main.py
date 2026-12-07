"""FastAPI application entrypoint for Enterprise Multi-Agent RAG."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth_routes import auth_router
from app.api.routes import router
from app.core.config import get_settings
from app.services.auth_service import AuthService
from app.services.llm_service import GeminiService
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService
from app.services.task_service import TaskService
from app.services.vector_store import QdrantVectorStoreService


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize shared services on startup and release resources on shutdown."""
    settings = get_settings()
    gemini_service = GeminiService(settings=settings)
    mongo_service = MongoDataService(settings=settings)
    auth_service = AuthService(settings=settings, mongo_service=mongo_service)
    vector_service = QdrantVectorStoreService(
        settings=settings,
        gemini_service=gemini_service,
    )
    notification_service = NotificationService(
        settings=settings,
        mongo_service=mongo_service,
    )
    task_service = TaskService(
        settings=settings,
        mongo_service=mongo_service,
    )

    app.state.settings = settings
    app.state.gemini_service = gemini_service
    app.state.mongo_service = mongo_service
    app.state.auth_service = auth_service
    app.state.vector_service = vector_service
    app.state.notification_service = notification_service
    app.state.task_service = task_service

    yield

    mongo_service.close()
    await vector_service.aclose()


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.2.0",
        description=(
            "Enterprise RBAC Multi-Agent RAG API with Admin-verified onboarding, "
            "3-tier MongoDB + Qdrant ingestion, notifications, and cross-agent tasks."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(auth_router)
    application.include_router(router, prefix="/api/v1")
    application.include_router(router)
    return application


app = create_app()
