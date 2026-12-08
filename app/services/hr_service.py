"""Leave management rules shared by the REST API and HRAgent."""

import threading
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any

from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.collection import Collection

from app.core.config import Settings
from app.core.security import AuthenticatedUser, is_admin_role
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService

HR_AGENT_NAME = "HRAgent"
LEAVE_TYPES: tuple[str, ...] = ("casual", "sick", "earned")
LEAVE_STATUSES: tuple[str, ...] = ("pending", "approved", "rejected")
HR_SIGNOFF_THRESHOLD_DAYS = 5
SICK_BACKDATE_DAYS = 7
PLANNED_LEAVE_TYPES: tuple[str, ...] = ("casual", "earned")
# Planned leave longer than HR_SIGNOFF_THRESHOLD_DAYS must be requested this far ahead.
EXTENDED_LEAVE_NOTICE_DAYS = 14


class HRService:
    """Owns the `leave_requests` collection and every rule about who may do what."""

    def __init__(
        self,
        settings: Settings,
        mongo_service: MongoDataService,
        notification_service: NotificationService,
        today_provider: Callable[[], date] = date.today,
    ) -> None:
        self._settings = settings
        self._mongo = mongo_service
        self._notifications = notification_service
        self._today = today_provider
        self._indexes_initialized = False
        # Serializes balance checks with writes. Covers one server process; running
        # several workers would need a database-level guard instead.
        self._balance_lock = threading.Lock()

    # ---------- storage helpers ----------

    def _leaves(self) -> Collection:
        col = self._mongo.collection(self._settings.mongo_leave_requests_collection)
        if not self._indexes_initialized:
            col.create_index("request_code", unique=True)
            col.create_index([("username", ASCENDING), ("status", ASCENDING)])
            col.create_index([("status", ASCENDING), ("created_at", DESCENDING)])
            self._indexes_initialized = True
        return col

    def _users(self) -> Collection:
        return self._mongo.collection(self._settings.mongo_users_collection)

    def _require_user(self, username: str) -> dict[str, Any]:
        doc = self._users().find_one({"username": username.strip().lower()})
        if not doc:
            raise LookupError(f"User '{username}' not found.")
        return doc

    def _next_request_code(self) -> str:
        doc = self._mongo.collection("counters").find_one_and_update(
            {"_id": "leave_request_seq"},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return f"LR-{int(doc['seq']):04d}"

    @staticmethod
    def _to_dict(doc: dict[str, Any]) -> dict[str, Any]:
        record = {key: value for key, value in doc.items() if key != "_id"}
        record["id"] = str(doc["_id"])
        return record

    # ---------- role helpers ----------

    @staticmethod
    def is_hr_staff(user: AuthenticatedUser) -> bool:
        """CEO/CTO or the HR Manager: company-wide leave authority."""
        return is_admin_role(user.role) or (
            user.role == "manager" and user.department == "hr"
        )

    def _direct_reports(self, username: str) -> list[str]:
        return [
            doc["username"]
            for doc in self._users().find({"manager_id": username}, {"username": 1})
        ]

    def has_direct_reports(self, username: str) -> bool:
        return bool(self._direct_reports(username))

    # ---------- leave arithmetic ----------

    def _stretch(
        self, username: str, start: date, end: date, leave_types: tuple[str, ...]
    ) -> tuple[date, int, list[str]]:
        """Join start..end with pending or approved leave that touches it, with no day between.

        Returns the first day of the run, its length, and the codes of the other requests in it,
        so that splitting one absence into several requests changes nothing.
        """
        requests = list(
            self._leaves().find(
                {
                    "username": username,
                    "status": {"$in": ["pending", "approved"]},
                    "leave_type": {"$in": list(leave_types)},
                }
            )
        )
        # Live requests never overlap, so each day starts or ends at most one of them.
        ending_on = {r["end_date"]: r for r in requests}
        starting_on = {r["start_date"]: r for r in requests}
        one_day = timedelta(days=1)
        first, last = start, end
        codes: list[str] = []
        while neighbour := ending_on.get((first - one_day).isoformat()):
            first = date.fromisoformat(neighbour["start_date"])
            codes.insert(0, neighbour["request_code"])
        while neighbour := starting_on.get((last + one_day).isoformat()):
            last = date.fromisoformat(neighbour["end_date"])
            codes.append(neighbour["request_code"])
        return first, (last - first).days + 1, codes

    # ---------- reads ----------

    def get_balance(self, username: str) -> dict[str, dict[str, int]]:
        """Return the stored balance, days reserved by pending requests, and what is left."""
        user_doc = self._require_user(username)
        balance = {t: int((user_doc.get("leave_balance") or {}).get(t, 0)) for t in LEAVE_TYPES}
        pending = dict.fromkeys(LEAVE_TYPES, 0)
        for request in self._leaves().find(
            {"username": user_doc["username"], "status": "pending"}
        ):
            pending[request["leave_type"]] += int(request["days"])
        return {
            "balance": balance,
            "pending": pending,
            "available": {t: balance[t] - pending[t] for t in LEAVE_TYPES},
        }

    def list_leave_requests(
        self,
        user: AuthenticatedUser,
        status_filter: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """HR staff see everything; others see their own and their direct reports'."""
        if status_filter and status_filter not in LEAVE_STATUSES:
            raise ValueError(
                f"Invalid status '{status_filter}'. Allowed: {', '.join(LEAVE_STATUSES)}"
            )
        query: dict[str, Any] = {}
        if not self.is_hr_staff(user):
            query["username"] = {"$in": [user.username, *self._direct_reports(user.username)]}
        if status_filter:
            query["status"] = status_filter
        cursor = (
            self._leaves()
            .find(query)
            .sort([("created_at", DESCENDING), ("request_code", DESCENDING)])
            .limit(limit)
        )
        return [self._to_dict(doc) for doc in cursor]

    def get_employee_profile(self, actor: AuthenticatedUser, username: str) -> dict[str, Any]:
        """Profile visible to the employee, their manager, the HR Manager, or an Admin."""
        target = username.strip().lower()
        doc = self._users().find_one({"username": target})
        allowed = (
            target == actor.username
            or self.is_hr_staff(actor)
            or bool(doc and doc.get("manager_id") == actor.username)
        )
        if not allowed:
            raise PermissionError("You are not authorized to view this employee's profile.")
        if not doc:
            raise LookupError(f"User '{username}' not found.")
        return {
            "username": doc["username"],
            "full_name": doc.get("full_name", ""),
            "email": doc.get("email", ""),
            "role": doc.get("role"),
            "department": doc.get("department"),
            "manager_id": doc.get("manager_id"),
            "status": doc.get("status"),
            "leave_balance": dict(doc.get("leave_balance") or {}),
        }

    # ---------- writes ----------

    def submit_leave(
        self,
        user: AuthenticatedUser,
        leave_type: str,
        start_date: date,
        end_date: date,
        reason: str,
    ) -> dict[str, Any]:
        """Validate and store a pending request, then notify HR and the reporting manager."""
        kind = leave_type.strip().lower()
        if kind not in LEAVE_TYPES:
            raise ValueError(
                f"Unknown leave type '{leave_type}'. Allowed: {', '.join(LEAVE_TYPES)}"
            )
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValueError("A reason is required for a leave request.")
        if end_date < start_date:
            raise ValueError("The end date is before the start date.")

        today = self._today()
        if kind == "sick":
            if start_date < today - timedelta(days=SICK_BACKDATE_DAYS):
                raise ValueError(
                    f"Sick leave cannot be filed more than {SICK_BACKDATE_DAYS} days "
                    "after it started."
                )
        elif start_date <= today:
            raise ValueError("Casual and earned leave must be requested at least one day in advance.")

        days = (end_date - start_date).days + 1
        start_iso, end_iso = start_date.isoformat(), end_date.isoformat()

        with self._balance_lock:
            user_doc = self._require_user(user.username)
            leaves = self._leaves()
            clash = leaves.find_one(
                {
                    "username": user_doc["username"],
                    "status": {"$in": ["pending", "approved"]},
                    "start_date": {"$lte": end_iso},
                    "end_date": {"$gte": start_iso},
                }
            )
            if clash:
                raise ValueError(
                    f"This request overlaps {clash['request_code']} ({clash['status']}, "
                    f"{clash['start_date']} to {clash['end_date']})."
                )
            if kind in PLANNED_LEAVE_TYPES:
                self._require_notice(user_doc["username"], start_date, end_date, today)
            available = self.get_balance(user_doc["username"])["available"][kind]
            if days > available:
                raise ValueError(
                    f"Insufficient {kind} leave: {days} days requested, {available} available."
                )

            manager_id = user_doc.get("manager_id")
            record: dict[str, Any] = {
                "request_code": self._next_request_code(),
                "user_id": str(user_doc["_id"]),
                "username": user_doc["username"],
                "department": user_doc.get("department"),
                "manager_id": manager_id if manager_id != user_doc["username"] else None,
                "leave_type": kind,
                "start_date": start_iso,
                "end_date": end_iso,
                "days": days,
                "reason": clean_reason,
                "status": "pending",
                "reviewed_by": None,
                "review_comment": "",
                "reviewed_at": None,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            record["_id"] = leaves.insert_one(record).inserted_id

        result = self._to_dict(record)
        result["notifications"] = self._notify_submission(result)
        return result

    def _require_notice(self, username: str, start: date, end: date, today: date) -> None:
        first, total, codes = self._stretch(username, start, end, PLANNED_LEAVE_TYPES)
        if total <= HR_SIGNOFF_THRESHOLD_DAYS:
            return
        if first >= today + timedelta(days=EXTENDED_LEAVE_NOTICE_DAYS):
            return
        joined = (
            f"Together with {', '.join(codes)} this is {total} days in a row. " if codes else ""
        )
        raise ValueError(
            f"{joined}Leave over {HR_SIGNOFF_THRESHOLD_DAYS} days must be requested at least "
            f"{EXTENDED_LEAVE_NOTICE_DAYS} days in advance."
        )

    def _notify_submission(self, request: dict[str, Any]) -> list[dict[str, Any]]:
        code = request["request_code"]
        title = f"Leave request {code} awaiting approval"
        message = (
            f"{request['username']} requested {request['days']} day(s) of {request['leave_type']} "
            f"leave from {request['start_date']} to {request['end_date']}. "
            f"Reason: {request['reason']}"
        )
        _, total, codes = self._stretch(
            request["username"],
            date.fromisoformat(request["start_date"]),
            date.fromisoformat(request["end_date"]),
            LEAVE_TYPES,
        )
        if total > HR_SIGNOFF_THRESHOLD_DAYS:
            if codes:
                message += f" With {', '.join(codes)} this is {total} days in a row."
            message += " HR Manager sign-off is required."
        ref = {
            "ref_collection": self._settings.mongo_leave_requests_collection,
            "ref_id": code,
        }
        sent = [self._notifications.notify_department("hr", HR_AGENT_NAME, title, message, **ref)]
        if request["manager_id"]:
            sent.append(
                self._notifications.notify_user(
                    request["manager_id"], HR_AGENT_NAME, title, message, **ref
                )
            )
        return sent

    def decide_leave(
        self,
        user: AuthenticatedUser,
        request_code: str,
        decision: str,
        comment: str = "",
    ) -> dict[str, Any]:
        """Approve or reject a pending request exactly once; approval deducts the balance."""
        if decision not in ("approve", "reject"):
            raise ValueError("Decision must be 'approve' or 'reject'.")
        code = request_code.strip().upper()
        leaves = self._leaves()
        doc = leaves.find_one({"request_code": code})
        if not doc:
            raise LookupError(f"Leave request '{request_code}' not found.")
        if doc["username"] == user.username:
            raise PermissionError("You cannot decide your own leave request.")

        if not self.is_hr_staff(user):
            requester = self._require_user(doc["username"])
            if requester.get("manager_id") != user.username:
                raise PermissionError(
                    "Only the reporting manager, the HR Manager, or an Admin can decide this request."
                )
            _, total, codes = self._stretch(
                doc["username"],
                date.fromisoformat(doc["start_date"]),
                date.fromisoformat(doc["end_date"]),
                LEAVE_TYPES,
            )
            if total > HR_SIGNOFF_THRESHOLD_DAYS:
                joined = (
                    f"With {', '.join(codes)}, {code} is part of {total} days in a row. "
                    if codes
                    else ""
                )
                raise PermissionError(
                    f"{joined}Leave over {HR_SIGNOFF_THRESHOLD_DAYS} days needs HR Manager "
                    "(or CEO/CTO) sign-off."
                )

        new_status = "approved" if decision == "approve" else "rejected"
        with self._balance_lock:
            claimed = leaves.find_one_and_update(
                {"_id": doc["_id"], "status": "pending"},
                {
                    "$set": {
                        "status": new_status,
                        "reviewed_by": user.username,
                        "review_comment": comment.strip(),
                        "reviewed_at": datetime.now(timezone.utc).isoformat(),
                    }
                },
                return_document=ReturnDocument.AFTER,
            )
            if not claimed:
                current = leaves.find_one({"_id": doc["_id"]}) or doc
                raise ValueError(f"{code} is already {current['status']}.")

            if new_status == "approved":
                field = f"leave_balance.{claimed['leave_type']}"
                deducted = self._users().update_one(
                    {"username": claimed["username"], field: {"$gte": claimed["days"]}},
                    {"$inc": {field: -claimed["days"]}},
                )
                if deducted.modified_count != 1:
                    leaves.update_one(
                        {"_id": doc["_id"]},
                        {
                            "$set": {
                                "status": "pending",
                                "reviewed_by": None,
                                "review_comment": "",
                                "reviewed_at": None,
                            }
                        },
                    )
                    raise ValueError(
                        f"Insufficient {claimed['leave_type']} leave to approve {code}."
                    )

        result = self._to_dict(claimed)
        message = (
            f"Your {result['leave_type']} leave from {result['start_date']} to "
            f"{result['end_date']} was {new_status} by {user.username}."
        )
        if result["review_comment"]:
            message += f" Comment: {result['review_comment']}"
        result["notifications"] = [
            self._notifications.notify_user(
                result["username"],
                HR_AGENT_NAME,
                f"Leave request {code} {new_status}",
                message,
                ref_collection=self._settings.mongo_leave_requests_collection,
                ref_id=code,
            )
        ]
        return result
