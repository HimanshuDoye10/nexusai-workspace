"""Tests for Task 4.7 — SupportAgent tools, linked Tech/Finance escalations, and Sales alerts."""

import asyncio
import json

import pytest

from app.agents.support_agent import build_support_agent, build_support_tools
from app.core.security import AuthenticatedUser
from tests.agent_helpers import (
    FakeVectorService,
    ScriptedLLM,
    build_context,
    call,
    tool_call,
    tool_map,
)
from tests.conftest import CompanyEnv

BASE_TOOLS = {
    "search_support_kb",
    "create_customer_ticket",
    "list_support_tickets",
    "escalate_bug_to_tech",
    "escalate_refund_to_finance",
}
SUPPORT_EMP_TOOLS = BASE_TOOLS | {"notify_sales_of_expansion_or_churn"}
ALL_EIGHT = SUPPORT_EMP_TOOLS | {"update_customer_ticket", "send_support_notification"}


def add_user(
    company: CompanyEnv,
    username: str,
    role: str,
    department: str,
    manager_id: str | None = "ceo",
) -> None:
    rec = company.auth.create_user_by_admin(
        username=username,
        password="Password!123",
        role=role,  # type: ignore[arg-type]
        department=department,
        admin_username="ceo",
        manager_id=manager_id,
    )
    company.users[username] = AuthenticatedUser(
        id=rec["id"],
        username=username,
        role=role,  # type: ignore[arg-type]
        department=department,
        manager_id=manager_id,
    )


def run(context, name: str, **kwargs) -> str:
    return asyncio.run(call(tool_map(build_support_tools(context))[name], **kwargs))


@pytest.mark.parametrize(
    ("username", "expected"),
    [
        ("alice", BASE_TOOLS),
        ("sales_mgr", BASE_TOOLS),
        ("ceo", ALL_EIGHT),
    ],
)
def test_support_tools_depend_on_role(
    company: CompanyEnv, username: str, expected: set[str]
) -> None:
    assert set(tool_map(build_support_tools(build_context(company, username)))) == expected


def test_support_staff_and_assignee_tools(company: CompanyEnv) -> None:
    add_user(company, "support_mgr", "manager", "support", "ceo")
    add_user(company, "frank", "employee", "support", "support_mgr")

    assert set(tool_map(build_support_tools(build_context(company, "support_mgr")))) == ALL_EIGHT
    assert set(tool_map(build_support_tools(build_context(company, "frank")))) == SUPPORT_EMP_TOOLS

    t = company.tickets.create_ticket(
        company.users["alice"], "support", "customer_support", "P2", "SSO setup", "SAML error"
    )
    company.tickets.update_ticket(company.users["support_mgr"], t["ticket_code"], assignee="frank")
    assert set(tool_map(build_support_tools(build_context(company, "frank")))) == (
        SUPPORT_EMP_TOOLS | {"update_customer_ticket"}
    )


