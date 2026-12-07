# Day 1 Task Checklist — Live Infrastructure, Admin-Verified Onboarding & User Profiles

> **Objective:** Bring local MongoDB + Qdrant online and build the **Admin-verified onboarding gate** from scratch inside the `app/` structure so new users must be reviewed, assigned a role/department/manager, and activated by an Admin (`ceo`/`cto`) before they can log in.

---

## Task 1.1 — Start & Verify Local Infrastructure (`MongoDB` + `Qdrant`)
- [x] **1.1.1** Configured `qdrant/qdrant:latest` (`6333`/`6334`) alongside `mongo:7` (`27017`) in [docker-compose.yml](file:///l:/RAG/docker-compose.yml) and `QDRANT_URL=http://localhost:6333` in [.env](file:///l:/RAG/.env).
- [x] **1.1.2** Started Docker Desktop and launched `rag_mongodb` + `rag_qdrant` containers (`docker compose up -d`).
- [x] **1.1.3** Verified connectivity to MongoDB (`localhost:27017`), Qdrant (`localhost:6333`), and Gemini API key.

---

## Task 1.2 — Centralize Settings & Department/Role/Status Constants
**Target Files:** [app/core/config.py](file:///l:/RAG/app/core/config.py), [app/core/constants.py](file:///l:/RAG/app/core/constants.py)

- [x] **1.2.1** Create `app/core/config.py` (`Settings` loading `.env` for Gemini, JWT, MongoDB, and Qdrant).
- [x] **1.2.2** Create `app/core/constants.py` with:
  - Canonical **10 mandatory departments** + `executive` + `general`
  - Roles: `ceo`, `cto`, `manager`, `employee` (`ADMIN_ROLES = {"ceo", "cto"}`)
  - Onboarding statuses: `pending_verification`, `active`, `rejected`
  - `DEFAULT_LEAVE_BALANCE`: `{"casual": 12, "sick": 8, "earned": 15}`

---

## Task 1.3 — Security Utilities, JWT & Active-Status Guard
**Target Files:** [app/core/security.py](file:///l:/RAG/app/core/security.py), [app/api/deps.py](file:///l:/RAG/app/api/deps.py)

- [x] **1.3.1** Add `bcrypt` password hashing/verification and `PyJWT` token creation/decoding (`sub`, `uid`, `role`, `department`, `status`, `manager_id`).
- [x] **1.3.2** Define `AuthenticatedUser` and RBAC filter builders (`build_qdrant_access_filter`, `build_mongo_access_filter`, `validate_ingest_permission`).
- [x] **1.3.3** Create `app/api/deps.py` with `get_current_user` (rejects `status != "active"` with `403`) and `require_admin` (`role in {"ceo", "cto"}`).

---

## Task 1.4 — Auth, Onboarding & Profile Schemas
**Target File:** [app/models/schemas.py](file:///l:/RAG/app/models/schemas.py)

- [x] **1.4.1** Define `HealthResponse`, `BootstrapAdminRequest`, `RequestAccessPayload`, `VerifyUserRequest`, `AdminCreateUserRequest`, `UpdateProfileRequest`, `UserResponse`, `PendingUsersResponse`, `TokenResponse`.

---

## Task 1.5 — MongoDB Data Service & Admin-Verified `AuthService`
**Target Files:** [app/services/mongo_service.py](file:///l:/RAG/app/services/mongo_service.py), [app/services/auth_service.py](file:///l:/RAG/app/services/auth_service.py)

- [x] **1.5.1** Create `app/services/mongo_service.py` (`MongoClient` lifecycle, `ping()`, `close()`).
- [x] **1.5.2** Create `app/services/auth_service.py` with:
  - Unique `username` index and `(status, created_at)` index on `users`
  - `bootstrap_admin(...)` (only when `users` collection is empty)
  - `request_access(...)` (`status="pending_verification"`)
  - `list_pending_users()`
  - `verify_user(...)` (`approve` / `reject`, assigns `role`, `department`, `manager_id`, `leave_balance`)
  - `authenticate(...)` (blocks pending/rejected users with `AccountStatusError`)
  - `get_user_profile(...)` and `update_profile(...)`

---

## Task 1.6 — FastAPI App, Health & Onboarding Endpoints
**Target Files:** [app/api/auth_routes.py](file:///l:/RAG/app/api/auth_routes.py), [app/api/routes.py](file:///l:/RAG/app/api/routes.py), [app/main.py](file:///l:/RAG/app/main.py)

- [x] **1.6.1** Wire `/auth/bootstrap-admin`, `/auth/request-access`, `/auth/pending-users`, `/auth/verify-user/{user_id}`, `/auth/users`, `/auth/login`, `/auth/me`, `/auth/profile`.
- [x] **1.6.2** Wire `/health` in `app/api/routes.py` and FastAPI lifespan in `app/main.py`.

---

## Task 1.7 — Day 1 Testing & Acceptance Verification
**Target File:** `tests/test_api.py`

- [ ] **1.7.1** Add unit/API tests for bootstrap, pending login block (`403`), non-admin guard (`403`), admin approval -> active login (`200`), rejected login block (`403`), and profile endpoints.
- [ ] **1.7.2** Run `.\.venv\Scripts\pytest.exe -v` and verify live `/health` + Swagger UI (`http://localhost:8000/docs`) + MongoDB Compass.
