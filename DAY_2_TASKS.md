# Day 2 Task Checklist — 3-Tier Knowledge Ingestion, Qdrant RBAC Retrieval & Notification/Task Bus

> **Objective:** Build the **AI Knowledge Pipeline (Gemini + Qdrant + MongoDB documents)** with strict 3-tier RBAC filtering (`public`, `department`, `private`, `executive`), create the persistent **MongoDB Notification & Cross-Agent Task Bus**, seed initial company knowledge, and integrate these workflows into the FastAPI backend and React portal.

---

## Baseline Entering Day 2
Already completed on Day 1 (`feature/initial-structure`):
- Live Docker **MongoDB** (`localhost:27017`) and **Qdrant** (`http://localhost:6333`).
- Canonical departments, roles, statuses, and defaults in [constants.py](file:///l:/RAG/app/core/constants.py).
- JWT auth, `bcrypt`, `AuthenticatedUser`, and RBAC filter builders (`build_qdrant_access_filter`, `build_mongo_access_filter`, `validate_ingest_permission`) in [security.py](file:///l:/RAG/app/core/security.py).
- Admin-verified onboarding, profiles, `/health`, and standalone React portal (`frontend/`).

---

## Task 2.1 — Gemini LLM & Embedding Service
**Target File:** [app/services/llm_service.py](file:///l:/RAG/app/services/llm_service.py)

- [x] **2.1.1** Create `GeminiService` wrapping:
  - `GoogleGenAI` (`model=settings.gemini_model`, `temperature=settings.gemini_temperature`)
  - `GoogleGenAIEmbedding` (`model_name=settings.gemini_embedding_model`)
- [x] **2.1.2** Add `_ensure_configured()` validating `settings.is_gemini_configured` (raises descriptive `ValueError` if missing/placeholder) and sync `LlamaSettings.llm`, `LlamaSettings.embed_model`, `chunk_size`, and `chunk_overlap`.
- [x] **2.1.3** Write unit tests (plus live Gemini embedding & LLM verification) in [tests/test_llm_task2_1.py](file:///l:/RAG/tests/test_llm_task2_1.py). (Also switched default `GEMINI_MODEL` to `gemini-3.5-flash-lite` after benchmarking `2.03s` vs `631.9s` on `gemini-3.7-flash`.)

---

## Task 2.2 — Qdrant Vector Store Service with Payload Indexing
**Target File:** [app/services/vector_store.py](file:///l:/RAG/app/services/vector_store.py)

- [x] **2.2.1** Implement `QdrantVectorStoreService`:
  - Supports **Qdrant Server** (`QDRANT_URL=http://localhost:6333`, initializing both `QdrantClient` and `AsyncQdrantClient`) and **local disk fallback** (`QDRANT_PATH=./data/qdrant`).
  - Auto-creates Qdrant `KEYWORD` payload indexes (`department`, `owner_id`, `access_level`, `source`) when connected to Qdrant Server for fast RBAC filtering.
- [x] **2.2.2** Implement document chunking & indexing methods:
  - `ingest_text(text, source, department, owner_id, access_level, metadata)` using `SentenceSplitter`.
  - `load_file_documents(file_path, source_name, department, owner_id, access_level)` supporting `.txt`, `.md`, `.pdf`, `.csv`, `.json` via `SimpleDirectoryReader`.
  - `index_documents(documents)` persisting 3072-dim embeddings into Qdrant `rag_chunks`.
- [x] **2.2.3** Implement RBAC-filtered retrieval & lifecycle methods:
  - `retrieve(query, top_k=None, filters=None)` using `aretrieve` (server mode) or `asyncio.to_thread(retriever.retrieve, ...)` (local disk mode).
  - `get_vector_count()` and `async def aclose()`.
- [x] **2.2.4** Test chunking, indexing, payload index creation, RBAC isolation (`ceo`, `cto`, `manager`, `employee`), and cleanup against live `rag_qdrant` in [tests/test_vector_store_task2_2.py](file:///l:/RAG/tests/test_vector_store_task2_2.py).

---

## Task 2.3 — MongoDB 3-Tier Operational Document Store
**Target File:** [app/services/mongo_service.py](file:///l:/RAG/app/services/mongo_service.py)

- [x] **2.3.1** Add MongoDB indexes on the `documents` collection:
  - `(department, access_level)`
  - `owner_id`
  - `(source, created_at)`
- [x] **2.3.2** Implement `save_document(...)` storing raw text + RBAC fields (`source`, `department`, `owner_id`, `access_level`, `metadata`, `chunks_created`, `created_at`).
- [x] **2.3.3** Implement RBAC-scoped read helpers using `build_mongo_access_filter(user)`:
  - `get_document_stats(user)` -> accessible document count and distinct `sources`.
  - `list_documents(user, limit=50)` -> document summaries (`id`, `source`, `department`, `owner_id`, `access_level`, `chunks_created`, `preview`, `created_at`) excluding unauthorized tiers.
- [x] **2.3.4** Write unit + live `rag_mongodb` tests verifying CEO, Manager, and Employee visibility rules in [tests/test_mongo_docs_task2_3.py](file:///l:/RAG/tests/test_mongo_docs_task2_3.py).

---

## Task 2.4 — Persistent Notification Bus Service
**Target Files:** [app/core/config.py](file:///l:/RAG/app/core/config.py), [app/services/notification_service.py](file:///l:/RAG/app/services/notification_service.py)

- [x] **2.4.1** Add `mongo_notifications_collection: str = "notifications"` and `mongo_tasks_collection: str = "agent_tasks"` to `Settings` in [config.py](file:///l:/RAG/app/core/config.py) and [.env.example](file:///l:/RAG/.env.example).
- [x] **2.4.2** Create `NotificationService` managing MongoDB `notifications` with indexes on `(recipient_user_id, is_read, created_at)` and `(recipient_department, created_at)`.
- [x] **2.4.3** Implement core notification methods:
  - `notify_user(recipient_username, sender_agent, title, message, ref_collection=None, ref_id=None)`
  - `notify_department(department, sender_agent, title, message, ref_collection=None, ref_id=None)`
  - `list_inbox(user, unread_only=False, limit=50)` (CEO/CTO sees all; Manager sees own + department notifications; Employee sees only own notifications)
  - `unread_count(user)`
  - `mark_as_read(user, notification_id)` (enforces ownership/department permission before updating `is_read=True`).
- [x] **2.4.4** Write unit + live MongoDB tests verifying department vs personal inbox isolation and mark-as-read authorization in [tests/test_notifications_task2_4.py](file:///l:/RAG/tests/test_notifications_task2_4.py).

---

## Task 2.5 — Cross-Agent Task Bus Service
**Target File:** [app/services/task_service.py](file:///l:/RAG/app/services/task_service.py)

- [x] **2.5.1** Create `TaskService` managing MongoDB `agent_tasks` with indexes on `task_code` (unique), `(to_agent, status)`, `(department, created_at)`, and `requested_by_user`.
- [x] **2.5.2** Implement task lifecycle methods:
  - `create_task(from_agent, to_agent, requested_by_user, department, title, payload=None)` -> generates atomic `task_code` (e.g., `TASK-0001`), sets `status="open"`.
  - `list_tasks(user, status_filter=None, limit=50)` (RBAC-filtered: CEO/CTO sees all; Manager sees own + department tasks; Employee sees only tasks they requested).
  - `update_task_status(user, task_id, status, result=None)` validating valid transitions (`open`, `in_progress`, `completed`, `blocked`), supporting `ObjectId` or `TASK-XXXX`, and caller permission.
- [x] **2.5.3** Write unit + live MongoDB tests covering creation, RBAC visibility, status updates, and error handling in [tests/test_tasks_task2_5.py](file:///l:/RAG/tests/test_tasks_task2_5.py).

---

## Task 2.6 — Ingestion, Retrieval, Notifications & Tasks API Routes
**Target Files:** [app/models/schemas.py](file:///l:/RAG/app/models/schemas.py), [app/api/deps.py](file:///l:/RAG/app/api/deps.py), [app/api/routes.py](file:///l:/RAG/app/api/routes.py), [app/main.py](file:///l:/RAG/app/main.py)

- [x] **2.6.1** Add Pydantic schemas in [schemas.py](file:///l:/RAG/app/models/schemas.py):
  - Ingestion & Retrieval: `TextIngestRequest`, `IngestResponse`, `DocumentItem`, `DocumentStatsResponse`, `RetrieveRequest`, `SourceSnippet`, `RetrieveResponse`
  - Notifications & Tasks: `NotificationItem`, `NotificationListResponse`, `AgentTaskItem`, `AgentTaskListResponse`, `UpdateTaskStatusRequest`
- [x] **2.6.2** Initialize `GeminiService`, `QdrantVectorStoreService`, `NotificationService`, and `TaskService` in [main.py](file:///l:/RAG/app/main.py) `lifespan` (and await `vector_service.aclose()` on shutdown); expose dependencies in [deps.py](file:///l:/RAG/app/api/deps.py).
- [x] **2.6.3** Wire protected endpoints in [routes.py](file:///l:/RAG/app/api/routes.py):
  - `POST /ingest/text` & `POST /ingest/file` (validates `validate_ingest_permission`, indexes chunks in Qdrant, stores raw doc in MongoDB)
  - `GET /documents` (returns accessible MongoDB document stats/list + Qdrant vector count)
  - `POST /retrieve` (RBAC-filtered Qdrant vector search via `build_qdrant_access_filter`)
  - `GET /notifications` & `PATCH /notifications/{notification_id}/read`
  - `GET /tasks` & `PATCH /tasks/{task_id}`
- [x] **2.6.4** Write route + live E2E API tests in [tests/test_day2_routes_task2_6.py](file:///l:/RAG/tests/test_day2_routes_task2_6.py) verifying `401`/`403` guards, file upload validation, filtered retrieval, and notification/task endpoints.

---

## Task 2.7 — Company Knowledge Base Seed Script
**Target File:** [scripts/seed_knowledge_base.py](file:///l:/RAG/scripts/seed_knowledge_base.py)

- [x] **2.7.1** Create an idempotent CLI script (`l:\RAG\.venv\Scripts\python.exe scripts\seed_knowledge_base.py`) that seeds realistic sample documents across all tiers into MongoDB `documents` and Qdrant `rag_chunks`:
  - `public`: Company Holiday Calendar 2026, General Employee Handbook
  - `department`: HR Leave & Attendance Policy (`hr`), IT Access & Incident Runbook (`technology`), Sales Enterprise Pricing Playbook (`sales`), Marketing Brand Guidelines (`marketing`), Finance Expense Policy (`finance`), Legal Standard NDA/MSA Guide (`legal`)
  - `executive`: Confidential Q4 Board & M&A Strategy Memo (`executive`)
  - `private`: Sample personal employee onboarding notes (`owner_id` scoped)
- [x] **2.7.2** Run the seed script against live MongoDB + Qdrant + Gemini and verify `/retrieve` isolation across roles in [tests/test_seed_task2_7.py](file:///l:/RAG/tests/test_seed_task2_7.py).

---

## Task 2.8 — React Portal Integration (Knowledge Base + Inbox) & Day 2 Verification
**Target Files:** [workspaceApi.js](file:///l:/RAG/frontend/src/api/workspaceApi.js), [KnowledgePanel.jsx](file:///l:/RAG/frontend/src/components/KnowledgePanel.jsx), [InboxPanel.jsx](file:///l:/RAG/frontend/src/components/InboxPanel.jsx), [Sidebar.jsx](file:///l:/RAG/frontend/src/components/Sidebar.jsx), [App.jsx](file:///l:/RAG/frontend/src/App.jsx)

- [x] **2.8.1** Add `workspaceApi.js` wrapping `/ingest/text`, `/ingest/file`, `/documents`, `/retrieve`, `/notifications`, and `/tasks`.
- [x] **2.8.2** Add **Knowledge Base** view in React portal:
  - Upload files or ingest text with department + access-level selector (restricted by logged-in role).
  - Inspect accessible company documents and test live **Semantic Search (`/retrieve`)** showing similarity scores and source metadata.
- [x] **2.8.3** Add **Notifications & Tasks** view + unread counter badge in `Sidebar.jsx`:
  - View department/personal notifications, mark as read, and track cross-agent task statuses.
- [x] **2.8.4** Run full backend `pytest` suite + frontend `npm run lint` & `npm run build`.

---

## Day 2 Definition of Done
- [x] 3-tier documents (`public`, `department`, `private`, `executive`) ingest into both MongoDB (`documents`) and Qdrant (`rag_chunks` with Gemini embeddings + payload indexes).
- [x] `POST /retrieve` and `GET /documents` strictly enforce role/department isolation across CEO/CTO, Managers, and Employees.
- [x] `notifications` and `agent_tasks` MongoDB services and endpoints are tested and ready for Day 3 (`SupervisorAgent`, `ExecutiveAdminAgent`, and `HRAgent` leave workflow).
- [x] React portal supports uploading documents, testing filtered search, and viewing notifications/tasks.
