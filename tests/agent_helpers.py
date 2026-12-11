"""Test doubles for the agent layer: no Gemini calls, real MongoDB."""

from collections.abc import Sequence
from typing import Any

from llama_index.core.llms import ChatMessage, MessageRole
from llama_index.core.llms.mock import MockFunctionCallingLLM
from llama_index.core.schema import NodeWithScore, TextNode
from llama_index.core.tools import FunctionTool, ToolSelection

from app.agents.context import AgentContext, AgentServices
from app.services.audit_service import AuditService
from app.services.query_router import RoutePlan
from tests.conftest import TODAY, CompanyEnv


class FakeVectorService:
    """Records searches and ingests instead of calling Gemini and Qdrant."""

    def __init__(self) -> None:
        self.searches: list[dict[str, Any]] = []
        self.ingested: list[dict[str, Any]] = []

    async def retrieve(self, query: str, top_k: int | None = None, filters: Any = None):
        self.searches.append({"query": query, "top_k": top_k, "filters": filters})
        node = TextNode(
            text="Casual leave: 12 days per year.",
            metadata={"source": "hr_leave_policy.md", "department": "general"},
        )
        return [NodeWithScore(node=node, score=0.9)]

    async def search(self, query: str, top_k: int | None = None, filters: Any = None):
        nodes = await self.retrieve(query, top_k=top_k, filters=filters)
        return nodes, RoutePlan("hybrid", [query], "test double")

    def ingest_text(self, **kwargs: Any) -> tuple[int, int]:
        self.ingested.append(kwargs)
        return 1, 1


def build_services(company: CompanyEnv, vector: Any = None) -> AgentServices:
    return AgentServices(
        settings=company.settings,
        mongo=company.mongo,
        vector=vector or FakeVectorService(),
        auth=company.auth,
        hr=company.hr,
        notifications=company.notifications,
        tasks=company.tasks,
        audit=AuditService(company.settings, company.mongo),
        tickets=company.tickets,
        finance=company.finance,
    )


def build_context(
    company: CompanyEnv, username: str, message: str = "", vector: Any = None
) -> AgentContext:
    return AgentContext(
        user=company.users[username],
        services=build_services(company, vector),
        user_message=message,
        today=TODAY,
    )


def tool_map(tools: Sequence[FunctionTool]) -> dict[str, FunctionTool]:
    return {tool.metadata.name: tool for tool in tools}


async def call(tool: FunctionTool, **kwargs: Any) -> str:
    return (await tool.acall(**kwargs)).content


def tool_call(name: str, **kwargs: Any) -> tuple[str, dict[str, Any]]:
    return name, kwargs


class ScriptedLLM(MockFunctionCallingLLM):
    """Plays back a fixed list of steps so the real AgentWorkflow can run offline.

    A step is a (tool_name, kwargs) tuple, a final reply string, or an Exception to raise.
    """

    def __init__(self, steps: list[Any]) -> None:
        pending = list(steps)
        calls: list[dict[str, Any]] = []

        def respond(messages: Sequence[ChatMessage], **kwargs: Any) -> ChatMessage:
            system = next((m.content for m in messages if m.role == MessageRole.SYSTEM), "")
            calls.append(
                {
                    "system": system,
                    "tools": [t.metadata.name for t in kwargs.get("tools") or []],
                    "messages": [(m.role.value, m.content or "") for m in messages],
                }
            )
            step = pending.pop(0)
            if isinstance(step, Exception):
                raise step
            if isinstance(step, str):
                return ChatMessage(role=MessageRole.ASSISTANT, content=step)
            name, arguments = step
            return ChatMessage(
                role=MessageRole.ASSISTANT,
                additional_kwargs={
                    "tool_calls": [
                        ToolSelection(
                            tool_id=f"call-{len(calls)}", tool_name=name, tool_kwargs=arguments
                        )
                    ]
                },
            )

        super().__init__(response_generator=respond)
        object.__setattr__(self, "calls", calls)
