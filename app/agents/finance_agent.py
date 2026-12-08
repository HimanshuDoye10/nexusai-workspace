"""FinanceAgent: expense claims, approvals, budgets, refunds, and Legal escalations."""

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
from app.services.finance_service import FinanceService

FINANCE_AGENT_NAME = "FinanceAgent"
LEGAL_AGENT_NAME = "LegalAgent"

FINANCE_AGENT_DESCRIPTION = (
    "Handles expense claims, expense approvals ($2,500 CEO/CTO gate), department budget checks, "
    "customer refund reviews, and flagging custom payment terms to Legal."
)

_EXPENSE_FIELDS = (
    "claim_code",
    "username",
    "department",
    "amount",
    "currency",
    "category",
    "description",
    "ticket_ref",
    "status",
    "requires_executive_approval",
    "reviewed_by",
)


def _require_finance(context: AgentContext) -> FinanceService:
    if context.services.finance is None:
        raise RuntimeError("FinanceService is not configured.")
    return context.services.finance


def build_finance_tools(context: AgentContext) -> list[FunctionTool]:
    """Return Finance tools permitted for the signed-in user."""
    finance = _require_finance(context)
    tasks = context.services.tasks
    notifications = context.services.notifications
    settings = context.services.settings
    user = context.user

    def submit_expense_claim(
        amount: float,
        category: Literal[
            "travel", "equipment", "software", "meals", "conference", "refund", "other"
        ],
        description: str,
        currency: str = "USD",
        ticket_ref: str = "",
    ) -> str:
        created = finance.submit_expense(
            user=user,
            amount=amount,
            currency=currency,
            category=category,
            description=description,
            ticket_ref=ticket_ref.strip() or None,
        )
        context.record_notifications(created["notifications"])
        context.record_action(
            FINANCE_AGENT_NAME,
            "expense_submitted",
            settings.mongo_expenses_collection,
            created["claim_code"],
            f"{created['claim_code']}: {created['amount']:.2f} {created['currency']} ({created['category']})",
        )
        return to_json({k: created[k] for k in _EXPENSE_FIELDS})

    def list_expense_claims(status: str = "") -> str:
        claims = finance.list_expenses(
            user,
            status_filter=status.strip() or None,
            limit=20,
        )
        return to_json({"expenses": [{k: c[k] for k in _EXPENSE_FIELDS} for c in claims]})

    def approve_or_reject_expense(
        claim_code: str,
        decision: Literal["approve", "reject"],
        comment: str = "",
    ) -> str:
        code = claim_code.strip().upper()
        require_user_mention(context, code, "decide an expense claim")
        decided = finance.decide_expense(user, code, decision, comment)
        context.record_notifications(decided["notifications"])
        context.record_action(
            FINANCE_AGENT_NAME,
            f"expense_{decided['status']}",
            settings.mongo_expenses_collection,
            code,
            f"{code} for {decided['username']} {decided['status']}",
        )
        return to_json({k: decided[k] for k in _EXPENSE_FIELDS})

    def check_department_budget(department: str = "") -> str:
        return to_json(finance.get_department_budget(user, department=department))

    def process_customer_refund_request(
        customer_name: str,
        amount: float,
        reason: str,
        ticket_code: str = "",
        task_code: str = "",
        currency: str = "USD",
    ) -> str:
        if not FinanceService.is_finance_staff(user):
            raise PermissionError(
                "Only the Finance Manager or an Admin (CEO/CTO) can process customer refund requests."
            )
        clean_customer = customer_name.strip()
        clean_reason = reason.strip()
        if not clean_customer or not clean_reason:
            raise ValueError("Both customer_name and reason are required to process a refund.")

        clean_ticket = ticket_code.strip().upper() or None
        claim = finance.submit_expense(
            user=user,
            amount=amount,
            currency=currency,
            category="refund",
            description=f"Customer refund ({clean_customer}): {clean_reason}",
            ticket_ref=clean_ticket,
            department="support",
        )
        notifs = [*claim["notifications"]]

        clean_task = task_code.strip().upper()
        if clean_task:
            updated_task = tasks.update_task_status(
                user=user,
                task_id=clean_task,
                status="in_progress",
                result=(
                    f"Refund claim {claim['claim_code']} ({claim['amount']:.2f} "
                    f"{claim['currency']}) queued for {clean_customer}."
                ),
            )
            task_note = f" (linked {updated_task['task_code']})"
        else:
            task_note = ""

        support_notif = notifications.notify_department(
            "support",
            FINANCE_AGENT_NAME,
            f"Refund review logged ({claim['claim_code']})",
            f"{user.username} logged refund claim {claim['claim_code']} for {clean_customer} "
            f"({claim['amount']:.2f} {claim['currency']}){task_note}.",
            ref_collection=settings.mongo_expenses_collection,
            ref_id=claim["claim_code"],
        )
        notifs.append(support_notif)
        context.record_notifications(notifs)
        context.record_action(
            FINANCE_AGENT_NAME,
            "customer_refund_logged",
            settings.mongo_expenses_collection,
            claim["claim_code"],
            f"{claim['claim_code']}: customer refund for {clean_customer} ({claim['amount']:.2f} {claim['currency']})",
        )
        return to_json(
            {
                **{k: claim[k] for k in _EXPENSE_FIELDS},
                "customer": clean_customer,
                "task_code": clean_task or None,
            }
        )

    def flag_payment_terms_to_legal(
        account_or_deal: str,
        terms_summary: str,
        contract_value_usd: float = 0.0,
    ) -> str:
        if not (FinanceService.is_finance_staff(user) or user.role == "manager"):
            raise PermissionError("Only managers, Finance staff, or Admins can escalate terms to Legal.")
        clean_account = account_or_deal.strip()
        clean_terms = terms_summary.strip()
        if not clean_account or not clean_terms:
            raise ValueError("Both account_or_deal and terms_summary are required.")

        task = tasks.create_task(
            from_agent=FINANCE_AGENT_NAME,
            to_agent=LEGAL_AGENT_NAME,
            requested_by_user=user.username,
            department="legal",
            title=f"Review payment terms for {clean_account}",
            payload={
                "account_or_deal": clean_account,
                "terms_summary": clean_terms,
                "contract_value_usd": round(float(contract_value_usd), 2),
            },
        )
        notif = notifications.notify_department(
            "legal",
            FINANCE_AGENT_NAME,
            f"Payment terms review requested ({task['task_code']})",
            f"{user.username} flagged non-standard payment terms for '{clean_account}': {clean_terms}",
            ref_collection=settings.mongo_tasks_collection,
            ref_id=task["task_code"],
        )
        context.record_notifications([notif])
        context.record_action(
            FINANCE_AGENT_NAME,
            "payment_terms_flagged_to_legal",
            settings.mongo_tasks_collection,
            task["task_code"],
            f"{task['task_code']}: flagged payment terms for {clean_account} to Legal",
        )
        return to_json(
            {
                "task_code": task["task_code"],
                "assigned_to": LEGAL_AGENT_NAME,
                "status": task["status"],
            }
        )

    tools: list[FunctionTool] = [
        make_kb_search_tool(
            context,
            tool_name="search_finance_policies",
            description=(
                "Search Finance expense reimbursement, budget, and company policy documents "
                "the user may read."
            ),
            department_hint="finance",
        ),
        make_tool(
            submit_expense_claim,
            name="submit_expense_claim",
            description=(
                "Submit an expense claim for reimbursement and notify Finance. "
                "Claims over $2,500 require CEO or CTO approval."
            ),
        ),
        make_tool(
            list_expense_claims,
            name="list_expense_claims",
            description="List expense claims visible to the current user. Optional status: pending, approved, rejected.",
        ),
    ]

    if FinanceService.is_finance_staff(user) or user.role == "manager":
        tools.extend(
            [
                make_tool(
                    check_department_budget,
                    name="check_department_budget",
                    description="Inspect allocated budget, approved spend, pending exposure, and remaining funds.",
                ),
                make_tool(
                    flag_payment_terms_to_legal,
                    name="flag_payment_terms_to_legal",
                    description="Create a cross-agent LegalAgent task to review custom payment terms or Net-60 clauses.",
                ),
            ]
        )

    if FinanceService.is_finance_staff(user):
        tools.extend(
            [
                make_tool(
                    approve_or_reject_expense,
                    name="approve_or_reject_expense",
                    description=(
                        "Approve or reject a pending EXP-XXXX claim. Claims over $2,500 require CEO/CTO. "
                        "Use only when the user names the exact EXP- code."
                    ),
                ),
                make_tool(
                    process_customer_refund_request,
                    name="process_customer_refund_request",
                    description=(
                        "Process/log a customer refund claim and optionally advance a SupportAgent handoff TASK-XXXX."
                    ),
                ),
                make_send_notification_tool(
                    context,
                    FINANCE_AGENT_NAME,
                    tool_name="send_finance_notification",
                    description="Send a Finance notification to exactly one department or username.",
                ),
            ]
        )

    return tools


def build_finance_agent(context: AgentContext, llm: LLM) -> FunctionAgent:
    """Build the Finance & Expenses specialist FunctionAgent."""
    return FunctionAgent(
        name=FINANCE_AGENT_NAME,
        description=FINANCE_AGENT_DESCRIPTION,
        system_prompt=(
            "You are FinanceAgent, the Finance and Expense Governance specialist of NexusAI. "
            f"{describe_session(context)}\n\n"
            "Guidelines:\n"
            "- Use search_finance_policies for reimbursement rules and approval thresholds.\n"
            "- Claims up to $2,500 may be decided by Finance Manager or CEO/CTO; claims over $2,500 "
            "require CEO or CTO approval. Self-approval is never allowed.\n"
            "- Report exact claim_code (EXP-XXXX) and amounts returned by tools.\n"
            "- Decide EXP-XXXX claims only when the user explicitly requests it and names the code.\n\n"
            f"{SHARED_RULES}\n"
            f"For anything outside Finance, hand off to {SUPERVISOR_AGENT_NAME}."
        ),
        tools=build_finance_tools(context),
        llm=llm,
        can_handoff_to=[SUPERVISOR_AGENT_NAME],
        allow_parallel_tool_calls=False,
        streaming=False,
    )
