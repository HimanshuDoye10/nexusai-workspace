"""Tests for Task 3.2 — leave business rules in HRService (live MongoDB)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from tests.conftest import CompanyEnv


def d(day: int, month: int = 12) -> date:
    return date(2026, month, day)


def submit(company: CompanyEnv, who: str = "alice", leave_type: str = "casual",
           start: date = d(10), end: date = d(12), reason: str = "Personal travel") -> dict:
    return company.hr.submit_leave(company.users[who], leave_type, start, end, reason)


def test_submit_creates_pending_request_and_notifies_hr_and_manager(company: CompanyEnv) -> None:
    request = submit(company)

    assert request["request_code"] == "LR-0001"
    assert request["days"] == 3  # calendar days, inclusive; Dec 12 is a Saturday
    assert request["status"] == "pending"
    assert (request["username"], request["department"], request["manager_id"]) == (
        "alice", "sales", "sales_mgr",
    )
    assert (request["start_date"], request["end_date"]) == ("2026-12-10", "2026-12-12")

    recipients = {
        (n["recipient_department"], n["recipient_user_id"]) for n in request["notifications"]
    }
    assert recipients == {("hr", None), (None, "sales_mgr")}
    assert all(n["ref_id"] == "LR-0001" for n in request["notifications"])

    balance = company.hr.get_balance("alice")
    assert balance["balance"]["casual"] == 12  # nothing deducted until approval
    assert balance["pending"]["casual"] == 3
    assert balance["available"]["casual"] == 9


@pytest.mark.parametrize(
    ("leave_type", "start", "end", "reason", "message"),
    [
        ("holiday", d(10), d(12), "trip", "Unknown leave type"),
        ("casual", d(12), d(10), "trip", "before the start date"),
        ("casual", d(7), d(7), "trip", "at least one day in advance"),
        ("earned", d(1), d(2), "trip", "at least one day in advance"),
        ("sick", d(29, 11), d(29, 11), "flu", "more than 7 days"),
        ("casual", d(21), date(2027, 1, 2), "trip", "Insufficient casual leave"),
        ("casual", d(10), d(12), "   ", "reason is required"),
    ],
)
def test_submit_rejects_rule_violations(
    company: CompanyEnv, leave_type: str, start: date, end: date, reason: str, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        submit(company, leave_type=leave_type, start=start, end=end, reason=reason)
    assert company.hr.list_leave_requests(company.users["ceo"]) == []


def test_sick_leave_may_be_filed_up_to_seven_days_late(company: CompanyEnv) -> None:
    request = submit(company, leave_type="sick", start=d(30, 11), end=d(1), reason="Flu")
    assert request["days"] == 2


def test_overlapping_requests_are_refused_until_the_earlier_one_is_rejected(
    company: CompanyEnv,
) -> None:
    first = submit(company)
    with pytest.raises(ValueError, match="overlaps LR-0001"):
        submit(company, start=d(12), end=d(14))

    company.hr.decide_leave(company.users["sales_mgr"], first["request_code"], "reject")
    assert submit(company, start=d(12), end=d(14))["status"] == "pending"


def test_pending_requests_reserve_balance(company: CompanyEnv) -> None:
    submit(company, start=d(21), end=d(28))  # 8 of 12 casual days
    with pytest.raises(ValueError, match="Insufficient casual leave"):
        submit(company, start=d(10), end=d(14))  # 5 more would be 13


def test_simultaneous_submissions_cannot_overbook(company: CompanyEnv) -> None:
    def attempt(index: int) -> bool:
        try:
            submit(company, start=date(2027, index + 1, 1), end=date(2027, index + 1, 3))
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(attempt, range(6)))

    assert sum(outcomes) == 4  # 4 x 3 days = 12 casual days
    assert company.hr.get_balance("alice")["available"]["casual"] == 0


def test_manager_approval_deducts_balance_once_and_notifies_employee(
    company: CompanyEnv,
) -> None:
    code = submit(company)["request_code"]
    decided = company.hr.decide_leave(
        company.users["sales_mgr"], code.lower(), "approve", comment="Enjoy"
    )

    assert decided["status"] == "approved"
    assert decided["reviewed_by"] == "sales_mgr"
    assert decided["review_comment"] == "Enjoy"
    assert [n["recipient_user_id"] for n in decided["notifications"]] == ["alice"]
    assert company.hr.get_balance("alice")["balance"]["casual"] == 9
    assert company.hr.get_balance("alice")["pending"]["casual"] == 0

    with pytest.raises(ValueError, match="already approved"):
        company.hr.decide_leave(company.users["hr_mgr"], code, "approve")
    assert company.hr.get_balance("alice")["balance"]["casual"] == 9


def test_simultaneous_approvals_deduct_once(company: CompanyEnv) -> None:
    code = submit(company)["request_code"]

    def approve(who: str) -> bool:
        try:
            company.hr.decide_leave(company.users[who], code, "approve")
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(approve, ["sales_mgr", "hr_mgr", "ceo"] * 2))

    assert sum(outcomes) == 1
    assert company.hr.get_balance("alice")["balance"]["casual"] == 9


def test_rejection_keeps_balance(company: CompanyEnv) -> None:
    code = submit(company)["request_code"]
    decided = company.hr.decide_leave(company.users["hr_mgr"], code, "reject", comment="Release week")
    assert decided["status"] == "rejected"
    balance = company.hr.get_balance("alice")
    assert (balance["balance"]["casual"], balance["available"]["casual"]) == (12, 12)


def test_approval_fails_and_stays_pending_when_balance_no_longer_covers_it(
    company: CompanyEnv,
) -> None:
    code = submit(company)["request_code"]
    company.mongo.collection(company.settings.mongo_users_collection).update_one(
        {"username": "alice"}, {"$set": {"leave_balance.casual": 1}}
    )

    with pytest.raises(ValueError, match="Insufficient casual leave"):
        company.hr.decide_leave(company.users["sales_mgr"], code, "approve")

    request = company.hr.list_leave_requests(company.users["ceo"])[0]
    assert (request["status"], request["reviewed_by"]) == ("pending", None)
    assert company.hr.get_balance("alice")["balance"]["casual"] == 1


@pytest.mark.parametrize("who", ["hr_mgr", "ceo"])
def test_nobody_decides_their_own_leave(company: CompanyEnv, who: str) -> None:
    code = submit(company, who=who)["request_code"]
    with pytest.raises(PermissionError, match="your own"):
        company.hr.decide_leave(company.users[who], code, "approve")


@pytest.mark.parametrize("who", ["bob", "sales_mgr"])
def test_unrelated_users_cannot_decide(company: CompanyEnv, who: str) -> None:
    code = submit(company, who="hr_mgr")["request_code"]
    with pytest.raises(PermissionError):
        company.hr.decide_leave(company.users[who], code, "approve")


def test_leave_over_five_days_needs_hr_or_admin(company: CompanyEnv) -> None:
    code = submit(company, start=d(21), end=d(26))["request_code"]  # 6 days
    with pytest.raises(PermissionError, match="HR Manager"):
        company.hr.decide_leave(company.users["sales_mgr"], code, "approve")
    assert company.hr.decide_leave(company.users["hr_mgr"], code, "approve")["status"] == "approved"


def test_employee_without_manager_goes_to_hr_only(company: CompanyEnv) -> None:
    request = submit(company, who="bob")
    assert request["manager_id"] is None
    assert [n["recipient_department"] for n in request["notifications"]] == ["hr"]
    decided = company.hr.decide_leave(company.users["hr_mgr"], request["request_code"], "approve")
    assert decided["status"] == "approved"


def test_unknown_code_and_decision_are_errors(company: CompanyEnv) -> None:
    with pytest.raises(LookupError):
        company.hr.decide_leave(company.users["ceo"], "LR-9999", "approve")
    code = submit(company)["request_code"]
    with pytest.raises(ValueError, match="'approve' or 'reject'"):
        company.hr.decide_leave(company.users["ceo"], code, "maybe")


def test_list_visibility_by_role(company: CompanyEnv) -> None:
    submit(company, who="alice")
    submit(company, who="bob")
    submit(company, who="sales_mgr")

    def visible(who: str) -> set[str]:
        return {r["username"] for r in company.hr.list_leave_requests(company.users[who])}

    assert visible("alice") == {"alice"}
    assert visible("bob") == {"bob"}
    assert visible("sales_mgr") == {"sales_mgr", "alice"}
    assert visible("hr_mgr") == {"alice", "bob", "sales_mgr"}
    assert visible("ceo") == {"alice", "bob", "sales_mgr"}
    assert company.hr.list_leave_requests(company.users["ceo"], status_filter="approved") == []
    with pytest.raises(ValueError, match="Invalid status"):
        company.hr.list_leave_requests(company.users["ceo"], status_filter="done")


def test_employee_profile_is_scoped_and_hides_secrets(company: CompanyEnv) -> None:
    for viewer in ("alice", "sales_mgr", "hr_mgr", "ceo"):
        profile = company.hr.get_employee_profile(company.users[viewer], "Alice")
        assert profile["username"] == "alice"
        assert profile["manager_id"] == "sales_mgr"
        assert "password_hash" not in profile

    with pytest.raises(PermissionError):
        company.hr.get_employee_profile(company.users["bob"], "alice")
    with pytest.raises(PermissionError):  # does not reveal whether the account exists
        company.hr.get_employee_profile(company.users["bob"], "nobody")
    with pytest.raises(LookupError):
        company.hr.get_employee_profile(company.users["ceo"], "nobody")


def test_role_helpers(company: CompanyEnv) -> None:
    assert company.hr.has_direct_reports("sales_mgr") is True
    assert company.hr.has_direct_reports("bob") is False
    assert company.hr.is_hr_staff(company.users["hr_mgr"]) is True
    assert company.hr.is_hr_staff(company.users["ceo"]) is True
    assert company.hr.is_hr_staff(company.users["sales_mgr"]) is False


@pytest.mark.parametrize("leave_type", ["casual", "earned"])
def test_leave_over_five_days_needs_fourteen_days_notice(
    company: CompanyEnv, leave_type: str
) -> None:
    with pytest.raises(ValueError, match="at least 14 days in advance"):
        submit(company, leave_type=leave_type, start=d(20), end=d(25))  # 6 days, 13 ahead
    assert company.hr.list_leave_requests(company.users["ceo"]) == []

    request = submit(company, leave_type=leave_type, start=d(21), end=d(26))  # 14 ahead
    assert (request["days"], request["status"]) == (6, "pending")


def test_five_days_of_leave_needs_only_one_days_notice(company: CompanyEnv) -> None:
    assert submit(company, start=d(8), end=d(12))["days"] == 5


def test_long_sick_leave_needs_no_advance_notice(company: CompanyEnv) -> None:
    request = submit(company, leave_type="sick", start=d(7), end=d(12), reason="Surgery")
    assert request["days"] == 6


# ---------- back-to-back requests count as one stretch of leave ----------


@pytest.mark.parametrize("second_type", ["casual", "earned"])
def test_back_to_back_requests_cannot_avoid_the_notice_period(
    company: CompanyEnv, second_type: str
) -> None:
    submit(company, start=d(8), end=d(12))  # 5 days: short notice is fine on its own
    with pytest.raises(ValueError, match="LR-0001.*7 days in a row.*at least 14 days in advance"):
        submit(company, leave_type=second_type, start=d(13), end=d(14))
    assert len(company.hr.list_leave_requests(company.users["ceo"])) == 1


def test_booking_in_front_of_existing_leave_is_caught_too(company: CompanyEnv) -> None:
    submit(company, start=d(13), end=d(17))
    with pytest.raises(ValueError, match="at least 14 days in advance"):
        submit(company, start=d(8), end=d(12))


def test_a_chain_of_short_requests_is_added_up(company: CompanyEnv) -> None:
    submit(company, start=d(8), end=d(9))
    submit(company, start=d(10), end=d(11))
    with pytest.raises(ValueError, match="LR-0001, LR-0002.*6 days in a row"):
        submit(company, start=d(12), end=d(13))


def test_a_day_between_requests_keeps_them_separate(company: CompanyEnv) -> None:
    submit(company, start=d(8), end=d(12))
    assert submit(company, start=d(14), end=d(18))["status"] == "pending"


def test_rejected_leave_does_not_extend_a_stretch(company: CompanyEnv) -> None:
    code = submit(company, start=d(8), end=d(12))["request_code"]
    company.hr.decide_leave(company.users["sales_mgr"], code, "reject")
    assert submit(company, start=d(13), end=d(17))["status"] == "pending"


def test_simultaneous_adjoining_requests_cannot_both_pass(company: CompanyEnv) -> None:
    def attempt(start_day: int) -> bool:
        try:
            submit(company, start=d(start_day), end=d(start_day + 2))
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, [8, 11]))

    assert sum(outcomes) == 1


def test_back_to_back_requests_both_need_hr_sign_off(company: CompanyEnv) -> None:
    first = submit(company, start=d(21), end=d(25))
    second = submit(company, start=d(26), end=d(28))

    assert all("sign-off is required" in n["message"] for n in second["notifications"])
    for request in (first, second):
        with pytest.raises(PermissionError, match="8 days in a row.*HR Manager"):
            company.hr.decide_leave(company.users["sales_mgr"], request["request_code"], "approve")
        decided = company.hr.decide_leave(
            company.users["hr_mgr"], request["request_code"], "approve"
        )
        assert decided["status"] == "approved"


def test_extending_already_approved_leave_needs_hr_sign_off(company: CompanyEnv) -> None:
    first = submit(company, start=d(21), end=d(25))["request_code"]
    company.hr.decide_leave(company.users["sales_mgr"], first, "approve")
    second = submit(company, start=d(26), end=d(26))["request_code"]

    with pytest.raises(PermissionError, match="HR Manager"):
        company.hr.decide_leave(company.users["sales_mgr"], second, "approve")


def test_sick_days_count_for_sign_off_but_not_for_notice(company: CompanyEnv) -> None:
    submit(company, leave_type="sick", start=d(7), end=d(11), reason="Flu")
    casual = submit(company, start=d(12), end=d(13))  # accepted without 14 days' notice

    with pytest.raises(PermissionError, match="HR Manager"):
        company.hr.decide_leave(company.users["sales_mgr"], casual["request_code"], "approve")
