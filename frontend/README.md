# Enterprise Multi-Agent RAG — Frontend (React + Vite)

Standalone React client located inside `frontend/` so it can easily be moved to its own repository later.

## Setup & Run

```powershell
cd frontend
Copy-Item .env.example .env   # Uses VITE_API_BASE_URL=http://localhost:8000
npm install
npm run dev
```

Open http://localhost:5173 while FastAPI is running on http://localhost:8000.

## Integrated Backend Endpoints
- `GET /health`
- `POST /auth/bootstrap-admin`, `POST /auth/request-access`, `POST /auth/login`
- `GET /auth/me`, `PATCH /auth/profile`
- `GET /auth/pending-users`, `POST /auth/verify-user/{user_id}`, `POST /auth/users`
- `POST /ingest/text`, `POST /ingest/file`, `GET /documents`, `POST /retrieve`
- `GET /notifications`, `PATCH /notifications/{id}/read`, `GET /tasks`, `PATCH /tasks/{id}`
- `POST /query` (Multi-agent chat workflow: `SupervisorAgent`, `HRAgent`, `TechAgent`, `FinanceAgent`, `SupportAgent`, `ExecutiveAdminAgent`)
- `GET /hr/leaves`, `POST /hr/leaves`, `PATCH /hr/leaves/{request_code}/decision`
- `GET /tickets`, `POST /tickets`, `PATCH /tickets/{ticket_code}`
- `GET /finance/expenses`, `POST /finance/expenses`, `PATCH /finance/expenses/{claim_code}/decision`, `GET /finance/budget`