def test_linked_bug_and_refund_escalations(company: CompanyEnv) -> None:
    add_user(company, "support_mgr", "manager", "support", "ceo")
    add_user(company, "tech_mgr", "manager", "technology", "ceo")
    vector = FakeVectorService()

    ctx_sup = build_context(company, "support_mgr", vector=vector)
    kb = json.loads(run(ctx_sup, "search_support_kb", query="Platinum SLA crash refund"))
    assert kb["results"][0]["source"] == "hr_leave_policy.md"
    assert vector.searches[0]["filters"] is not None

    # Create parent customer ticket TKT-0001
    parent = json.loads(
        run(
            ctx_sup,
            "create_customer_ticket",
            title="Globex PDF upload 502 crash + double charge",
            description="Customer charged twice and PDF ingestion returns 502.",
            priority="P1",
        )
    )
    assert parent["ticket_code"] == "TKT-0001"
    assert len(json.loads(run(ctx_sup, "list_support_tickets"))["tickets"]) == 1

    # Reject unknown parent_ticket_code without creating orphan child ticket or task
    missing = run(
        ctx_sup,
        "escalate_bug_to_tech",
        title="Bad parent bug",
        description="Should fail cleanly",
        parent_ticket_code="TKT-9999",
    )
    assert "ERROR:" in missing
    assert company.tasks.list_tasks(company.users["ceo"]) == []

    # Escalate bug -> creates linked Tech TKT-0002 + TASK-0001
    bug_esc = json.loads(
        run(
            ctx_sup,
            "escalate_bug_to_tech",
            title="PDF ingestion 502 gateway crash",
            description="Multipart parser crashes on large scanned PDFs.",
            priority="P1",
            parent_ticket_code="tkt-0001",
        )
    )
    assert (bug_esc["tech_ticket_code"], bug_esc["task_code"], bug_esc["linked_ticket_id"]) == (
        "TKT-0002",
        "TASK-0001",
        "TKT-0001",
    )
    # Bidirectional link verified in MongoDB
    refreshed_parent = company.tickets.get_ticket(company.users["support_mgr"], "TKT-0001")
    refreshed_child = company.tickets.get_ticket(company.users["tech_mgr"], "TKT-0002")
    assert refreshed_parent["linked_ticket_id"] == "TKT-0002"
    assert refreshed_child["linked_ticket_id"] == "TKT-0001"

    # Escalate billing refund -> creates TASK-0002 -> FinanceAgent & notifies finance
    ref_esc = json.loads(
        run(
            ctx_sup,
            "escalate_refund_to_finance",
            customer_name="Globex Corp",
            amount=499.0,
            reason="Duplicate subscription charge during outage",
            ticket_code="TKT-0001",
        )
    )
    assert (ref_esc["task_code"], ref_esc["assigned_to"], ref_esc["ticket_code"]) == (
        "TASK-0002",
        "FinanceAgent",
        "TKT-0001",
    )
    assert any(n["recipient_department"] == "finance" for n in ctx_sup.notifications)

    # Notify Sales of churn risk -> creates TASK-0003 -> SalesAgent & notifies sales
    sales_sig = json.loads(
        run(
            ctx_sup,
            "notify_sales_of_expansion_or_churn",
            customer_name="Globex Corp",
            signal_type="churn_risk",
            summary="Threatened cancellation unless 502 bug and refund are resolved this week.",
            ticket_code="TKT-0001",
        )
    )
    assert (sales_sig["task_code"], sales_sig["assigned_to"]) == ("TASK-0003", "SalesAgent")
    assert any(n["recipient_department"] == "sales" for n in ctx_sup.notifications)


def test_update_customer_ticket_mention_guard_and_agent_config(company: CompanyEnv) -> None:
    add_user(company, "support_mgr", "manager", "support", "ceo")
    t = company.tickets.create_ticket(
        company.users["alice"], "support", "customer_support", "P2", "Export bug", "CSV empty"
    )

    no_mention = build_context(company, "support_mgr", message="Close the export ticket")
    assert "PERMISSION DENIED" in run(
        no_mention,
        "update_customer_ticket",
        ticket_code=t["ticket_code"],
        status="resolved",
    )

    ok_ctx = build_context(company, "support_mgr", message="Mark TKT-0001 resolved")
    res = json.loads(
        run(
            ok_ctx,
            "update_customer_ticket",
            ticket_code=t["ticket_code"],
            status="resolved",
            resolution_note="Patched CSV streaming export",
        )
    )
    assert res["status"] == "resolved"

    llm = ScriptedLLM(
        [
            tool_call(
                "create_customer_ticket",
                title="Customer login issue",
                description="SSO certificate expired",
                priority="P1",
            ),
            "Logged customer support ticket TKT-0002.",
        ]
    )
    wf_ctx = build_context(company, "alice", message="Customer login issue")
    agent = build_support_agent(wf_ctx, llm)
    assert agent.can_handoff_to == ["SupervisorAgent", "TechAgent", "FinanceAgent"]

    async def _run() -> str:
        output = await agent.run(user_msg="Customer login issue")
        return str(output.response.content)

    assert "TKT-0002" in asyncio.run(_run())
