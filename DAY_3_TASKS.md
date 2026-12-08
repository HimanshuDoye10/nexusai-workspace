# Day 3 Task Checklist — Modular Agents, Supervisor, Executive Admin & HR Leave Workflow

> **Goal:** An employee asks for leave in chat; `SupervisorAgent` hands off to `HRAgent`; a `LR-XXXX` record is created, HR and the manager are notified, and approval deducts the balance.
>
> **Source:** Day 3 of [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

## Architecture

```
HTTP      POST /query                       GET|POST /hr/leaves, PATCH /hr/leaves/{code}/decision
             |                                        |
Agents    ChatService -> AgentWorkflow                |
          SupervisorAgent -> HRAgent / ExecutiveAdminAgent
             |  tools (bound to the signed-in user)   |
Domain    HRService, NotificationService, TaskService, AuthService, AuditService, vector store
```

- **Business rules live in services only.** REST routes and agent tools call the same `HRService`, so they cannot drift.
- **Agents are built per request.** Every tool closes over the signed-in user; the model never chooses who it is acting as.
- **Two layers of permission.** A role only receives the tools it may use, and the service checks again.
- **One registry** (`app/agents/registry.py`) says which agents a user gets. A Day 4 agent is one new file plus one registry entry.

**Tech:** FastAPI, LlamaIndex `AgentWorkflow` + `FunctionAgent`, Gemini, MongoDB, Qdrant, pytest.

## Decisions (change any of these if the company rule differs)

| # | Rule |
|---|------|
| D1 | The leave policy is `public` **and** `department="general"` (managers only see public documents under their own department or `general`). |
| D2 | Leave is counted in **calendar days**, inclusive. Dec 10–12 = 3 days. |
| D3 | Leave types: `casual`, `sick`, `earned`. Personal reasons or travel map to `casual`. |
| D4 | `casual` and `earned` must start tomorrow or later. `sick` may start up to 7 days in the past. |
| D5 | Pending requests reserve balance. Overlapping pending/approved requests are refused. |
| D6 | Approvers: CEO/CTO, HR manager, or the requester's `manager_id`. Nobody approves their own leave. |
| D7 | More than 5 days needs the HR manager or CEO/CTO. |
| D8 | Only `pending` requests can be decided, once. |
| D9 | No `manager_id`: HR alone is notified and approves. |
| D10 | Grievances are stored as `agent_tasks` until the Day 4 ticket service exists. |
| D11 | Chat decisions require the exact `LR-` code or username in the user's own message; announcements require "announce" or "publish". This stops text inside a retrieved document from triggering them. |
| D12 | Chat onboarding approval works on pending accounts only and cannot grant `ceo`/`cto`. |
| D13 | `casual` and `earned` leave over 5 days must start at least 14 calendar days ahead. `sick` is exempt. |
| D14 | Pending or approved requests with no day between them count as one stretch. The notice rule (D13) adds up `casual` and `earned`; HR sign-off (D7) adds up every type. |

## Global constraints

- No new dependencies.
- Tests that touch MongoDB or Qdrant use their own `test_*` database or collection and drop it.
- Departments come from `app/core/constants.py`.
- No commits until asked.

## Review focus

1. Two decisions on one request must deduct the balance once.
2. Two quick submissions must not reserve more than the balance.
3. An employee must not reach approval or executive tools, whatever the message says.
4. A model failure after an action succeeded must still report the action.
5. Internal errors must not reach the model or the user as raw text.

---

## Task 3.1 — Make the HR leave policy public
**Files:** `scripts/seed_knowledge_base.py`, `tests/test_seed_task2_7.py`

- [x] Test: Sales manager and employee retrieve `hr_leave_policy.md`.
- [x] Test: a database holding the old department-only copy ends with exactly one public copy after re-seeding.
- [x] Reclassify the seed entry (D1) and state rules D2 and D4 in its text.
- [x] Seeder replaces its own outdated copies (matched on `metadata.seeded`), never user uploads.

## Task 3.2 — Leave domain service
**Files:** create `app/services/hr_service.py`; modify `app/core/config.py`, `.env.example`; test `tests/test_hr_service_task3_2.py`

**Produces** `HRService(settings, mongo_service, notification_service, today_provider=date.today)`:
`submit_leave(user, leave_type, start_date, end_date, reason) -> dict`,
`list_leave_requests(user, status_filter=None, limit=50) -> list[dict]`,
`decide_leave(user, request_code, decision, comment="") -> dict`,
`get_balance(username) -> {"balance", "pending", "available"}`,
`get_employee_profile(actor, username) -> dict`, `has_direct_reports(username) -> bool`, `is_hr_staff(user) -> bool`.
Errors: `ValueError` (rule broken), `PermissionError`, `LookupError`.

- [x] Tests for D2–D9 and review focus 1–2, then implement.

## Task 3.3 — Leave REST endpoints
**Files:** create `app/api/department_routes.py`; modify `app/models/schemas.py`, `app/api/deps.py`, `app/main.py`; test `tests/test_hr_routes_task3_3.py`

- [x] `GET /hr/leaves`, `POST /hr/leaves` (201), `PATCH /hr/leaves/{request_code}/decision`; also under `/api/v1`.
- [x] Errors map to 400 / 403 / 404 / 503; anonymous gets 401.

## Task 3.4 — Agent foundation
**Files:** create `app/agents/{__init__,context,base}.py`; test `tests/test_agent_base_task3_4.py`

**Produces** `AgentServices`, `AgentContext(user, services, user_message, today)` with an action/source recorder; `make_tool`, `make_kb_search_tool`, `make_inbox_tools`, `make_send_notification_tool`, `require_user_mention`.

- [x] Search always applies the user's RBAC filter, narrowed by department when given.
- [x] Tool errors become short messages; unexpected errors are logged and hidden (review focus 5).

## Task 3.5 — HRAgent
**Files:** create `app/agents/hr_agent.py`; test `tests/test_hr_agent_task3_5.py`

- [x] Nine tools: `search_hr_policy`, `get_my_leave_balance`, `submit_leave_request`, `list_leave_requests`, `approve_or_reject_leave`, `get_employee_profile`, `log_hr_grievance_or_ticket`, `trigger_new_hire_it_onboarding`, `send_hr_notification`.
- [x] Employees get no approval, onboarding-trigger or notification tools.

## Task 3.6 — ExecutiveAdminAgent and audit log
**Files:** create `app/agents/executive_agent.py`, `app/services/audit_service.py`; test `tests/test_executive_agent_task3_6.py`

- [x] Seven tools: `search_all_company_knowledge`, `get_company_kpi_summary`, `list_pending_onboarding_requests`, `approve_or_reject_user_onboarding`, `publish_company_announcement`, `inspect_audit_logs`, `notify_department`.
- [x] KPI counts for modules not built yet report 0 and say so.
- [x] D11 and D12 are tested.

## Task 3.7 — Supervisor, registry and ChatService
**Files:** create `app/agents/{supervisor,registry,orchestrator}.py`; test `tests/test_orchestrator_task3_7.py`

**Produces** `ChatService(settings, llm_provider, services, today_provider).chat(user, message, history) -> ChatResult(reply, agents_involved, actions_executed, notifications_created, sources)`.

- [x] Scripted-model tests run the real `AgentWorkflow`: handoff, tool call, database write, reply.
- [x] Non-admins have no route to `ExecutiveAdminAgent` (review focus 3).
- [x] Review focus 4 is tested. Every run is written to `query_logs`.

## Task 3.8 — Chat endpoint
**Files:** create `app/api/chat_routes.py`; modify `app/models/schemas.py`, `app/api/deps.py`, `app/main.py`; test `tests/test_query_route_task3_8.py`

- [x] `POST /query` `{message, history}`; 401 anonymous, 422 blank, 503 Gemini not configured, 502 agent failure.

## Task 3.9 — Live verification
**Files:** test `tests/test_live_agents_task3_9.py`; modify `README.md`

- [x] Real Gemini + MongoDB + Qdrant: the plan's leave sentence creates a 3-day casual request; the manager approves in chat; balance goes 12 → 9.
- [x] Full `pytest` passes. Re-run the seeder on the development database.

## Not in Day 3

Chat screen in the React portal, streaming (Day 6), leave cancellation, other department agents.
