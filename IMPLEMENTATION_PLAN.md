# 7-Day End-to-End Implementation Plan: Enterprise Multi-Agent RAG & Autonomous Action Platform

> **Scope:** Complete 7-day roadmap to evolve the current `l:\RAG` foundation into the full enterprise platform defined in `RAG.md` — featuring **Admin-verified onboarding**, **3-tier RBAC data isolation**, **MongoDB operational workflows**, **Qdrant vector search**, **10 specialized Department Agents + `SupervisorAgent` + `ExecutiveAdminAgent`**, **inter-agent handoffs**, and an **interactive UI**.

---

## 0. Current Baseline (Already Completed in `l:\RAG`)

Before Day 1 starts, the following foundation is already built and passing (`8/8` pytest tests):
- **Virtual Environment & Dependencies**: `.venv` (Python 3.11.9) + `requirements.txt` (`FastAPI`, `LlamaIndex`, `google-genai`, `qdrant-client`, `pymongo`, `PyJWT`, `bcrypt`, `pytest`).
- **Gemini LLM & Embeddings**: [app/services/llm_service.py](file:///l:/RAG/app/services/llm_service.py) configured for `gemini-3.7-flash` and `gemini-embedding-001` (3072 dimensions).
- **Dual-Database Split**:
  - [app/services/mongo_service.py](file:///l:/RAG/app/services/mongo_service.py) — MongoDB operational documents & query logs (`rag_multi_agent`).
  - [app/services/vector_store.py](file:///l:/RAG/app/services/vector_store.py) — Qdrant vector DB (`rag_chunks`) with LlamaIndex `MetadataFilters`.
- **RBAC & Auth Skeleton**: [app/core/security.py](file:///l:/RAG/app/core/security.py), [app/services/auth_service.py](file:///l:/RAG/app/services/auth_service.py), [app/api/auth_routes.py](file:///l:/RAG/app/api/auth_routes.py), [app/api/deps.py](file:///l:/RAG/app/api/deps.py).
- **Base 3-Agent RAG Workflow**: [app/services/agents.py](file:///l:/RAG/app/services/agents.py) (`ResearchAgent` -> `AnalystAgent` -> `WriterAgent`).

---

## 7-Day Execution Roadmap

```mermaid
flowchart LR
    D1["Day 1\nAdmin-Verified Auth\n& Live MongoDB"] --> D2["Day 2\n3-Tier Ingestion\n& Notification/Task Bus"]
    D2 --> D3["Day 3\nAgent Framework,\nSupervisor, Admin & HR Leave"]
    D3 --> D4["Day 4\nTech, Finance\n& Support Agents"]
    D4 --> D5["Day 5\nSales, Marketing\n& Legal Agents"]
    D5 --> D6["Day 6\nOps, Product, Business\n& Unified Orchestrator"]
    D6 --> D7["Day 7\nUI Dashboard, E2E Tests\n& Docker Hardening"]
```

---

## Day 1 — Live Infrastructure, Admin-Verified Onboarding & Rich User Profiles

**Day 1 Goal:** Start local MongoDB + Qdrant cleanly, replace open registration with an **Admin-verified onboarding gate**, and enrich user profiles with department, manager, and leave balances.

### Tasks
1. **Verify Live Databases (`MongoDB` + `Qdrant`)**
   - Update [docker-compose.yml](file:///l:/RAG/docker-compose.yml) to enable both `mongo:7` (`27017`) and `qdrant/qdrant` (`6333`) services (keeping `./data/qdrant` as local fallback).
   - Start services with `docker compose up -d` and verify `GET /health` reports `mongo_connected: true` and `qdrant_ready: true`.
2. **Upgrade User Model for Admin Verification (`app/models/schemas.py`, `app/core/security.py`)**
   - Add user lifecycle fields to MongoDB `users` documents:
     - `status`: `"pending_verification" | "active" | "rejected"`
     - `role`: `"ceo" | "cto" | "manager" | "employee" | None`
     - `department`: `"executive" | "technology" | "hr" | "sales" | "marketing" | "finance" | "operations" | "product" | "support" | "business" | "legal" | "general"`
     - `requested_department`, `full_name`, `email`, `manager_id`
     - `leave_balance`: `{"casual": 12, "sick": 8, "earned": 15}`
     - `verified_by`, `verified_at`, `rejection_reason`
   - Update `AuthenticatedUser` in [app/core/security.py](file:///l:/RAG/app/core/security.py) to carry `status` and `manager_id`, and add `require_admin` dependency (`role in {"ceo", "cto"}`).
3. **Implement Admin-Verified Auth Flow (`app/services/auth_service.py`, `app/api/auth_routes.py`)**
   - `POST /auth/bootstrap-admin` — One-time setup to create initial `ceo` / `cto` (`status="active"`).
   - `POST /auth/request-access` — New employee submits onboarding request (`status="pending_verification"`, `role=None`).
   - `GET /auth/pending-users` — Admin-only queue of pending onboarding requests.
   - `POST /auth/verify-user/{user_id}` — Admin approves or rejects request, assigns `role`, `department`, `manager_id`, and initial `leave_balance`.
   - `POST /auth/login` — Rejects `pending_verification` or `rejected` accounts with HTTP `403`; issues JWT only for `active` accounts.
   - `GET /auth/me` & `PATCH /auth/profile` — View profile, reporting manager, and leave balance.

### Day 1 Deliverables & Acceptance Criteria
- Unverified user cannot log in (`403 Forbidden` with clear pending message).
- Admin approves user via `/auth/verify-user/{user_id}` -> user logs in and receives JWT (`200 OK`).
- Updated unit tests pass in `pytest`.

---

## Day 2 — 3-Tier Data Classification, Notification Bus & Cross-Agent Task Queue

**Day 2 Goal:** Support company `public`, `department`, `private`, and `executive` data tiers across MongoDB & Qdrant, and build the persistent **Notification & Inter-Agent Task Bus**.

### Tasks
1. **Standardize Department & Data-Tier Enums (`app/core/constants.py`)**
   - Create centralized constants for the 10 mandatory departments + `executive` + `general` so routes, agents, and schemas never drift.
   - Update `build_qdrant_access_filter` and `build_mongo_access_filter` in [app/core/security.py](file:///l:/RAG/app/core/security.py) to support `executive` (`ceo`, `cto`), `manager`, and `employee` roles cleanly across all 10 departments.
2. **Create Notification Service (`app/services/notification_service.py`)**
   - MongoDB collection: `notifications` (`recipient_user_id`, `recipient_department`, `sender_agent`, `title`, `message`, `ref_collection`, `ref_id`, `is_read`, `created_at`).
   - Methods: `notify_user(...)`, `notify_department(...)`, `list_inbox(user)`, `mark_as_read(user, notification_id)`.
3. **Create Cross-Agent Task Bus (`app/services/task_service.py`)**
   - MongoDB collection: `agent_tasks` (`from_agent`, `to_agent`, `requested_by_user`, `department`, `title`, `payload`, `status ("open" | "in_progress" | "completed" | "blocked")`, `result`, `created_at`, `updated_at`).
   - Methods: `create_task(...)`, `update_task_status(...)`, `list_tasks(user)`.
4. **Expose API Endpoints & Seed Sample Company Knowledge Base**
   - Add `GET /notifications`, `PATCH /notifications/{id}/read`, `GET /tasks`, `PATCH /tasks/{id}` to [app/api/routes.py](file:///l:/RAG/app/api/routes.py).
   - Create `scripts/seed_knowledge_base.py` to seed initial `public` (holiday policy, handbook), `department` (HR leave policy, IT runbooks, Sales playbook, Legal NDA template, Finance expense rules), and sample `executive` documents into MongoDB + Qdrant.

### Day 2 Deliverables & Acceptance Criteria
- Qdrant + MongoDB enforce isolation across all 10 departments and 4 access levels.
- Creating a notification or inter-agent task persists in MongoDB and appears in `GET /notifications` / `GET /tasks` only for authorized users/departments.

---

## Day 3 — Modular Agent Architecture, `SupervisorAgent`, `ExecutiveAdminAgent` & `HRAgent` (Leave Workflow)

**Day 3 Goal:** Refactor the monolithic agent file into a modular multi-agent package and complete the **end-to-end 3-day leave request** autonomous workflow.

### Tasks
1. **Create Modular Agent Package (`app/agents/`)**
   - `app/agents/__init__.py`
   - `app/agents/base.py`:
     - `make_kb_search_tool(vector_service, current_user, top_k, department_hint=None)` — always binds the user's RBAC Qdrant filter (and narrows by department when applicable).
     - `make_notification_tools(notification_service, agent_name)`
     - `make_task_tools(task_service, current_user, agent_name)`
   - `app/agents/supervisor.py` (`SupervisorAgent`):
     - Root agent in `AgentWorkflow` that interprets intent, checks user permissions, and delegates to the right specialist agent(s).
2. **Build `ExecutiveAdminAgent` (`app/agents/executive_agent.py`)**
   - Accessible **only** to `ceo` / `cto` (`role in {"ceo", "cto"}`).
   - **Tools (7+):**
     1. `search_all_company_knowledge` (unrestricted Qdrant search)
     2. `get_company_kpi_summary` (aggregate counts across `users`, `leave_requests`, `tickets`, `expenses`, `deals`)
     3. `list_pending_onboarding_requests`
     4. `approve_or_reject_user_onboarding`
     5. `publish_company_announcement` (writes `access_level="public"` doc to MongoDB + Qdrant)
     6. `inspect_audit_logs` (`query_logs` & `agent_tasks`)
     7. `notify_department`
3. **Build HR Service & `HRAgent` (`app/services/hr_service.py`, `app/agents/hr_agent.py`)**
   - MongoDB collection: `leave_requests` (`request_code`, `user_id`, `username`, `department`, `manager_id`, `leave_type`, `start_date`, `end_date`, `days`, `reason`, `status`, `reviewed_by`, `created_at`).
   - **`HRAgent` Tools (9 tools):**
     1. `search_hr_policy` (Qdrant HR + public docs)
     2. `get_my_leave_balance`
     3. `submit_leave_request` (validates dates & balance -> creates `leave_requests` entry -> sends notifications to **HR department** + **employee's `manager_id`**)
     4. `list_leave_requests` (own requests for employees; department/all for HR Manager & CEO)
     5. `approve_or_reject_leave` (restricted to HR Manager / reporting manager / CEO -> updates `leave_requests` status + deducts `leave_balance` + notifies employee)
     6. `get_employee_profile`
     7. `log_hr_grievance_or_ticket`
     8. `trigger_new_hire_it_onboarding` (creates `agent_tasks` entry & hands off to `TechAgent`)
     9. `send_hr_notification`
   - Expose REST endpoints in `app/api/department_routes.py`: `GET /hr/leaves`, `POST /hr/leaves`, `PATCH /hr/leaves/{request_code}/decision`.

### Day 3 Deliverables & Acceptance Criteria
- Employee chats: *"I need 3 days leave from Dec 10 to Dec 12 for personal travel"* -> `SupervisorAgent` -> `HRAgent` verifies balance & HR policy -> creates `LR-...` in MongoDB `leave_requests` -> notifies HR & manager -> confirms to user.
- HR Manager or Employee's Manager approves `LR-...` -> balance decreases by 3 days and employee receives approval notification.

---

## Day 4 — Core Operational Agents (`TechAgent`, `FinanceAgent`, `SupportAgent`)

**Day 4 Goal:** Implement full action tools and cross-agent handoffs for Technology, Finance, and Customer Support.

### Tasks
1. **Build Operational Services (`app/services/ticket_service.py`, `app/services/finance_service.py`)**
   - MongoDB `tickets` collection (shared schema with `department="technology" | "support" | "operations" | "hr"`, `priority`, `assigned_agent`, `linked_ticket_id`, `status`).
   - MongoDB `expenses` collection (`claim_code`, `user_id`, `department`, `amount`, `currency`, `category`, `status`, `approved_by`).
2. **Build `TechAgent` (`app/agents/tech_agent.py` — 7+ tools)**
   - `search_tech_docs_and_runbooks` (Qdrant)
   - `create_it_ticket` / `update_ticket_status`
   - `request_software_or_system_access`
   - `log_production_incident` (`P0`–`P3` -> notifies `technology` department & `ExecutiveAdminAgent` if `P0`)
   - `provision_new_hire_it_setup` (handles handoffs from `HRAgent`)
   - `list_assigned_it_tickets`
3. **Build `FinanceAgent` (`app/agents/finance_agent.py` — 7+ tools)**
   - `search_finance_policies` (Qdrant)
   - `submit_expense_claim` (creates `expenses` doc + notifies `finance`)
   - `list_expense_claims`
   - `approve_or_reject_expense` (Finance Manager / CEO only -> updates status + notifies employee)
   - `check_department_budget`
   - `process_customer_refund_request` (handles escalations from `SupportAgent`)
   - `flag_payment_terms_to_legal` (hands off to `LegalAgent`)
4. **Build `SupportAgent` (`app/agents/support_agent.py` — 7+ tools)**
   - `search_support_kb` (Qdrant)
   - `create_customer_ticket` / `update_customer_ticket`
   - `list_support_tickets`
   - `escalate_bug_to_tech` (creates linked ticket + task & hands off to `TechAgent`)
   - `escalate_refund_to_finance` (creates task & hands off to `FinanceAgent`)
   - `notify_sales_of_expansion_or_churn` (notifies/hands off to `SalesAgent`)

### Day 4 Deliverables & Acceptance Criteria
- Support user reports a billing/crash bug -> `SupportAgent` creates customer ticket -> escalates technical bug to `TechAgent` and refund check to `FinanceAgent`, saving linked records and notifications in MongoDB.
- Normal employee submits an expense claim -> `FinanceAgent` records it and notifies Finance; Finance Manager approves it.

---

## Day 5 — Revenue & Compliance Agents (`SalesAgent`, `MarketingAgent`, `LegalAgent`)

**Day 5 Goal:** Implement Sales, Marketing, and Legal agents with full CRM/campaign/contract tools and inter-agent workflows.

### Tasks
1. **Build Domain Services (`app/services/commercial_service.py`)**
   - MongoDB collections: `deals` (Sales CRM), `campaigns` (Marketing), `legal_reviews` (Legal contracts & NDAs).
2. **Build `SalesAgent` (`app/agents/sales_agent.py` — 7+ tools)**
   - `search_sales_playbook` (Qdrant)
   - `create_or_update_deal` (`deals` collection: stage, value, account, notes)
   - `query_sales_pipeline` (filtered by owner or `sales` manager scope)
   - `get_pipeline_forecast`
   - `request_legal_contract_review` (creates `legal_reviews` task & hands off to `LegalAgent`)
   - `request_marketing_collateral` (creates task & hands off to `MarketingAgent`)
   - `request_finance_pricing_approval` (hands off to `FinanceAgent`)
3. **Build `MarketingAgent` (`app/agents/marketing_agent.py` — 6+ tools)**
   - `search_brand_and_campaign_docs` (Qdrant)
   - `create_marketing_campaign` / `update_campaign_metrics`
   - `list_campaigns`
   - `request_legal_compliance_review` (hands off to `LegalAgent`)
   - `request_campaign_budget` (hands off to `FinanceAgent`)
   - `share_qualified_leads_with_sales` (notifies/hands off to `SalesAgent`)
4. **Build `LegalAgent` (`app/agents/legal_agent.py` — 6+ tools)**
   - `search_legal_clauses_and_compliance` (Qdrant)
   - `create_legal_review_request` / `list_pending_legal_reviews`
   - `approve_or_flag_contract` (Legal Manager / CEO only -> updates `legal_reviews` + notifies requesting agent/user)
   - `run_nda_compliance_checklist`
   - `escalate_high_risk_clause` (notifies `ExecutiveAdminAgent`)

### Day 5 Deliverables & Acceptance Criteria
- Sales Manager asks: *"Create a \$50k Acme Corp deal with net-60 payment terms and get Legal and Finance approval"* -> `SalesAgent` creates deal -> hands off to `LegalAgent` (`legal_reviews` entry) and `FinanceAgent` (`agent_tasks` + notification).
- Marketing Manager cannot query `sales` private deals, and Sales Manager cannot query `marketing` internal campaign budgets (verified by RBAC filter tests).

---

## Day 6 — Remaining Department Agents (`OperationsAgent`, `ProductAgent`, `BusinessAgent`), Unified Orchestrator & Streaming

**Day 6 Goal:** Complete the remaining 3 departments so all **12 agents** are live, and unify them under a permission-scoped LlamaIndex `AgentWorkflow` with streaming responses.

### Tasks
1. **Build `OperationsAgent` (`app/agents/operations_agent.py` — 6+ tools)**
   - MongoDB `vendors` & `procurement_requests` collections.
   - Tools: `search_operations_sops`, `create_vendor_onboarding`, `submit_procurement_request`, `create_facilities_ticket`, `route_vendor_contract_to_legal`, `route_vendor_payment_to_finance`.
2. **Build `ProductAgent` (`app/agents/product_agent.py` — 6+ tools)**
   - MongoDB `roadmap_items` collection.
   - Tools: `search_prds_and_release_notes`, `create_feature_request`, `update_roadmap_priority`, `synthesize_support_and_sales_feedback`, `handoff_spec_to_tech`.
3. **Build `BusinessAgent` (`app/agents/business_agent.py` — 6+ tools)**
   - MongoDB `okrs` & `partnerships` collections.
   - Tools: `search_strategy_docs`, `create_or_update_okr`, `log_partnership_opportunity`, `generate_department_summary`, `handoff_partnership_to_legal`.
4. **Build Dynamic RBAC Agent Registry (`app/agents/registry.py`) & Update `MultiAgentRAGService` (`app/services/agents.py`)**
   - Dynamically select which agents and tools are mounted per request based on `current_user`:
     - **`ceo` / `cto`**: `SupervisorAgent` + `ExecutiveAdminAgent` + all 10 department agents with full tools.
     - **`manager`**: `SupervisorAgent` + own department agent (with manager approval tools) + read/submit tools on shared employee workflows (`HRAgent`, `TechAgent`, `FinanceAgent`) + cross-department handoff ability.
     - **`employee` / `user`**: `SupervisorAgent` + self-service tools only (`HRAgent` leave submit/balance, `TechAgent` IT ticket, `FinanceAgent` expense submit, personal/public RAG search — **zero** manager approval tools or cross-department data access).
   - Enrich `QueryResponse` with `agents_involved`, `actions_executed` (DB IDs created/updated), `notifications_created`, and `sources`.
   - Add `POST /query/stream` (FastAPI `StreamingResponse` / SSE) emitting real-time LlamaIndex `AgentStream` / `ToolCall` / `ToolCallResult` progress events.

### Day 6 Deliverables & Acceptance Criteria
- All 12 agents (`SupervisorAgent`, `ExecutiveAdminAgent`, + 10 department agents) build cleanly and pass permission-boundary tests.
- `POST /query/stream` streams agent transitions and tool calls in real time.

---

## Day 7 — Interactive Dashboard UI, End-to-End Integration Suite & Production Hardening

**Day 7 Goal:** Build a full interactive UI for testing all user roles, run complete live end-to-end scenarios (MongoDB + Qdrant + Gemini), and harden the project for production deployment.

### Tasks
1. **Build Interactive Web UI (`ui/streamlit_app.py`)**
   - Add `streamlit` to `requirements.txt` and `docker-compose.yml`.
   - **Pages / Tabs**:
     1. **Onboarding & Login**: Submit access request (`pending_verification` flow) + Login with JWT session.
     2. **Admin Verification Panel** (CEO/CTO only): View `pending_verification` requests, assign role/department/manager, approve/reject, view company KPIs & audit logs.
     3. **Knowledge Ingestion**: Upload PDF/MD/TXT/CSV or paste text with `department` and `access_level` tags (`public`, `department`, `private`, `executive`).
     4. **Multi-Agent Chat**: Chat interface displaying active agent trace, executed DB actions (e.g., Leave Request ID), and cited Qdrant snippets.
     5. **Notifications & Action Tracker**: Inbox (`notifications`), Leave Requests (`leave_requests`), Tickets (`tickets`), Expenses (`expenses`), Deals (`deals`).
2. **Write & Run End-to-End Integration Test Suite (`tests/test_e2e_flows.py`)**
   - Scenario 1: Admin bootstrap -> employee access request -> login blocked (`403`) -> Admin approval -> employee login (`200`).
   - Scenario 2: Ingest `public`, `sales`, `marketing`, `executive`, and `private` docs -> verify zero cross-department leakage in `/retrieve` and `/query`.
   - Scenario 3: Employee 3-day leave request via `/query` -> `leave_requests` DB record -> HR + Manager notifications -> HR approval -> leave balance deducted.
   - Scenario 4: `SupportAgent` -> `TechAgent` + `FinanceAgent` escalation; `SalesAgent` -> `LegalAgent` + `FinanceAgent` deal review.
3. **Production Hardening & Documentation**
   - Add structured request logging middleware, global exception handlers, configurable CORS origins, and startup health verification.
   - Finalize [README.md](file:///l:/RAG/README.md), [.env.example](file:///l:/RAG/.env.example), [docker-compose.yml](file:///l:/RAG/docker-compose.yml), and regenerate [requirements.txt](file:///l:/RAG/requirements.txt).

### Day 7 Deliverables & Acceptance Criteria
- Full pytest suite (unit + RBAC + E2E) passes cleanly with zero regressions.
- Complete live walkthrough works in `http://localhost:8000/docs` (FastAPI) and `http://localhost:8501` (Streamlit UI) backed by MongoDB, Qdrant, and Gemini.

---

## Summary Checklist (Day-by-Day Milestones)

| Day | Focus | Key Output |
| :--- | :--- | :--- |
| **Day 1** | Auth & Infrastructure | Live MongoDB/Qdrant + Admin-verified onboarding gate |
| **Day 2** | Data & Messaging Bus | 3-tier RBAC ingestion + `notifications` & `agent_tasks` collections + KB seed script |
| **Day 3** | Agent Core & HR | `SupervisorAgent`, `ExecutiveAdminAgent`, `HRAgent` + 3-day leave end-to-end flow |
| **Day 4** | Core Ops Agents | `TechAgent`, `FinanceAgent`, `SupportAgent` + linked ticket/refund escalations |
| **Day 5** | Commercial & Legal | `SalesAgent`, `MarketingAgent`, `LegalAgent` + contract/campaign workflows |
| **Day 6** | Remaining Agents & Stream | `OperationsAgent`, `ProductAgent`, `BusinessAgent` + dynamic RBAC registry + SSE streaming |
| **Day 7** | UI, E2E & Hardening | Streamlit dashboard + full E2E test suite + Docker Compose production setup |
