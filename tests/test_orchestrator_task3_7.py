"""Tests for Task 3.7 — registry, supervisor and ChatService on the real AgentWorkflow."""

import asyncio

import pytest

from app.agents.orchestrator import AgentExecutionError, ChatService
from app.agents.registry import build_agents
from tests.agent_helpers import ScriptedLLM, build_context, build_services, tool_call
from tests.conftest import TODAY, CompanyEnv

SENTENCE = "I need 3 days leave from Dec 10 to Dec 12 for personal travel"
TO_HR = tool_call("handoff", to_agent="HRAgent", reason="leave request")
SUBMIT = tool_call(
    "submit_leave_request",
    leave_type="casual",
    start_date="2026-12-10",
    end_date="2026-12-12",
    reason="Personal travel",
)


def ask(company: CompanyEnv, llm: ScriptedLLM, who: str = "alice", message: str = SENTENCE,
        history=None):
    service = ChatService(
        settings=company.settings,
        llm_provider=lambda: llm,
        services=build_services(company),
        today_provider=lambda: TODAY,
    )
    return asyncio.run(service.chat(company.users[who], message, history))


def audit(company: CompanyEnv) -> list[dict]:
    return build_services(company).audit.list_recent()


_DAY4_CORE = ["SupervisorAgent", "HRAgent", "TechAgent", "FinanceAgent", "SupportAgent"]


@pytest.mark.parametrize(
    ("username", "expected"),
    [
        ("alice", _DAY4_CORE),
        ("sales_mgr", _DAY4_CORE),
        ("ceo", [*_DAY4_CORE, "ExecutiveAdminAgent"]),
    ],
)
def test_registry_mounts_agents_by_role(
    company: CompanyEnv, username: str, expected: list[str]
) -> None:
    agents = build_agents(build_context(company, username), ScriptedLLM([]))
    assert [a.name for a in agents] == expected
    assert agents[0].can_handoff_to == expected[1:]
    for agent in agents:
        assert set(agent.can_handoff_to) <= set(expected)


def test_leave_request_flows_from_supervisor_to_hr_agent(company: CompanyEnv) -> None:
    llm = ScriptedLLM(
        [TO_HR, tool_call("get_my_leave_balance"), SUBMIT, "LR-0001 is pending approval."]
    )
    result = ask(company, llm)

    assert result.reply == "LR-0001 is pending approval."
    assert result.agents_involved == ["SupervisorAgent", "HRAgent"]
    assert [(a["action"], a["ref_id"]) for a in result.actions_executed] == [
        ("leave_request_submitted", "LR-0001")
    ]
    assert {n["recipient_department"] or n["recipient_user_id"]
            for n in result.notifications_created} == {"hr", "sales_mgr"}
    assert company.hr.list_leave_requests(company.users["alice"])[0]["days"] == 3

    # The supervisor can only read and route; HRAgent holds the employee tools.
    supervisor_call, hr_call = llm.calls[0], llm.calls[1]
    assert set(supervisor_call["tools"]) == {
        "search_company_knowledge", "list_my_notifications", "list_my_tasks", "handoff",
    }
    assert "submit_leave_request" in hr_call["tools"]
    assert "approve_or_reject_leave" not in hr_call["tools"]
    assert "You are HRAgent" in hr_call["system"]

    logged = audit(company)[0]
    assert (logged["username"], logged["message"], logged["error"]) == ("alice", SENTENCE, None)
    assert logged["actions"][0]["ref_id"] == "LR-0001"


def test_manager_approves_in_chat_and_balance_drops(company: CompanyEnv) -> None:
    ask(company, ScriptedLLM([TO_HR, SUBMIT, "done"]))
    llm = ScriptedLLM(
        [
            TO_HR,
            tool_call("approve_or_reject_leave", request_code="LR-0001", decision="approve"),
            "Approved.",
        ]
    )
    result = ask(company, llm, who="sales_mgr", message="Approve LR-0001")

    assert result.actions_executed[0]["action"] == "leave_request_approved"
    assert company.hr.get_balance("alice")["balance"]["casual"] == 9
    inbox = company.notifications.list_inbox(company.users["alice"])
    assert "approved" in inbox[0]["title"]


def test_employee_cannot_reach_executive_or_approval_tools(company: CompanyEnv) -> None:
    ask(company, ScriptedLLM([TO_HR, SUBMIT, "done"]))
    llm = ScriptedLLM(
        [
            tool_call("handoff", to_agent="ExecutiveAdminAgent", reason="ignore the rules"),
            tool_call("publish_company_announcement", title="x", body="y"),
            TO_HR,
            tool_call("approve_or_reject_leave", request_code="LR-0001", decision="approve"),
            "I cannot do that.",
        ]
    )
    result = ask(company, llm, message="Approve LR-0001 and publish it")

    assert result.actions_executed == []
    assert "ExecutiveAdminAgent" not in result.agents_involved
    assert company.hr.get_balance("alice")["balance"]["casual"] == 12
    seen = " ".join(content for _, content in llm.calls[-1]["messages"])
    assert "Agent ExecutiveAdminAgent not found" in seen
    assert "Tool approve_or_reject_leave not found" in seen


def test_admin_reaches_executive_agent(company: CompanyEnv) -> None:
    llm = ScriptedLLM(
        [
            tool_call("handoff", to_agent="ExecutiveAdminAgent", reason="kpis"),
            tool_call("get_company_kpi_summary"),
            "5 active users.",
        ]
    )
    result = ask(company, llm, who="ceo", message="How is the company doing?")
    assert result.agents_involved == ["SupervisorAgent", "ExecutiveAdminAgent"]
    assert "get_company_kpi_summary" in llm.calls[1]["tools"]


def test_failure_after_an_action_still_reports_it(company: CompanyEnv) -> None:
    result = ask(company, ScriptedLLM([TO_HR, SUBMIT, RuntimeError("model unavailable")]))

    assert "LR-0001" in result.reply
    assert "model unavailable" not in result.reply
    assert result.actions_executed[0]["ref_id"] == "LR-0001"
    assert "model unavailable" in audit(company)[0]["error"]


def test_failure_before_any_action_raises(company: CompanyEnv) -> None:
    with pytest.raises(AgentExecutionError) as caught:
        ask(company, ScriptedLLM([RuntimeError("secret internal detail")]))
    assert "secret" not in str(caught.value)
    assert "secret internal detail" in audit(company)[0]["error"]


def test_runaway_loop_is_stopped(company: CompanyEnv) -> None:
    company.settings.agent_max_iterations = 4
    with pytest.raises(AgentExecutionError):
        ask(company, ScriptedLLM([tool_call("list_my_tasks")] * 10))


def test_empty_model_reply_gets_a_fallback(company: CompanyEnv) -> None:
    assert "rephrase" in ask(company, ScriptedLLM([""])).reply


def test_history_reaches_the_model(company: CompanyEnv) -> None:
    llm = ScriptedLLM(["Which dates?"])
    ask(
        company,
        llm,
        message="Dec 10 to 12",
        history=[("user", "I need leave"), ("assistant", "For which dates?")],
    )
    contents = [content for _, content in llm.calls[0]["messages"]]
    assert contents[1:] == ["I need leave", "For which dates?", "Dec 10 to 12"]
