"""Pydantic request and response schemas for health, onboarding, auth, ingestion, and bus APIs."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.constants import (
    AccessLevelType,
    AccountStatusType,
    RoleType,
    normalize_department,
)
from app.core.security import AuthenticatedUser
from app.services.task_service import TaskStatusType


def _validate_non_blank(value: str, field_name: str, min_len: int) -> str:
    cleaned = value.strip()
    if len(cleaned) < min_len:
        raise ValueError(f"{field_name} must be at least {min_len} non-whitespace characters.")
    return cleaned


def _validate_leave_balance(balance: dict[str, int] | None) -> dict[str, int] | None:
    if balance is None:
        return None
    for leave_type, days in balance.items():
        if days < 0:
            raise ValueError(f"Leave balance for '{leave_type}' cannot be negative.")
    return balance


class HealthResponse(BaseModel):
    """Health check status response."""

    status: str
    app_name: str
    environment: str
    gemini_configured: bool
    mongo_configured: bool
    mongo_connected: bool
    qdrant_mode: str
    qdrant_ready: bool
    gemini_model: str
    embedding_model: str


class BootstrapAdminRequest(BaseModel):
    """Payload to create the initial Admin (CEO or CTO) when no users exist."""

    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=160)
    role: Literal["ceo", "cto"] = "ceo"

    @field_validator("username")
    @classmethod
    def check_username(cls, value: str) -> str:
        return _validate_non_blank(value, "username", 3).lower()

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return _validate_non_blank(value, "password", 6)


class RequestAccessPayload(BaseModel):
    """Payload for a new employee to request onboarding access (pending Admin approval)."""

    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=160)
    requested_department: str = Field(default="general", min_length=2, max_length=64)
    reason: str = Field(default="", max_length=500)

    @field_validator("username")
    @classmethod
    def check_username(cls, value: str) -> str:
        return _validate_non_blank(value, "username", 3).lower()

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return _validate_non_blank(value, "password", 6)

    @field_validator("requested_department")
    @classmethod
    def check_requested_department(cls, value: str) -> str:
        return normalize_department(value)


class VerifyUserRequest(BaseModel):
    """Admin decision payload to approve or reject a pending user request."""

    decision: Literal["approve", "reject"]
    role: RoleType | None = None
    department: str | None = Field(default=None, min_length=2, max_length=64)
    manager_id: str | None = Field(default=None, max_length=64)
    leave_balance: dict[str, int] | None = None
    rejection_reason: str | None = Field(default=None, max_length=500)

    @field_validator("leave_balance")
    @classmethod
    def check_leave_balance(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        return _validate_leave_balance(value)

    @model_validator(mode="after")
    def validate_approval_fields(self) -> "VerifyUserRequest":
        if self.decision == "approve":
            if self.role is None or self.department is None:
                raise ValueError(
                    "Both 'role' and 'department' are required when decision is 'approve'."
                )
            self.department = normalize_department(self.department)
        elif self.department is not None:
            self.department = normalize_department(self.department)

        if self.manager_id is not None:
            cleaned = self.manager_id.strip().lower()
            self.manager_id = cleaned or None
        return self


class AdminCreateUserRequest(BaseModel):
    """Payload for an Admin to directly provision an active user account."""

    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    role: RoleType
    department: str = Field(..., min_length=2, max_length=64)
    full_name: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=160)
    manager_id: str | None = Field(default=None, max_length=64)
    leave_balance: dict[str, int] | None = None

    @field_validator("username")
    @classmethod
    def check_username(cls, value: str) -> str:
        return _validate_non_blank(value, "username", 3).lower()

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return _validate_non_blank(value, "password", 6)

    @field_validator("department")
    @classmethod
    def check_department(cls, value: str) -> str:
        return normalize_department(value)

    @field_validator("leave_balance")
    @classmethod
    def check_leave_balance(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        return _validate_leave_balance(value)


class UpdateProfileRequest(BaseModel):
    """Safe self-service profile fields an active user can update."""

    full_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=160)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str | None) -> str | None:
        return value.strip().lower() if value is not None else None


class UserResponse(BaseModel):
    """Public user profile returned by auth and onboarding endpoints."""

    id: str
    username: str
    full_name: str = ""
    email: str = ""
    role: RoleType | None = None
    department: str | None = None
    requested_department: str | None = None
    manager_id: str | None = None
    status: AccountStatusType = "active"
    leave_balance: dict[str, int] = Field(default_factory=dict)
    verified_by: str | None = None
    rejection_reason: str | None = None
    created_at: str = ""


class PendingUsersResponse(BaseModel):
    """Queue of pending onboarding requests awaiting Admin verification."""

    total: int
    users: list[UserResponse] = Field(default_factory=list)


class TokenResponse(BaseModel):
    """JWT access token response."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class TextIngestRequest(BaseModel):
    """Payload for ingesting raw text into MongoDB and Qdrant with RBAC tags."""

    text: str = Field(..., min_length=1, description="Text content to store and index.")
    source: str = Field(
        default="api_text",
        description="Logical source identifier stored in MongoDB and Qdrant metadata.",
    )
    department: str = Field(
        default="general",
        description="Owning department (e.g., sales, marketing, hr, technology, general).",
    )
    access_level: AccessLevelType = Field(
        default="department",
        description="Visibility level: public, department, private, or executive.",
    )
    owner_id: str | None = Field(
        default=None,
        description="Optional owner username (defaults to authenticated user; Admin may assign).",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional metadata attached to the document.",
    )

    @field_validator("text")
    @classmethod
    def check_text(cls, value: str) -> str:
        return _validate_non_blank(value, "text", 1)

    @field_validator("department")
    @classmethod
    def check_department(cls, value: str) -> str:
        return normalize_department(value)


