"""Tests for Task 4.8 — multi-agent orchestrator, multi-hop handoffs, KPIs, and RBAC."""

import asyncio
import json

from llama_index.core.schema import NodeWithScore, TextNode

from app.agents.executive_agent import build_executive_tools
from app.agents.hr_agent import build_hr_agent
from app.agents.orchestrator import ChatService
from app.agents.supervisor import build_supervisor_agent
from app.core.security import AuthenticatedUser
from app.services.query_router import RoutePlan
from tests.agent_helpers import ScriptedLLM, build_context, build_services, call, tool_call, tool_map
from tests.conftest import TODAY, CompanyEnv


def add_mgr(company: CompanyEnv, username: str, department: str) -> None:
    rec = company.auth.create_user_by_admin(
        username=username,
        password="Password!123",
        role="manager",
        department=department,
        admin_username="ceo",
        manager_id="ceo",
    )
    company.users[username] = AuthenticatedUser(
        id=rec["id"],
        username=username,
        role="manager",
        department=department,
        manager_id="ceo",
    )


def ask(company: CompanyEnv, llm: ScriptedLLM, who: str, message: str):
    service = ChatService(
        settings=company.settings,
        llm_provider=lambda: llm,
        services=build_services(company),
        today_provider=lambda: TODAY,
    )
    return asyncio.run(service.chat(company.users[who], message))


def test_support_to_tech_and_finance_multi_hop_handoff(company: CompanyEnv) -> None:
    add_mgr(company, "support_mgr", "support")
    add_mgr(company, "tech_mgr", "technology")

    llm = ScriptedLLM(
        [
            tool_call("handoff", to_agent="SupportAgent", reason="Customer crash & refund"),
            tool_call(
                "create_customer_ticket",
                title="Enterprise customer 502 upload crash + duplicate charge",
                description="PDF ingestion crashes with 502 and customer was billed twice.",
                priority="P1",
            ),
            tool_call(
                "escalate_bug_to_tech",
                title="Fix 502 PDF ingestion crash",
                description="Gateway crashes on 15MB scanned PDFs.",
                priority="P1",
                parent_ticket_code="TKT-0001",
            ),
            tool_call(
                "escalate_refund_to_finance",
                customer_name="Acme Corp",
                amount=499.0,
                reason="Duplicate billing during outage",
                ticket_code="TKT-0001",
            ),
            tool_call("handoff", to_agent="TechAgent", reason="Verify queued tech ticket"),
            tool_call("list_assigned_it_tickets"),
            "Logged TKT-0001, escalated bug TKT-0002 (TASK-0001) to TechAgent and refund TASK-0002 to FinanceAgent.",
        ]
    )

    result = ask(
        company,
        llm,
        "support_mgr",
        "Customer reports 502 PDF crash and double charge of $499. Escalate both.",
    )
    assert result.agents_involved == ["SupervisorAgent", "SupportAgent", "TechAgent"]
    assert [(a["agent"], a["action"]) for a in result.actions_executed] == [
        ("SupportAgent", "support_ticket_created"),
        ("SupportAgent", "bug_escalated_to_tech"),
        ("SupportAgent", "refund_escalated_to_finance"),
    ]

    # Supervisor prompt reflects Day 4 agents and removed the stale IT/expense disclaimer
    sup_system = llm.calls[0]["system"]
    assert "TechAgent" in sup_system and "FinanceAgent" in sup_system and "SupportAgent" in sup_system
    assert "not available yet" not in sup_system

    # Bidirectional linked tickets persisted in MongoDB
    t1 = company.tickets.get_ticket(company.users["ceo"], "TKT-0001")
    t2 = company.tickets.get_ticket(company.users["ceo"], "TKT-0002")
    assert (t1["linked_ticket_id"], t2["linked_ticket_id"]) == ("TKT-0002", "TKT-0001")
    assert len(company.tasks.list_tasks(company.users["ceo"])) == 2


