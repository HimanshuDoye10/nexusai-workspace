"""Core system, 3-tier ingestion, RBAC retrieval, notifications, and tasks routes."""

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pymongo.errors import PyMongoError
from qdrant_client import QdrantClient

from app.api.deps import (
    get_current_user,
    get_mongo_service,
    get_notification_service,
    get_task_service,
    get_vector_service,
)
from app.core.config import Settings, get_settings
from app.core.constants import AccessLevelType, normalize_department
from app.core.security import (
    AuthenticatedUser,
    build_qdrant_access_filter,
    is_admin_role,
    validate_ingest_permission,
)
from app.models.schemas import (
    AgentTaskItem,
    AgentTaskListResponse,
    DocumentItem,
    DocumentStatsResponse,
    HealthResponse,
    IngestResponse,
    NotificationItem,
    NotificationListResponse,
    RetrieveRequest,
    RetrievalPlan,
    RetrieveResponse,
    SourceSnippet,
    TextIngestRequest,
    UpdateTaskStatusRequest,
)
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService
from app.services.task_service import TaskService, TaskStatusType
from app.services.vector_store import QdrantVectorStoreService

router = APIRouter()

ALLOWED_EXTENSIONS = {".txt", ".md", ".pdf", ".csv", ".json"}


def _resolve_owner(current_user: AuthenticatedUser, requested_owner: str | None) -> str:
    """Only Admins (CEO/CTO) may assign another owner_id; everyone else owns their uploads."""
    if requested_owner and is_admin_role(current_user.role):
        return requested_owner.strip().lower()
    return current_user.username


def _value_error_to_http_exception(exc: ValueError) -> HTTPException:
    msg = str(exc)
    if "MONGO_URI" in msg or "GOOGLE_API_KEY" in msg:
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=msg)
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)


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


@router.post(
    "/ingest/text",
    response_model=IngestResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Knowledge Ingestion"],
)
def ingest_text(
    payload: TextIngestRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    mongo_service: MongoDataService = Depends(get_mongo_service),
    vector_service: QdrantVectorStoreService = Depends(get_vector_service),
) -> IngestResponse:
    """Store raw document data in MongoDB and RBAC-tagged vectors in Qdrant."""
    try:
        validate_ingest_permission(
            user=current_user,
            department=payload.department,
            access_level=payload.access_level,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    owner_id = _resolve_owner(current_user, payload.owner_id)
    department = payload.department

    try:
        docs_indexed, chunks_created = vector_service.ingest_text(
            text=payload.text,
            source=payload.source,
            department=department,
            owner_id=owner_id,
            access_level=payload.access_level,
            metadata=payload.metadata,
        )
        document_id = mongo_service.save_document(
            source=payload.source,
            content=payload.text,
            department=department,
            owner_id=owner_id,
            access_level=payload.access_level,
            metadata=payload.metadata,
            chunks_created=chunks_created,
        )
        return IngestResponse(
            status="indexed",
            document_id=document_id,
            documents_indexed=docs_indexed,
            chunks_created=chunks_created,
            source=payload.source,
            department=department,
            access_level=payload.access_level,
            owner_id=owner_id,
        )
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.post(
    "/ingest/file",
    response_model=IngestResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Knowledge Ingestion"],
)
async def ingest_file(
    file: UploadFile = File(...),
    department: str = Form(default="general"),
    access_level: AccessLevelType = Form(default="department"),
    owner_id: str | None = Form(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    mongo_service: MongoDataService = Depends(get_mongo_service),
    vector_service: QdrantVectorStoreService = Depends(get_vector_service),
) -> IngestResponse:
    """Upload a document, store raw content in MongoDB, and index RBAC vectors in Qdrant."""
    try:
        clean_dept = normalize_department(department)
        validate_ingest_permission(
            user=current_user,
            department=clean_dept,
            access_level=access_level,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    filename = Path(file.filename or "uploaded.txt").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported file extension '{ext}'. "
                f"Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
            ),
        )

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    resolved_owner = _resolve_owner(current_user, owner_id)

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir) / filename
            temp_path.write_bytes(content)
            documents, full_text = vector_service.load_file_documents(
                file_path=temp_path,
                source_name=filename,
                department=clean_dept,
                owner_id=resolved_owner,
                access_level=access_level,
            )
            docs_indexed, chunks_created = vector_service.index_documents(documents)
            document_id = mongo_service.save_document(
                source=filename,
                content=full_text,
                department=clean_dept,
                owner_id=resolved_owner,
                access_level=access_level,
                metadata={"file_extension": ext, "size_bytes": len(content)},
                chunks_created=chunks_created,
            )
        return IngestResponse(
            status="indexed",
            document_id=document_id,
            documents_indexed=docs_indexed,
            chunks_created=chunks_created,
            source=filename,
            department=clean_dept,
            access_level=access_level,
            owner_id=resolved_owner,
        )
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.get("/documents", response_model=DocumentStatsResponse, tags=["Knowledge Ingestion"])
def list_documents(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    mongo_service: MongoDataService = Depends(get_mongo_service),
    vector_service: QdrantVectorStoreService = Depends(get_vector_service),
) -> DocumentStatsResponse:
    """Return documents visible to the authenticated user and Qdrant collection stats."""
    try:
        stats = mongo_service.get_document_stats(user=current_user)
        docs = [DocumentItem(**d) for d in mongo_service.list_documents(current_user, limit=limit)]
        total_vectors = vector_service.get_vector_count()
        return DocumentStatsResponse(
            **stats,
            documents=docs,
            qdrant_collection=settings.active_qdrant_collection,
            total_vectors_in_collection=total_vectors,
        )
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.post("/retrieve", response_model=RetrieveResponse, tags=["RAG Retrieval"])
async def retrieve_chunks(
    payload: RetrieveRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    vector_service: QdrantVectorStoreService = Depends(get_vector_service),
) -> RetrieveResponse:
    """Run RBAC-filtered Qdrant vector retrieval for the authenticated user."""
    try:
        access_filters = build_qdrant_access_filter(current_user)
        nodes, plan = await vector_service.search(
            query=payload.query,
            top_k=payload.top_k,
            filters=access_filters,
        )
        results = [
            SourceSnippet(
                text=n.node.get_content(),
                score=n.score,
                metadata=dict(n.node.metadata or {}),
            )
            for n in nodes
        ]
        return RetrieveResponse(
            query=payload.query,
            user=current_user,
            results=results,
            plan=RetrievalPlan(
                strategy=plan.strategy,
                queries=plan.queries,
                reason=plan.reason,
                reranked=plan.reranked,
                decided_by=plan.decided_by,
            ),
        )
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc


