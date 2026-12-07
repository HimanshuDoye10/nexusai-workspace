"""FastAPI application entrypoint for Enterprise Multi-Agent RAG."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth_routes import auth_router
from app.api.routes import router
from app.core.config import get_settings
from app.services.auth_service import AuthService
from app.services.mongo_service import MongoDataService


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize shared services on startup and release resources on shutdown."""
    settings = get_settings()
    mongo_service = MongoDataService(settings=settings)
    auth_service = AuthService(settings=settings, mongo_service=mongo_service)

    app.state.settings = settings
    app.state.mongo_service = mongo_service
    app.state.auth_service = auth_service

    yield

    mongo_service.close()


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Enterprise RBAC Multi-Agent RAG API with Admin-verified onboarding, "
            "MongoDB operational storage, Qdrant vector search, and Gemini."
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
