"""Tests for Task 3.3 — /hr/leaves REST endpoints."""

from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import PyMongoError

from app.api.deps import get_current_user, get_hr_service
from app.main import create_app
from tests.conftest import CompanyEnv

LEAVE = {
    "leave_type": "casual",
    "start_date": "2026-12-10",
    "end_date": "2026-12-12",
    "reason": "Personal travel",
}


@pytest.fixture
def api(company: CompanyEnv) -> Iterator[tuple[TestClient, callable]]:
    app = create_app()
    app.dependency_overrides[get_hr_service] = lambda: company.hr

    def sign_in(username: str) -> None:
        app.dependency_overrides[get_current_user] = lambda: company.users[username]

    with TestClient(app) as client:
        yield client, sign_in
    app.dependency_overrides.clear()


def test_leave_endpoints_require_authentication() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/hr/leaves").status_code == 401
        assert client.post("/hr/leaves", json=LEAVE).status_code == 401
        assert (
            client.patch("/hr/leaves/LR-0001/decision", json={"decision": "approve"}).status_code
            == 401
        )


def test_submit_list_and_decide_over_http(api, company: CompanyEnv) -> None:
    client, sign_in = api

    sign_in("alice")
    created = client.post("/hr/leaves", json=LEAVE)
    assert created.status_code == 201
    assert (created.json()["request_code"], created.json()["status"]) == ("LR-0001", "pending")
    assert created.json()["days"] == 3
    assert client.get("/api/v1/hr/leaves").json()["total"] == 1
    assert client.post("/hr/leaves", json=LEAVE).status_code == 400  # overlap
    assert (
        client.post("/hr/leaves", json={**LEAVE, "leave_type": "sabbatical"}).status_code == 422
    )
    own = client.patch("/hr/leaves/LR-0001/decision", json={"decision": "approve"})
    assert own.status_code == 403

    sign_in("sales_mgr")
    approved = client.patch("/hr/leaves/LR-0001/decision", json={"decision": "approve"})
    assert approved.status_code == 200
    assert (approved.json()["status"], approved.json()["reviewed_by"]) == ("approved", "sales_mgr")
    assert (
        client.patch("/hr/leaves/LR-0001/decision", json={"decision": "reject"}).status_code == 400
    )
    assert (
        client.patch("/hr/leaves/LR-9999/decision", json={"decision": "approve"}).status_code
        == 404
    )
    assert client.get("/hr/leaves?status=approved").json()["total"] == 1
    assert client.get("/hr/leaves?status=nonsense").status_code == 422
    assert company.hr.get_balance("alice")["balance"]["casual"] == 9


def test_database_outage_maps_to_503() -> None:
    app = create_app()
    broken = MagicMock()
    broken.list_leave_requests.side_effect = PyMongoError("down")
    app.dependency_overrides[get_hr_service] = lambda: broken
    app.dependency_overrides[get_current_user] = lambda: MagicMock()
    with TestClient(app) as client:
        assert client.get("/hr/leaves").status_code == 503
