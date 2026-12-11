"""FastAPI application entrypoint for Enterprise Multi-Agent RAG."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.context import AgentServices
from app.agents.orchestrator import ChatService
from app.api.auth_routes import auth_router
from app.api.candidate_routes import candidate_router
from app.api.chat_routes import chat_router
from app.api.department_routes import department_router
from app.api.routes import router
from app.core.config import get_settings
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.candidate_service import CandidateService
from app.services.finance_service import FinanceService
from app.services.hr_service import HRService
from app.services.llm_service import GeminiService
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService
from app.services.task_service import TaskService
from app.services.ticket_service import TicketService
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

    hr_service = HRService(
        settings=settings,
        mongo_service=mongo_service,
        notification_service=notification_service,
    )
    ticket_service = TicketService(
        settings=settings,
        mongo_service=mongo_service,
        notification_service=notification_service,
    )
    finance_service = FinanceService(
        settings=settings,
        mongo_service=mongo_service,
        notification_service=notification_service,
    )

    # Resume extraction shares the search helper model (GEMINI_SEARCH_MODEL) when set.
    candidate_service = CandidateService(
        settings=settings,
        mongo_service=mongo_service,
        llm_provider=lambda: gemini_service.search_llm,
    )

    chat_service = ChatService(
        settings=settings,
        llm_provider=lambda: gemini_service.llm,
        services=AgentServices(
            settings=settings,
            mongo=mongo_service,
            vector=vector_service,
            auth=auth_service,
            hr=hr_service,
            notifications=notification_service,
            tasks=task_service,
            audit=AuditService(settings=settings, mongo_service=mongo_service),
            tickets=ticket_service,
            finance=finance_service,
            candidates=candidate_service,
        ),
    )

    app.state.settings = settings
    app.state.chat_service = chat_service
    app.state.hr_service = hr_service
    app.state.ticket_service = ticket_service
    app.state.finance_service = finance_service
    app.state.gemini_service = gemini_service
    app.state.mongo_service = mongo_service
    app.state.auth_service = auth_service
    app.state.vector_service = vector_service
    app.state.notification_service = notification_service
    app.state.task_service = task_service
    app.state.candidate_service = candidate_service

    # Carry on with resumes queued before a restart.
    if settings.is_mongo_configured and settings.is_gemini_configured:
        try:
            if candidate_service.has_queued_work():
                candidate_service.start_worker()
        except Exception:  # noqa: BLE001 - startup must not fail if MongoDB is down
            pass

    yield

    await candidate_service.stop_worker()

    mongo_service.close()
    await vector_service.aclose()


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.3.0",
        description=(
            "Enterprise RBAC Multi-Agent RAG API with Admin-verified onboarding, "
            "3-tier MongoDB + Qdrant ingestion, notifications, cross-agent tasks, "
            "HR leave workflow, and multi-agent chat."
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
    application.include_router(department_router, prefix="/api/v1")
    application.include_router(department_router)
    application.include_router(candidate_router, prefix="/api/v1")
    application.include_router(candidate_router)
    application.include_router(chat_router, prefix="/api/v1")
    application.include_router(chat_router)
    return application


app = create_app()