def test_hr_to_tech_onboarding_workflow(company: CompanyEnv) -> None:
    add_mgr(company, "tech_mgr", "technology")

    hr_llm = ScriptedLLM(
        [
            tool_call("handoff", to_agent="HRAgent", reason="Trigger IT onboarding"),
            tool_call("trigger_new_hire_it_onboarding", employee_username="alice"),
            "Created onboarding task TASK-0001 for TechAgent.",
        ]
    )
    hr_res = ask(company, hr_llm, "hr_mgr", "Start IT onboarding for alice")
    assert hr_res.actions_executed[0]["ref_id"] == "TASK-0001"

    tech_llm = ScriptedLLM(
        [
            tool_call("handoff", to_agent="TechAgent", reason="Provision new-hire IT"),
            tool_call("provision_new_hire_it_setup", task_code="TASK-0001"),
            "Completed TASK-0001 and provisioned IT ticket TKT-0001 for alice.",
        ]
    )
    tech_res = ask(company, tech_llm, "tech_mgr", "Provision IT setup for TASK-0001")
    assert tech_res.agents_involved == ["SupervisorAgent", "TechAgent"]
    assert company.tasks.list_tasks(company.users["ceo"])[0]["status"] == "completed"
    assert company.tickets.list_tickets(company.users["ceo"])[0]["task_code"] == "TASK-0001"


def test_finance_threshold_rbac_and_live_executive_kpi_counts(company: CompanyEnv) -> None:
    add_mgr(company, "fin_mgr", "finance")

    # Employee submits >$2,500 claim
    ask(
        company,
        ScriptedLLM(
            [
                tool_call("handoff", to_agent="FinanceAgent", reason="Submit expense"),
                tool_call(
                    "submit_expense_claim",
                    amount=3000.0,
                    category="equipment",
                    description="GPU workstation",
                ),
                "Submitted EXP-0001.",
            ]
        ),
        "alice",
        "Submit $3000 equipment expense for GPU workstation",
    )

    # Employee cannot invoke approve_or_reject_expense
    blocked_llm = ScriptedLLM(
        [
            tool_call("handoff", to_agent="FinanceAgent", reason="Approve own claim"),
            tool_call("approve_or_reject_expense", claim_code="EXP-0001", decision="approve"),
            "Not permitted.",
        ]
    )
    blocked_res = ask(company, blocked_llm, "alice", "Approve EXP-0001")
    assert company.finance.list_expenses(company.users["alice"])[0]["status"] == "pending"
    seen = " ".join(content for _, content in blocked_llm.calls[-1]["messages"])
    assert "Tool approve_or_reject_expense not found" in seen
    assert blocked_res.actions_executed == []

    # Finance Manager blocked above $2,500; CEO approves
    ask(
        company,
        ScriptedLLM(
            [
                tool_call("handoff", to_agent="FinanceAgent", reason="Approve claim"),
                tool_call("approve_or_reject_expense", claim_code="EXP-0001", decision="approve"),
                "Requires CEO or CTO approval.",
            ]
        ),
        "fin_mgr",
        "Approve EXP-0001",
    )
    assert company.finance.list_expenses(company.users["fin_mgr"])[0]["status"] == "pending"

    ceo_res = ask(
        company,
        ScriptedLLM(
            [
                tool_call("handoff", to_agent="FinanceAgent", reason="Executive approval"),
                tool_call("approve_or_reject_expense", claim_code="EXP-0001", decision="approve"),
                "Approved EXP-0001.",
            ]
        ),
        "ceo",
        "Approve EXP-0001",
    )
    assert ceo_res.actions_executed[0]["action"] == "expense_approved"
    assert company.finance.list_expenses(company.users["ceo"])[0]["status"] == "approved"

    # ExecutiveAdminAgent KPI summary includes live tickets_by_status and expenses_by_status
    company.tickets.create_ticket(
        company.users["alice"], "technology", "it", "P2", "Monitor arm", "Desk mount needed"
    )
    kpi = json.loads(
        asyncio.run(
            call(tool_map(build_executive_tools(build_context(company, "ceo")))["get_company_kpi_summary"])
        )
    )
    assert kpi["tickets"] == 1
    assert kpi["tickets_by_status"] == {"open": 1}
    assert kpi["expenses"] == 1
    assert kpi["expenses_by_status"] == {"approved": 1}
    assert kpi["deals"] == 0
    assert "Deal module" in kpi["note"]


def _matches_filters(meta: dict, f) -> bool:
    if f is None:
        return True
    if hasattr(f, "filters"):
        checks = [_matches_filters(meta, sub) for sub in f.filters]
        cond = str(getattr(f, "condition", "and")).lower()
        return any(checks) if "or" in cond else all(checks)
    return meta.get(f.key) == f.value


