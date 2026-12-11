"""Per-request state shared by every agent tool."""

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.core.config import Settings
from app.core.security import AuthenticatedUser
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.candidate_service import CandidateService
from app.services.finance_service import FinanceService
from app.services.hr_service import HRService
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService
from app.services.task_service import TaskService
from app.services.ticket_service import TicketService
from app.services.vector_store import QdrantVectorStoreService


@dataclass(frozen=True)
class AgentServices:
    """Application services the tools are allowed to use."""

    settings: Settings
    mongo: MongoDataService
    vector: QdrantVectorStoreService
    auth: AuthService
    hr: HRService
    notifications: NotificationService
    tasks: TaskService
    audit: AuditService
    tickets: TicketService | None = None
    finance: FinanceService | None = None
    candidates: CandidateService | None = None


@dataclass
class AgentContext:
    """Identity and results for one chat request.

    Tools close over this object, so the model can never choose who it acts as.
    """

    user: AuthenticatedUser
    services: AgentServices
    user_message: str
    today: date
    actions: list[dict[str, Any]] = field(default_factory=list)
    notifications: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)

    def record_action(
        self, agent: str, action: str, ref_collection: str, ref_id: str, summary: str
    ) -> None:
        self.actions.append(
            {
                "agent": agent,
                "action": action,
                "ref_collection": ref_collection,
                "ref_id": ref_id,
                "summary": summary,
            }
        )

    def record_notifications(self, notifications: list[dict[str, Any]]) -> None:
        self.notifications.extend(
            {
                "id": n["id"],
                "recipient_user_id": n.get("recipient_user_id"),
                "recipient_department": n.get("recipient_department"),
                "title": n["title"],
            }
            for n in notifications
        )

    def record_source(self, source: str, department: str, score: float | None) -> None:
        if all(s["source"] != source for s in self.sources):
            self.sources.append({"source": source, "department": department, "score": score})
