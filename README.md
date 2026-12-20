# Meeting2Execution

An AI-powered **Meeting-to-Execution** engineering platform that turns meeting transcripts into grounded, deduplicated, ambiguity-checked, dependency-ordered issues on **GitHub** and **Jira** — with human-in-the-loop approval, idempotent retries, RBAC authentication, and pull request lifecycle tracking.

## Key Capabilities

- **Week 1 — Transcript Extraction:** Upload `.txt`/`.md` transcripts, extract structured summaries, decisions, open questions, and action items with evidence & confidence scores via **Groq LLM**, and review/edit tasks in React.
- **Week 2 — Project Intelligence:** Project-scoped meeting memory, local 384-dim embeddings (`fastembed` `BAAI/bge-small-en-v1.5`), dual-mode **pgvector** semantic search (native HNSW cosine search + automatic NumPy fallback), historical decision retrieval, duplicate detection, ambiguity detection with clarifying questions, context-aware acceptance criteria, and chunked long-transcript analysis (safe for 8k TPM limits).
- **Week 3 — Real-World Integrations:** Live **GitHub Issues API** integration, **Jira Cloud REST v3** (ADF JSON + mock mode), strict backend human approval gate (`409` guardrail), SHA-256 idempotency locking with ghost-success recovery, exponential backoff + jitter retry logic, and a **DAG task dependency graph** (cycle detection + Kahn's topological sort + ordered execution).
- **Week 4 — Engineering Quality:** **PR lifecycle tracking** (HMAC-verified GitHub webhook + manual sync + auto-complete on merge), **JWT + bcrypt RBAC** (`admin` / `reviewer` / `member`), **pytest** unit & integration suite, **evaluation benchmark** (extraction F1, duplicate F1, ambiguity F1, latency), **Docker Compose** (`pgvector/pgvector:pg16`), **GitHub Actions CI**, and **Render + Vercel** deployment configs.

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for Mermaid architecture/sequence diagrams, RBAC matrix, and schema details.

## Project Structure

```text
Meeting2Execution/
├── backend/
│   ├── main.py                    # FastAPI app, CORS, router registration
│   ├── models.py                  # SQLAlchemy ORM models (Weeks 1–4)
│   ├── schemas.py                 # Pydantic schemas
│   ├── migrate_week2.py           # Idempotent project memory & pgvector migration
│   ├── migrate_week3.py           # Integrations, DAG & idempotent executions migration
│   ├── migrate_week4.py           # Users (RBAC) & pull_requests migration
│   ├── routes/                    # auth, projects, meetings, tasks, integrations, pull_requests
│   ├── services/                  # llm, embedding, vector_store, context, duplicate, ambiguity,
│   │                              # dependency, execution, retry, auth, pr_lifecycle, integrations/
│   ├── tests/                     # pytest unit & integration tests (CI-safe)
│   └── Dockerfile
├── frontend/
│   ├── src/pages/                 # Dashboard, Projects, Executions, Meetings, MeetingDetails, Login
│   ├── src/components/            # Navbar, MeetingUpload, TaskCard, DecisionCard, etc.
│   ├── src/services/api.ts        # Axios client with Bearer JWT interceptor
│   ├── Dockerfile
│   ├── nginx.conf
│   └── vercel.json
├── eval/
│   ├── dataset.json               # Labeled multi-meeting & duplicate-pair benchmark dataset
│   ├── run_eval.py                # Computes P/R/F1 and embedding/LLM latency
│   └── REPORT.md                  # Generated benchmark report
├── docs/
│   └── ARCHITECTURE.md
├── .github/workflows/ci.yml
├── docker-compose.yml
├── render.yaml
└── .env.example
```

## Quick Start

### Option A — Docker Compose (Recommended; includes native `pgvector`)

```bash
cp .env.example .env
# Edit .env with your GROQ_API_KEY and a strong JWT_SECRET_KEY
docker compose up --build
```

- Frontend: `http://localhost:3000`
- Backend API & Swagger: `http://localhost:8000/docs`
- PostgreSQL + `pgvector`: `localhost:5432`

### Option B — Local Development

**1. Backend**
```powershell
cp .env.example backend/.env
# Fill DATABASE_URL, GROQ_API_KEY, JWT_SECRET_KEY (and optional GITHUB_TOKEN)
.\backend\.venv\Scripts\python.exe -m backend.migrate_week2 --backfill
.\backend\.venv\Scripts\python.exe -m backend.migrate_week3
.\backend\.venv\Scripts\python.exe -m backend.migrate_week4
.\backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

**2. Frontend**
```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```

Open `http://localhost:5173`. The **first user you register** automatically receives the **`admin`** role.

## Testing & Evaluation

```powershell
# Unit & integration tests (SQLite in-memory, no external API keys needed)
.\backend\.venv\Scripts\pytest.exe backend/tests -v

# Offline duplicate/ambiguity/latency evaluation benchmark
.\backend\.venv\Scripts\python.exe eval/run_eval.py

# Include live Groq LLM extraction F1 & end-to-end latency
.\backend\.venv\Scripts\python.exe eval/run_eval.py --live-llm
```

Latest benchmark output is saved to [eval/REPORT.md](eval/REPORT.md).

## Deployment (Render + Vercel)

1. **Backend + PostgreSQL (Render):** Connect the repo to Render using [`render.yaml`](render.yaml). Set `GROQ_API_KEY`, `CORS_ORIGINS` (your Vercel URL), and optional `GITHUB_*` / `JIRA_*` env vars.
2. **Frontend (Vercel):** Import the repo with Root Directory = `frontend`. Set `VITE_API_URL` to your Render backend URL. [`frontend/vercel.json`](frontend/vercel.json) handles SPA routing rewrites.
3. **GitHub Webhook (Optional):** Point a repo webhook at `https://<render-url>/api/webhooks/github`, choose **Pull requests**, content type `application/json`, and set the secret to `GITHUB_WEBHOOK_SECRET`.

## Core API Overview

| Method & Path | Role | Purpose |
| :--- | :--- | :--- |
| `POST /api/auth/register` / `login` | Public | Register (first user = `admin`) / obtain JWT |
| `GET /api/auth/me` | Any | Current user profile & role |
| `GET/POST /api/projects/` | Any / `admin` | List / create projects |
| `POST /api/projects/{id}/search` | Any | Semantic search across transcripts, decisions, tasks |
| `GET /api/projects/{id}/decisions?q=...` | Any | Retrieve/rank historical decisions |
| `POST /api/meetings/upload` & `/{id}/analyze` | Any | Upload transcript & run Week 2+3 analysis |
| `POST /api/tasks/{id}/approve` / `reject` | `reviewer`/`admin` | Human approval gate with audit trail |
| `GET /api/tasks/{id}/execution-preview` | Any | Dry-run GitHub/Jira payload preview |
| `POST /api/tasks/{id}/execute` | `reviewer`/`admin` | Idempotent issue creation with retry/backoff |
| `GET /api/projects/{id}/dependencies` | Any | Layered DAG & topological execution order |
| `POST /api/projects/{id}/execute-approved` | `reviewer`/`admin` | Ordered batch execution (blockers first) |
| `POST /api/projects/{id}/sync-prs` | `reviewer`/`admin` | Sync GitHub PRs & auto-complete merged tasks |
| `POST /api/webhooks/github` | HMAC signature | Real-time PR lifecycle updates |
