# NexusAI Workspace — Enterprise RBAC Multi-Agent RAG & Operations Platform

An enterprise multi-agent Retrieval-Augmented Generation (RAG) and operations platform built with **FastAPI**, **LlamaIndex**, **Google Gemini**, **MongoDB**, **Qdrant**, and a **React + Vite** workspace portal (`frontend/`). Role-based access control (RBAC) is enforced at the database layer **before** any retrieved context reaches the LLM.

## Architecture & Tech Stack

- **API & Services**: FastAPI (`app/main.py`) with shared domain services so REST endpoints and agent tools follow identical business rules.
- **Multi-Agent Orchestration**: LlamaIndex `AgentWorkflow` & `FunctionAgent` (`app/agents/`):
  - **`SupervisorAgent`**: Front-desk router that answers general company and personal private-document questions and delegates specialized requests.
  - **`HRAgent`**: Leave balances/requests (`LR-XXXX`), policy search, employee profiles, HR grievances, new-hire IT handoffs, and structured candidate resume search (HR Manager / CEO / CTO).
  - **`TechAgent`**: IT helpdesk tickets, software/system access requests, P0–P3 production incidents, runbooks, and IT onboarding tasks (`TKT-XXXX`).
  - **`FinanceAgent`**: Expense claims (`EXP-XXXX`), approvals (`> $2,500` escalates to CEO/CTO), department budgets, customer refunds, and Legal escalations.
  - **`SupportAgent`**: Customer support tickets, troubleshooting KB, bug escalations to `TechAgent`, refund escalations to `FinanceAgent`, and Sales alerts.
  - **`ExecutiveAdminAgent`** *(CEO/CTO only)*: Company-wide search, KPI summary, onboarding approvals, public announcements, audit logs, and department notifications.
- **LLM & Embeddings**: Google Gemini (`gemini-3.5-flash-lite` & `gemini-embedding-001`, 3072 dimensions), with optional `GEMINI_SEARCH_MODEL` to isolate search helper and resume-extraction rate limits.
- **Hybrid Retrieval, Routing & Reranking**:
  - **Hybrid Qdrant Search** (`RETRIEVAL_MODE=hybrid`): Dense vectors + BM25 sparse vectors fused with Reciprocal Rank Fusion (RRF), plus `dense` fallback.
  - **Query Router** (`app/services/query_router.py` + `app/services/llm_router.py`): Rule-based routing (`sparse` for record IDs/exact quotes, `multi` for multi-part questions, `hybrid` default) with optional Gemini fallback for ambiguous queries.
  - **LLM Reranker** (`app/services/reranker.py`): Optional Gemini relevance scoring over top candidate chunks (`RERANK_ENABLED=true`).
- **Operational Database**: MongoDB (`users`, `documents`, `leave_requests`, `tickets`, `expenses`, `candidates`, `candidate_access_logs`, `notifications`, `agent_tasks`, `query_logs`).
- **Frontend Portal (`frontend/`)**: React 19 + Vite workspace (`NexusAI`) with light/dark glassmorphism UI, Overview dashboard, Agent Chat (Markdown rendering), Leave & Time Off, Tickets & Incidents, Expenses & Budget, Knowledge Base, HR Candidates, Inbox & Tasks, Profile, and Admin Approvals.

## Role-Based Access Control (RBAC)

Data isolation spans 4 access levels (`public`, `department`, `private`, `executive`) across canonical company departments (`executive`, `technology`, `hr`, `sales`, `marketing`, `finance`, `operations`, `product`, `support`, `business`, `legal`, `general`).

| Role | Department | Access Scope |
| :--- | :--- | :--- |
| **`ceo` / `cto`** | `executive` | Full access to all company, department, executive, and user records |
| **`manager`** | any department | `public` and `department` docs in own department, `users`, and `general` + own `private` docs |
| **`employee` / `user`** | any department | Own `private` docs (`owner_id == username`) and `public` company docs |

Every Qdrant vector search (`POST /retrieve`, `POST /query`, agent KB tools) and MongoDB query (`GET /documents`, operational endpoints) applies RBAC filters before results reach Gemini.

## Quick Start

### 1. Configure Environment Variables