class IngestResponse(BaseModel):
    """Response returned after storing raw data in MongoDB and vectors in Qdrant."""

    status: str
    document_id: str
    documents_indexed: int
    chunks_created: int
    source: str
    department: str
    access_level: AccessLevelType
    owner_id: str


class DocumentItem(BaseModel):
    """Summary of an ingested document visible to the user."""

    id: str
    source: str
    department: str
    owner_id: str
    access_level: AccessLevelType
    chunks_created: int
    preview: str
    created_at: str


class DocumentStatsResponse(BaseModel):
    """Summary of operational documents in MongoDB and vectors in Qdrant."""

    database: str
    documents_collection: str
    accessible_documents: int
    sources: list[str] = Field(default_factory=list)
    documents: list[DocumentItem] = Field(default_factory=list)
    qdrant_collection: str
    total_vectors_in_collection: int


class RetrieveRequest(BaseModel):
    """Payload for semantic vector search against Qdrant."""

    query: str = Field(..., min_length=1, description="Search query.")
    top_k: int | None = Field(
        default=None,
        ge=1,
        le=20,
        description="Optional override for number of retrieved chunks.",
    )

    @field_validator("query")
    @classmethod
    def check_query(cls, value: str) -> str:
        return _validate_non_blank(value, "query", 1)


class SourceSnippet(BaseModel):
    """Retrieved vector document snippet matching user permissions."""

    text: str
    score: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetrievalPlan(BaseModel):
    """How the query router chose to search: strategy, queries run, and why."""

    strategy: str
    queries: list[str] = Field(default_factory=list)
    reason: str = ""
    reranked: bool = False
    decided_by: str = "rules"


class RetrieveResponse(BaseModel):
    """Raw semantic retrieval results from Qdrant filtered by user permissions."""

    query: str
    user: AuthenticatedUser
    results: list[SourceSnippet] = Field(default_factory=list)
    plan: RetrievalPlan | None = None


class NotificationItem(BaseModel):
    """Stored notification entry visible in user/department inbox."""

    id: str
    recipient_user_id: str | None = None
    recipient_department: str | None = None
    sender_agent: str
    title: str
    message: str
    ref_collection: str | None = None
    ref_id: str | None = None
    is_read: bool
    read_by: str | None = None
    read_at: str | None = None
    created_at: str


class NotificationListResponse(BaseModel):
    """Inbox listing with total and unread count."""

    total: int
    unread_count: int
    notifications: list[NotificationItem] = Field(default_factory=list)


class AgentTaskItem(BaseModel):
    """Cross-agent task entry from MongoDB."""

    id: str
    task_code: str
    from_agent: str
    to_agent: str
    requested_by_user: str
    department: str
    title: str
    payload: dict[str, Any] = Field(default_factory=dict)
    status: TaskStatusType
    result: str | None = None
    updated_by: str | None = None
    created_at: str
    updated_at: str


