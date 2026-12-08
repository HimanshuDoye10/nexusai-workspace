"""Persistent MongoDB expense claims, refunds, and department budget service."""

import math
import threading
from datetime import datetime, timezone
from typing import Any, Literal

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.collection import Collection

from app.core.config import Settings
from app.core.constants import DEPARTMENTS, normalize_department
from app.core.security import AuthenticatedUser, is_admin_role
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService

FINANCE_AGENT_NAME = "FinanceAgent"
EXPENSE_ADMIN_THRESHOLD = 2500.0

EXPENSE_CATEGORIES: tuple[str, ...] = (
    "travel",
    "equipment",
    "software",
    "meals",
    "conference",
    "refund",
    "other",
)
EXPENSE_STATUSES: tuple[str, ...] = ("pending", "approved", "rejected")

ExpenseCategoryType = Literal[
    "travel", "equipment", "software", "meals", "conference", "refund", "other"
]
ExpenseStatusType = Literal["pending", "approved", "rejected"]

DEFAULT_DEPARTMENT_BUDGETS: dict[str, float] = {
    "executive": 100_000.0,
    "technology": 120_000.0,
    "hr": 45_000.0,
    "sales": 80_000.0,
    "marketing": 75_000.0,
    "finance": 40_000.0,
    "operations": 65_000.0,
    "product": 55_000.0,
    "support": 50_000.0,
    "business": 45_000.0,
    "legal": 45_000.0,
    "general": 35_000.0,
}


