"""HRAgent: leave, profiles, HR tickets and new-hire handoffs."""

from datetime import date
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
from app.core.security import is_admin_role
from app.services.hr_service import HR_AGENT_NAME

TECH_AGENT_NAME = "TechAgent"

HR_AGENT_DESCRIPTION = (
    "Handles leave requests, leave balances and approvals, HR policy questions, "
    "employee profiles, HR grievances, and new-hire IT onboarding."
)

_REQUEST_FIELDS = (
    "request_code", "username", "leave_type", "start_date", "end_date", "days",
    "reason", "status", "reviewed_by",
)


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError(f"Dates must be in YYYY-MM-DD format, got '{value}'.") from exc


def build_hr_tools(context: AgentContext) -> list[FunctionTool]:
    """Return the HR tools this user is allowed to use."""
    hr = context.services.hr
    settings = context.services.settings
    user = context.user

    def get_my_leave_balance() -> str:
        return to_json(hr.get_balance(user.username))

    def submit_leave_request(
        leave_type: Literal["casual", "sick", "earned"],
        start_date: str,
        end_date: str,
        reason: str,
    ) -> str:
        request = hr.submit_leave(
            user, leave_type, _parse_date(start_date), _parse_date(end_date), reason
        )
        context.record_notifications(request["notifications"])
        context.record_action(
            HR_AGENT_NAME,
            "leave_request_submitted",
            settings.mongo_leave_requests_collection,
            request["request_code"],
            f"{request['request_code']}: {request['days']} day(s) of {request['leave_type']} "
            f"leave, {request['start_date']} to {request['end_date']}, pending approval",
        )
        return to_json({k: request[k] for k in (*_REQUEST_FIELDS, "manager_id")})

    def list_leave_requests(status: str = "") -> str:
        requests = hr.list_leave_requests(user, status_filter=status.strip() or None, limit=20)
        return to_json({"requests": [{k: r[k] for k in _REQUEST_FIELDS} for r in requests]})

    def approve_or_reject_leave(
        request_code: str, decision: Literal["approve", "reject"], comment: str = ""
    ) -> str:
        code = request_code.strip().upper()
        require_user_mention(context, code, "decide a leave request")
        request = hr.decide_leave(user, code, decision, comment)
        context.record_notifications(request["notifications"])
        context.record_action(
            HR_AGENT_NAME,
            f"leave_request_{request['status']}",
            settings.mongo_leave_requests_collection,
            code,
            f"{code} for {request['username']} {request['status']}",
        )
        return to_json({k: request[k] for k in _REQUEST_FIELDS})

    def get_employee_profile(username: str = "") -> str:
        return to_json(hr.get_employee_profile(user, username.strip() or user.username))

    def log_hr_grievance_or_ticket(
        subject: str, description: str, category: Literal["grievance", "query"] = "grievance"
    ) -> str:
        if not subject.strip() or not description.strip():
            raise ValueError("Both a subject and a description are required.")
        task = context.services.tasks.create_task(
            from_agent=HR_AGENT_NAME,
            to_agent=HR_AGENT_NAME,
            requested_by_user=user.username,
            department="hr",
            title=subject,
            payload={"type": "hr_ticket", "category": category, "description": description},
        )
        # The description stays on the task; the notification only points at it.
        sent = context.services.notifications.notify_department(
            "hr",
            HR_AGENT_NAME,
            f"New HR {category} {task['task_code']}",
            f"{user.username} opened {task['task_code']}: {task['title']}",
            ref_collection=settings.mongo_tasks_collection,
            ref_id=task["task_code"],
        )
        context.record_notifications([sent])
        context.record_action(
            HR_AGENT_NAME,
            "hr_ticket_logged",
            settings.mongo_tasks_collection,
            task["task_code"],
            f"HR {category} {task['task_code']} logged",
        )
        return to_json({"task_code": task["task_code"], "status": task["status"]})

    def trigger_new_hire_it_onboarding(employee_username: str, notes: str = "") -> str:
        if not hr.is_hr_staff(user):
            raise PermissionError("Only the HR Manager or an Admin can start IT onboarding.")
        employee = hr.get_employee_profile(user, employee_username)
        if employee["status"] != "active":
            raise ValueError(f"'{employee['username']}' is not an active employee.")
        task = context.services.tasks.create_task(
            from_agent=HR_AGENT_NAME,
            to_agent=TECH_AGENT_NAME,
            requested_by_user=user.username,
            department="technology",
            title=f"IT onboarding for {employee['username']}",
            payload={
                "type": "new_hire_it_onboarding",
                "employee_username": employee["username"],
                "employee_department": employee["department"],
                "notes": notes,
            },
        )
        sent = context.services.notifications.notify_department(
            "technology",
            HR_AGENT_NAME,
            f"IT onboarding requested ({task['task_code']})",
            f"Please set up accounts and equipment for {employee['username']}.",
            ref_collection=settings.mongo_tasks_collection,
            ref_id=task["task_code"],
        )
        context.record_notifications([sent])
        context.record_action(
            HR_AGENT_NAME,
            "it_onboarding_requested",
            settings.mongo_tasks_collection,
            task["task_code"],
            f"IT onboarding task for {employee['username']}",
        )
        return to_json({"task_code": task["task_code"], "assigned_to": TECH_AGENT_NAME})

    tools = [
        make_kb_search_tool(
            context,
            tool_name="search_hr_policy",
            description="Search HR and company-wide policy documents the user may read.",
            department_hint="hr",
        ),
        make_tool(
            get_my_leave_balance,
            name="get_my_leave_balance",
            description="Current user's leave balance, days reserved by pending requests, and days available.",
        ),
        make_tool(
            submit_leave_request,
            name="submit_leave_request",
            description=(
                "Submit a leave request for the current user and notify HR and their manager. "
                "Dates are YYYY-MM-DD and both are counted."
            ),
        ),
        make_tool(
            list_leave_requests,
            name="list_leave_requests",
            description=(
                "List leave requests the user may see. Optional status: pending, approved, rejected."
            ),
        ),
        make_tool(
            get_employee_profile,
            name="get_employee_profile",
            description="Employee profile. Leave username empty for the current user.",
        ),
        make_tool(
            log_hr_grievance_or_ticket,
            name="log_hr_grievance_or_ticket",
            description="Record a grievance or HR question for the HR team to follow up.",
        ),
    ]

    if is_admin_role(user.role) or user.role == "manager" or hr.has_direct_reports(user.username):
        tools.append(
            make_tool(
                approve_or_reject_leave,
                name="approve_or_reject_leave",
                description=(
                    "Approve or reject a pending leave request by its LR- code. Use only when the "
                    "user asks for this decision and names the code."
                ),
            )
        )
    if hr.is_hr_staff(user):
        tools.append(
            make_tool(
                trigger_new_hire_it_onboarding,
                name="trigger_new_hire_it_onboarding",
                description="Ask the Technology department to set up IT for a new employee.",
            )
        )
        tools.append(
            make_send_notification_tool(
                context,
                HR_AGENT_NAME,
                tool_name="send_hr_notification",
                description=(
                    "Send an HR notification to exactly one department or one username."
                ),
            )
        )
    return tools


