"""Shared fixtures: a throwaway MongoDB database populated with a small company."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.security import AuthenticatedUser
from app.services.auth_service import AuthService
from app.services.finance_service import FinanceService
from app.services.hr_service import HRService
from app.services.mongo_service import MongoDataService
from app.services.notification_service import NotificationService
from app.services.task_service import TaskService
from app.services.ticket_service import TicketService

TODAY = date(2026, 12, 7)  # a Monday
PASSWORD = "Password!123"

# username: (role, department, manager_id)
PEOPLE: dict[str, tuple[str, str, str | None]] = {
    "ceo": ("ceo", "executive", None),
    "hr_mgr": ("manager", "hr", "ceo"),
    "sales_mgr": ("manager", "sales", "ceo"),
    "alice": ("employee", "sales", "sales_mgr"),
    "bob": ("employee", "technology", None),
}


@dataclass
class CompanyEnv:
    settings: Settings
    mongo: MongoDataService
    auth: AuthService
    notifications: NotificationService
    tasks: TaskService
    hr: HRService
    tickets: TicketService
    finance: FinanceService
    users: dict[str, AuthenticatedUser]


@pytest.fixture
def company() -> Iterator[CompanyEnv]:
    settings = Settings(
        mongo_db_name=f"test_day3_{uuid4().hex[:10]}",
        jwt_secret_key="day3-test-secret-key-at-least-32-bytes",
    )
    mongo = MongoDataService(settings)
    assert mongo.ping(), "Local MongoDB must be running."
    auth = AuthService(settings, mongo)
    notifications = NotificationService(settings, mongo)
    try:
        users: dict[str, AuthenticatedUser] = {}
        for username, (role, department, manager_id) in PEOPLE.items():
            record = auth.create_user_by_admin(
                username=username,
                password=PASSWORD,
                role=role,  # type: ignore[arg-type]
                department=department,
                admin_username="system",
                manager_id=manager_id,
            )
            users[username] = AuthenticatedUser(
                id=record["id"],
                username=username,
                role=role,  # type: ignore[arg-type]
                department=department,
                manager_id=manager_id,
            )
        yield CompanyEnv(
            settings=settings,
            mongo=mongo,
            auth=auth,
            notifications=notifications,
            tasks=TaskService(settings, mongo),
            hr=HRService(settings, mongo, notifications, today_provider=lambda: TODAY),
            tickets=TicketService(settings, mongo, notifications),
            finance=FinanceService(settings, mongo, notifications),
            users=users,
        )
    finally:
        mongo.client.drop_database(settings.mongo_db_name)
        mongo.close()
