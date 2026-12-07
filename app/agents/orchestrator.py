"""ChatService: runs one user message through a freshly built, permission-scoped workflow."""

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from llama_index.core.agent.workflow import AgentOutput, AgentWorkflow, BaseWorkflowAgent
from llama_index.core.llms import LLM, ChatMessage
from pymongo.errors import PyMongoError

from app.agents.base import SUPERVISOR_AGENT_NAME
from app.agents.context import AgentContext, AgentServices
from app.agents.registry import build_agents
from app.core.config import Settings
from app.core.security import AuthenticatedUser

logger = logging.getLogger(__name__)


class AgentExecutionError(RuntimeError):
    """The agents could not answer and nothing was recorded as changed."""


@dataclass
class ChatResult:
    reply: str
    agents_involved: list[str] = field(default_factory=list)
    actions_executed: list[dict[str, Any]] = field(default_factory=list)
    notifications_created: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)


class ChatService:
    def __init__(
        self,
        settings: Settings,
        llm_provider: Callable[[], LLM],
        services: AgentServices,
        today_provider: Callable[[], date] = date.today,
    ) -> None:
        self._settings = settings
        self._llm_provider = llm_provider
        self._services = services
        self._today = today_provider

    async def chat(
        self,
        user: AuthenticatedUser,
        message: str,
        history: Sequence[tuple[str, str]] | None = None,
    ) -> ChatResult:
        """Answer one message. `history` is (role, content) pairs, oldest first."""
        llm = await self._load_llm()
        context = AgentContext(
            user=user,
            services=self._services,
            user_message=message,
            today=self._today(),
        )
        # Building tools reads the database, so keep it off the event loop.
        agents: list[BaseWorkflowAgent] = [
            *await asyncio.to_thread(build_agents, context, llm)
        ]
        involved: list[str] = []
        error: str | None = None
        reply = ""
        try:
            workflow = AgentWorkflow(
                agents=agents,
                root_agent=SUPERVISOR_AGENT_NAME,
                timeout=self._settings.agent_timeout_seconds,
            )
            handler = workflow.run(
                user_msg=message,
                chat_history=[ChatMessage(role=r, content=c) for r, c in history or []],
                max_iterations=self._settings.agent_max_iterations,
            )
            async for event in handler.stream_events():
                if isinstance(event, AgentOutput) and event.current_agent_name not in involved:
                    involved.append(event.current_agent_name)
            output = await handler
            reply = (output.response.content or "").strip()
        except Exception as exc:  # noqa: BLE001 - the model or workflow failed
            logger.exception("Agent run failed for user '%s'", user.username)
            error = f"{type(exc).__name__}: {exc}"
            if not context.actions:
                await self._audit(context, message, "", involved, error)
                raise AgentExecutionError(
                    "The assistant could not complete this request. Please try again."
                ) from exc
            # Something already changed: say so, or the user may repeat it.
            reply = "These actions were completed, but I could not finish my reply:\n" + "\n".join(
                f"- {action['summary']}" for action in context.actions
            )

        if not reply:
            reply = (
                "\n".join(action["summary"] for action in context.actions)
                or "I could not produce an answer. Please rephrase your request."
            )
        await self._audit(context, message, reply, involved, error)
        return ChatResult(
            reply=reply,
            agents_involved=involved,
            actions_executed=context.actions,
            notifications_created=context.notifications,
            sources=context.sources,
        )

    async def _load_llm(self) -> LLM:
        """Creating the model client can call the provider, so do it off the event loop."""
        try:
            return await asyncio.to_thread(self._llm_provider)
        except (ValueError, PyMongoError):
            raise  # configuration problems keep their own status codes
        except Exception as exc:
            logger.exception("Could not create the language model client")
            raise AgentExecutionError(
                "The assistant is unavailable right now. Please try again."
            ) from exc

    async def _audit(
        self,
        context: AgentContext,
        message: str,
        reply: str,
        involved: list[str],
        error: str | None,
    ) -> None:
        try:
            await asyncio.to_thread(
                self._services.audit.log_query,
                context.user.username,
                context.user.role,
                message,
                reply,
                involved,
                context.actions,
                error,
            )
        except Exception:  # noqa: BLE001 - never lose the answer because logging failed
            logger.exception("Could not write the audit log")
