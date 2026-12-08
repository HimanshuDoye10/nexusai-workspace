"""Unit and live MongoDB tests for Task 4.2 (app/services/ticket_service.py)."""

from unittest.mock import MagicMock

import pytest
from bson import ObjectId

from app.core.config import Settings
from app.core.security import AuthenticatedUser
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService
from app.services.ticket_service import TicketService

CEO = AuthenticatedUser(id="1", username="ceo", role="ceo", department="executive")
CTO = AuthenticatedUser(id="2", username="cto", role="cto", department="executive")
TECH_MGR = AuthenticatedUser(id="3", username="tech_mgr", role="manager", department="technology")
SUPPORT_MGR = AuthenticatedUser(
    id="4", username="support_mgr", role="manager", department="support"
)
SALES_MGR = AuthenticatedUser(id="5", username="sales_mgr", role="manager", department="sales")
ALICE = AuthenticatedUser(id="6", username="alice", role="employee", department="sales")
BOB = AuthenticatedUser(id="7", username="bob", role="employee", department="technology")


def test_ticket_service_validation_and_error_paths() -> None:
    fake_col = MagicMock()
    fake_mongo = MagicMock()
    fake_mongo.collection.return_value = fake_col
    fake_notif = MagicMock()
    svc = TicketService(Settings(_env_file=None), fake_mongo, fake_notif)
    svc._indexes_initialized = True

    with pytest.raises(ValueError, match="Invalid ticket department"):
        svc.create_ticket(ALICE, "sales", "it", "P2", "VPN broken", "Cannot connect")

    with pytest.raises(ValueError, match="Invalid ticket_type"):
        svc.create_ticket(ALICE, "technology", "refund", "P2", "VPN broken", "Cannot connect")

    with pytest.raises(ValueError, match="Invalid priority"):
        svc.create_ticket(ALICE, "technology", "it", "P9", "VPN broken", "Cannot connect")

    with pytest.raises(ValueError, match="at least 3"):
        svc.create_ticket(ALICE, "technology", "it", "P2", "  x ", "Description")

    with pytest.raises(ValueError, match="description cannot be empty"):
        svc.create_ticket(ALICE, "technology", "it", "P2", "Valid title", "   ")

    with pytest.raises(ValueError, match="Invalid ticket department"):
        svc.list_tickets(CEO, department_filter="marketing")

    with pytest.raises(ValueError, match="Invalid ticket status"):
        svc.list_tickets(CEO, status_filter="archived")

    with pytest.raises(ValueError, match="Provide at least one field"):
        svc.update_ticket(CEO, "TKT-0001")

    with pytest.raises(ValueError, match="Invalid ticket status"):
        svc.update_ticket(CEO, "TKT-0001", status="done")

    with pytest.raises(ValueError, match="Invalid ticket identifier"):
        svc.update_ticket(CEO, "not-valid-id", status="in_progress")

    fake_col.find_one.return_value = None
    with pytest.raises(LookupError, match="not found"):
        svc.update_ticket(CEO, "TKT-9999", status="in_progress")

    # Closed ticket cannot reopen
    fake_col.find_one.return_value = {
        "_id": ObjectId(),
        "ticket_code": "TKT-0001",
        "department": "technology",
        "ticket_type": "it",
        "priority": "P2",
        "title": "Laptop issue",
        "status": "closed",
        "created_by": "alice",
        "assignee": None,
    }
    with pytest.raises(ValueError, match="Invalid status transition"):
        svc.update_ticket(CEO, "TKT-0001", status="open")

    # Permission guards on open IT ticket
    fake_col.find_one.return_value = {
        "_id": ObjectId(),
        "ticket_code": "TKT-0002",
        "department": "technology",
        "ticket_type": "it",
        "priority": "P2",
        "title": "Laptop setup",
        "status": "open",
        "created_by": "alice",
        "assignee": None,
    }
    with pytest.raises(PermissionError, match="not authorized"):
        svc.update_ticket(BOB, "TKT-0002", status="in_progress")
    with pytest.raises(PermissionError, match="not authorized"):
        svc.update_ticket(SALES_MGR, "TKT-0002", status="in_progress")
    with pytest.raises(PermissionError, match="cannot assign"):
        svc.update_ticket(ALICE, "TKT-0002", assignee="bob")
    with pytest.raises(PermissionError, match="close their own non-incident"):
        svc.update_ticket(ALICE, "TKT-0002", status="in_progress")

    # Incident cannot be modified by creator
    fake_col.find_one.return_value["ticket_type"] = "incident"
    with pytest.raises(PermissionError, match="incident tickets"):
        svc.update_ticket(ALICE, "TKT-0002", status="closed")

    # Ticket linking validations
    with pytest.raises(ValueError, match="required"):
        svc.link_tickets("", "TKT-0002")
    with pytest.raises(ValueError, match="Cannot link a ticket to itself"):
        svc.link_tickets("TKT-0001", "tkt-0001")
    fake_col.find_one.return_value = None
    with pytest.raises(LookupError, match="not found"):
        svc.link_tickets("TKT-0001", "TKT-0002")


