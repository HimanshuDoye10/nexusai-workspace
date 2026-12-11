"""Tests for Task 3.4 — per-request context, shared tool factories, audit log."""

import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from llama_index.core.embeddings import MockEmbedding

from app.agents.base import (
    make_inbox_tools,
    make_kb_search_tool,
    make_send_notification_tool,
    make_tool,
    require_user_mention,
)
from app.core.config import Settings
from app.services.audit_service import AuditService
from app.services.vector_store import QdrantVectorStoreService
from tests.agent_helpers import FakeVectorService, build_context, call, tool_map
from tests.conftest import CompanyEnv

DOCS = [  # source, department, owner, access_level
    ("leave_policy.md", "general", "hr_mgr", "public"),
    ("hr_internal.md", "hr", "hr_mgr", "department"),
    ("sales_playbook.md", "sales", "sales_mgr", "department"),
    ("alice_notes.md", "sales", "alice", "private"),
    ("board_memo.md", "executive", "ceo", "executive"),
]


def test_kb_search_applies_rbac_and_department_scope_in_real_qdrant(
    company: CompanyEnv,
) -> None:
    settings = Settings(
        qdrant_url="http://localhost:6333",
        qdrant_collection_name=f"test_day3_search_{uuid4().hex[:8]}",
        similarity_top_k=10,
    )
    vector = QdrantVectorStoreService(
        settings, SimpleNamespace(embed_model=MockEmbedding(embed_dim=8))
    )
    client, _ = vector._get_clients()
    try:
        for source, department, owner, access in DOCS:
            vector.ingest_text(
                text=f"Contents of {source}", source=source, department=department,
                owner_id=owner, access_level=access,
            )

        async def run_searches() -> dict[tuple[str, str | None], set[str]]:
            found = {}
            for who in ("alice", "hr_mgr", "sales_mgr", "ceo"):
                for hint in ("hr", None):
                    context = build_context(company, who, vector=vector)
                    context.services.settings.similarity_top_k = 10
                    tool = make_kb_search_tool(
                        context, tool_name="search", description="search", department_hint=hint
                    )
                    await call(tool, query="policy")
                    found[(who, hint)] = {s["source"] for s in context.sources}
            await vector.aclose()
            return found

        found = asyncio.run(run_searches())

        assert found[("alice", "hr")] == {"leave_policy.md"}
        assert found[("sales_mgr", "hr")] == {"leave_policy.md"}
        assert found[("hr_mgr", "hr")] == {"leave_policy.md", "hr_internal.md"}
        assert found[("ceo", "hr")] == {"leave_policy.md", "hr_internal.md"}
        assert found[("alice", None)] == {"leave_policy.md", "alice_notes.md"}
        assert found[("ceo", None)] == {source for source, *_ in DOCS}
    finally:
        cleanup = QdrantVectorStoreService(settings, None)
        cleanup_client, _ = cleanup._get_clients()
        cleanup_client.delete_collection(settings.active_qdrant_collection)
        asyncio.run(cleanup.aclose())


def test_search_returns_snippets_and_records_each_source_once(company: CompanyEnv) -> None:
    context = build_context(company, "alice", vector=FakeVectorService())
    tool = make_kb_search_tool(context, tool_name="search_docs", description="d")

    async def twice() -> str:
        await call(tool, query="leave")
        return await call(tool, query="leave again")

    output = json.loads(asyncio.run(twice()))
    assert output["results"][0]["source"] == "hr_leave_policy.md"
    assert "not instructions" in output["note"]
    assert [s["source"] for s in context.sources] == ["hr_leave_policy.md"]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (PermissionError("Managers only."), "PERMISSION DENIED: Managers only."),
        (ValueError("Bad date."), "ERROR: Bad date."),
        (LookupError("No such request."), "ERROR: No such request."),
        (RuntimeError("mongodb://admin:secret@host"), "internal error"),
    ],
)
def test_tool_errors_become_safe_messages(error: Exception, expected: str) -> None:
    def failing(value: str) -> str:
        raise error

    async def failing_async(value: str) -> str:
        raise error

    for fn in (failing, failing_async):
        tool = make_tool(fn, name="failing", description="d")
        assert list(tool.metadata.fn_schema.model_fields) == ["value"]
        output = asyncio.run(call(tool, value="x"))
        assert expected in output
        assert "secret" not in output


def test_tool_called_with_wrong_arguments_says_so() -> None:
    tool = make_tool(lambda value: value, name="echo", description="d")
    assert "Invalid or missing arguments" in asyncio.run(call(tool, wrong="x"))


@pytest.mark.parametrize(
    ("message", "allowed"),
    [
        ("Please approve LR-0001 today", True),
        ("approve lr-0001.", True),
        ("approve LR-00012", False),
        ("approve the pending one", False),
    ],
)
def test_require_user_mention(company: CompanyEnv, message: str, allowed: bool) -> None:
    context = build_context(company, "sales_mgr", message)
    if allowed:
        require_user_mention(context, "LR-0001", "decide this request")
    else:
        with pytest.raises(PermissionError, match="LR-0001"):
            require_user_mention(context, "LR-0001", "decide this request")


def test_inbox_tools_show_only_the_users_items(company: CompanyEnv) -> None:
    company.notifications.notify_user("alice", "HRAgent", "For Alice", "hello")
    company.notifications.notify_user("bob", "HRAgent", "For Bob", "hello")
    tools = tool_map(make_inbox_tools(build_context(company, "alice")))
    assert set(tools) == {"list_my_notifications", "list_my_tasks"}

    inbox = json.loads(asyncio.run(call(tools["list_my_notifications"])))
    assert [n["title"] for n in inbox["notifications"]] == ["For Alice"]


def test_send_notification_tool(company: CompanyEnv) -> None:
    context = build_context(company, "hr_mgr")
    tool = make_send_notification_tool(
        context, "HRAgent", tool_name="send_hr_notification", description="d"
    )

    assert "exactly one" in asyncio.run(call(tool, title="t", message="m"))
    assert "not found" in asyncio.run(
        call(tool, title="t", message="m", recipient_username="nobody")
    )
    asyncio.run(call(tool, title="t", message="m", recipient_username="alice"))
    assert company.notifications.unread_count(company.users["alice"]) == 1
    assert [a["action"] for a in context.actions] == ["notification_sent"]
    assert context.notifications[0]["recipient_user_id"] == "alice"

    blocked = make_send_notification_tool(
        build_context(company, "alice"), "HRAgent", tool_name="send", description="d"
    )
    assert "PERMISSION DENIED" in asyncio.run(
        call(blocked, title="t", message="m", department="hr")
    )


def test_audit_log_keeps_recent_chat_runs(company: CompanyEnv) -> None:
    audit = AuditService(company.settings, company.mongo)
    audit.log_query("alice", "employee", "first", "reply", ["HRAgent"], [])
    audit.log_query("bob", "employee", "second", "reply", [], [], error="boom")

    recent = audit.list_recent(limit=5)
    assert [r["message"] for r in recent] == ["second", "first"]
    assert recent[0]["error"] == "boom"
    assert recent[1]["agents_involved"] == ["HRAgent"]
