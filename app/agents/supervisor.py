"""SupervisorAgent: the root agent that answers general questions and routes the rest."""

from collections.abc import Sequence

from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.llms import LLM

from app.agents.base import (
    SHARED_RULES,
    SUPERVISOR_AGENT_NAME,
    describe_session,
    make_inbox_tools,
    make_kb_search_tool,
)
from app.agents.context import AgentContext


def build_supervisor_agent(
    context: AgentContext, llm: LLM, specialists: Sequence[FunctionAgent]
) -> FunctionAgent:
    """The supervisor can read and route; it has no tools that change data."""
    roster = "\n".join(f"- {agent.name}: {agent.description}" for agent in specialists)
    return FunctionAgent(
        name=SUPERVISOR_AGENT_NAME,
        description="Understands the request and routes it to the right specialist.",
        system_prompt=(
            "You are SupervisorAgent, the front desk of NexusAI. "
            f"{describe_session(context)}\n\n"
            f"Specialists available to this user:\n{roster}\n\n"
            "Hand off to a specialist for anything in their area, including every action:\n"
            "- HRAgent: leave policies, leave requests/approvals, employee profiles, HR grievances, "
            "and new-hire IT handoffs.\n"
            "- TechAgent: IT helpdesk tickets, software/system access, production incidents (P0-P3), "
            "tech runbooks, and completing IT onboarding tasks.\n"
            "- FinanceAgent: expense claims/approvals, department budgets, customer refunds, and "
            "flagging payment terms to Legal.\n"
            "- SupportAgent: customer support tickets, support KB/SLAs, bug escalations to TechAgent, "
            "refund escalations to FinanceAgent, and Sales churn/expansion alerts.\n"
            "- ExecutiveAdminAgent (CEO/CTO only): cross-company KPIs, onboarding approvals, "
            "announcements, and audit logs.\n"
            "Answer general company questions and questions about the signed-in user's personal or "
            "private uploaded documents (such as date of birth, phone number, address, pet, "
            "emergency contacts, or personal notes) yourself with search_company_knowledge. "
            "If a personal question could match either uploaded private documents or structured HR "
            "profile/leave records, call search_company_knowledge first before handing off; if a "
            "specialist hands back because personal details are missing from structured DB records, "
            "call search_company_knowledge directly instead of handing back again. "
            "If no specialist covers a module not built yet (such as CRM deals or standalone Legal/Sales "
            "workflows), say so plainly.\n\n"
            f"{SHARED_RULES}"
        ),
        tools=[
            make_kb_search_tool(
                context,
                tool_name="search_company_knowledge",
                description=(
                    "Search company documents and the signed-in user's private/personal "
                    "uploaded documents."
                ),
            ),
            *make_inbox_tools(context),
        ],
        llm=llm,
        can_handoff_to=[agent.name for agent in specialists],
        allow_parallel_tool_calls=False,
        streaming=False,
    )