def build_hr_agent(context: AgentContext, llm: LLM) -> FunctionAgent:
    return FunctionAgent(
        name=HR_AGENT_NAME,
        description=HR_AGENT_DESCRIPTION,
        system_prompt=(
            "You are HRAgent, the HR specialist of NexusAI. "
            f"{describe_session(context)}\n\n"
            "Leave requests:\n"
            "- Types are casual, sick and earned. Personal reasons or travel are casual unless the "
            "user says otherwise; illness is sick. Ask only if it is genuinely unclear.\n"
            "- Resolve dates given without a year to the next upcoming date (for sick days already "
            "taken, the recent past date). Days are calendar days, both ends included.\n"
            "- Check get_my_leave_balance and search_hr_policy, then submit. When dates and reason "
            "are clear, submit without asking for confirmation. If dates are missing, ask.\n"
            "- After submitting, give the request code, dates, number of days, and say it is "
            "pending approval.\n"
            "- Decide a request only when the user asks you to and names its LR- code.\n\n"
            f"{SHARED_RULES}\n"
            f"For anything outside HR, hand off to {SUPERVISOR_AGENT_NAME}."
        ),
        tools=build_hr_tools(context),
        llm=llm,
        can_handoff_to=[SUPERVISOR_AGENT_NAME],
        allow_parallel_tool_calls=False,
        streaming=False,
    )