class AgentTaskListResponse(BaseModel):
    """Cross-agent tasks visible to the authenticated user."""

    total: int
    tasks: list[AgentTaskItem] = Field(default_factory=list)


class UpdateTaskStatusRequest(BaseModel):
    """Payload to update an agent task's status and optional result."""

    status: TaskStatusType
    result: str | None = Field(default=None, max_length=2000)


class LeaveRequestCreate(BaseModel):
    """Payload to submit a leave request."""

    leave_type: Literal["casual", "sick", "earned"]
    start_date: date
    end_date: date
    reason: str = Field(..., min_length=1, max_length=500)


class LeaveDecisionRequest(BaseModel):
    """Approve or reject a pending leave request."""

    decision: Literal["approve", "reject"]
    comment: str = Field(default="", max_length=500)


class LeaveRequestItem(BaseModel):
    """Stored leave request."""

    id: str
    request_code: str
    user_id: str
    username: str
    department: str | None = None
    manager_id: str | None = None
    leave_type: str
    start_date: str
    end_date: str
    days: int
    reason: str
    status: str
    reviewed_by: str | None = None
    review_comment: str = ""
    reviewed_at: str | None = None
    created_at: str


class LeaveRequestListResponse(BaseModel):
    """Leave requests visible to the authenticated user."""

    total: int
    requests: list[LeaveRequestItem] = Field(default_factory=list)


class ChatTurn(BaseModel):
    """One earlier message in the conversation."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class QueryRequest(BaseModel):
    """A chat message for the agents, with optional earlier turns."""

    message: str = Field(..., min_length=1, max_length=4000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)

    @field_validator("message")
    @classmethod
    def check_message(cls, value: str) -> str:
        return _validate_non_blank(value, "message", 1)


class ActionItem(BaseModel):
    """A change an agent made on the user's behalf."""

    agent: str
    action: str
    ref_collection: str
    ref_id: str
    summary: str


class QueryResponse(BaseModel):
    """The agents' reply plus what they did and read to produce it."""

    reply: str
    agents_involved: list[str] = Field(default_factory=list)
    actions_executed: list[ActionItem] = Field(default_factory=list)
    notifications_created: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)


TicketDepartmentType = Literal["technology", "support", "operations", "hr"]
TicketKindType = Literal["it", "access", "incident", "customer_support", "grievance"]
TicketPriorityType = Literal["P0", "P1", "P2", "P3"]
TicketStatusType = Literal["open", "in_progress", "resolved", "closed"]
ExpenseCategoryType = Literal[
    "travel", "equipment", "software", "meals", "conference", "refund", "other"
]
ExpenseStatusType = Literal["pending", "approved", "rejected"]


