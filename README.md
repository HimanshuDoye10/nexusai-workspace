# Enterprise RBAC Multi-Agent RAG API (FastAPI + LlamaIndex + Gemini + MongoDB + Qdrant)

A FastAPI backend for a multi-agent Retrieval-Augmented Generation (RAG) system with **JWT authentication** and **role/department access control** enforced at the database layer:
- **Orchestration**: LlamaIndex `AgentWorkflow` & `FunctionAgent` (`SupervisorAgent`, `HRAgent`, `ExecutiveAdminAgent`)
- **LLM & Embeddings**: Google Gemini (`gemini-3.5-flash-lite` & `gemini-embedding-001`)
- **Operational Data & Auth**: **MongoDB** (`users`, `documents`, `leave_requests`, `notifications`, `agent_tasks`, `query_logs`)
- **AI Vector Database**: **Qdrant** (`llama-index-vector-stores-qdrant`) with per-user metadata filtering

## Role-Based Access Control (RBAC)

| Role | Department | Access Scope |
| :--- | :--- | :--- |
| **`ceo`** | `executive` | Full access to all company, department, executive, and user records |
| **`manager`** | `sales` | Access to `sales`, `users`, and `general` (`public`/`department`) + own docs |
| **`manager`** | `marketing` | Access to `marketing`, `users`, and `general` (`public`/`department`) + own docs |
| **`user`** | any | Access only to own docs (`owner_id == username`) and `public` docs |

All vector searches in Qdrant (`POST /retrieve`, `POST /query`) and MongoDB document queries (`GET /documents`) filter records **before** any context reaches Gemini.

## Quick Start

1. Activate `.venv` and start local MongoDB (`docker compose up -d`).
2. Start FastAPI:
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
   ```
3. Open Swagger UI (`http://localhost:8000/docs`):
   - `POST /auth/bootstrap-admin` — Create the initial CEO/CTO Admin account (first-time setup).
   - `POST /auth/request-access` — Submit an employee onboarding request (`status="pending_verification"`).
   - `POST /auth/login` — Click **Authorize** in Swagger UI to log in as Admin (`ceo`/`cto`) and get a JWT token.
   - `GET /auth/pending-users` & `POST /auth/verify-user/{user_id}` — As Admin, verify pending users and assign `role`, `department`, and `manager_id` (or use `POST /auth/users` directly).
   - `POST /ingest/text` or `POST /ingest/file` — Ingest data tagged with `department` and `access_level` (`public`, `department`, `private`, `executive`).
   - `POST /retrieve` — Permission-filtered semantic search.
   - `POST /query` — Chat with the agents, e.g. `{"message": "I need 3 days leave from Dec 10 to Dec 12 for personal travel"}`. Send earlier turns in `history` for follow-ups.
   - `GET /hr/leaves`, `POST /hr/leaves`, `PATCH /hr/leaves/{request_code}/decision` — The same leave workflow without chat.

## Agents

```
SupervisorAgent  (reads and routes; changes nothing)
  ├── HRAgent              everyone; approval and HR tools depend on role
  └── ExecutiveAdminAgent  CEO and CTO only
```

Agents are built per request and act only as the signed-in user. Business rules live in `app/services/`, so chat and REST behave the same. To add an agent, create `app/agents/<name>_agent.py` and add one entry in `app/agents/registry.py`.

In chat, decisions must name their target ("approve LR-0001", "approve newbie as a finance employee") and announcements must say "announce" or "publish". Leave rules are listed in [DAY_3_TASKS.md](DAY_3_TASKS.md).

Seed the sample knowledge base with `.\.venv\Scripts\python.exe scripts\seed_knowledge_base.py`.

## Run Tests
Needs MongoDB and Qdrant running; some tests call Gemini and use API quota.

```powershell
.\.venv\Scripts\pytest.exe -v
```
