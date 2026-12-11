"""HR candidate resume endpoints: bulk upload, extraction queue, structured search."""

import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from llama_index.core import SimpleDirectoryReader

from app.api.department_routes import _http_errors
from app.api.deps import get_candidate_service, get_current_user
from app.core.security import AuthenticatedUser
from app.models.schemas import (
    CandidateItem,
    CandidateListResponse,
    CandidateSearchResponse,
    CandidateStatsResponse,
    CandidateUploadResponse,
    CandidateUploadResult,
)
from app.services.candidate_service import CandidateService

candidate_router = APIRouter(prefix="/candidates", tags=["HR Candidates"])

RESUME_EXTENSIONS = {".pdf", ".txt", ".md"}


def extract_text(filename: str, content: bytes) -> str:
    """Read the text of one resume file."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        path = Path(tmp_dir) / Path(filename).name
        path.write_bytes(content)
        documents = SimpleDirectoryReader(input_files=[str(path)]).load_data()
    return "\n\n".join(doc.get_content() for doc in documents)


@candidate_router.post("/upload", response_model=CandidateUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_resumes(
    files: list[UploadFile] = File(...),
    current_user: AuthenticatedUser = Depends(get_current_user),
    service: CandidateService = Depends(get_candidate_service),
) -> CandidateUploadResponse:
    """Queue resumes for extraction. Files are parsed now; Gemini reads them in the background."""
    settings = service.settings
    with _http_errors():
        if not service.can_manage(current_user):
            raise PermissionError("Only the HR Manager or an Admin can upload candidate resumes.")
        if len(files) > settings.candidate_max_files_per_upload:
            raise ValueError(f"Upload at most {settings.candidate_max_files_per_upload} files at a time.")

    max_bytes = int(settings.candidate_max_file_mb * 1024 * 1024)
    results: list[CandidateUploadResult] = []
    for upload in files:
        name = upload.filename or "resume"
        ext = Path(name).suffix.lower()
        if ext not in RESUME_EXTENSIONS:
            results.append(CandidateUploadResult(file=name, status="rejected", reason=f"Unsupported type '{ext}'. Use PDF, TXT or MD."))
            continue
        content = await upload.read()
        if not content or len(content) > max_bytes:
            reason = "Empty file." if not content else f"Larger than {settings.candidate_max_file_mb:g} MB."
            results.append(CandidateUploadResult(file=name, status="rejected", reason=reason))
            continue
        try:
            text = extract_text(name, content)
            with _http_errors():
                outcome = service.queue_resume(current_user, name, text)
        except Exception as exc:  # noqa: BLE001 - one bad file must not fail the batch
            detail = getattr(exc, "detail", None) or str(exc)
            results.append(CandidateUploadResult(file=name, status="rejected", reason=str(detail)[:200]))
            continue
        results.append(CandidateUploadResult(file=name, **outcome))

    if any(r.status == "queued" for r in results):
        service.start_worker()
    return CandidateUploadResponse(
        queued=sum(r.status == "queued" for r in results),
        duplicates=sum(r.status == "duplicate" for r in results),
        rejected=sum(r.status == "rejected" for r in results),
        results=results,
    )


@candidate_router.get("/stats", response_model=CandidateStatsResponse)
def candidate_stats(
    current_user: AuthenticatedUser = Depends(get_current_user),
    service: CandidateService = Depends(get_candidate_service),
) -> CandidateStatsResponse:
    """Queue progress: how many resumes are pending, ready, failed or duplicates."""
    with _http_errors():
        return CandidateStatsResponse(**service.stats(current_user))


@candidate_router.get("/search", response_model=CandidateSearchResponse)
def search_candidates(
    field: str = Query(default="", description="engineering, science, commerce, management, ..."),
    min_years: float | None = Query(default=None, ge=0),
    max_years: float | None = Query(default=None, ge=0),
    city: str = Query(default=""),
    skills: str = Query(default="", description="comma-separated; all must match"),
    q: str = Query(default="", description="keywords ranked against the resume text"),
    limit: int = Query(default=10, ge=1, le=50),
    current_user: AuthenticatedUser = Depends(get_current_user),
    service: CandidateService = Depends(get_candidate_service),
) -> CandidateSearchResponse:
    """Find candidates with exact filters on the extracted fields."""
    with _http_errors():
        result = service.search(
            current_user,
            field_category=field,
            min_experience_years=min_years,
            max_experience_years=max_years,
            city=city,
            skills=[s for s in skills.split(",") if s.strip()],
            keywords=q,
            limit=limit,
        )
    return CandidateSearchResponse(**result)


@candidate_router.get("", response_model=CandidateListResponse)
def list_candidates(
    status_filter: Literal["pending", "processing", "ready", "failed", "duplicate"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_user),
    service: CandidateService = Depends(get_candidate_service),
) -> CandidateListResponse:
    """Most recent uploads, optionally by status (e.g. to review failures)."""
    with _http_errors():
        rows = service.list_recent(current_user, status_filter or "", limit)
    return CandidateListResponse(candidates=[CandidateItem(**r) for r in rows])


@candidate_router.post("/retry-failed")
def retry_failed(
    current_user: AuthenticatedUser = Depends(get_current_user),
    service: CandidateService = Depends(get_candidate_service),
) -> dict[str, int]:
    """Re-queue every failed resume and make sure the worker is running."""
    with _http_errors():
        count = service.retry_failed(current_user)
    if count:
        service.start_worker()
    return {"requeued": count}


@candidate_router.get("/{candidate_code}", response_model=CandidateItem)
def get_candidate(
    candidate_code: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    service: CandidateService = Depends(get_candidate_service),
) -> CandidateItem:
    with _http_errors():
        return CandidateItem(**service.get(current_user, candidate_code))


@candidate_router.delete("/{candidate_code}", status_code=status.HTTP_204_NO_CONTENT)
def delete_candidate(
    candidate_code: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    service: CandidateService = Depends(get_candidate_service),
) -> None:
    with _http_errors():
        service.delete(current_user, candidate_code)