def test_supervisor_and_hr_private_personal_document_lookup(company: CompanyEnv) -> None:
    rec = company.auth.create_user_by_admin(
        username="bhargav",
        password="Password!123",
        role="employee",
        department="product",
        admin_username="ceo",
        manager_id="ceo",
        full_name="Bhargav Doye",
        email="bhargav@gmail.com",
    )
    company.users["bhargav"] = AuthenticatedUser(
        id=rec["id"],
        username="bhargav",
        role="employee",
        department="product",
        manager_id="ceo",
    )

    private_doc = NodeWithScore(
        node=TextNode(
            text="Full Name: Bhargav Doye\nDate of Birth: August 14, 1998\nPet: Bruno",
            metadata={
                "source": "priv_bhargav_doye_personal_profile.md",
                "department": "product",
                "access_level": "private",
                "owner_id": "bhargav",
            },
        ),
        score=0.95,
    )

    class PrivateDocVector:
        async def retrieve(self, query: str, top_k: int | None = None, filters=None):
            return [private_doc] if _matches_filters(private_doc.node.metadata, filters) else []

        async def search(self, query: str, top_k: int | None = None, filters=None):
            return await self.retrieve(query, top_k, filters), RoutePlan("hybrid", [query], "test")

    vector = PrivateDocVector()
    services = build_services(company, vector=vector)

    # HRAgent's department_hint="hr" blocks a private document tagged department="product",
    # so SupervisorAgent's search_company_knowledge (no department_hint) is required.
    hr_agent = build_hr_agent(build_context(company, "bhargav", vector=vector), ScriptedLLM(["ok"]))
    hr_tools = tool_map(hr_agent.tools)
    assert "No matching documents were found." in asyncio.run(
        call(hr_tools["search_hr_policy"], query="date of birth")
    )
    assert "SupervisorAgent" in hr_agent.system_prompt
    assert "private" in hr_agent.system_prompt.lower()

    sup_agent = build_supervisor_agent(
        build_context(company, "bhargav", vector=vector), ScriptedLLM(["ok"]), [hr_agent]
    )
    sup_tool_desc = tool_map(sup_agent.tools)["search_company_knowledge"].metadata.description.lower()
    assert "private" in sup_tool_desc or "personal" in sup_tool_desc

    # Path A: Supervisor answers directly with search_company_knowledge
    direct_llm = ScriptedLLM(
        [
            tool_call("search_company_knowledge", query="what is my date of birth"),
            "Your date of birth is August 14, 1998.",
        ]
    )
    direct_res = asyncio.run(
        ChatService(
            settings=company.settings,
            llm_provider=lambda: direct_llm,
            services=services,
            today_provider=lambda: TODAY,
        ).chat(company.users["bhargav"], "what is my date of birth?")
    )
    assert direct_res.agents_involved == ["SupervisorAgent"]
    assert "August 14, 1998" in direct_res.reply
    assert "search_company_knowledge" in direct_llm.calls[0]["tools"]
    assert "private" in direct_llm.calls[0]["system"].lower()

    # Path B: If Supervisor mistakenly delegates to HRAgent first, HRAgent hands back to SupervisorAgent
    fallback_llm = ScriptedLLM(
        [
            tool_call("handoff", to_agent="HRAgent", reason="Check profile DOB"),
            tool_call("get_employee_profile"),
            tool_call("handoff", to_agent="SupervisorAgent", reason="Search private docs for DOB"),
            tool_call("search_company_knowledge", query="date of birth"),
            "Your date of birth is August 14, 1998 (from priv_bhargav_doye_personal_profile.md).",
        ]
    )
    fallback_res = asyncio.run(
        ChatService(
            settings=company.settings,
            llm_provider=lambda: fallback_llm,
            services=services,
            today_provider=lambda: TODAY,
        ).chat(company.users["bhargav"], "what is my date of birth?")
    )
    assert fallback_res.agents_involved == ["SupervisorAgent", "HRAgent"]
    assert "August 14, 1998" in fallback_res.reply
    # Verify Supervisor actually received the private document snippet via search_company_knowledge
    final_sup_messages = " ".join(content for _, content in fallback_llm.calls[-1]["messages"])
    assert "August 14, 1998" in final_sup_messages
    assert "priv_bhargav_doye_personal_profile.md" in final_sup_messages