class TicketCreateRequest(BaseModel):
    """Payload to create a technology, support, operations, or HR ticket."""

    department: TicketDepartmentType = "technology"
    ticket_type: TicketKindType = "it"
    priority: TicketPriorityType = "P2"
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=1, max_length=4000)
    assigned_agent: str | None = Field(default=None, max_length=64)
    linked_ticket_id: str | None = Field(default=None, max_length=32)

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str) -> str:
        return _validate_non_blank(value, "title", 3)

    @field_validator("description")
    @classmethod
    def check_description(cls, value: str) -> str:
        return _validate_non_blank(value, "description", 1)

    @field_validator("assigned_agent")
    @classmethod
    def clean_assigned_agent(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip()

    @field_validator("linked_ticket_id")
    @classmethod
    def clean_linked_ticket(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip().upper()


class TicketUpdateRequest(BaseModel):
    """Payload to update ticket status, resolution notes, links, or assignee."""

    status: TicketStatusType | None = None
    resolution_note: str | None = Field(default=None, max_length=2000)
    linked_ticket_id: str | None = Field(default=None, max_length=32)
    assignee: str | None = Field(default=None, max_length=64)

    @field_validator("resolution_note")
    @classmethod
    def clean_resolution_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("linked_ticket_id")
    @classmethod
    def clean_update_link(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip().upper()

    @field_validator("assignee")
    @classmethod
    def clean_assignee(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip().lower()

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "TicketUpdateRequest":
        if (
            self.status is None
            and self.resolution_note is None
            and self.linked_ticket_id is None
            and self.assignee is None
        ):
            raise ValueError(
                "Provide at least one field to update (status, resolution_note, linked_ticket_id, or assignee)."
            )
        return self


class TicketItem(BaseModel):
    """Stored IT, incident, support, or HR ticket record."""

    id: str
    ticket_code: str
    department: str
    ticket_type: str
    priority: str
    title: str
    description: str
    status: str
    created_by: str
    assigned_agent: str | None = None
    assignee: str | None = None
    linked_ticket_id: str | None = None
    task_code: str | None = None
    resolution_note: str = ""
    updated_by: str | None = None
    created_at: str
    updated_at: str


class TicketListResponse(BaseModel):
    """Tickets visible to the authenticated user."""

    total: int
    tickets: list[TicketItem] = Field(default_factory=list)


class ExpenseCreateRequest(BaseModel):
    """Payload to submit an employee expense or refund claim."""

    amount: float = Field(..., gt=0, le=1_000_000)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    category: ExpenseCategoryType = "other"
    description: str = Field(..., min_length=1, max_length=1000)
    department: str | None = Field(default=None)
    ticket_ref: str | None = Field(default=None, max_length=32)

    @field_validator("currency")
    @classmethod
    def clean_currency(cls, value: str) -> str:
        cleaned = _validate_non_blank(value, "currency", 3)
        return cleaned.upper()

    @field_validator("description")
    @classmethod
    def check_expense_description(cls, value: str) -> str:
        return _validate_non_blank(value, "description", 1)

    @field_validator("department")
    @classmethod
    def clean_expense_department(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return normalize_department(value)

    @field_validator("ticket_ref")
    @classmethod
    def clean_ticket_ref(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip().upper()


class ExpenseDecisionRequest(BaseModel):
    """Approve or reject a pending expense claim."""

    decision: Literal["approve", "reject"]
    comment: str = Field(default="", max_length=500)


class ExpenseItem(BaseModel):
    """Stored expense or refund claim."""

    id: str
    claim_code: str
    user_id: str
    username: str
    department: str
    amount: float
    currency: str
    category: str
    description: str
    ticket_ref: str | None = None
    status: str
    requires_executive_approval: bool = False
    reviewed_by: str | None = None
    review_comment: str = ""
    reviewed_at: str | None = None
    created_at: str


class ExpenseListResponse(BaseModel):
    """Expense claims visible to the authenticated user."""

    total: int
    expenses: list[ExpenseItem] = Field(default_factory=list)


class DepartmentBudgetResponse(BaseModel):
    """Budget allocation and spend snapshot for one department."""

    department: str
    currency: str = "USD"
    allocated_budget: float
    approved_spend: float
    pending_exposure: float
    remaining_budget: float
    approved_claims_count: int = 0
    pending_claims_count: int = 0


# ---------- Candidate resumes (HR) ----------


class CandidateItem(BaseModel):
    """A candidate's extracted profile (the raw resume text is never returned)."""

    candidate_code: str
    status: str
    source: str | None = None
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    current_title: str | None = None
    current_company: str | None = None
    degree_level: str | None = None
    field_of_study: str | None = None
    field_category: str | None = None
    experience_years: float | None = None
    city: str | None = None
    skills: list[str] = Field(default_factory=list)
    summary: str | None = None
    error: str | None = None
    duplicate_of: str | None = None
    uploaded_by: str | None = None
    uploaded_at: str | None = None
    processed_at: str | None = None


class CandidateUploadResult(BaseModel):
    """Per-file outcome of a bulk resume upload."""

    file: str
    status: str  # queued | duplicate | rejected
    candidate_code: str | None = None
    reason: str | None = None


class CandidateUploadResponse(BaseModel):
    queued: int
    duplicates: int
    rejected: int
    results: list[CandidateUploadResult] = Field(default_factory=list)


class CandidateStatsResponse(BaseModel):
    pending: int = 0
    processing: int = 0
    ready: int = 0
    failed: int = 0
    duplicate: int = 0
    total: int = 0
    worker_running: bool = False


class CandidateSearchResponse(BaseModel):
    total_matched: int
    returned: int
    filters: dict[str, Any] = Field(default_factory=dict)
    candidates: list[CandidateItem] = Field(default_factory=list)


class CandidateListResponse(BaseModel):
    candidates: list[CandidateItem] = Field(default_factory=list)