def test_live_mongodb_ticket_lifecycle_rbac_and_linking() -> None:
    db_name = "test_task4_2_tickets_db"
    settings = Settings(mongo_db_name=db_name)
    mongo_svc = MongoDataService(settings)
    assert mongo_svc.ping() is True, "Local MongoDB must be running for Task 4.2 live test."

    notif_svc = NotificationService(settings, mongo_svc)
    ticket_svc = TicketService(settings, mongo_svc, notif_svc)

    try:
        mongo_svc.client.drop_database(db_name)

        t1 = ticket_svc.create_ticket(
            user=ALICE,
            department="technology",
            ticket_type="it",
            priority="P2",
            title="Need Okta MFA reset",
            description="Replaced phone and need new Okta Verify QR code.",
        )
        t2 = ticket_svc.create_ticket(
            user=BOB,
            department="technology",
            ticket_type="access",
            priority="P2",
            title="Request staging Qdrant read token",
            description="Need read token for vector benchmark script.",
        )
        t3 = ticket_svc.create_ticket(
            user=SUPPORT_MGR,
            department="support",
            ticket_type="customer_support",
            priority="P1",
            title="Globex PDF upload returning 502",
            description="Customer fails when uploading 15MB PDF files.",
        )
        p0 = ticket_svc.create_ticket(
            user=TECH_MGR,
            department="technology",
            ticket_type="incident",
            priority="P0",
            title="Production API gateway crash on /retrieve",
            description="5xx surge across EU cluster after gateway deploy.",
            task_code="TASK-0007",
        )

        assert [t1["ticket_code"], t2["ticket_code"], t3["ticket_code"], p0["ticket_code"]] == [
            "TKT-0001",
            "TKT-0002",
            "TKT-0003",
            "TKT-0004",
        ]
        assert t1["assigned_agent"] == "TechAgent"
        assert t3["assigned_agent"] == "SupportAgent"
        assert p0["task_code"] == "TASK-0007"

        # Indexes were created cleanly
        indexes = ticket_svc._tickets().index_information()
        assert any("ticket_code" in idx["key"][0] for idx in indexes.values())

        # P0 incident emitted both technology AND executive notifications
        p0_depts = {n["recipient_department"] for n in p0["notifications"]}
        assert p0_depts == {"technology", "executive"}
        ceo_inbox = notif_svc.list_inbox(CEO, limit=20)
        assert any("[P0 ESCALATION] TKT-0004" in n["title"] for n in ceo_inbox)
        alice_inbox = notif_svc.list_inbox(ALICE, limit=20)
        assert not any("TKT-0004" in n["title"] for n in alice_inbox)

        # RBAC visibility isolation across roles
        assert [t["ticket_code"] for t in ticket_svc.list_tickets(ALICE)] == ["TKT-0001"]
        assert [t["ticket_code"] for t in ticket_svc.list_tickets(BOB)] == ["TKT-0002"]
        assert ticket_svc.list_tickets(SALES_MGR) == []
        assert [t["ticket_code"] for t in ticket_svc.list_tickets(SUPPORT_MGR)] == ["TKT-0003"]
        tech_codes = {t["ticket_code"] for t in ticket_svc.list_tickets(TECH_MGR)}
        assert tech_codes == {"TKT-0001", "TKT-0002", "TKT-0004"}
        ceo_codes = {t["ticket_code"] for t in ticket_svc.list_tickets(CEO)}
        assert ceo_codes == {"TKT-0001", "TKT-0002", "TKT-0003", "TKT-0004"}
        assert [
            t["ticket_code"]
            for t in ticket_svc.list_tickets(CTO, department_filter="support", status_filter="open")
        ] == ["TKT-0003"]

        # Assign TKT-0001 to Bob -> Bob sees & updates it; Alice receives notification
        assigned = ticket_svc.update_ticket(TECH_MGR, "TKT-0001", assignee="Bob")
        assert assigned["assignee"] == "bob"
        assert {t["ticket_code"] for t in ticket_svc.list_tickets(BOB)} == {"TKT-0001", "TKT-0002"}

        resolved = ticket_svc.update_ticket(
            BOB,
            "tkt-0001",
            status="resolved",
            resolution_note="Reset Okta MFA token and verified login.",
        )
        assert resolved["status"] == "resolved"
        assert resolved["updated_by"] == "bob"
        alice_inbox = notif_svc.list_inbox(ALICE, limit=20)
        assert any("Ticket TKT-0001 updated to resolved" in n["title"] for n in alice_inbox)

        # Requester Alice may close her own resolved non-incident ticket
        closed = ticket_svc.update_ticket(ALICE, str(ObjectId(t1["id"])), status="closed")
        assert closed["status"] == "closed"

        # Bidirectional ticket linking between Support TKT-0003 and Tech P0 TKT-0004
        parent, child = ticket_svc.link_tickets("tkt-0003", "tkt-0004")
        assert parent["linked_ticket_id"] == "TKT-0004"
        assert child["linked_ticket_id"] == "TKT-0003"
    finally:
        mongo_svc.client.drop_database(db_name)
        mongo_svc.close()