Copy the example environment files and fill in your local secrets (never commit `.env` or `frontend/.env`):

```powershell
Copy-Item .env.example .env
Copy-Item frontend\.env.example frontend\.env
```

Set `GOOGLE_API_KEY` and a strong `JWT_SECRET_KEY` in `.env`. See [`.env.example`](.env.example) for MongoDB, Qdrant, hybrid retrieval, reranking, and model quota options.

### 2. Start MongoDB & Qdrant

```powershell
docker compose up -d
```

### 3. Start the FastAPI Backend

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
```

Swagger UI is available at `http://localhost:8000/docs`.

### 4. Start the React Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. See [`frontend/README.md`](frontend/README.md) for frontend details.

### 5. First-Time Bootstrap & Knowledge Seeding

1. Create the initial CEO/CTO admin via `POST /auth/bootstrap-admin` (or in the portal's onboarding flow).
2. Seed sample multi-tier enterprise documents into MongoDB and Qdrant:
   ```powershell
   .\.venv\Scripts\python.exe scripts\seed_knowledge_base.py
   ```
3. *(Optional)* Rebuild the hybrid Qdrant collection from MongoDB if switching from `dense` to `hybrid`:
   ```powershell
   .\.venv\Scripts\python.exe scripts\reindex_hybrid.py --rebuild
   ```

## Key API Endpoints

Routes under `/api/v1` and `/` are mounted (except `/auth/*`, which uses `/auth`):

- **System & Auth**: `GET /health`, `POST /auth/bootstrap-admin`, `POST /auth/request-access`, `POST /auth/login`, `GET /auth/me`, `PATCH /auth/profile`, `GET /auth/pending-users`, `POST /auth/verify-user/{user_id}`, `POST /auth/users`
- **Knowledge & Retrieval**: `POST /ingest/text`, `POST /ingest/file`, `GET /documents`, `POST /retrieve`
- **Multi-Agent Chat**: `POST /query`
- **HR Leave & Candidates**: `GET|POST /hr/leaves`, `PATCH /hr/leaves/{request_code}/decision`, `POST /candidates/upload`, `GET /candidates/stats`, `GET /candidates/search`, `GET /candidates`, `POST /candidates/retry-failed`, `GET|DELETE /candidates/{candidate_code}`
- **Tickets & Finance**: `GET|POST /tickets`, `PATCH /tickets/{ticket_code}`, `GET|POST /finance/expenses`, `PATCH /finance/expenses/{claim_code}/decision`, `GET /finance/budget`
- **Inbox & Cross-Agent Tasks**: `GET /notifications`, `PATCH /notifications/{id}/read`, `DELETE /notifications/read`, `DELETE /notifications/{id}`, `GET /tasks`, `PATCH /tasks/{id}`

## Utility Scripts

- `scripts/seed_knowledge_base.py` — Seeds sample `public`, `department`, and `executive` knowledge documents.
- `scripts/reindex_hybrid.py` — Builds or rebuilds the hybrid dense + BM25 Qdrant collection from MongoDB.
- `scripts/eval_retrieval.py` — Benchmarks retrieval strategies (`dense`, `sparse`, `hybrid`, `rules`, `rules+gemini`, `rules+gemini+rerank`) against `scripts/retrieval_eval_set.json`.
- `scripts/generate_sample_resumes.py` — Generates fictional sample resumes for testing candidate extraction and structured search.

## Running Tests

Full suite requires MongoDB and Qdrant running; live agent tests also call the Gemini API:

```powershell
.\.venv\Scripts\pytest.exe -v
```

## Project Structure

```text
app/
  agents/       # Supervisor, specialist agents, tool builders, registry & orchestrator
  api/          # FastAPI routers (auth, routes, department ops, candidates, chat)
  core/         # Settings, department/role constants, JWT & RBAC filter builders
  models/       # Pydantic request/response schemas
  services/     # MongoDB, Qdrant hybrid/rerank/routing, Gemini, HR, Tickets, Finance, Candidates
frontend/       # React + Vite NexusAI Workspace portal
scripts/        # Seeding, hybrid reindexing, retrieval evaluation, sample resume generator
synthetic_data/ # Synthetic test corpus across all 4 RBAC tiers
tests/          # Unit and integration test suite
```
