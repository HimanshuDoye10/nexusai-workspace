"""Which agents a user gets. Add a new department agent by adding one entry here."""

from collections.abc import Callable
from dataclasses import dataclass

from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.llms import LLM

from app.agents.base import SUPERVISOR_AGENT_NAME
from app.agents.context import AgentContext
from app.agents.executive_agent import build_executive_agent
from app.agents.hr_agent import build_hr_agent
from app.agents.supervisor import build_supervisor_agent
from app.core.security import AuthenticatedUser, is_admin_role


@dataclass(frozen=True)
class AgentSpec:
    is_available: Callable[[AuthenticatedUser], bool]
    build: Callable[[AgentContext, LLM], FunctionAgent]


SPECIALIST_AGENTS: tuple[AgentSpec, ...] = (
    AgentSpec(is_available=lambda user: True, build=build_hr_agent),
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
        agent.can_handoff_to = [name for name in agent.can_handoff_to or [] if name in mounted]
    return [build_supervisor_agent(context, llm, specialists), *specialists]
