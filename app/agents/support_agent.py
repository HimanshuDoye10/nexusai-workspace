"""SupportAgent: customer support tickets, KB search, Tech/Finance escalations, Sales alerts."""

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
from app.agents.finance_agent import FINANCE_AGENT_NAME
from app.agents.tech_agent import TECH_AGENT_NAME
from app.core.security import AuthenticatedUser, is_admin_role
from app.services.ticket_service import TicketService

SUPPORT_AGENT_NAME = "SupportAgent"
SALES_AGENT_NAME = "SalesAgent"

SUPPORT_AGENT_DESCRIPTION = (
    "Handles customer support tickets, troubleshooting knowledge search, bug escalations "
    "to TechAgent, billing/refund escalations to FinanceAgent, and Sales churn/expansion alerts."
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


def is_support_staff(user: AuthenticatedUser) -> bool:
    """CEO/CTO or Support Manager: full Customer Support ticket management authority."""
    return is_admin_role(user.role) or (
        user.role == "manager" and user.department.strip().lower() == "support"
    )


def _require_tickets(context: AgentContext) -> TicketService:
    if context.services.tickets is None:
        raise RuntimeError("TicketService is not configured.")
    return context.services.tickets


def build_support_tools(context: AgentContext) -> list[FunctionTool]:
    """Return Customer Support tools permitted for the signed-in user."""
    tickets = _require_tickets(context)
    tasks = context.services.tasks
    notifications = context.services.notifications
    settings = context.services.settings
    user = context.user

    def create_customer_ticket(
        title: str,
        description: str,
        priority: Literal["P0", "P1", "P2", "P3"] = "P2",
    ) -> str:
        created = tickets.create_ticket(
            user=user,
            department="support",
            ticket_type="customer_support",
            priority=priority,
            title=title,
            description=description,
            assigned_agent=SUPPORT_AGENT_NAME,
        )
        context.record_notifications(created["notifications"])
        context.record_action(
            SUPPORT_AGENT_NAME,
            "support_ticket_created",
            settings.mongo_tickets_collection,
            created["ticket_code"],
            f"{created['ticket_code']} ({created['priority']}): {created['title']}",
        )
        return to_json({k: created[k] for k in _TICKET_FIELDS})

    def update_customer_ticket(
        ticket_code: str,
        status: Literal["open", "in_progress", "resolved", "closed"],
        resolution_note: str = "",
        assignee: str = "",
    ) -> str:
        code = ticket_code.strip().upper()
        require_user_mention(context, code, "update a customer support ticket")
        updated = tickets.update_ticket(
            user=user,
            ticket_code=code,
            status=status,
            resolution_note=resolution_note.strip() or None,
            assignee=assignee.strip().lower() or None,
        )
        context.record_notifications(updated["notifications"])
        context.record_action(
            SUPPORT_AGENT_NAME,
            f"support_ticket_{updated['status']}",
            settings.mongo_tickets_collection,
            code,
            f"{code} updated to {updated['status']}",
        )
        return to_json({k: updated[k] for k in _TICKET_FIELDS})

    def list_support_tickets(status: str = "") -> str:
        items = tickets.list_tickets(
            user,
            department_filter="support",
            status_filter=status.strip() or None,
            limit=20,
        )
        return to_json({"tickets": [{k: t[k] for k in _TICKET_FIELDS} for t in items]})

    def escalate_bug_to_tech(
        title: str,
        description: str,
        priority: Literal["P0", "P1", "P2", "P3"] = "P1",
        parent_ticket_code: str = "",
    ) -> str:
        clean_title = title.strip()
        clean_desc = description.strip()
        if len(clean_title) < 3 or not clean_desc:
            raise ValueError("Both bug title (min 3 chars) and description are required.")

        clean_parent = parent_ticket_code.strip().upper()
        if clean_parent:
            tickets.get_ticket(user, clean_parent)

        task = tasks.create_task(
            from_agent=SUPPORT_AGENT_NAME,
            to_agent=TECH_AGENT_NAME,
            requested_by_user=user.username,
            department="technology",
            title=f"Bug escalation: {clean_title}",
            payload={
                "parent_ticket_code": clean_parent or None,
                "priority": priority,
                "description": clean_desc,
            },
        )
        tech_ticket = tickets.create_ticket(
            user=user,
            department="technology",
            ticket_type="incident" if priority in ("P0", "P1") else "it",
            priority=priority,
            title=clean_title,
            description=clean_desc,
            assigned_agent=TECH_AGENT_NAME,
            linked_ticket_id=clean_parent or None,
            task_code=task["task_code"],
        )
        if clean_parent:
            tickets.link_tickets(clean_parent, tech_ticket["ticket_code"])

        context.record_notifications(tech_ticket["notifications"])
        context.record_action(
            SUPPORT_AGENT_NAME,
            "bug_escalated_to_tech",
            settings.mongo_tickets_collection,
            tech_ticket["ticket_code"],
            f"Escalated {clean_parent or 'bug'} -> {tech_ticket['ticket_code']} ({task['task_code']})",
        )
        return to_json(
            {
                "tech_ticket_code": tech_ticket["ticket_code"],
                "task_code": task["task_code"],
                "linked_ticket_id": clean_parent or None,
                "assigned_to": TECH_AGENT_NAME,
                "priority": tech_ticket["priority"],
            }
        )

    def escalate_refund_to_finance(
        customer_name: str,
        amount: float,
        reason: str,
        ticket_code: str = "",
        currency: str = "USD",
    ) -> str:
        clean_customer = customer_name.strip()
        clean_reason = reason.strip()
        if not clean_customer or not clean_reason:
            raise ValueError("Both customer_name and reason are required to escalate a refund.")
        if float(amount) <= 0:
            raise ValueError("Refund amount must be positive.")

        clean_ticket = ticket_code.strip().upper()
        if clean_ticket:
            tickets.get_ticket(user, clean_ticket)

        clean_curr = currency.strip().upper() or "USD"
        clean_amount = round(float(amount), 2)
        task = tasks.create_task(
            from_agent=SUPPORT_AGENT_NAME,
            to_agent=FINANCE_AGENT_NAME,
            requested_by_user=user.username,
            department="finance",
            title=f"Customer refund review: {clean_customer} ({clean_amount:.2f} {clean_curr})",
            payload={
                "customer_name": clean_customer,
                "amount": clean_amount,
                "currency": clean_curr,
                "ticket_code": clean_ticket or None,
                "reason": clean_reason,
            },
        )
        notif = notifications.notify_department(
            "finance",
            SUPPORT_AGENT_NAME,
            f"Refund escalation ({task['task_code']})",
            f"{user.username} escalated a refund review for {clean_customer} "
            f"({clean_amount:.2f} {clean_curr}, ticket: {clean_ticket or 'N/A'}): {clean_reason}",
            ref_collection=settings.mongo_tasks_collection,
            ref_id=task["task_code"],
        )
        context.record_notifications([notif])
        context.record_action(
            SUPPORT_AGENT_NAME,
            "refund_escalated_to_finance",
            settings.mongo_tasks_collection,
            task["task_code"],
            f"{task['task_code']}: refund escalation for {clean_customer} ({clean_amount:.2f} {clean_curr})",
        )
        return to_json(
            {
                "task_code": task["task_code"],
                "assigned_to": FINANCE_AGENT_NAME,
                "customer": clean_customer,
                "amount": clean_amount,
                "currency": clean_curr,
                "ticket_code": clean_ticket or None,
            }
        )

    def notify_sales_of_expansion_or_churn(
        customer_name: str,
        signal_type: Literal["expansion", "churn_risk"],
        summary: str,
        ticket_code: str = "",
    ) -> str:
        clean_customer = customer_name.strip()
        clean_summary = summary.strip()
        if not clean_customer or not clean_summary:
            raise ValueError("Both customer_name and summary are required.")

        clean_ticket = ticket_code.strip().upper()
        task = tasks.create_task(
            from_agent=SUPPORT_AGENT_NAME,
            to_agent=SALES_AGENT_NAME,
            requested_by_user=user.username,
            department="sales",
            title=f"Account {signal_type.replace('_', ' ')}: {clean_customer}",
            payload={
                "customer_name": clean_customer,
                "signal_type": signal_type,
                "ticket_code": clean_ticket or None,
                "summary": clean_summary,
            },
        )
        notif = notifications.notify_department(
            "sales",
            SUPPORT_AGENT_NAME,
            f"Sales alert ({signal_type}): {clean_customer}",
            f"{user.username} flagged {signal_type} for {clean_customer} "
            f"({task['task_code']}): {clean_summary}",
            ref_collection=settings.mongo_tasks_collection,
            ref_id=task["task_code"],
        )
        context.record_notifications([notif])
        context.record_action(
            SUPPORT_AGENT_NAME,
            f"sales_{signal_type}_notified",
            settings.mongo_tasks_collection,
            task["task_code"],
            f"{task['task_code']}: notified Sales of {signal_type} for {clean_customer}",
        )
        return to_json(
            {
                "task_code": task["task_code"],
                "assigned_to": SALES_AGENT_NAME,
                "signal_type": signal_type,
            }
        )

    tools: list[FunctionTool] = [
        make_kb_search_tool(
            context,
            tool_name="search_support_kb",
            description=(
                "Search Customer Support troubleshooting guides, SLAs, refund escalation rules, "
                "and company-wide docs the user may read."
            ),
            department_hint="support",
        ),
        make_tool(
            create_customer_ticket,
            name="create_customer_ticket",
            description="Create a Customer Support ticket (TKT-XXXX) in priority P0-P3.",
        ),
        make_tool(
            list_support_tickets,
            name="list_support_tickets",
            description="List Support tickets visible to the current user. Optional status filter.",
        ),
        make_tool(
            escalate_bug_to_tech,
            name="escalate_bug_to_tech",
            description=(
                "Escalate a technical crash or product bug to Technology by creating a linked "
                "Tech ticket and TASK-XXXX for TechAgent."
            ),
        ),
        make_tool(
            escalate_refund_to_finance,
            name="escalate_refund_to_finance",
            description=(
                "Escalate a billing dispute or SLA refund request to Finance by creating a "
                "TASK-XXXX handoff for FinanceAgent."
            ),
        ),
    ]

    has_assigned_support_ticket = any(
        t.get("assignee") == user.username
        for t in tickets.list_tickets(user, department_filter="support", limit=50)
    )
    if is_support_staff(user) or has_assigned_support_ticket:
        tools.append(
            make_tool(
                update_customer_ticket,
                name="update_customer_ticket",
                description=(
                    "Update a customer support ticket status/resolution/assignee by its TKT-XXXX code. "
                    "Use only when the user names the exact TKT- code."
                ),
            )
        )

    if is_support_staff(user) or user.department.strip().lower() == "support":
        tools.append(
            make_tool(
                notify_sales_of_expansion_or_churn,
                name="notify_sales_of_expansion_or_churn",
                description="Alert Sales via TASK-XXXX and notification about customer expansion or churn risk.",
            )
        )

    if is_support_staff(user):
        tools.append(
            make_send_notification_tool(
                context,
                SUPPORT_AGENT_NAME,
                tool_name="send_support_notification",
                description="Send a Support notification to exactly one department or username.",
            )
        )

    return tools


def build_support_agent(context: AgentContext, llm: LLM) -> FunctionAgent:
    """Build the Customer Support specialist FunctionAgent."""
    return FunctionAgent(
        name=SUPPORT_AGENT_NAME,
        description=SUPPORT_AGENT_DESCRIPTION,
        system_prompt=(
            "You are SupportAgent, the Customer Support specialist of NexusAI. "
            f"{describe_session(context)}\n\n"
            "Guidelines:\n"
            "- Search search_support_kb for troubleshooting steps and SLA/refund rules.\n"
            "- Use create_customer_ticket for new customer issues, escalate_bug_to_tech when a "
            "technical defect requires TechAgent, and escalate_refund_to_finance for refund reviews.\n"
            "- When linking escalations, pass the parent customer ticket TKT-XXXX code into "
            "escalate_bug_to_tech / escalate_refund_to_finance, and hand off to TechAgent or "
            "FinanceAgent if immediate follow-up is needed.\n"
            "- Update an existing ticket only when the user names its TKT-XXXX code.\n\n"
            f"{SHARED_RULES}\n"
            f"For issues outside Support, hand off to {SUPERVISOR_AGENT_NAME}, {TECH_AGENT_NAME}, "
            f"or {FINANCE_AGENT_NAME}."
        ),
        tools=build_support_tools(context),
        llm=llm,
        can_handoff_to=[SUPERVISOR_AGENT_NAME, TECH_AGENT_NAME, FINANCE_AGENT_NAME],
        allow_parallel_tool_calls=False,
        streaming=False,
    )
