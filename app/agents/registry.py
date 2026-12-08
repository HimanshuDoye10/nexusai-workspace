"""Which agents a user gets. Add a new department agent by adding one entry here."""

from collections.abc import Callable
from dataclasses import dataclass

from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.llms import LLM

from app.agents.base import SUPERVISOR_AGENT_NAME
from app.agents.context import AgentContext
from app.agents.executive_agent import build_executive_agent
from app.agents.finance_agent import build_finance_agent
from app.agents.hr_agent import build_hr_agent
from app.agents.supervisor import build_supervisor_agent
from app.agents.support_agent import build_support_agent
from app.agents.tech_agent import TECH_AGENT_NAME, build_tech_agent
from app.core.security import AuthenticatedUser, is_admin_role
from app.services.hr_service import HR_AGENT_NAME


@dataclass(frozen=True)
class AgentSpec:
    is_available: Callable[[AuthenticatedUser], bool]
    build: Callable[[AgentContext, LLM], FunctionAgent]


SPECIALIST_AGENTS: tuple[AgentSpec, ...] = (
    AgentSpec(is_available=lambda user: True, build=build_hr_agent),
    AgentSpec(is_available=lambda user: True, build=build_tech_agent),
    AgentSpec(is_available=lambda user: True, build=build_finance_agent),
    AgentSpec(is_available=lambda user: True, build=build_support_agent),
    AgentSpec(is_available=lambda user: is_admin_role(user.role), build=build_executive_agent),
)


def build_agents(context: AgentContext, llm: LLM) -> list[FunctionAgent]:
    """Supervisor first, followed by the specialists this user may reach."""
    specialists = [
        spec.build(context, llm)
        for spec in SPECIALIST_AGENTS
        if spec.is_available(context.user)
    ]
    mounted = {SUPERVISOR_AGENT_NAME, *(agent.name for agent in specialists)}
    for agent in specialists:
        handoffs = list(agent.can_handoff_to or [])
        if agent.name == HR_AGENT_NAME and TECH_AGENT_NAME in mounted and TECH_AGENT_NAME not in handoffs:
            handoffs.append(TECH_AGENT_NAME)
        agent.can_handoff_to = [name for name in handoffs if name in mounted]
    return [build_supervisor_agent(context, llm, specialists), *specialists]
