"""Tests for Task 4.6 — FinanceAgent tools, role scoping, $2,500 gate, refunds, and Legal flags."""

import asyncio
import json

import pytest

from app.agents.finance_agent import build_finance_agent, build_finance_tools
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

SELF_SERVICE = {
    "search_finance_policies",
    "submit_expense_claim",
    "list_expense_claims",
}
MANAGER_TOOLS = SELF_SERVICE | {
    "check_department_budget",
    "flag_payment_terms_to_legal",
}
FINANCE_AND_ADMIN = MANAGER_TOOLS | {
    "approve_or_reject_expense",
    "process_customer_refund_request",
    "send_finance_notification",
}


def add_fin_mgr(company: CompanyEnv) -> None:
    rec = company.auth.create_user_by_admin(
        username="fin_mgr",
        password="Password!123",
        role="manager",
        department="finance",
        admin_username="ceo",
        manager_id="ceo",
    )
    company.users["fin_mgr"] = AuthenticatedUser(
        id=rec["id"],
        username="fin_mgr",
        role="manager",
        department="finance",
        manager_id="ceo",
    )


def run(context, name: str, **kwargs) -> str:
    return asyncio.run(call(tool_map(build_finance_tools(context))[name], **kwargs))


@pytest.mark.parametrize(
    ("username", "expected"),
    [
        ("alice", SELF_SERVICE),
        ("bob", SELF_SERVICE),
        ("sales_mgr", MANAGER_TOOLS),
        ("ceo", FINANCE_AND_ADMIN),
    ],
)
def test_finance_tools_depend_on_role(
    company: CompanyEnv, username: str, expected: set[str]
) -> None:
    assert set(tool_map(build_finance_tools(build_context(company, username)))) == expected


def test_fin_mgr_gets_finance_tools(company: CompanyEnv) -> None:
    add_fin_mgr(company)
    assert set(tool_map(build_finance_tools(build_context(company, "fin_mgr")))) == FINANCE_AND_ADMIN


def test_submit_threshold_approval_and_budget_tools(company: CompanyEnv) -> None:
    add_fin_mgr(company)
    vector = FakeVectorService()

    # Employee searches policy & submits regular + executive-threshold claims
    ctx_alice = build_context(company, "alice", vector=vector)
    pol = json.loads(run(ctx_alice, "search_finance_policies", query="reimbursement limits"))
    assert pol["results"][0]["source"] == "hr_leave_policy.md"
    assert vector.searches[0]["filters"] is not None

    e1 = json.loads(
        run(
            ctx_alice,
            "submit_expense_claim",
            amount=450.0,
            category="travel",
            description="Flight to NYC client QBR",
        )
    )
    e2 = json.loads(
        run(
            ctx_alice,
            "submit_expense_claim",
            amount=3200.0,
            category="equipment",
            description="Portable demo rig",
        )
    )
    assert (e1["claim_code"], e1["requires_executive_approval"]) == ("EXP-0001", False)
    assert (e2["claim_code"], e2["requires_executive_approval"]) == ("EXP-0002", True)

    # Bob only sees his own claims (none)
    assert json.loads(run(build_context(company, "bob"), "list_expense_claims"))["expenses"] == []

    # Finance manager needs EXP-0001 named in user message and is blocked above $2,500
    no_mention = build_context(company, "fin_mgr", message="Approve Alice expense")
    assert "PERMISSION DENIED" in run(
        no_mention, "approve_or_reject_expense", claim_code="EXP-0001", decision="approve"
    )

    fin_ctx = build_context(company, "fin_mgr", message="Approve EXP-0001 and EXP-0002")
    dec1 = json.loads(
        run(
            fin_ctx,
            "approve_or_reject_expense",
            claim_code="EXP-0001",
            decision="approve",
            comment="Receipts verified",
        )
    )
    assert dec1["status"] == "approved"
    assert "CEO or CTO" in run(
        fin_ctx, "approve_or_reject_expense", claim_code="EXP-0002", decision="approve"
    )

    # CEO approves > $2,500 claim
    ceo_ctx = build_context(company, "ceo", message="Approve EXP-0002")
    dec2 = json.loads(
        run(ceo_ctx, "approve_or_reject_expense", claim_code="EXP-0002", decision="approve")
    )
    assert dec2["status"] == "approved"

    # Sales manager checks sales budget (sees $3,650 spent) and cannot check technology
    sales_ctx = build_context(company, "sales_mgr")
    sales_budget = json.loads(run(sales_ctx, "check_department_budget"))
    assert sales_budget["department"] == "sales"
    assert sales_budget["approved_spend"] == 3650.0
    assert "PERMISSION DENIED" in run(sales_ctx, "check_department_budget", department="technology")


def test_refund_processing_and_legal_escalation_tools(company: CompanyEnv) -> None:
    add_fin_mgr(company)

    # Manager flags custom Net-60 payment terms to LegalAgent
    sales_ctx = build_context(company, "sales_mgr")
    legal_flag = json.loads(
        run(
            sales_ctx,
            "flag_payment_terms_to_legal",
            account_or_deal="Globex Corp MSA",
            terms_summary="Requested Net-60 terms and 20% discount",
            contract_value_usd=96000.0,
        )
    )
    assert (legal_flag["task_code"], legal_flag["assigned_to"]) == ("TASK-0001", "LegalAgent")
    assert any(n["recipient_department"] == "legal" for n in sales_ctx.notifications)

    # Support handoff task -> FinanceAgent processes refund claim & notifies both depts
    support_task = company.tasks.create_task(
        from_agent="SupportAgent",
        to_agent="FinanceAgent",
        requested_by_user="alice",
        department="finance",
        title="Review duplicate charge refund for Globex Corp",
        payload={"ticket_code": "TKT-0001", "amount": 499.0},
    )
    fin_ctx = build_context(company, "fin_mgr")
    refund = json.loads(
        run(
            fin_ctx,
            "process_customer_refund_request",
            customer_name="Globex Corp",
            amount=499.0,
            reason="Duplicate invoice billing in November",
            ticket_code="TKT-0001",
            task_code=support_task["task_code"],
        )
    )
    assert (refund["category"], refund["department"], refund["ticket_ref"]) == (
        "refund",
        "support",
        "TKT-0001",
    )
    assert {n["recipient_department"] for n in fin_ctx.notifications} == {"finance", "support"}
    updated_tasks = company.tasks.list_tasks(company.users["fin_mgr"])
    assert any(
        t["task_code"] == support_task["task_code"] and t["status"] == "in_progress"
        for t in updated_tasks
    )


def test_finance_agent_workflow_execution(company: CompanyEnv) -> None:
    llm = ScriptedLLM(
        [
            tool_call(
                "submit_expense_claim",
                amount=215.0,
                category="conference",
                description="AI Summit ticket",
            ),
            "Submitted expense claim EXP-0001 for 215.00 USD.",
        ]
    )
    ctx = build_context(company, "alice", message="Submit conference ticket expense $215")
    agent = build_finance_agent(ctx, llm)

    async def _run() -> str:
        output = await agent.run(user_msg="Submit conference ticket expense $215")
        return str(output.response.content)

    assert "EXP-0001" in asyncio.run(_run())
    assert len(company.finance.list_expenses(company.users["alice"])) == 1
