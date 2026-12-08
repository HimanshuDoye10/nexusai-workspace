"""ExecutiveAdminAgent: company-wide oversight, available to CEO and CTO only."""

import re
from datetime import datetime, timezone
from typing import Any, Literal

from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.llms import LLM
from llama_index.core.tools import FunctionTool

from app.agents.base import (
    EXECUTIVE_AGENT_NAME,
    SHARED_RULES,
    SUPERVISOR_AGENT_NAME,
    deliver_notification,
    describe_session,
    make_kb_search_tool,
    make_tool,
    require_user_mention,
    to_json,
)
from app.agents.context import AgentContext
from app.core.security import is_admin_role
from app.services.hr_service import HR_AGENT_NAME

EXECUTIVE_AGENT_DESCRIPTION = (
    "CEO/CTO only: company-wide knowledge search, KPI summary, onboarding approvals, "
    "company announcements, audit logs and department notifications."
)

# Admin accounts are created through the REST API, never through chat.
CHAT_ASSIGNABLE_ROLES = ("manager", "employee", "user")
_FUTURE_COLLECTIONS = ("deals",)
_PUBLISH_INTENT = re.compile(r"\b(announce\w*|publish\w*)\b", re.IGNORECASE)


def _clip(text: str, limit: int = 200) -> str:
    return text if len(text) <= limit else f"{text[:limit]}..."


