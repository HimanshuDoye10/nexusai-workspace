# Enterprise RBAC Multi-Agent RAG API (FastAPI + LlamaIndex + Gemini + MongoDB + Qdrant)

A FastAPI backend for a multi-agent Retrieval-Augmented Generation (RAG) system with **JWT authentication** and **role/department access control** enforced at the database layer:
- **Orchestration**: LlamaIndex `AgentWorkflow` & `FunctionAgent` (`ResearchAgent`, `AnalystAgent`, `WriterAgent`)
- **LLM & Embeddings**: Google Gemini (`gemini-3.7-flash` & `gemini-embedding-001`)
- **Operational Data & Auth**: **MongoDB** (`users`, `documents`, `query_logs`)
- **AI Vector Database**: **Qdrant** (`llama-index-vector-stores-qdrant`) with per-user metadata filtering

## Role-Based Access Control (RBAC)

| Role | Department | Access Scope |
| :--- | :--- | :--- |
| **`ceo`** | `executive` | Full access to all company, department, executive, and user records |
| **`manager`** | `sales` | Access to `sales`, `users`, and `general` (`public`/`department`) + own docs |
| **`manager`** | `marketing` | Access to `marketing`, `users`, and `general` (`public`/`department`) + own docs |
| **`user`** | any | Access only to own docs (`owner_id == username`) and `public` docs |

All vector searches in Qdrant (`POST /retrieve`, `POST /query`) and MongoDB queries (`GET /documents`, `GET /queries`) filter records **before** any context reaches Gemini.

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
   - `POST /retrieve` / `POST /query` — Query RAG and multi-agent workflow strictly within the logged-in user's scope.

## Run Tests
```powershell
.\.venv\Scripts\pytest.exe -v
```
