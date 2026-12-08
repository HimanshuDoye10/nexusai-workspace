"""Persistent IT, incident, support, and HR ticketing service backed by MongoDB."""

from datetime import datetime, timezone
from typing import Any, Literal

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.collection import Collection

from app.core.config import Settings
from app.core.security import AuthenticatedUser, is_admin_role
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService

TICKET_DEPARTMENTS: tuple[str, ...] = ("technology", "support", "operations", "hr")
TICKET_TYPES: tuple[str, ...] = ("it", "access", "incident", "customer_support", "grievance")
TICKET_PRIORITIES: tuple[str, ...] = ("P0", "P1", "P2", "P3")
TICKET_STATUSES: tuple[str, ...] = ("open", "in_progress", "resolved", "closed")

TicketDepartmentType = Literal["technology", "support", "operations", "hr"]
TicketKindType = Literal["it", "access", "incident", "customer_support", "grievance"]
TicketPriorityType = Literal["P0", "P1", "P2", "P3"]
TicketStatusType = Literal["open", "in_progress", "resolved", "closed"]

ALLOWED_TICKET_TRANSITIONS: dict[str, set[str]] = {
    "open": {"open", "in_progress", "resolved", "closed"},
    "in_progress": {"in_progress", "open", "resolved", "closed"},
    "resolved": {"resolved", "in_progress", "open", "closed"},
    "closed": {"closed"},
}

_DEFAULT_DEPT_AGENTS: dict[str, str] = {
    "technology": "TechAgent",
    "support": "SupportAgent",
    "operations": "OperationsAgent",
    "hr": "HRAgent",
}