class FinanceService:
    """Manages expense claims, customer refund expenses, and department budgets."""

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
        self._decision_lock = threading.Lock()

    # ---------- storage & role helpers ----------

    def _expenses(self) -> Collection:
        col = self._mongo.collection(self._settings.mongo_expenses_collection)
        if not self._indexes_initialized:
            col.create_index("claim_code", unique=True)
            col.create_index([("username", ASCENDING), ("status", ASCENDING)])
            col.create_index(
                [("department", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)]
            )
            self._indexes_initialized = True
        return col

    def _next_claim_code(self) -> str:
        doc = self._mongo.collection("counters").find_one_and_update(
            {"_id": "expense_claim_seq"},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        seq = int((doc or {}).get("seq", 1))
        return f"EXP-{seq:04d}"

    @staticmethod
    def is_finance_staff(user: AuthenticatedUser) -> bool:
        """CEO/CTO or the Finance Manager: company-wide expense review authority."""
        return is_admin_role(user.role) or (
            user.role == "manager" and user.department.strip().lower() == "finance"
        )

    @staticmethod
    def _to_expense_dict(doc: dict[str, Any]) -> dict[str, Any]:
        amount = round(float(doc.get("amount", 0.0)), 2)
        return {
            "id": str(doc["_id"]),
            "claim_code": doc.get("claim_code", ""),
            "user_id": doc.get("user_id", ""),
            "username": doc.get("username", ""),
            "department": doc.get("department", ""),
            "amount": amount,
            "currency": doc.get("currency", "USD"),
            "category": doc.get("category", "other"),
            "description": doc.get("description", ""),
            "ticket_ref": doc.get("ticket_ref"),
            "status": doc.get("status", "pending"),
            "requires_executive_approval": amount > EXPENSE_ADMIN_THRESHOLD,
            "reviewed_by": doc.get("reviewed_by"),
            "review_comment": doc.get("review_comment", ""),
            "reviewed_at": doc.get("reviewed_at"),
            "created_at": doc.get("created_at", ""),
        }

    @staticmethod
    def _build_lookup_query(claim_id_or_code: str) -> dict[str, Any]:
        cleaned = claim_id_or_code.strip()
        if cleaned.upper().startswith("EXP-"):
            return {"claim_code": cleaned.upper()}
        try:
            return {"_id": ObjectId(cleaned)}
        except InvalidId as exc:
            raise ValueError(
                "Invalid expense identifier. Provide a MongoDB ObjectId or EXP-XXXX claim code."
            ) from exc

    # ---------- writes & reads ----------

    def submit_expense(
        self,
        user: AuthenticatedUser,
        amount: float,
        currency: str = "USD",
        category: str = "other",
        description: str = "",
        ticket_ref: str | None = None,
        department: str | None = None,
    ) -> dict[str, Any]:
        """Submit an expense or refund claim and notify Finance."""
        if isinstance(amount, bool) or not math.isfinite(float(amount)) or float(amount) <= 0:
            raise ValueError("Expense amount must be a positive number.")
        clean_amount = round(float(amount), 2)

        clean_currency = currency.strip().upper()
        if not clean_currency or len(clean_currency) < 3 or len(clean_currency) > 8:
            raise ValueError("Currency must be a valid 3-8 character code (e.g., USD).")

        clean_category = category.strip().lower()
        if clean_category not in EXPENSE_CATEGORIES:
            raise ValueError(
                f"Invalid expense category '{category}'. "
                f"Allowed: {', '.join(EXPENSE_CATEGORIES)}"
            )

        clean_desc = description.strip()
        if not clean_desc:
            raise ValueError("Expense description cannot be empty.")

        user_dept = normalize_department(user.department)
        if department is not None and department.strip():
            target_dept = normalize_department(department)
            if target_dept != user_dept and not self.is_finance_staff(user):
                raise PermissionError(
                    "Only Finance Staff or Admins can assign an expense claim to another department."
                )
        else:
            target_dept = user_dept

        clean_ticket = ticket_ref.strip().upper() if ticket_ref and ticket_ref.strip() else None

        col = self._expenses()
        claim_code = self._next_claim_code()
        now = datetime.now(timezone.utc).isoformat()
        record: dict[str, Any] = {
            "claim_code": claim_code,
            "user_id": user.id,
            "username": user.username,
            "department": target_dept,
            "amount": clean_amount,
            "currency": clean_currency,
            "category": clean_category,
            "description": clean_desc,
            "ticket_ref": clean_ticket,
            "status": "pending",
            "reviewed_by": None,
            "review_comment": "",
            "reviewed_at": None,
            "created_at": now,
        }
        inserted = col.insert_one(record)
        record["_id"] = inserted.inserted_id

        result = self._to_expense_dict(record)
        result["notifications"] = self._notify_submission(result)
        return result

    def _notify_submission(self, claim: dict[str, Any]) -> list[dict[str, Any]]:
        code = claim["claim_code"]
        gate_note = (
            " Executive (CEO/CTO) approval required."
            if claim["requires_executive_approval"]
            else ""
        )
        title = f"Expense claim {code} awaiting review"
        message = (
            f"{claim['username']} ({claim['department']}) submitted {claim['category']} claim "
            f"{code} for {claim['amount']:.2f} {claim['currency']}: {claim['description']}."
            f"{gate_note}"
        )
        ref = {
            "ref_collection": self._settings.mongo_expenses_collection,
            "ref_id": code,
        }
        sent = [self._notifications.notify_department("finance", FINANCE_AGENT_NAME, title, message, **ref)]
        if claim["requires_executive_approval"]:
            sent.append(
                self._notifications.notify_department(
                    "executive", FINANCE_AGENT_NAME, title, message, **ref
                )
            )
        return sent

    def list_expenses(
        self,
        user: AuthenticatedUser,
        status_filter: str | None = None,
        department_filter: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List expense claims scoped by role and optional filters."""
        clean_status: str | None = None
        if status_filter is not None:
            clean_status = status_filter.strip().lower()
            if clean_status not in EXPENSE_STATUSES:
                raise ValueError(
                    f"Invalid expense status '{status_filter}'. "
                    f"Allowed: {', '.join(EXPENSE_STATUSES)}"
                )

        clean_dept: str | None = None
        if department_filter is not None:
            clean_dept = normalize_department(department_filter)

        clauses: list[dict[str, Any]] = []
        if not self.is_finance_staff(user):
            if user.role == "manager":
                clauses.append(
                    {
                        "$or": [
                            {"username": user.username},
                            {"department": user.department.strip().lower()},
                        ]
                    }
                )
            else:
                clauses.append({"username": user.username})

        if clean_status is not None:
            clauses.append({"status": clean_status})
        if clean_dept is not None:
            clauses.append({"department": clean_dept})

        query: dict[str, Any] = {}
        if len(clauses) == 1:
            query = clauses[0]
        elif len(clauses) > 1:
            query = {"$and": clauses}

        cursor = (
            self._expenses()
            .find(query)
            .sort([("created_at", DESCENDING), ("claim_code", DESCENDING)])
            .limit(limit)
        )
        return [self._to_expense_dict(doc) for doc in cursor]

    def decide_expense(
        self,
        user: AuthenticatedUser,
        claim_code: str,
        decision: str,
        comment: str = "",
    ) -> dict[str, Any]:
        """Approve or reject a pending claim atomically; enforces $2,500 executive gate."""
        clean_decision = decision.strip().lower()
        if clean_decision not in ("approve", "reject"):
            raise ValueError("Decision must be 'approve' or 'reject'.")

        col = self._expenses()
        lookup = self._build_lookup_query(claim_code)
        doc = col.find_one(lookup)
        if not doc:
            raise LookupError(f"Expense claim '{claim_code}' not found.")

        if doc.get("username") == user.username:
            raise PermissionError("You cannot decide your own expense claim.")

        if not self.is_finance_staff(user):
            raise PermissionError(
                "Only the Finance Manager or an Admin (CEO/CTO) can decide expense claims."
            )

        amount = float(doc.get("amount", 0.0))
        if amount > EXPENSE_ADMIN_THRESHOLD and not is_admin_role(user.role):
            raise PermissionError(
                f"Expense claims over ${EXPENSE_ADMIN_THRESHOLD:,.0f} require CEO or CTO approval."
            )

        new_status = "approved" if clean_decision == "approve" else "rejected"
        clean_comment = comment.strip()
        with self._decision_lock:
            claimed = col.find_one_and_update(
                {"_id": doc["_id"], "status": "pending"},
                {
                    "$set": {
                        "status": new_status,
                        "reviewed_by": user.username,
                        "review_comment": clean_comment,
                        "reviewed_at": datetime.now(timezone.utc).isoformat(),
                    }
                },
                return_document=ReturnDocument.AFTER,
            )
            if not claimed:
                current = col.find_one({"_id": doc["_id"]}) or doc
                raise ValueError(
                    f"{doc.get('claim_code', claim_code)} is already {current['status']}."
                )

        result = self._to_expense_dict(claimed)
        code = result["claim_code"]
        note = f" Comment: {clean_comment}" if clean_comment else ""
        notif = self._notifications.notify_user(
            result["username"],
            FINANCE_AGENT_NAME,
            f"Expense claim {code} {new_status}",
            f"{user.username} {new_status} expense claim {code} ({result['amount']:.2f} {result['currency']}).{note}",
            ref_collection=self._settings.mongo_expenses_collection,
            ref_id=code,
        )
        result["notifications"] = [notif]
        return result

    def get_department_budget(
        self,
        user: AuthenticatedUser,
        department: str = "",
    ) -> dict[str, Any]:
        """Return budget cap, approved spend, pending exposure, and remaining funds."""
        user_dept = user.department.strip().lower()
        target_dept = (
            normalize_department(department) if department.strip() else normalize_department(user_dept)
        )

        if not self.is_finance_staff(user):
            if user.role != "manager":
                raise PermissionError(
                    "Employees cannot view department budgets. Use list_expense_claims for personal claims."
                )
            if target_dept != user_dept:
                raise PermissionError(
                    f"Manager in '{user_dept}' can only inspect the '{user_dept}' department budget."
                )

        if target_dept not in DEPARTMENTS:
            raise ValueError(f"Unknown department '{target_dept}'.")

        allocated = float(DEFAULT_DEPARTMENT_BUDGETS.get(target_dept, 40_000.0))
        pipeline = [
            {"$match": {"department": target_dept, "status": {"$in": ["approved", "pending"]}}},
            {
                "$group": {
                    "_id": "$status",
                    "total": {"$sum": "$amount"},
                    "count": {"$sum": 1},
                }
            },
        ]
        summary = {row["_id"]: row for row in self._expenses().aggregate(pipeline)}
        approved_spend = round(float((summary.get("approved") or {}).get("total", 0.0)), 2)
        pending_exposure = round(float((summary.get("pending") or {}).get("total", 0.0)), 2)
        approved_count = int((summary.get("approved") or {}).get("count", 0))
        pending_count = int((summary.get("pending") or {}).get("count", 0))
        remaining = round(allocated - approved_spend, 2)

        return {
            "department": target_dept,
            "currency": "USD",
            "allocated_budget": allocated,
            "approved_spend": approved_spend,
            "pending_exposure": pending_exposure,
            "remaining_budget": remaining,
            "approved_claims_count": approved_count,
            "pending_claims_count": pending_count,
        }