def build_executive_tools(context: AgentContext) -> list[FunctionTool]:
    """Return the executive tools. Refuses to build them for anyone but an Admin."""
    user = context.user
    if not is_admin_role(user.role):
        raise PermissionError("ExecutiveAdminAgent is available to the CEO and CTO only.")
    services = context.services
    settings = services.settings

    def counts_by(collection: str, field: str, match: dict[str, Any] | None = None) -> dict:
        pipeline = [{"$match": match or {}}, {"$group": {"_id": f"${field}", "n": {"$sum": 1}}}]
        return {
            str(row["_id"]): row["n"]
            for row in services.mongo.collection(collection).aggregate(pipeline)
        }

    def get_company_kpi_summary() -> str:
        users = settings.mongo_users_collection
        tickets_by_status = counts_by(settings.mongo_tickets_collection, "status")
        expenses_by_status = counts_by(settings.mongo_expenses_collection, "status")
        return to_json(
            {
                "users_by_status": counts_by(users, "status"),
                "active_users_by_department": counts_by(users, "department", {"status": "active"}),
                "leave_requests_by_status": counts_by(
                    settings.mongo_leave_requests_collection, "status"
                ),
                "tickets_by_status": tickets_by_status,
                "expenses_by_status": expenses_by_status,
                "tickets": sum(tickets_by_status.values()),
                "expenses": sum(expenses_by_status.values()),
                "agent_tasks_by_status": counts_by(settings.mongo_tasks_collection, "status"),
                **{
                    name: services.mongo.collection(name).count_documents({})
                    for name in _FUTURE_COLLECTIONS
                },
                "note": "Deal module (Sales CRM) is not built yet.",
            }
        )

    def list_pending_onboarding_requests() -> str:
        keys = ("username", "full_name", "email", "requested_department", "created_at")
        pending = services.auth.list_pending_users()
        return to_json({"pending": [{k: p[k] for k in keys} for p in pending]})

    def approve_or_reject_user_onboarding(
        username: str,
        decision: Literal["approve", "reject"],
        role: str = "",
        department: str = "",
        manager_username: str = "",
        rejection_reason: str = "",
    ) -> str:
        target = username.strip().lower()
        require_user_mention(context, target, "decide an onboarding request")
        pending = next(
            (p for p in services.auth.list_pending_users() if p["username"] == target), None
        )
        if pending is None:
            raise LookupError(f"There is no pending onboarding request for '{target}'.")

        clean_role = role.strip().lower()
        manager_id = manager_username.strip().lower() or None
        if decision == "approve":
            if not clean_role or not department.strip():
                raise ValueError("Approval needs a role and a department.")
            if clean_role not in CHAT_ASSIGNABLE_ROLES:
                raise ValueError(
                    f"Chat approval cannot grant '{clean_role}'. "
                    f"Allowed: {', '.join(CHAT_ASSIGNABLE_ROLES)}."
                )
            if manager_id:
                services.auth.get_user_profile(manager_id)

        updated = services.auth.verify_user(
            user_id=pending["id"],
            admin_user=user,
            decision=decision,
            role=clean_role or None,  # type: ignore[arg-type]
            department=department.strip() or None,
            manager_id=manager_id,
            rejection_reason=rejection_reason.strip() or None,
        )
        outcome = "approved" if decision == "approve" else "rejected"
        context.record_action(
            EXECUTIVE_AGENT_NAME,
            f"user_onboarding_{outcome}",
            settings.mongo_users_collection,
            updated["id"],
            f"Onboarding for {target} {outcome}",
        )
        keys = ("username", "status", "role", "department", "manager_id")
        return to_json({k: updated[k] for k in keys})

    def publish_company_announcement(title: str, body: str) -> str:
        if not _PUBLISH_INTENT.search(context.user_message):
            raise PermissionError(
                "To publish, the user must ask to 'announce' or 'publish' in their message."
            )
        if not title.strip() or not body.strip():
            raise ValueError("An announcement needs a title and a body.")
        slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:40] or "notice"
        source = f"announcement_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{slug}.md"
        text = f"# {title.strip()}\n{body.strip()}"
        document = {
            "source": source,
            "department": "general",
            "owner_id": user.username,
            "access_level": "public",
            "metadata": {"announcement": True},
        }
        _, chunks = services.vector.ingest_text(text=text, **document)
        document_id = services.mongo.save_document(
            content=text, chunks_created=chunks, **document
        )
        context.record_action(
            EXECUTIVE_AGENT_NAME,
            "announcement_published",
            settings.mongo_documents_collection,
            document_id,
            f"Published '{title.strip()}' to the whole company",
        )
        return to_json({"source": source, "visibility": "public"})

    def inspect_audit_logs(limit: int = 10) -> str:
        capped = max(1, min(limit, 25))
        queries = [
            {
                "username": q["username"],
                "message": _clip(q["message"]),
                "agents_involved": q["agents_involved"],
                "actions": [a["summary"] for a in q["actions"]],
                "error": q["error"],
                "created_at": q["created_at"],
            }
            for q in services.audit.list_recent(limit=capped)
        ]
        keys = ("task_code", "title", "from_agent", "to_agent", "status", "requested_by_user")
        tasks = [
            {k: t[k] for k in keys} for t in services.tasks.list_tasks(user, limit=capped)
        ]
        return to_json({"queries": queries, "tasks": tasks})

    def notify_department(department: str, title: str, message: str) -> str:
        return deliver_notification(
            context, EXECUTIVE_AGENT_NAME, title, message, department=department
        )

    return [
        make_kb_search_tool(
            context,
            tool_name="search_all_company_knowledge",
            description="Search every company document, including confidential ones.",
        ),
        make_tool(
            get_company_kpi_summary,
            name="get_company_kpi_summary",
            description="Headcount, leave and task counts across the company.",
        ),
        make_tool(
            list_pending_onboarding_requests,
            name="list_pending_onboarding_requests",
            description="Accounts waiting for Admin verification.",
        ),
        make_tool(
            approve_or_reject_user_onboarding,
            name="approve_or_reject_user_onboarding",
            description=(
                "Approve or reject one pending account. Approval needs role "
                "(manager, employee or user) and department. Use only when the user names "
                "the account."
            ),
        ),
        make_tool(
            publish_company_announcement,
            name="publish_company_announcement",
            description="Publish a document every employee can read. Use only when asked to.",
        ),
        make_tool(
            inspect_audit_logs,
            name="inspect_audit_logs",
            description="Recent chat requests with their actions, and recent cross-agent tasks.",
        ),
        make_tool(
            notify_department,
            name="notify_department",
            description="Send a notification to one department.",
        ),
    ]


def build_executive_agent(context: AgentContext, llm: LLM) -> FunctionAgent:
    return FunctionAgent(
        name=EXECUTIVE_AGENT_NAME,
        description=EXECUTIVE_AGENT_DESCRIPTION,
        system_prompt=(
            "You are ExecutiveAdminAgent, the assistant to NexusAI's leadership. "
            f"{describe_session(context)}\n\n"
            "Approve or reject accounts, publish announcements and send notifications only when "
            "the user asks for that specific action. If role or department is missing for an "
            "approval, ask.\n\n"
            f"{SHARED_RULES}\n"
            f"Hand off leave and other HR work to {HR_AGENT_NAME}; hand anything else outside "
            f"your tools to {SUPERVISOR_AGENT_NAME}."
        ),
        tools=build_executive_tools(context),
        llm=llm,
        can_handoff_to=[SUPERVISOR_AGENT_NAME, HR_AGENT_NAME],
        allow_parallel_tool_calls=False,
        streaming=False,
    )