class TicketService:
    """Manages IT, incident, customer support, and HR tickets in MongoDB with RBAC."""

    def __init__(
        self,
        settings: Settings,
        mongo_service: MongoDataService,
        notification_service: NotificationService,
    ) -> None:
        self._settings = settings
        self._mongo = mongo_service
        self._notifications = notification_service
        self._indexes_initialized = False

    # ---------- storage helpers ----------

    def _tickets(self) -> Collection:
        col = self._mongo.collection(self._settings.mongo_tickets_collection)
        if not self._indexes_initialized:
            col.create_index("ticket_code", unique=True)
            col.create_index(
                [("department", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)]
            )
            col.create_index("created_by")
            col.create_index("linked_ticket_id")
            self._indexes_initialized = True
        return col

    def _next_ticket_code(self) -> str:
        doc = self._mongo.collection("counters").find_one_and_update(
            {"_id": "ticket_seq"},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        seq = int((doc or {}).get("seq", 1))
        return f"TKT-{seq:04d}"

    @staticmethod
    def _to_ticket_dict(doc: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(doc["_id"]),
            "ticket_code": doc.get("ticket_code", ""),
            "department": doc.get("department", ""),
            "ticket_type": doc.get("ticket_type", "it"),
            "priority": doc.get("priority", "P2"),
            "title": doc.get("title", ""),
            "description": doc.get("description", ""),
            "status": doc.get("status", "open"),
            "created_by": doc.get("created_by", ""),
            "assigned_agent": doc.get("assigned_agent"),
            "assignee": doc.get("assignee"),
            "linked_ticket_id": doc.get("linked_ticket_id"),
            "task_code": doc.get("task_code"),
            "resolution_note": doc.get("resolution_note", ""),
            "updated_by": doc.get("updated_by"),
            "created_at": doc.get("created_at", ""),
            "updated_at": doc.get("updated_at", ""),
        }

    @staticmethod
    def _build_lookup_query(ticket_id_or_code: str) -> dict[str, Any]:
        cleaned = ticket_id_or_code.strip()
        if cleaned.upper().startswith("TKT-"):
            return {"ticket_code": cleaned.upper()}
        try:
            return {"_id": ObjectId(cleaned)}
        except InvalidId as exc:
            raise ValueError(
                "Invalid ticket identifier. Provide a MongoDB ObjectId or TKT-XXXX code."
            ) from exc

    @staticmethod
    def _build_visibility_filter(
        user: AuthenticatedUser,
        department_filter: str | None = None,
        status_filter: str | None = None,
    ) -> dict[str, Any]:
        clean_dept_filter: str | None = None
        if department_filter is not None:
            clean_dept_filter = department_filter.strip().lower()
            if clean_dept_filter not in TICKET_DEPARTMENTS:
                raise ValueError(
                    f"Invalid ticket department '{department_filter}'. "
                    f"Allowed: {', '.join(TICKET_DEPARTMENTS)}"
                )

        clean_status_filter: str | None = None
        if status_filter is not None:
            clean_status_filter = status_filter.strip().lower()
            if clean_status_filter not in TICKET_STATUSES:
                raise ValueError(
                    f"Invalid ticket status '{status_filter}'. "
                    f"Allowed: {', '.join(TICKET_STATUSES)}"
                )

        clauses: list[dict[str, Any]] = []
        user_dept = user.department.strip().lower()
        if not is_admin_role(user.role):
            if user.role == "manager" and user_dept in TICKET_DEPARTMENTS:
                clauses.append(
                    {
                        "$or": [
                            {"department": user_dept},
                            {"created_by": user.username},
                            {"assignee": user.username},
                        ]
                    }
                )
            else:
                clauses.append(
                    {
                        "$or": [
                            {"created_by": user.username},
                            {"assignee": user.username},
                        ]
                    }
                )

        if clean_dept_filter is not None:
            clauses.append({"department": clean_dept_filter})
        if clean_status_filter is not None:
            clauses.append({"status": clean_status_filter})

        if not clauses:
            return {}
        if len(clauses) == 1:
            return clauses[0]
        return {"$and": clauses}

    # ---------- writes & reads ----------

    def create_ticket(
        self,
        user: AuthenticatedUser,
        department: str,
        ticket_type: str,
        priority: str,
        title: str,
        description: str,
        assigned_agent: str | None = None,
        linked_ticket_id: str | None = None,
        task_code: str | None = None,
    ) -> dict[str, Any]:
        """Create a persistent ticket and emit department (and P0 executive) notifications."""
        clean_dept = department.strip().lower()
        if clean_dept not in TICKET_DEPARTMENTS:
            raise ValueError(
                f"Invalid ticket department '{department}'. Allowed: {', '.join(TICKET_DEPARTMENTS)}"
            )

        clean_type = ticket_type.strip().lower()
        if clean_type not in TICKET_TYPES:
            raise ValueError(
                f"Invalid ticket_type '{ticket_type}'. Allowed: {', '.join(TICKET_TYPES)}"
            )

        clean_priority = priority.strip().upper()
        if clean_priority not in TICKET_PRIORITIES:
            raise ValueError(
                f"Invalid priority '{priority}'. Allowed: {', '.join(TICKET_PRIORITIES)}"
            )

        clean_title = title.strip()
        if len(clean_title) < 3:
            raise ValueError("Ticket title must be at least 3 non-whitespace characters.")

        clean_desc = description.strip()
        if not clean_desc:
            raise ValueError("Ticket description cannot be empty.")

        clean_agent = (
            assigned_agent.strip()
            if assigned_agent and assigned_agent.strip()
            else _DEFAULT_DEPT_AGENTS[clean_dept]
        )
        clean_link = linked_ticket_id.strip().upper() if linked_ticket_id and linked_ticket_id.strip() else None
        clean_task = task_code.strip().upper() if task_code and task_code.strip() else None

        col = self._tickets()
        ticket_code = self._next_ticket_code()
        now = datetime.now(timezone.utc).isoformat()
        record: dict[str, Any] = {
            "ticket_code": ticket_code,
            "department": clean_dept,
            "ticket_type": clean_type,
            "priority": clean_priority,
            "title": clean_title,
            "description": clean_desc,
            "status": "open",
            "created_by": user.username,
            "assigned_agent": clean_agent,
            "assignee": None,
            "linked_ticket_id": clean_link,
            "task_code": clean_task,
            "resolution_note": "",
            "updated_by": user.username,
            "created_at": now,
            "updated_at": now,
        }
        inserted = col.insert_one(record)
        record["_id"] = inserted.inserted_id

        result = self._to_ticket_dict(record)
        result["notifications"] = self._notify_creation(result, clean_agent)
        return result

    def _notify_creation(self, ticket: dict[str, Any], sender_agent: str) -> list[dict[str, Any]]:
        code = ticket["ticket_code"]
        prio = ticket["priority"]
        dept = ticket["department"]
        title = f"[{prio}] Ticket {code}: {ticket['title']}"
        message = (
            f"{ticket['created_by']} created {ticket['ticket_type']} ticket {code} "
            f"in {dept} ({prio}): {ticket['description']}"
        )
        ref = {
            "ref_collection": self._settings.mongo_tickets_collection,
            "ref_id": code,
        }
        sent = [self._notifications.notify_department(dept, sender_agent, title, message, **ref)]
        if prio == "P0" and dept != "executive":
            sent.append(
                self._notifications.notify_department(
                    "executive",
                    sender_agent,
                    f"[P0 ESCALATION] {code}: {ticket['title']}",
                    message,
                    **ref,
                )
            )
        return sent

    def list_tickets(
        self,
        user: AuthenticatedUser,
        department_filter: str | None = None,
        status_filter: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List tickets visible to the authenticated user according to RBAC rules."""
        col = self._tickets()
        query = self._build_visibility_filter(
            user,
            department_filter=department_filter,
            status_filter=status_filter,
        )
        cursor = (
            col.find(query)
            .sort([("created_at", DESCENDING), ("ticket_code", DESCENDING)])
            .limit(limit)
        )
        return [self._to_ticket_dict(doc) for doc in cursor]

    def get_ticket(self, user: AuthenticatedUser, ticket_code: str) -> dict[str, Any]:
        """Fetch one ticket if it exists and lies within the signed-in user's RBAC scope."""
        doc = self._tickets().find_one(self._build_lookup_query(ticket_code))
        if not doc:
            raise LookupError(f"Ticket '{ticket_code}' not found.")

        user_dept = user.department.strip().lower()
        visible = (
            is_admin_role(user.role)
            or doc.get("created_by") == user.username
            or doc.get("assignee") == user.username
            or (
                user.role == "manager"
                and user_dept in TICKET_DEPARTMENTS
                and doc.get("department") == user_dept
            )
        )
        if not visible:
            raise PermissionError("You are not authorized to access this ticket.")
        return self._to_ticket_dict(doc)

    def _authorize_update(
        self,
        user: AuthenticatedUser,
        doc: dict[str, Any],
        *,
        status: str | None,
        assignee: str | None,
    ) -> None:
        is_admin = is_admin_role(user.role)
        user_dept = user.department.strip().lower()
        is_dept_mgr = user.role == "manager" and user_dept == doc.get("department")
        is_assignee = bool(doc.get("assignee")) and doc.get("assignee") == user.username
        if is_admin or is_dept_mgr or is_assignee:
            return

        is_creator = doc.get("created_by") == user.username
        if not is_creator:
            raise PermissionError("You are not authorized to update this ticket.")

        if doc.get("ticket_type") == "incident":
            raise PermissionError(
                "Only Technology/Admin staff or an assignee may update incident tickets."
            )
        if assignee is not None:
            raise PermissionError("Requesters cannot assign or reassign tickets.")
        if status is not None and status != "closed":
            raise PermissionError(
                "Requesters may only add notes or close their own non-incident tickets."
            )

    def update_ticket(
        self,
        user: AuthenticatedUser,
        ticket_code: str,
        status: str | None = None,
        resolution_note: str | None = None,
        linked_ticket_id: str | None = None,
        assignee: str | None = None,
    ) -> dict[str, Any]:
        """Update ticket status, resolution note, linked ticket, or assignee."""
        if (
            status is None
            and resolution_note is None
            and linked_ticket_id is None
            and assignee is None
        ):
            raise ValueError("Provide at least one field to update on the ticket.")

        clean_status: str | None = None
        if status is not None:
            clean_status = status.strip().lower()
            if clean_status not in TICKET_STATUSES:
                raise ValueError(
                    f"Invalid ticket status '{status}'. Allowed: {', '.join(TICKET_STATUSES)}"
                )

        col = self._tickets()
        lookup = self._build_lookup_query(ticket_code)
        doc = col.find_one(lookup)
        if not doc:
            raise LookupError(f"Ticket '{ticket_code}' not found.")

        self._authorize_update(user, doc, status=clean_status, assignee=assignee)

        updates: dict[str, Any] = {
            "updated_by": user.username,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

        if clean_status is not None:
            current_status = doc.get("status", "open")
            allowed_next = ALLOWED_TICKET_TRANSITIONS.get(current_status, set(TICKET_STATUSES))
            if clean_status not in allowed_next:
                raise ValueError(
                    f"Invalid status transition from '{current_status}' to '{clean_status}'."
                )
            updates["status"] = clean_status

        if resolution_note is not None:
            updates["resolution_note"] = resolution_note.strip()
        if linked_ticket_id is not None:
            clean_link = linked_ticket_id.strip().upper()
            updates["linked_ticket_id"] = clean_link or None
        if assignee is not None:
            clean_assignee = assignee.strip().lower()
            updates["assignee"] = clean_assignee or None

        col.update_one({"_id": doc["_id"]}, {"$set": updates})
        updated = col.find_one({"_id": doc["_id"]})
        if not updated:
            raise LookupError(f"Ticket '{ticket_code}' not found.")

        result = self._to_ticket_dict(updated)
        notifs: list[dict[str, Any]] = []
        if clean_status is not None and updated.get("created_by") != user.username:
            code = result["ticket_code"]
            sender = result.get("assigned_agent") or _DEFAULT_DEPT_AGENTS.get(
                result["department"], "TechAgent"
            )
            note_suffix = f" Note: {result['resolution_note']}" if result["resolution_note"] else ""
            notifs.append(
                self._notifications.notify_user(
                    result["created_by"],
                    sender,
                    f"Ticket {code} updated to {clean_status}",
                    f"{user.username} updated {code} ({result['title']}) to '{clean_status}'.{note_suffix}",
                    ref_collection=self._settings.mongo_tickets_collection,
                    ref_id=code,
                )
            )
        result["notifications"] = notifs
        return result

    def link_tickets(self, parent_code: str, child_code: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Bidirectionally link two tickets (e.g., Support ticket <-> Technology escalation)."""
        parent_clean = parent_code.strip().upper()
        child_clean = child_code.strip().upper()
        if not parent_clean or not child_clean:
            raise ValueError("Both parent_code and child_code are required.")
        if parent_clean == child_clean:
            raise ValueError("Cannot link a ticket to itself.")

        col = self._tickets()
        parent_doc = col.find_one({"ticket_code": parent_clean})
        if not parent_doc:
            raise LookupError(f"Ticket '{parent_code}' not found.")
        child_doc = col.find_one({"ticket_code": child_clean})
        if not child_doc:
            raise LookupError(f"Ticket '{child_code}' not found.")

        now = datetime.now(timezone.utc).isoformat()
        col.update_one(
            {"_id": parent_doc["_id"]},
            {"$set": {"linked_ticket_id": child_clean, "updated_at": now}},
        )
        col.update_one(
            {"_id": child_doc["_id"]},
            {"$set": {"linked_ticket_id": parent_clean, "updated_at": now}},
        )

        refreshed_parent = col.find_one({"_id": parent_doc["_id"]}) or parent_doc
        refreshed_child = col.find_one({"_id": child_doc["_id"]}) or child_doc
        return self._to_ticket_dict(refreshed_parent), self._to_ticket_dict(refreshed_child)
