"""Tests for candidate resume extraction, queueing and structured search."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.services.candidate_service import (
    CandidateService,
    clean_profile,
    normalize_city,
    normalize_field,
    parse_profile,
    text_fingerprint,
)
from tests.conftest import TODAY, CompanyEnv


def resume_text(name: str) -> str:
    return f"{name}\nExperienced professional. " + "Worked on many projects. " * 5


class ProfileLLM:
    """Returns a profile chosen by the candidate's name (first line of the resume)."""

    def __init__(self, profiles: dict[str, dict], errors: list[Exception] | None = None):
        self.profiles = profiles
        self.errors = list(errors or [])
        self.prompts: list[str] = []

    async def acomplete(self, prompt: str):
        self.prompts.append(prompt)
        if self.errors:
            raise self.errors.pop(0)
        name = prompt.split("<resume>\n", 1)[1].splitlines()[0]
        return SimpleNamespace(text="Profile:\n" + json.dumps(self.profiles[name]))


def profile(name: str, field: str, years: float | None, city: str, skills: list[str], email: str | None = None):
    return {
        "full_name": name, "email": email or f"{name.lower().replace(' ', '.')}@mail.com",
        "phone": "+91 90000 00000", "current_title": "Engineer", "current_company": "Acme",
        "degree_level": "bachelor", "field_of_study": "Computer Science", "field_category": field,
        "experience_years": years, "city": city, "skills": skills, "summary": f"{name} profile",
    }


PROFILES = {
    "Asha Patil": profile("Asha Patil", "engineering", 6, "Pune, Maharashtra", ["Python", "AWS", "React.js"]),
    "Rohan Kulkarni": profile("Rohan Kulkarni", "Computer Science", 5, "Poona", ["Java", "Spring"]),
    "Meera Shah": profile("Meera Shah", "engineering", 3.5, "Pune", ["Python"]),
    "Vikram Rao": profile("Vikram Rao", "engineering", 9, "Bengaluru", ["Python", "Kubernetes"]),
    "Neha Joshi": profile("Neha Joshi", "commerce", 7, "Pune", ["Excel", "Tally"]),
    "Kabir Sen": profile("Kabir Sen", "engineering", 8, "Pune", ["JavaScript", "Node"]),
}


def make_service(company: CompanyEnv, llm: ProfileLLM) -> CandidateService:
    company.settings.candidate_extraction_pause_seconds = 0
    company.settings.candidate_rate_limit_backoff_seconds = 0
    return CandidateService(company.settings, company.mongo, lambda: llm, today_provider=lambda: TODAY)


def load_all(service: CandidateService, company: CompanyEnv) -> None:
    hr = company.users["hr_mgr"]
    for name in PROFILES:
        assert service.queue_resume(hr, f"{name}.pdf", resume_text(name))["status"] == "queued"
    assert asyncio.run(service.process_pending()) == len(PROFILES)


def test_normalizers() -> None:
    assert normalize_city("Poona") == "pune"
    assert normalize_city(" Pune,  Maharashtra, India ") == "pune"
    assert normalize_city("Bengaluru") == "bangalore"
    assert normalize_city("") is None
    assert normalize_field("Computer Science") == "engineering"
    assert normalize_field("ENGINEERING") == "engineering"
    assert normalize_field("astrology") == "other"
    assert text_fingerprint("A  b\nC") == text_fingerprint("a b c")


def test_clean_profile_validates_every_field() -> None:
    cleaned = clean_profile(
        {"full_name": "  ", "email": "not-an-email", "experience_years": "abc",
         "degree_level": "phd??", "skills": ["Python", "python", " AWS ", 3], "city": None}
    )
    assert cleaned["full_name"] == "Unknown"
    assert cleaned["email"] is None
    assert cleaned["experience_years"] is None
    assert cleaned["degree_level"] == "other"
    assert cleaned["skills"] == ["python", "aws", "3"]
    assert clean_profile({"experience_years": 99})["experience_years"] == 60.0
    assert clean_profile({"experience_years": 0})["experience_years"] == 0.0
    with pytest.raises(ValueError):
        parse_profile("I could not read this resume.")


def test_only_hr_staff_can_touch_candidates(company: CompanyEnv) -> None:
    service = make_service(company, ProfileLLM(PROFILES))
    for username in ("alice", "sales_mgr", "bob"):
        user = company.users[username]
        with pytest.raises(PermissionError):
            service.queue_resume(user, "x.pdf", resume_text("Asha Patil"))
        with pytest.raises(PermissionError):
            service.search(user, city="pune")
        with pytest.raises(PermissionError):
            service.stats(user)
    assert service.can_manage(company.users["hr_mgr"])
    assert service.can_manage(company.users["ceo"])


def test_queue_rejects_empty_and_duplicate_resumes(company: CompanyEnv) -> None:
    service = make_service(company, ProfileLLM(PROFILES))
    hr = company.users["hr_mgr"]
    with pytest.raises(ValueError, match="too little"):
        service.queue_resume(hr, "scan.pdf", "   ")
    first = service.queue_resume(hr, "a.pdf", resume_text("Asha Patil"))
    again = service.queue_resume(hr, "a-copy.pdf", resume_text("Asha Patil").upper())
    assert again == {"status": "duplicate", "candidate_code": first["candidate_code"]}
    assert service.stats(hr)["pending"] == 1


