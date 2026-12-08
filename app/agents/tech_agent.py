"""TechAgent: IT helpdesk tickets, access requests, incidents, and new-hire IT setup."""

from typing import Literal

from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.llms import LLM
from llama_index.core.tools import FunctionTool

from app.agents.base import (
    SHARED_RULES,
    SUPERVISOR_AGENT_NAME,
    describe_session,
    make_kb_search_tool,
    make_send_notification_tool,
    make_tool,
    require_user_mention,
    to_json,
)
from app.agents.context import AgentContext
from app.core.security import AuthenticatedUser, is_admin_role
from app.services.ticket_service import TicketService

TECH_AGENT_NAME = "TechAgent"

TECH_AGENT_DESCRIPTION = (
    "Handles IT helpdesk tickets, software/system access requests, P0-P3 production "
    "incidents, technical runbooks, and new-hire IT onboarding provisioning."
)

_TICKET_FIELDS = (
    "ticket_code",
    "department",
    "ticket_type",
    "priority",
    "title",
    "status",
    "created_by",
    "assignee",
    "linked_ticket_id",
    "task_code",
    "resolution_note",
)


def is_tech_staff(user: AuthenticatedUser) -> bool:
    """CEO/CTO or Technology Manager: full IT & engineering operational authority."""
    return is_admin_role(user.role) or (
        user.role == "manager" and user.department.strip().lower() == "technology"
    )


def _require_tickets(context: AgentContext) -> TicketService:
    if context.services.tickets is None:
        raise RuntimeError("TicketService is not configured.")
    return context.services.tickets