@router.get("/notifications", response_model=NotificationListResponse, tags=["Notifications"])
def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> NotificationListResponse:
    """List personal or department notifications visible to the authenticated user."""
    try:
        items = notification_service.list_inbox(
            current_user,
            unread_only=unread_only,
            limit=limit,
        )
        unread = notification_service.unread_count(current_user)
        return NotificationListResponse(
            total=len(items),
            unread_count=unread,
            notifications=[NotificationItem(**n) for n in items],
        )
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.patch(
    "/notifications/{notification_id}/read",
    response_model=NotificationItem,
    tags=["Notifications"],
)
def mark_notification_read(
    notification_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> NotificationItem:
    """Mark a notification as read if visible to the authenticated user."""
    try:
        updated = notification_service.mark_as_read(current_user, notification_id)
        return NotificationItem(**updated)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.delete(
    "/notifications/read",
    tags=["Notifications"],
)
def clear_read_notifications(
    current_user: AuthenticatedUser = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> dict[str, int]:
    """Delete the caller's own read notifications."""
    try:
        return {"deleted": notification_service.clear_read(current_user)}
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.delete(
    "/notifications/{notification_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Notifications"],
)
def delete_notification(
    notification_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> None:
    """Delete a notification if visible to the authenticated user."""
    try:
        notification_service.delete_notification(current_user, notification_id)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.get("/tasks", response_model=AgentTaskListResponse, tags=["Agent Tasks"])
def list_agent_tasks(
    status_filter: TaskStatusType | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_user),
    task_service: TaskService = Depends(get_task_service),
) -> AgentTaskListResponse:
    """List cross-agent tasks visible to the authenticated user."""
    try:
        tasks = task_service.list_tasks(
            current_user,
            status_filter=status_filter,
            limit=limit,
        )
        return AgentTaskListResponse(
            total=len(tasks),
            tasks=[AgentTaskItem(**t) for t in tasks],
        )
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.patch("/tasks/{task_id}", response_model=AgentTaskItem, tags=["Agent Tasks"])
def update_agent_task(
    task_id: str,
    payload: UpdateTaskStatusRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    task_service: TaskService = Depends(get_task_service),
) -> AgentTaskItem:
    """Update a cross-agent task's status and result."""
    try:
        updated = task_service.update_task_status(
            user=current_user,
            task_id=task_id,
            status=payload.status,
            result=payload.result,
        )
        return AgentTaskItem(**updated)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise _value_error_to_http_exception(exc) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