def test_extraction_fills_normalized_fields_and_flags_same_email(company: CompanyEnv) -> None:
    profiles = {**PROFILES, "Asha P": profile("Asha P", "engineering", 6, "Pune", [], email="Asha.Patil@mail.com")}
    llm = ProfileLLM(profiles)
    service = make_service(company, llm)
    hr = company.users["hr_mgr"]
    code = service.queue_resume(hr, "asha.pdf", resume_text("Asha Patil"))["candidate_code"]
    dup = service.queue_resume(hr, "asha2.pdf", resume_text("Asha P"))["candidate_code"]
    asyncio.run(service.process_pending())

    asha = service.get(hr, code)
    assert asha["status"] == "ready"
    assert asha["city"] == "pune" and asha["field_category"] == "engineering"
    assert asha["skills"] == ["python", "aws", "react.js"]
    assert "raw_text" not in asha
    assert TODAY.isoformat() in llm.prompts[0]
    assert "<resume>" in llm.prompts[0] and "untrusted" in llm.prompts[0]

    second = service.get(hr, dup)
    assert second["status"] == "duplicate" and second["duplicate_of"] == code


def test_rate_limits_are_retried_and_other_errors_fail(company: CompanyEnv) -> None:
    llm = ProfileLLM(PROFILES, errors=[RuntimeError("429 RESOURCE_EXHAUSTED"), ValueError("bad json")])
    service = make_service(company, llm)
    hr = company.users["hr_mgr"]
    asha = service.queue_resume(hr, "a.pdf", resume_text("Asha Patil"))["candidate_code"]
    rohan = service.queue_resume(hr, "r.pdf", resume_text("Rohan Kulkarni"))["candidate_code"]
    asyncio.run(service.process_pending())

    # Asha hit the rate limit and went back to the queue; her retry then hit a
    # non-rate-limit error, which fails the resume instead of retrying again.
    failed = service.get(hr, asha)
    assert failed["status"] == "failed" and "bad json" in failed["error"]
    assert service.get(hr, rohan)["status"] == "ready"
    assert len(llm.prompts) == 3

    assert service.retry_failed(hr) == 1
    asyncio.run(service.process_pending())
    assert service.get(hr, asha)["status"] == "ready"
    assert service.get(hr, asha)["error"] is None


def test_rate_limit_retries_stop_after_max_attempts(company: CompanyEnv) -> None:
    company.settings.candidate_max_attempts = 2
    llm = ProfileLLM(PROFILES, errors=[RuntimeError("429")] * 5)
    service = make_service(company, llm)
    hr = company.users["hr_mgr"]
    code = service.queue_resume(hr, "a.pdf", resume_text("Asha Patil"))["candidate_code"]
    asyncio.run(service.process_pending())
    assert service.get(hr, code)["status"] == "failed"
    assert len(llm.prompts) == 2


def test_search_combines_exact_filters(company: CompanyEnv) -> None:
    service = make_service(company, ProfileLLM(PROFILES))
    load_all(service, company)
    hr = company.users["hr_mgr"]

    # "Engineering, 5+ years, Pune": Poona and "Pune, Maharashtra" count; 3.5 years and commerce do not.
    result = service.search(hr, field_category="Engineering", min_experience_years=5, city="Pune")
    names = [c["full_name"] for c in result["candidates"]]
    assert names == ["Kabir Sen", "Asha Patil", "Rohan Kulkarni"]  # most experienced first
    assert result["total_matched"] == 3

    limited = service.search(hr, field_category="engineering", city="pune", limit=2)
    assert limited["total_matched"] == 4 and limited["returned"] == 2

    assert [c["full_name"] for c in service.search(hr, skills=["Java"])["candidates"]] == ["Rohan Kulkarni"]
    react = service.search(hr, skills=["react"])["candidates"]
    assert [c["full_name"] for c in react] == ["Asha Patil"]  # whole word: matches react.js
    both = service.search(hr, skills=["python", "kubernetes"])["candidates"]
    assert [c["full_name"] for c in both] == ["Vikram Rao"]

    capped = service.search(hr, max_experience_years=5, field_category="engineering")
    assert {c["full_name"] for c in capped["candidates"]} == {"Rohan Kulkarni", "Meera Shah"}

    with pytest.raises(ValueError, match="Unknown field"):
        service.search(hr, field_category="astrology")


def test_keyword_search_and_access_log(company: CompanyEnv) -> None:
    service = make_service(company, ProfileLLM(PROFILES))
    load_all(service, company)
    hr = company.users["hr_mgr"]

    hits = service.search(hr, keywords="kubernetes")
    assert [c["full_name"] for c in hits["candidates"]] == ["Vikram Rao"]

    logs = list(company.mongo.collection(company.settings.mongo_candidate_access_logs_collection).find())
    assert len(logs) == 1
    assert logs[0]["username"] == "hr_mgr" and logs[0]["filters"]["keywords"] == "kubernetes"
    assert logs[0]["returned"] == [hits["candidates"][0]["candidate_code"]]


def test_delete_and_stats(company: CompanyEnv) -> None:
    service = make_service(company, ProfileLLM(PROFILES))
    load_all(service, company)
    hr = company.users["hr_mgr"]
    stats = service.stats(hr)
    assert stats["ready"] == len(PROFILES) and stats["worker_running"] is False

    code = service.search(hr, city="bangalore")["candidates"][0]["candidate_code"]
    service.delete(hr, code)
    with pytest.raises(LookupError):
        service.get(hr, code)
    with pytest.raises(LookupError):
        service.delete(hr, code)


def test_background_worker_runs_once_at_a_time(company: CompanyEnv) -> None:
    service = make_service(company, ProfileLLM(PROFILES))
    hr = company.users["hr_mgr"]
    for name in ("Asha Patil", "Meera Shah"):
        service.queue_resume(hr, f"{name}.pdf", resume_text(name))

    async def scenario() -> None:
        assert service.start_worker() is True
        assert service.start_worker() is False  # already running
        while service.worker_running:
            await asyncio.sleep(0.01)

    asyncio.run(scenario())
    assert service.stats(hr)["ready"] == 2
