"""Tests for Task 4.5 — TechAgent tools, role scoping, P0 alerts, and IT onboarding."""

import asyncio
import json

import pytest

from app.agents.tech_agent import build_tech_agent, build_tech_tools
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
    "search_tech_docs_and_runbooks",
    "create_it_ticket",
    "request_software_or_system_access",
    "list_assigned_it_tickets",
    "log_production_incident",
}
ADMIN_OR_TECH_MGR = SELF_SERVICE | {
    "update_ticket_status",
    "provision_new_hire_it_setup",
    "send_tech_notification",
}


def add_tech_mgr(company: CompanyEnv) -> None:
    rec = company.auth.create_user_by_admin(
        username="tech_mgr",
        password="Password!123",
        role="manager",
        department="technology",
        admin_username="ceo",
        manager_id="ceo",
    )
    from app.core.security import AuthenticatedUser

    company.users["tech_mgr"] = AuthenticatedUser(
        id=rec["id"],
        username="tech_mgr",
        role="manager",
        department="technology",
        manager_id="ceo",
    )


def run(context, name: str, **kwargs) -> str:
    return asyncio.run(call(tool_map(build_tech_tools(context))[name], **kwargs))


@pytest.mark.parametrize(
    ("username", "expected"),
    [
        ("alice", SELF_SERVICE),
        ("sales_mgr", SELF_SERVICE),
        ("bob", SELF_SERVICE),
        ("ceo", ADMIN_OR_TECH_MGR),
    ],
)
def test_tech_tools_depend_on_role(
    company: CompanyEnv, username: str, expected: set[str]
) -> None:
    assert set(tool_map(build_tech_tools(build_context(company, username)))) == expected


def test_tech_mgr_and_assigned_employee_tools(company: CompanyEnv) -> None:
    add_tech_mgr(company)
    assert set(tool_map(build_tech_tools(build_context(company, "tech_mgr")))) == ADMIN_OR_TECH_MGR

    # Assign an IT ticket to bob -> bob unlocks update_ticket_status only (not provisioning/broadcast)
    t = company.tickets.create_ticket(
        company.users["alice"], "technology", "it", "P2", "VPN broken", "Cannot authenticate"
    )
    company.tickets.update_ticket(company.users["tech_mgr"], t["ticket_code"], assignee="bob")
    assert set(tool_map(build_tech_tools(build_context(company, "bob")))) == (
        SELF_SERVICE | {"update_ticket_status"}
    )


def test_it_ticket_access_and_p0_incident_tools(company: CompanyEnv) -> None:
    add_tech_mgr(company)
    vector = FakeVectorService()
    ctx_alice = build_context(company, "alice", vector=vector)

    search_out = json.loads(run(ctx_alice, "search_tech_docs_and_runbooks", query="VPN MFA"))
    assert search_out["results"][0]["source"] == "hr_leave_policy.md"
    assert len(ctx_alice.sources) == 1
    assert vector.searches[0]["filters"] is not None

    it_res = json.loads(
        run(
            ctx_alice,
            "create_it_ticket",
            title="Laptop battery swelling",
            description="Hardware trackpad lifted on MacBook Pro.",
            priority="P1",
        )
    )
    assert (it_res["ticket_code"], it_res["priority"]) == ("TKT-0001", "P1")

    acc_res = json.loads(
        run(
            ctx_alice,
            "request_software_or_system_access",
            system_name="Staging Qdrant UI",
            justification="Verify retrieval hits",
        )
    )
    assert (acc_res["ticket_code"], acc_res["ticket_type"]) == ("TKT-0002", "access")
    assert len(json.loads(run(ctx_alice, "list_assigned_it_tickets"))["tickets"]) == 2

    # P0 incident triggers both technology & executive alerts
    ctx_bob = build_context(company, "bob")
    p0 = json.loads(
        run(
            ctx_bob,
            "log_production_incident",
            title="Production Qdrant cluster unreachable",
            description="Port 6333 connection refused on primary host.",
            severity="P0",
        )
    )
    assert (p0["ticket_code"], p0["priority"]) == ("TKT-0003", "P0")
    assert {n["recipient_department"] for n in ctx_bob.notifications} == {
        "technology",
        "executive",
    }


def test_update_ticket_and_onboarding_handoff_guardrails(company: CompanyEnv) -> None:
    add_tech_mgr(company)
    t = company.tickets.create_ticket(
        company.users["alice"], "technology", "it", "P2", "Printer offline", "Floor 3 printer down"
    )

    # Without explicit TKT-0001 in user message, update fails (D8)
    no_mention_ctx = build_context(company, "tech_mgr", message="Resolve the printer ticket")
    blocked = run(
        no_mention_ctx,
        "update_ticket_status",
        ticket_code=t["ticket_code"],
        status="resolved",
        resolution_note="Reconnected Ethernet",
    )
    assert "PERMISSION DENIED" in blocked

    ok_ctx = build_context(company, "tech_mgr", message="Please resolve TKT-0001 now.")
    updated = json.loads(
        run(
            ok_ctx,
            "update_ticket_status",
            ticket_code=t["ticket_code"],
            status="resolved",
            resolution_note="Reconnected Ethernet",
        )
    )
    assert updated["status"] == "resolved"
    assert any(a["action"] == "ticket_resolved" for a in ok_ctx.actions)

    # HR onboarding task handoff from HRAgent -> TechAgent
    task = company.tasks.create_task(
        from_agent="HRAgent",
        to_agent="TechAgent",
        requested_by_user="hr_mgr",
        department="technology",
        title="IT onboarding for alice",
        payload={"employee": "alice"},
    )
    no_task_mention = build_context(company, "tech_mgr", message="Finish onboarding setup")
    assert "PERMISSION DENIED" in run(
        no_task_mention, "provision_new_hire_it_setup", task_code=task["task_code"]
    )

    prov_ctx = build_context(
        company, "tech_mgr", message=f"Provision IT setup for {task['task_code']}"
    )
    prov = json.loads(
        run(prov_ctx, "provision_new_hire_it_setup", task_code=task["task_code"])
    )
    assert prov["task_status"] == "completed"
    assert prov["employee"] == "alice"
    assert prov["ticket_code"].startswith("TKT-")
    assert any("IT onboarding completed" in n["title"] for n in prov_ctx.notifications)
    assert any("IT workspace setup ready" in n["title"] for n in prov_ctx.notifications)


def test_tech_agent_workflow_execution(company: CompanyEnv) -> None:
    add_tech_mgr(company)
    llm = ScriptedLLM(
        [
            tool_call(
                "create_it_ticket",
                title="Need Docker desktop upgrade",
                description="WSL2 integration patch required",
                priority="P2",
            ),
            "Created IT ticket TKT-0001 for your Docker upgrade.",
        ]
    )
    ctx = build_context(company, "alice", message="Need Docker desktop upgrade")
    agent = build_tech_agent(ctx, llm)

    async def _run() -> str:
        output = await agent.run(user_msg="Need Docker desktop upgrade")
        return str(output.response.content)

    assert "TKT-0001" in asyncio.run(_run())
    assert len(company.tickets.list_tickets(company.users["alice"])) == 1
