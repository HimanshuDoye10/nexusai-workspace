"""Tests for Task 3.5 — HRAgent tools and role scoping."""

import asyncio
import json
from datetime import date

import pytest

from app.agents.hr_agent import build_hr_agent, build_hr_tools
from tests.agent_helpers import (
    FakeVectorService,
    ScriptedLLM,
    build_context,
    call,
    tool_map,
)
from tests.conftest import CompanyEnv

SELF_SERVICE = {
    "search_hr_policy",
    "get_my_leave_balance",
    "submit_leave_request",
    "list_leave_requests",
    "get_employee_profile",
    "log_hr_grievance_or_ticket",
}
ALL_NINE = SELF_SERVICE | {
    "approve_or_reject_leave",
    "trigger_new_hire_it_onboarding",
    "send_hr_notification",
}
LEAVE_ARGS = {
    "leave_type": "casual",
    "start_date": "2026-12-10",
    "end_date": "2026-12-12",
    "reason": "Personal travel",
}


def run(context, name: str, **kwargs) -> str:
    return asyncio.run(call(tool_map(build_hr_tools(context))[name], **kwargs))


@pytest.mark.parametrize(
    ("username", "expected"),
    [
        ("alice", SELF_SERVICE),
        ("sales_mgr", SELF_SERVICE | {"approve_or_reject_leave"}),
        ("hr_mgr", ALL_NINE),
        ("ceo", ALL_NINE),
    ],
)
def test_tools_depend_on_role(company: CompanyEnv, username: str, expected: set[str]) -> None:
    assert set(tool_map(build_hr_tools(build_context(company, username)))) == expected


def test_reporting_employee_with_direct_reports_can_approve(company: CompanyEnv) -> None:
    company.mongo.collection(company.settings.mongo_users_collection).update_one(
        {"username": "bob"}, {"$set": {"manager_id": "alice"}}
    )
    assert "approve_or_reject_leave" in tool_map(build_hr_tools(build_context(company, "alice")))


def test_submit_tool_writes_request_and_records_effects(company: CompanyEnv) -> None:
    context = build_context(company, "alice")
    result = json.loads(run(context, "submit_leave_request", **LEAVE_ARGS))

    assert (result["request_code"], result["days"], result["status"]) == ("LR-0001", 3, "pending")
    assert company.hr.list_leave_requests(company.users["alice"])[0]["request_code"] == "LR-0001"
    assert [(a["action"], a["ref_id"]) for a in context.actions] == [
        ("leave_request_submitted", "LR-0001")
    ]
    assert len(context.notifications) == 2


def test_submit_tool_reports_rule_violations_without_effects(company: CompanyEnv) -> None:
    context = build_context(company, "alice")
    assert "YYYY-MM-DD" in run(
        context, "submit_leave_request", **{**LEAVE_ARGS, "start_date": "Dec 10"}
    )
    assert "at least one day in advance" in run(
        context,
        "submit_leave_request",
        **{**LEAVE_ARGS, "start_date": "2026-12-07", "end_date": "2026-12-07"},
    )
    assert context.actions == [] and context.notifications == []


def test_balance_and_listing_tools(company: CompanyEnv) -> None:
    company.hr.submit_leave(
        company.users["bob"], "casual", date(2026, 12, 15), date(2026, 12, 16), "Move"
    )
    context = build_context(company, "alice")
    run(context, "submit_leave_request", **LEAVE_ARGS)

    assert json.loads(run(context, "get_my_leave_balance"))["available"]["casual"] == 9
    listed = json.loads(run(context, "list_leave_requests"))["requests"]
    assert [r["username"] for r in listed] == ["alice"]
    assert "Invalid status" in run(context, "list_leave_requests", status="done")


def test_decision_tool_needs_the_code_in_the_users_message(company: CompanyEnv) -> None:
    run(build_context(company, "alice"), "submit_leave_request", **LEAVE_ARGS)

    vague = build_context(company, "sales_mgr", "approve whatever is pending")
    assert "PERMISSION DENIED" in run(
        vague, "approve_or_reject_leave", request_code="LR-0001", decision="approve"
    )
    assert company.hr.get_balance("alice")["balance"]["casual"] == 12

    explicit = build_context(company, "sales_mgr", "Approve LR-0001")
    result = json.loads(
        run(explicit, "approve_or_reject_leave", request_code="LR-0001", decision="approve")
    )
    assert result["status"] == "approved"
    assert company.hr.get_balance("alice")["balance"]["casual"] == 9
    assert explicit.actions[0]["action"] == "leave_request_approved"
    assert explicit.notifications[0]["recipient_user_id"] == "alice"


def test_profile_tool_defaults_to_self_and_is_scoped(company: CompanyEnv) -> None:
    context = build_context(company, "alice")
    assert json.loads(run(context, "get_employee_profile"))["username"] == "alice"
    assert "PERMISSION DENIED" in run(context, "get_employee_profile", username="bob")


def test_grievance_is_visible_to_hr_but_not_other_managers(company: CompanyEnv) -> None:
    context = build_context(company, "alice")
    result = json.loads(
        run(
            context,
            "log_hr_grievance_or_ticket",
            subject="Workload concern",
            description="Private details here.",
        )
    )
    code = result["task_code"]

    def tasks_for(who: str) -> list[str]:
        return [t["task_code"] for t in company.tasks.list_tasks(company.users[who])]

    assert code in tasks_for("hr_mgr")
    assert code in tasks_for("alice")
    assert code not in tasks_for("sales_mgr")
    inbox = company.notifications.list_inbox(company.users["hr_mgr"])
    assert code in inbox[0]["message"]
    assert "Private details" not in inbox[0]["message"]
    assert context.actions[0]["action"] == "hr_ticket_logged"


def test_new_hire_onboarding_creates_task_for_tech_agent(company: CompanyEnv) -> None:
    context = build_context(company, "hr_mgr")
    assert "not found" in run(context, "trigger_new_hire_it_onboarding", employee_username="zed")

    result = json.loads(
        run(context, "trigger_new_hire_it_onboarding", employee_username="alice")
    )
    task = company.tasks.list_tasks(company.users["ceo"])[0]
    assert (task["task_code"], task["to_agent"], task["department"]) == (
        result["task_code"], "TechAgent", "technology",
    )
    assert task["payload"]["employee_username"] == "alice"
    assert context.notifications[0]["recipient_department"] == "technology"


def test_policy_search_is_permission_filtered(company: CompanyEnv) -> None:
    vector = FakeVectorService()
    run(build_context(company, "alice", vector=vector), "search_hr_policy", query="casual leave")
    assert vector.searches[0]["filters"] is not None


def test_agent_configuration(company: CompanyEnv) -> None:
    agent = build_hr_agent(build_context(company, "alice"), ScriptedLLM([]))
    assert agent.name == "HRAgent"
    assert agent.can_handoff_to == ["SupervisorAgent"]
    assert agent.allow_parallel_tool_calls is False
    assert "Monday, 2026-12-07" in agent.system_prompt
    assert "alice" in agent.system_prompt