def build_tech_tools(context: AgentContext) -> list[FunctionTool]:
    """Return Technology tools permitted for the signed-in user."""
    tickets = _require_tickets(context)
    tasks = context.services.tasks
    settings = context.services.settings
    user = context.user

    def create_it_ticket(
        title: str,
        description: str,
        priority: Literal["P1", "P2", "P3"] = "P2",
    ) -> str:
        created = tickets.create_ticket(
            user=user,
            department="technology",
            ticket_type="it",
            priority=priority,
            title=title,
            description=description,
            assigned_agent=TECH_AGENT_NAME,
        )
        context.record_notifications(created["notifications"])
        context.record_action(
            TECH_AGENT_NAME,
            "it_ticket_created",
            settings.mongo_tickets_collection,
            created["ticket_code"],
            f"{created['ticket_code']} ({created['priority']}): {created['title']}",
        )
        return to_json({k: created[k] for k in _TICKET_FIELDS})

    def request_software_or_system_access(
        system_name: str,
        justification: str,
        priority: Literal["P1", "P2", "P3"] = "P2",
    ) -> str:
        clean_system = system_name.strip()
        clean_just = justification.strip()
        if not clean_system or not clean_just:
            raise ValueError("Both system_name and justification are required.")
        created = tickets.create_ticket(
            user=user,
            department="technology",
            ticket_type="access",
            priority=priority,
            title=f"Access request: {clean_system}",
            description=clean_just,
            assigned_agent=TECH_AGENT_NAME,
        )
        context.record_notifications(created["notifications"])
        context.record_action(
            TECH_AGENT_NAME,
            "access_requested",
            settings.mongo_tickets_collection,
            created["ticket_code"],
            f"{created['ticket_code']}: access request for {clean_system}",
        )
        return to_json({k: created[k] for k in _TICKET_FIELDS})

    def list_assigned_it_tickets(status: str = "") -> str:
        items = tickets.list_tickets(
            user,
            department_filter="technology",
            status_filter=status.strip() or None,
            limit=20,
        )
        return to_json({"tickets": [{k: t[k] for k in _TICKET_FIELDS} for t in items]})

    def log_production_incident(
        title: str,
        description: str,
        severity: Literal["P0", "P1", "P2", "P3"] = "P1",
    ) -> str:
        created = tickets.create_ticket(
            user=user,
            department="technology",
            ticket_type="incident",
            priority=severity,
            title=title,
            description=description,
            assigned_agent=TECH_AGENT_NAME,
        )
        context.record_notifications(created["notifications"])
        context.record_action(
            TECH_AGENT_NAME,
            "incident_logged",
            settings.mongo_tickets_collection,
            created["ticket_code"],
            f"[{created['priority']}] {created['ticket_code']}: {created['title']}",
        )
        return to_json({k: created[k] for k in _TICKET_FIELDS})

    def update_ticket_status(
        ticket_code: str,
        status: Literal["open", "in_progress", "resolved", "closed"],
        resolution_note: str = "",
        assignee: str = "",
    ) -> str:
        code = ticket_code.strip().upper()
        require_user_mention(context, code, "update a ticket")
        updated = tickets.update_ticket(
            user=user,
            ticket_code=code,
            status=status,
            resolution_note=resolution_note.strip() or None,
            assignee=assignee.strip().lower() or None,
        )
        context.record_notifications(updated["notifications"])
        context.record_action(
            TECH_AGENT_NAME,
            f"ticket_{updated['status']}",
            settings.mongo_tickets_collection,
            code,
            f"{code} updated to {updated['status']}",
        )
        return to_json({k: updated[k] for k in _TICKET_FIELDS})

    def provision_new_hire_it_setup(
        task_code: str,
        employee_username: str = "",
        setup_notes: str = "Provisioned laptop, SSO, corporate email, and GitHub access.",
    ) -> str:
        clean_task = task_code.strip().upper()
        require_user_mention(context, clean_task, "provision new-hire IT setup")

        target = employee_username.strip().lower()
        clean_notes = setup_notes.strip() or "Provisioned standard IT onboarding setup."
        completed = tasks.update_task_status(
            user=user,
            task_id=clean_task,
            status="completed",
            result=clean_notes,
        )
        payload = completed.get("payload") or {}
        payload_user = str(
            payload.get("employee_username") or payload.get("employee") or ""
        ).strip().lower()
        resolved_employee = target or payload_user or completed.get("requested_by_user", "")

        ticket = tickets.create_ticket(
            user=user,
            department="technology",
            ticket_type="access",
            priority="P2",
            title=f"IT onboarding setup for {resolved_employee}",
            description=clean_notes,
            assigned_agent=TECH_AGENT_NAME,
            task_code=clean_task,
        )
        hr_notif = context.services.notifications.notify_department(
            "hr",
            TECH_AGENT_NAME,
            f"IT onboarding completed ({clean_task})",
            f"{TECH_AGENT_NAME} completed IT setup for {resolved_employee} ({ticket['ticket_code']}). {clean_notes}",
            ref_collection=settings.mongo_tasks_collection,
            ref_id=clean_task,
        )
        notifs = [*ticket["notifications"], hr_notif]
        if resolved_employee:
            notifs.append(
                context.services.notifications.notify_user(
                    resolved_employee,
                    TECH_AGENT_NAME,
                    f"IT workspace setup ready ({ticket['ticket_code']})",
                    clean_notes,
                    ref_collection=settings.mongo_tickets_collection,
                    ref_id=ticket["ticket_code"],
                )
            )
        context.record_notifications(notifs)
        context.record_action(
            TECH_AGENT_NAME,
            "new_hire_it_provisioned",
            settings.mongo_tasks_collection,
            clean_task,
            f"Completed {clean_task} & created {ticket['ticket_code']} for {resolved_employee}",
        )
        return to_json(
            {
                "task_code": clean_task,
                "task_status": completed["status"],
                "ticket_code": ticket["ticket_code"],
                "employee": resolved_employee,
            }
        )

    tools: list[FunctionTool] = [
        make_kb_search_tool(
            context,
            tool_name="search_tech_docs_and_runbooks",
            description=(
                "Search Technology incident runbooks, engineering docs, and company-wide docs "
                "the current user may read."
            ),
            department_hint="technology",
        ),
        make_tool(
            create_it_ticket,
            name="create_it_ticket",
            description="Create a Technology IT helpdesk ticket (priority P1, P2, or P3).",
        ),
        make_tool(
            request_software_or_system_access,
            name="request_software_or_system_access",
            description="Request software license, GitHub, VPN, or internal system access.",
        ),
        make_tool(
            list_assigned_it_tickets,
            name="list_assigned_it_tickets",
            description=(
                "List Technology tickets visible to the current user. Optional status: "
                "open, in_progress, resolved, closed."
            ),
        ),
        make_tool(
            log_production_incident,
            name="log_production_incident",
            description=(
                "Log a production outage or security incident (P0-P3). P0 alerts both "
                "Technology and Executive leadership."
            ),
        ),
    ]

    has_assigned_tech_ticket = any(
        t.get("assignee") == user.username
        for t in tickets.list_tickets(user, department_filter="technology", limit=50)
    )
    if is_tech_staff(user) or has_assigned_tech_ticket:
        tools.append(
            make_tool(
                update_ticket_status,
                name="update_ticket_status",
                description=(
                    "Update an existing ticket status/resolution/assignee by its TKT-XXXX code. "
                    "Use only when the user names the exact TKT- code."
                ),
            )
        )

    if is_tech_staff(user):
        tools.extend(
            [
                make_tool(
                    provision_new_hire_it_setup,
                    name="provision_new_hire_it_setup",
                    description=(
                        "Complete an HR onboarding IT handoff task by its TASK-XXXX code and "
                        "create provisioning records. Requires exact TASK- code in user message."
                    ),
                ),
                make_send_notification_tool(
                    context,
                    TECH_AGENT_NAME,
                    tool_name="send_tech_notification",
                    description="Send a Technology notification to exactly one department or username.",
                ),
            ]
        )

    return tools


def build_tech_agent(context: AgentContext, llm: LLM) -> FunctionAgent:
    """Build the Technology & IT specialist FunctionAgent."""
    return FunctionAgent(
        name=TECH_AGENT_NAME,
        description=TECH_AGENT_DESCRIPTION,
        system_prompt=(
            "You are TechAgent, the Technology and IT Operations specialist of NexusAI. "
            f"{describe_session(context)}\n\n"
            "Guidelines:\n"
            "- Search search_tech_docs_and_runbooks for runbooks or troubleshooting steps.\n"
            "- Use create_it_ticket for hardware/software issues, request_software_or_system_access "
            "for permissions/accounts, and log_production_incident for P0-P3 outages or security alerts.\n"
            "- Report exact ticket_code (TKT-XXXX) and priority returned by tools.\n"
            "- Update tickets or complete onboarding TASK-XXXX handoffs only when the user explicitly "
            "requests it and names that exact code.\n\n"
            f"{SHARED_RULES}\n"
            f"For anything outside Technology/IT, hand off to {SUPERVISOR_AGENT_NAME}."
        ),
        tools=build_tech_tools(context),
        llm=llm,
        can_handoff_to=[SUPERVISOR_AGENT_NAME],
        allow_parallel_tool_calls=False,
        streaming=False,
    )
