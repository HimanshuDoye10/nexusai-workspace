# Day 4 Task Checklist — Core Operational Agents (`TechAgent`, `FinanceAgent`, `SupportAgent`)

> **Goal:** Build persistent IT/Support ticketing (`tickets`) and Finance expense/refund governance (`expenses`), mount **`TechAgent`**, **`FinanceAgent`**, and **`SupportAgent`** in `AgentWorkflow` with role-scoped tools and cross-agent handoffs, expose REST endpoints, and integrate them into the React portal.
>
> **Source:** Day 4 of [IMPLEMENTATION_PLAN.md](file:///l:/RAG/IMPLEMENTATION_PLAN.md#L133-L167), continuing from [DAY_3_TASKS.md](file:///l:/RAG/DAY_3_TASKS.md).

---

## Architecture (Extending Day 3 Pattern)

```
HTTP      POST /query                       GET|POST /tickets, PATCH /tickets/{code}
             |                              GET|POST /finance/expenses, PATCH /finance/expenses/{code}/decision
             |                              GET /finance/budget
Agents    ChatService -> AgentWorkflow
          SupervisorAgent -> HRAgent / TechAgent / FinanceAgent / SupportAgent / ExecutiveAdminAgent
             |  (cross-handoffs: SupportAgent -> TechAgent / FinanceAgent; HRAgent -> TechAgent)
Domain    TicketService, FinanceService, HRService, NotificationService, TaskService, AuditService, Qdrant
```

- **Business rules live in services only.** REST endpoints and agent tools share `TicketService` and `FinanceService`, so behavior cannot drift.
- **Agents are built per request.** Tools close over the signed-in `AuthenticatedUser`; the LLM never selects the acting identity.
- **Two layers of permission.** Each specialist tool builder only mounts tools permitted for the user's role/department, and the backing service re-validates every write/decision.
- **One registry** ([app/agents/registry.py](file:///l:/RAG/app/agents/registry.py)) registers `TechAgent`, `FinanceAgent`, and `SupportAgent` and automatically filters `can_handoff_to` against mounted agents for that user.

**Tech:** FastAPI, LlamaIndex `AgentWorkflow` + `FunctionAgent`, Gemini (`gemini-3.5-flash-lite`), MongoDB, Qdrant, React + Vite, pytest.

---

## Decisions (Update Before Implementation if Company Policy Differs)

| # | Rule |
|---|---|
| D1 | **Ticket Codes & Scopes:** `TicketService` stores `tickets` in `mongo_tickets_collection` (`"tickets"`) with atomic `TKT-XXXX` codes (via `counters`), `department` in `{"technology", "support", "operations", "hr"}`, `ticket_type` (`"it"`, `"access"`, `"incident"`, `"customer_support"`, `"grievance"`), `priority` (`"P0"`, `"P1"`, `"P2"`, `"P3"`), `status` (`"open"`, `"in_progress"`, `"resolved"`, `"closed"`), `assigned_agent`, and optional `linked_ticket_id` + `task_code`. |
| D2 | **Ticket Visibility & Updates:** `ceo`/`cto` see all tickets. `technology` manager sees all `technology` tickets; `support` manager sees all `support` tickets. Standard employees and other managers see tickets they created (`created_by == user.username`) or are assigned to (`assignee == user.username`). Only `ceo`/`cto`, the ticket's department manager (`technology`/`support`), or an explicit `assignee` may transition ticket status; requesters may add comments/close their own non-incident tickets if desired, never re-assign incidents. |
| D3 | **P0 Production Incidents:** Logging a `P0` incident notifies the `technology` department **and** sends an executive alert to `ceo`/`cto` (or `executive` department/admins) immediately, recording both notifications in `AgentContext`. |
| D4 | **Expense Claim Codes & Rules:** `FinanceService` stores `expenses` in `mongo_expenses_collection` (`"expenses"`) with atomic `EXP-XXXX` codes, `amount > 0`, `currency` (default `"USD"`), `category` (`"travel"`, `"equipment"`, `"software"`, `"meals"`, `"conference"`, `"refund"`, `"other"`), `status` (`"pending"`, `"approved"`, `"rejected"`), and `reviewed_by`. Every submission notifies the `finance` department. |
| D5 | **Expense Approvals & Executive Escalation:** Claims `<= $2,500` may be approved/rejected by Finance Manager (`manager` in `finance`) or `ceo`/`cto`. Claims `> $2,500` require **`ceo` / `cto` approval** (`finance` manager receives `PermissionError`). Nobody can decide their own expense claim. |
| D6 | **Department Budget Checks:** `FinanceService.get_department_budget(user, department="")` computes baseline annual/quarterly caps + approved/pending `expenses` totals; `ceo`/`cto` and `finance` manager can query any department, other managers can query only their own department, and employees receive `PermissionError` (can still view their own claims). |
| D7 | **Multi-Agent Handoffs & Unbuilt Day 5 Targets:** `SupportAgent` can hand off live inside `AgentWorkflow` to `TechAgent` (`escalate_bug_to_tech`) and `FinanceAgent` (`escalate_refund_to_finance`) by creating linked MongoDB records (`linked_ticket_id` + `TASK-XXXX`) **and** handing off/noting next steps cleanly. For targets built on Day 5 (`LegalAgent` from Finance, `SalesAgent` from Support), queue a persistent `agent_tasks` entry + notify `legal` / `sales` departments. |
| D8 | **Chat Target Guardrail (`require_user_mention`):** Deciding an expense (`EXP-XXXX`) or mutating/updating an existing ticket (`TKT-XXXX`) in chat requires naming that exact code in the user's message so retrieved documents cannot spoof instructions. |
| D9 | **Role Tool Availability (`registry.py`):** Verified employees get self-service IT/support/expense submission (`create_it_ticket`, `request_software_or_system_access`, `submit_expense_claim`, `list_expense_claims`, `create_customer_ticket`, etc.) without manager approval or internal infra tools. Finance/Admin-only tools (`approve_or_reject_expense`, `process_customer_refund_request`, `flag_payment_terms_to_legal`) never mount for regular employees. |

---

## Global Constraints

- Follow existing Day 3 conventions in [app/agents/](file:///l:/RAG/app/agents) (`allow_parallel_tool_calls=False`, `streaming=False`, `make_tool` error wrapping, `to_json`, `SHARED_RULES`).
- No new Python/Node dependencies unless strictly necessary.
- Tests touching MongoDB or Qdrant use isolated `test_*` databases/collections and clean them up.
- Departments come strictly from [app/core/constants.py](file:///l:/RAG/app/core/constants.py).
- Commit only when explicitly asked.

---

## Review Focus

1. Support crash + billing escalation creates linked `tickets` (`support` ticket linked to `technology` ticket) + `agent_tasks` (`TechAgent` & `FinanceAgent`) + notifications in MongoDB.
2. Double-decision on an `EXP-XXXX` claim only succeeds once (`pending` -> `approved`/`rejected`), and self-approval is always blocked (`403`).
3. Regular employees (`alice`, `bob`) cannot reach `approve_or_reject_expense`, `log_production_incident` (if manager-scoped) or `check_department_budget`, and cannot read other employees' private tickets or expense claims.
4. `ExecutiveAdminAgent.get_company_kpi_summary()` reports live counts for `tickets` and `expenses` (updating the unbuilt-modules note to reference only `deals`).
5. `SupervisorAgent` system prompt removes the Day 3 "IT tickets or expense claims are not available yet" disclaimer.

---

## Task 4.1 — Configuration, Schemas & Knowledge Seed Alignment
**Files:** [app/core/config.py](file:///l:/RAG/app/core/config.py), [.env.example](file:///l:/RAG/.env.example), [app/models/schemas.py](file:///l:/RAG/app/models/schemas.py), [scripts/seed_knowledge_base.py](file:///l:/RAG/scripts/seed_knowledge_base.py)

- [x] **4.1.1** Add `mongo_tickets_collection: str = "tickets"` and `mongo_expenses_collection: str = "expenses"` to `Settings` in [config.py](file:///l:/RAG/app/core/config.py) and [.env.example](file:///l:/RAG/.env.example).
- [x] **4.1.2** Add Pydantic schemas in [schemas.py](file:///l:/RAG/app/models/schemas.py):
  - Tickets: `TicketCreateRequest`, `TicketUpdateRequest`, `TicketItem`, `TicketListResponse`
  - Expenses & Budgets: `ExpenseCreateRequest`, `ExpenseDecisionRequest`, `ExpenseItem`, `ExpenseListResponse`, `DepartmentBudgetResponse`
- [x] **4.1.3** Ensure [seed_knowledge_base.py](file:///l:/RAG/scripts/seed_knowledge_base.py) includes clear support troubleshooting/refund policy docs (e.g., `support_refund_sla_kb.md` under `support` + verify `finance_expense_policy.md` threshold rules match D5 `$500` review / `$2,500` CEO/CTO gate) and update unit test [tests/test_core_task1_2.py](file:///l:/RAG/tests/test_core_task1_2.py) if needed.

---

## Task 4.2 — Persistent Ticketing Service (`TicketService`)
**Files:** create [app/services/ticket_service.py](file:///l:/RAG/app/services/ticket_service.py); test [tests/test_ticket_service_task4_2.py](file:///l:/RAG/tests/test_ticket_service_task4_2.py)

- [x] **4.2.1** Implement `TicketService(settings, mongo_service, notification_service)` managing `tickets` collection with indexes on `ticket_code` (unique), `(department, status, created_at)`, `created_by`, and `linked_ticket_id`.
- [x] **4.2.2** Implement lifecycle methods:
  - `create_ticket(user, department, ticket_type, priority, title, description, assigned_agent=None, linked_ticket_id=None, task_code=None) -> dict`: generates atomic `TKT-XXXX`, validates priority (`P0`–`P3`), sets `status="open"`, notifies target department (plus admins if `priority == "P0"`).
  - `list_tickets(user, department_filter=None, status_filter=None, limit=50) -> list[dict]` enforcing D2 RBAC visibility.
  - `update_ticket(user, ticket_code, status=None, resolution_note=None, linked_ticket_id=None, assignee=None) -> dict` validating allowed status transitions and D2 authorization.
  - `link_tickets(parent_code, child_code)` helper for Support -> Tech escalations.
- [x] **4.2.3** Write unit & live MongoDB tests covering `TKT-XXXX` generation, RBAC visibility isolation, `P0` executive alerting, ticket linking, and invalid status/permission errors.

---

## Task 4.3 — Persistent Finance & Expense Service (`FinanceService`)
**Files:** create [app/services/finance_service.py](file:///l:/RAG/app/services/finance_service.py); test [tests/test_finance_service_task4_3.py](file:///l:/RAG/tests/test_finance_service_task4_3.py)

- [x] **4.3.1** Implement `FinanceService(settings, mongo_service, notification_service)` managing `expenses` collection with indexes on `claim_code` unique, `(username, status)`, and `(department, status, created_at)`.
- [x] **4.3.2** Implement lifecycle & budget methods:
  - `submit_expense(user, amount, currency, category, description, ticket_ref=None) -> dict`: generates atomic `EXP-XXXX`, validates `amount > 0` & non-empty description, stores `status="pending"`, notifies `finance` department.
  - `list_expenses(user, status_filter=None, department_filter=None, limit=50) -> list[dict]` (Admin & Finance Manager see all; other managers see own + department expenses; employees see own only).
  - `decide_expense(user, claim_code, decision, comment="") -> dict`: atomic `find_one_and_update` guarding against double-decision, self-approval (`403`), and enforcing `$2,500` Admin escalation (D5); notifies claimant.
  - `get_department_budget(user, department="") -> dict`: enforces D6 scope and aggregates allocated cap vs. `approved` spend and `pending` exposure.
- [x] **4.3.3** Write unit & live MongoDB tests covering submission, duplicate decision guard, `$2,500` CEO/CTO threshold, self-approval denial, and budget calculations.

---

## Task 4.4 — Tickets & Finance REST Endpoints
**Files:** modify [app/api/department_routes.py](file:///l:/RAG/app/api/department_routes.py), [app/api/deps.py](file:///l:/RAG/app/api/deps.py), [app/main.py](file:///l:/RAG/app/main.py), [app/agents/context.py](file:///l:/RAG/app/agents/context.py); test [tests/test_day4_routes_task4_4.py](file:///l:/RAG/tests/test_day4_routes_task4_4.py)

- [x] **4.4.1** Initialize `TicketService` & `FinanceService` in [main.py](file:///l:/RAG/app/main.py) `lifespan` (and attach to `AgentServices` in [app/agents/context.py](file:///l:/RAG/app/agents/context.py)), plus expose `get_ticket_service` and `get_finance_service` in [deps.py](file:///l:/RAG/app/api/deps.py).
- [x] **4.4.2** Expose protected routes in [department_routes.py](file:///l:/RAG/app/api/department_routes.py) (available at both `/` and `/api/v1`):
  - `GET /tickets` (`department`, `status`, `limit` query filters)
  - `POST /tickets` (`201 Created`)
  - `PATCH /tickets/{ticket_code}` (status/note/assignee update)
  - `GET /finance/expenses` (`status`, `department`, `limit`)
  - `POST /finance/expenses` (`201 Created`)
  - `PATCH /finance/expenses/{claim_code}/decision` (`approve`/`reject`)
  - `GET /finance/budget` (`department` query param)
- [x] **4.4.3** Write API route tests verifying `401` anonymous guards, `400`/`403`/`404` mappings, and E2E ticket + expense REST lifecycles.

---

## Task 4.5 — Build `TechAgent` (`7+` Tools)
**Files:** create [app/agents/tech_agent.py](file:///l:/RAG/app/agents/tech_agent.py); test [tests/test_tech_agent_task4_5.py](file:///l:/RAG/tests/test_tech_agent_task4_5.py)

- [x] **4.5.1** Implement role-scoped tools in `build_tech_tools(context)`:
  1. `search_tech_docs_and_runbooks` (`make_kb_search_tool(..., department_hint="technology")`)
  2. `create_it_ticket` (creates `technology` ticket via `TicketService`)
  3. `request_software_or_system_access` (creates `access` ticket + notifies `technology`)
  4. `list_assigned_it_tickets` (RBAC-filtered `tickets` list)
  5. `update_ticket_status` (protected by D2 + `require_user_mention` on `TKT-XXXX`)
  6. `log_production_incident` (`P0`–`P3` incident ticket -> notifies `technology`, plus Admins on `P0`)
  7. `provision_new_hire_it_setup` (Tech Manager / Admin only: completes onboarding `TASK-XXXX` from `HRAgent`, logs provisioning `TKT-XXXX`, notifies requester/HR)
  8. `send_tech_notification` (`make_send_notification_tool`, Tech Manager / Admin only)
- [x] **4.5.2** Configure `TechAgent` (`can_handoff_to=[SUPERVISOR_AGENT_NAME]`) and write comprehensive unit tests covering role-restricted tools, `P0` alerts, `TASK-XXXX` onboarding fulfillment, and D8 guardrails.

---

## Task 4.6 — Build `FinanceAgent` (`7+` Tools)
**Files:** create [app/agents/finance_agent.py](file:///l:/RAG/app/agents/finance_agent.py); test [tests/test_finance_agent_task4_6.py](file:///l:/RAG/tests/test_finance_agent_task4_6.py)

- [x] **4.6.1** Implement role-scoped tools in `build_finance_tools(context)`:
  1. `search_finance_policies` (`make_kb_search_tool(..., department_hint="finance")`)
  2. `submit_expense_claim` (creates `EXP-XXXX` + notifies `finance`)
  3. `list_expense_claims` (RBAC-filtered `expenses` list)
  4. `approve_or_reject_expense` (Finance Manager / Admin only; validates `require_user_mention` on `EXP-XXXX` and `$2,500` CEO/CTO threshold)
  5. `check_department_budget` (Managers + Finance Manager + Admin only via `FinanceService.get_department_budget`)
  6. `process_customer_refund_request` (Finance Manager / Admin / handoff flow: logs `refund` claim/review & updates linked refund `agent_tasks`, notifying `finance` & `support`)
  7. `flag_payment_terms_to_legal` (Managers + Finance/Admin only: creates `agent_tasks` entry for `LegalAgent` & notifies `legal` department)
- [x] **4.6.2** Configure `FinanceAgent` (`can_handoff_to=[SUPERVISOR_AGENT_NAME]`) and write unit tests verifying employee self-service isolation, `$2,500` threshold, refund processing, and Legal handoff task creation.

---

## Task 4.7 — Build `SupportAgent` (`7+` Tools) & Cross-Agent Handoffs
**Files:** create [app/agents/support_agent.py](file:///l:/RAG/app/agents/support_agent.py); test [tests/test_support_agent_task4_7.py](file:///l:/RAG/tests/test_support_agent_task4_7.py)

- [x] **4.7.1** Implement role-scoped tools in `build_support_tools(context)`:
  1. `search_support_kb` (`make_kb_search_tool(..., department_hint="support")`)
  2. `create_customer_ticket` (creates `support` ticket `TKT-XXXX`)
  3. `update_customer_ticket` (Support Manager / Admin / assignee; `require_user_mention` on `TKT-XXXX`)
  4. `list_support_tickets` (RBAC-filtered `support` tickets)
  5. `escalate_bug_to_tech` (creates linked `technology` `TKT-XXXX` + `TASK-XXXX` -> `TechAgent`, notifies `technology`, enables immediate handoff to `TechAgent`)
  6. `escalate_refund_to_finance` (creates `TASK-XXXX` -> `FinanceAgent` with customer/ticket context, notifies `finance`, enables immediate handoff to `FinanceAgent`)
  7. `notify_sales_of_expansion_or_churn` (creates `TASK-XXXX` -> `SalesAgent` & notifies `sales` department)
- [x] **4.7.2** Configure `SupportAgent` (`can_handoff_to=[SUPERVISOR_AGENT_NAME, "TechAgent", "FinanceAgent"]`) and write unit tests verifying linked ticket escalation, `TASK-XXXX` handoffs, and RBAC restrictions.

---

## Task 4.8 — Wire Registry, Supervisor, Executive KPIs & Agent Context
**Files:** modify [app/agents/context.py](file:///l:/RAG/app/agents/context.py), [app/agents/registry.py](file:///l:/RAG/app/agents/registry.py), [app/agents/supervisor.py](file:///l:/RAG/app/agents/supervisor.py), [app/agents/hr_agent.py](file:///l:/RAG/app/agents/hr_agent.py), [app/agents/executive_agent.py](file:///l:/RAG/app/agents/executive_agent.py); test [tests/test_day4_orchestrator_task4_8.py](file:///l:/RAG/tests/test_day4_orchestrator_task4_8.py)

- [x] **4.8.1** Add `tickets: TicketService` and `finance: FinanceService` to `AgentServices` in [context.py](file:///l:/RAG/app/agents/context.py).
- [x] **4.8.2** Register `TechAgent`, `FinanceAgent`, and `SupportAgent` in `SPECIALIST_AGENTS` in [registry.py](file:///l:/RAG/app/agents/registry.py) and allow `HRAgent` -> `TechAgent` optional handoff when `TechAgent` is mounted.
- [x] **4.8.3** Update [supervisor.py](file:///l:/RAG/app/agents/supervisor.py) system prompt to route IT/incident/access requests to `TechAgent`, expense/budget/refund requests to `FinanceAgent`, and customer support/escalation requests to `SupportAgent`.
- [x] **4.8.4** Update `get_company_kpi_summary` in [executive_agent.py](file:///l:/RAG/app/agents/executive_agent.py) so `tickets` and `expenses` report breakdown counts by status (`tickets_by_status`, `expenses_by_status`) and only `deals` remains noted as unbuilt.
- [x] **4.8.5** Update [hr_agent.py](file:///l:/RAG/app/agents/hr_agent.py) (`log_hr_grievance_or_ticket`) if switching grievances from `agent_tasks` to `TicketService(department="hr")` or keeping dual-compatible tests cleanly passing.
- [x] **4.8.6** Write scripted-LLM orchestrator tests in [tests/test_day4_orchestrator_task4_8.py](file:///l:/RAG/tests/test_day4_orchestrator_task4_8.py) verifying `SupervisorAgent -> SupportAgent -> TechAgent / FinanceAgent` multi-hop handoffs, `FinanceAgent` approval flows, and tool RBAC enforcement.

---

## Task 4.9 — React Portal Integration (`Tickets & Support` + `Expenses & Budget` + Agent UI)
**Files:** create [opsApi.js](file:///l:/RAG/frontend/src/api/opsApi.js), [TicketsPanel.jsx](file:///l:/RAG/frontend/src/components/TicketsPanel.jsx), [FinancePanel.jsx](file:///l:/RAG/frontend/src/components/FinancePanel.jsx); modify [Sidebar.jsx](file:///l:/RAG/frontend/src/components/Sidebar.jsx), [TopBar.jsx](file:///l:/RAG/frontend/src/components/TopBar.jsx), [ChatPanel.jsx](file:///l:/RAG/frontend/src/components/ChatPanel.jsx), [AgentsPreview.jsx](file:///l:/RAG/frontend/src/components/AgentsPreview.jsx), [DashboardOverview.jsx](file:///l:/RAG/frontend/src/components/DashboardOverview.jsx), [App.jsx](file:///l:/RAG/frontend/src/App.jsx), [index.css](file:///l:/RAG/frontend/src/index.css), [frontend/README.md](file:///l:/RAG/frontend/README.md)

- [x] **4.9.1** Add `opsApi.js` wrapping `/tickets`, `/tickets/{code}`, `/finance/expenses`, `/finance/expenses/{code}/decision`, and `/finance/budget`.
- [x] **4.9.2** Add **Tickets & Incidents** panel (`TicketsPanel.jsx`): submit IT/access/incident/customer support tickets, inspect linked escalations (`linked_ticket_id`), filter by status/department, and update/resolve tickets when authorized.
- [x] **4.9.3** Add **Expenses & Budget** panel (`FinancePanel.jsx`): submit expense claims, inspect department budget utilization (for authorized managers/Finance/Admin), and approve/reject `EXP-XXXX` claims enforcing the `$2,500` CEO/CTO gate.
- [x] **4.9.4** Update `ChatPanel.jsx` (active agent pills + IT/expense/support prompt chips), `AgentsPreview.jsx` + `DashboardOverview.jsx` (`TechAgent`, `FinanceAgent`, `SupportAgent` marked `Live · Day 4`), `Sidebar.jsx`, `TopBar.jsx`, and `App.jsx` live refresh hooks.
- [x] **4.9.5** Verify `npm run lint` (`oxlint`, 0 warnings/errors) and `npm run build` (`vite build`).

---

## Task 4.10 — Live Multi-Agent E2E Verification & Documentation
**Files:** test `tests/test_live_day4_agents_task4_10.py`; modify [README.md](file:///l:/RAG/README.md)

- [ ] **4.10.1** Write live Gemini + MongoDB + Qdrant E2E scenarios:
  - **Scenario A (Support Crash + Billing Refund Escalation):** Support user reports crash + refund -> `SupportAgent` creates `TKT-XXXX`, escalates bug to `TechAgent` (`linked_ticket_id` + `TASK-XXXX`) and refund to `FinanceAgent` (`TASK-XXXX` + notifications).
  - **Scenario B (Expense Submission & Approval):** Employee submits expense via `/query` -> `FinanceAgent` creates `EXP-XXXX` & notifies Finance -> Finance Manager (or CEO if `>$2,500`) approves via chat -> claimant notified.
  - **Scenario C (P0 Production Incident):** Tech lead/user logs P0 outage -> `TechAgent` creates `P0` ticket & notifies `technology` + executive admins.
- [ ] **4.10.2** Run the complete `pytest` suite (`l:\RAG\.venv\Scripts\pytest.exe -v l:\RAG\tests`) and verify zero regressions across Days 1–4.
- [ ] **4.10.3** Update [README.md](file:///l:/RAG/README.md) with Day 4 endpoints and agent hierarchy.

---

## Day 4 Definition of Done
- [ ] `TicketService` (`tickets`) and `FinanceService` (`expenses`) share single-source business rules across REST APIs (`/tickets`, `/finance/expenses`, `/finance/budget`) and specialist agent tools.
- [ ] `TechAgent`, `FinanceAgent`, and `SupportAgent` mount cleanly inside `AgentWorkflow` via `registry.py` with strict role/department RBAC isolation.
- [ ] Cross-agent escalation (`SupportAgent -> TechAgent` + `FinanceAgent`, `HRAgent -> TechAgent`) persists linked tickets, `TASK-XXXX` items, and notifications in MongoDB.
- [ ] React portal supports IT/Support tickets, Expense claims/approvals/budgets, and live `TechAgent`/`FinanceAgent`/`SupportAgent` interaction in **Agent Chat**.
- [ ] Full backend `pytest` suite + frontend `npm run lint` & `npm run build` pass cleanly.
