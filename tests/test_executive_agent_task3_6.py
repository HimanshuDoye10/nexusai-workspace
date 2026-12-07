"""Tests for Task 3.6 — ExecutiveAdminAgent tools."""

import asyncio
import json

import pytest

from app.agents.executive_agent import build_executive_agent, build_executive_tools
from tests.agent_helpers import (
    FakeVectorService,
    ScriptedLLM,
    build_context,
    call,
    tool_map,
)
from tests.conftest import PASSWORD, CompanyEnv

SEVEN = {
    "search_all_company_knowledge",
    "get_company_kpi_summary",
    "list_pending_onboarding_requests",
    "approve_or_reject_user_onboarding",
    "publish_company_announcement",
    "inspect_audit_logs",
    "notify_department",
}


def run(context, name: str, **kwargs) -> str:
    return asyncio.run(call(tool_map(build_executive_tools(context))[name], **kwargs))


def request_access(company: CompanyEnv, username: str) -> None:
    company.auth.request_access(username, PASSWORD, requested_department="finance")


def status_of(company: CompanyEnv, username: str) -> tuple[str, str | None]:
    profile = company.auth.get_user_profile(username)
    return profile["status"], profile["role"]


@pytest.mark.parametrize("username", ["alice", "sales_mgr", "hr_mgr"])
def test_only_admins_can_build_executive_tools(company: CompanyEnv, username: str) -> None:
    with pytest.raises(PermissionError):
        build_executive_tools(build_context(company, username))


def test_admin_gets_seven_tools_and_unrestricted_search(company: CompanyEnv) -> None:
    vector = FakeVectorService()
    context = build_context(company, "ceo", vector=vector)
    assert set(tool_map(build_executive_tools(context))) == SEVEN
    run(context, "search_all_company_knowledge", query="strategy")
    assert vector.searches[0]["filters"] is None

    agent = build_executive_agent(context, ScriptedLLM([]))
    assert agent.name == "ExecutiveAdminAgent"
    assert agent.can_handoff_to == ["SupervisorAgent", "HRAgent"]


def test_kpi_summary_counts_and_flags_unbuilt_modules(company: CompanyEnv) -> None:
    request_access(company, "newbie")
    summary = json.loads(run(build_context(company, "ceo"), "get_company_kpi_summary"))
    assert summary["users_by_status"] == {"active": 5, "pending_verification": 1}
    assert summary["active_users_by_department"]["sales"] == 2
    assert summary["leave_requests_by_status"] == {}
    assert (summary["tickets"], summary["expenses"], summary["deals"]) == (0, 0, 0)
    assert "not built yet" in summary["note"]


def test_onboarding_approval_through_chat(company: CompanyEnv) -> None:
    request_access(company, "newbie")
    listed = json.loads(
        run(build_context(company, "ceo"), "list_pending_onboarding_requests")
    )["pending"]
    assert [(p["username"], p["requested_department"]) for p in listed] == [("newbie", "finance")]
    args = {"username": "newbie", "decision": "approve", "role": "employee", "department": "finance"}

    vague = build_context(company, "ceo", "approve the new person")
    assert "PERMISSION DENIED" in run(vague, "approve_or_reject_user_onboarding", **args)

    context = build_context(company, "ceo", "Approve newbie as a finance employee")
    assert "cannot grant" in run(
        context, "approve_or_reject_user_onboarding", **{**args, "role": "ceo"}
    )
    assert "role and a department" in run(
        context, "approve_or_reject_user_onboarding", **{**args, "role": ""}
    )
    assert "not found" in run(
        context, "approve_or_reject_user_onboarding", **{**args, "manager_username": "ghost"}
    )
    assert status_of(company, "newbie") == ("pending_verification", None)

    run(context, "approve_or_reject_user_onboarding", **args)
    assert status_of(company, "newbie") == ("active", "employee")
    assert context.actions[0]["action"] == "user_onboarding_approved"


def test_onboarding_tool_never_touches_existing_accounts(company: CompanyEnv) -> None:
    context = build_context(company, "ceo", "reject alice")
    output = run(context, "approve_or_reject_user_onboarding", username="alice", decision="reject")
    assert "no pending onboarding request" in output
    assert status_of(company, "alice") == ("active", "employee")


def test_onboarding_rejection(company: CompanyEnv) -> None:
    request_access(company, "newbie")
    context = build_context(company, "ceo", "Reject newbie, duplicate account")
    run(
        context,
        "approve_or_reject_user_onboarding",
        username="newbie",
        decision="reject",
        rejection_reason="Duplicate account",
    )
    assert status_of(company, "newbie") == ("rejected", None)


def test_announcement_needs_explicit_request_and_is_public(company: CompanyEnv) -> None:
    vector = FakeVectorService()
    blocked = build_context(company, "ceo", "summarise the latest memo", vector=vector)
    assert "PERMISSION DENIED" in run(
        blocked, "publish_company_announcement", title="Hi", body="Body"
    )
    assert vector.ingested == []

    context = build_context(company, "ceo", "Publish an announcement about Friday", vector=vector)
    result = json.loads(
        run(context, "publish_company_announcement", title="Town Hall", body="Friday 4 PM.")
    )
    stored = vector.ingested[0]
    assert (stored["department"], stored["access_level"], stored["owner_id"]) == (
        "general", "public", "ceo",
    )
    assert "Friday 4 PM." in stored["text"]
    visible_to_alice = company.mongo.list_documents(company.users["alice"])
    assert [d["source"] for d in visible_to_alice] == [result["source"]]
    assert context.actions[0]["action"] == "announcement_published"


def test_audit_logs_include_queries_and_tasks(company: CompanyEnv) -> None:
    context = build_context(company, "ceo")
    context.services.audit.log_query("alice", "employee", "x" * 500, "ok", ["HRAgent"], [])
    company.tasks.create_task("SalesAgent", "LegalAgent", "sales_mgr", "sales", "Review MSA")

    logs = json.loads(run(context, "inspect_audit_logs"))
    assert logs["queries"][0]["username"] == "alice"
    assert len(logs["queries"][0]["message"]) <= 203
    assert logs["tasks"][0]["title"] == "Review MSA"


def test_notify_department(company: CompanyEnv) -> None:
    context = build_context(company, "ceo")
    run(context, "notify_department", department="sales", title="Kickoff", message="Monday")
    assert context.notifications[0]["recipient_department"] == "sales"
    assert "Invalid department" in run(
        context, "notify_department", department="moon", title="t", message="m"
    )
