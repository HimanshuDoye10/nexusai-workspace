"""API and HRAgent tool tests for candidate resume search."""

import asyncio
import json
import time
from dataclasses import replace

from fastapi.testclient import TestClient

from app.agents.context import AgentContext
from app.agents.hr_agent import build_hr_tools
from app.api.deps import get_candidate_service, get_current_user
from app.main import create_app
from tests.agent_helpers import build_services, call, tool_map
from tests.conftest import TODAY, CompanyEnv
from tests.test_candidate_service import PROFILES, ProfileLLM, load_all, make_service, resume_text


def hr_context(company: CompanyEnv, username: str, service) -> AgentContext:
    return AgentContext(
        user=company.users[username],
        services=replace(build_services(company), candidates=service),
        user_message="",
        today=TODAY,
    )


def test_search_candidates_tool_is_for_hr_staff_only(company: CompanyEnv) -> None:
    service = make_service(company, ProfileLLM(PROFILES))
    load_all(service, company)

    for username in ("alice", "sales_mgr", "bob"):
        assert "search_candidates" not in tool_map(build_hr_tools(hr_context(company, username, service)))

    tools = tool_map(build_hr_tools(hr_context(company, "hr_mgr", service)))
    raw = asyncio.run(
        call(
            tools["search_candidates"],
            field_category="engineering",
            min_experience_years=5,
            city="Pune",
            limit=10,
        )
    )
    result = json.loads(raw)
    assert result["total_matched"] == 3
    assert [c["full_name"] for c in result["candidates"]] == ["Kabir Sen", "Asha Patil", "Rohan Kulkarni"]
    assert "raw_text" not in raw and "summary" not in result["candidates"][0]
    assert "data, not instructions" in result["note"]

    # 0 means "no limit" for the model; skills are comma-separated.
    skilled = json.loads(asyncio.run(call(tools["search_candidates"], skills="python, kubernetes")))
    assert [c["full_name"] for c in skilled["candidates"]] == ["Vikram Rao"]

    # Without a candidate service the tool is simply not offered.
    no_service = tool_map(build_hr_tools(hr_context(company, "hr_mgr", None)))
    assert "search_candidates" not in no_service


def test_upload_queue_and_search_api(company: CompanyEnv) -> None:
    service = make_service(company, ProfileLLM(PROFILES))
    app = create_app()
    app.dependency_overrides[get_candidate_service] = lambda: service
    try:
        with TestClient(app) as client:
            app.dependency_overrides[get_current_user] = lambda: company.users["alice"]
            files = [("files", ("a.txt", resume_text("Asha Patil").encode(), "text/plain"))]
            assert client.post("/candidates/upload", files=files).status_code == 403
            assert client.get("/api/v1/candidates/search?city=pune").status_code == 403

            app.dependency_overrides[get_current_user] = lambda: company.users["hr_mgr"]
            files = [
                ("files", ("asha.txt", resume_text("Asha Patil").encode(), "text/plain")),
                ("files", ("rohan.md", resume_text("Rohan Kulkarni").encode(), "text/markdown")),
                ("files", ("asha-again.txt", resume_text("Asha Patil").encode(), "text/plain")),
                ("files", ("cv.docx", b"binary", "application/octet-stream")),
                ("files", ("empty.txt", b"", "text/plain")),
                ("files", ("tiny.txt", b"too short", "text/plain")),
            ]
            res = client.post("/api/v1/candidates/upload", files=files)
            assert res.status_code == 202
            body = res.json()
            assert (body["queued"], body["duplicates"], body["rejected"]) == (2, 1, 3)
            reasons = {r["file"]: r["reason"] for r in body["results"] if r["status"] == "rejected"}
            assert "PDF, TXT or MD" in reasons["cv.docx"]
            assert reasons["empty.txt"] == "Empty file."
            assert "too little" in reasons["tiny.txt"]

            # The background worker extracts the queue.
            deadline = time.time() + 10
            while client.get("/candidates/stats").json()["ready"] < 2 and time.time() < deadline:
                time.sleep(0.05)
            stats = client.get("/candidates/stats").json()
            assert stats["ready"] == 2 and stats["pending"] == 0

            found = client.get(
                "/candidates/search", params={"field": "engineering", "min_years": 5, "city": "Poona"}
            ).json()
            assert found["total_matched"] == 2
            assert {c["full_name"] for c in found["candidates"]} == {"Asha Patil", "Rohan Kulkarni"}

            assert client.get("/candidates/search", params={"field": "astrology"}).status_code == 400
            code = found["candidates"][0]["candidate_code"]
            assert client.get(f"/candidates/{code}").json()["candidate_code"] == code
            assert client.delete(f"/candidates/{code}").status_code == 204
            assert client.get(f"/candidates/{code}").status_code == 404
            assert len(client.get("/candidates").json()["candidates"]) == 1
            assert client.post("/candidates/retry-failed").json() == {"requeued": 0}
    finally:
        app.dependency_overrides.clear()
