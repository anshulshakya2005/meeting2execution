# Meeting2Execution — Architecture

## System Overview

Meeting2Execution turns raw meeting transcripts into **grounded, deduplicated, ambiguity-checked, dependency-ordered engineering tickets** with human approval, idempotent GitHub/Jira execution, RBAC authentication, and pull request lifecycle tracking.

```mermaid
flowchart TB
    subgraph Client["React + TypeScript Frontend (Vite / Vercel)"]
        UI_Auth["Login / Register (JWT)"]
        UI_Mem["Project Memory & Semantic Search"]
        UI_Meet["Meeting Review & Task Cards"]
        UI_Exec["Integrations, DAG & PR Lifecycle"]
    end

    subgraph API["FastAPI Backend (Render / Docker)"]
        AUTH["Auth & RBAC Middleware (JWT + bcrypt)"]
        MEET["Meeting Analysis Pipeline"]
        CTX["Context Retrieval (Dual-Mode pgvector)"]
        QUAL["Duplicate & Ambiguity Services"]
        DAG["DAG Dependency Service (Kahn's Sort)"]
        EXEC["Idempotent Execution Orchestrator"]
        PR["PR Lifecycle & HMAC Webhook Handler"]
    end

    subgraph Storage["PostgreSQL 16+ / pgvector"]
        DB_CORE["projects, meetings, decisions, tasks, users"]
        DB_VEC["meeting_chunks, embeddings (vector(384) HNSW / JSON fallback)"]
        DB_OPS["project_integrations, task_dependencies, task_executions, pull_requests"]
    end

    subgraph External["External Services"]
        GROQ["Groq LLM API (Chunked 8k TPM-safe)"]
        GH["GitHub REST API & Webhooks"]
        JIRA["Jira Cloud REST v3 (ADF + Mock Mode)"]
    end

    Client -->|"Bearer JWT"| AUTH
    AUTH --> MEET & CTX & DAG & EXEC & PR
    MEET --> CTX --> DB_VEC
    MEET --> GROQ
    MEET --> QUAL --> DB_CORE
    MEET --> DAG --> DB_OPS
    EXEC --> DAG
    EXEC -->|"Retry + Backoff + Idempotency Key"| GH & JIRA
    EXEC --> DB_OPS
    GH -->|"HMAC X-Hub-Signature-256"| PR --> DB_OPS
```

## Core Subsystems

### 1. Project-Level Meeting Memory & Dual-Mode `pgvector`
- Every `Meeting`, `Decision`, `Task`, and `MeetingChunk` is scoped to a `project_id`.
- Transcripts are split into overlapping chunks (`600` chars, `100` overlap) and embedded locally via `fastembed` (`BAAI/bge-small-en-v1.5`, **384 dimensions**, `threads=1` for low RAM overhead).
- **Dual-mode vector store (`backend/services/vector_store.py`)**:
  - When PostgreSQL has the `vector` extension installed (e.g., Docker `pgvector/pgvector:pg16` or Render), queries run natively via `embedding <=> CAST(:vec AS vector)` with HNSW cosine indexes.
  - On hosts without `vector.dll` (e.g., stock Windows PG19), it seamlessly falls back to exact NumPy cosine similarity over `embedding_json` with zero schema errors.

### 2. Contextual Intelligence Pipeline
Before calling Groq during `POST /api/meetings/{id}/analyze`:
1. Retrieve semantically similar **historical decisions**, **related tasks**, and **past transcript excerpts** from the same project (capped to fit token budgets).
2. Run Groq analysis with automatic **chunked map-reduce** for long transcripts (`> 14,000` chars) and exponential backoff on `429` / intermittent `json_validate_failed`.
3. Validate `related_decision_ids` against retrieved project decisions only (no hallucinated IDs).
4. Compute task embeddings and run:
   - **Duplicate Detection**: cosine `>= 0.84` auto-flags; borderline `0.72–0.84` verified by the LLM.
   - **Ambiguity Detection**: deterministic checks (missing owner, vague/missing deadline, brief description, hedging language) merged with LLM clarifying questions.
   - **Context-Aware Acceptance Criteria**: testable checklist grounded in prior project decisions.
   - **Dependency Extraction**: `depends_on_titles` resolved via exact match, substring match, and embedding similarity (`>= 0.78`).

### 3. Ordered Execution, Idempotency & Retry Safety

```mermaid
sequenceDiagram
    actor Reviewer
    participant API as FastAPI Execution Service
    participant DB as PostgreSQL
    participant GH as GitHub / Jira API

    Reviewer->>API: POST /api/tasks/{id}/approve
    API->>DB: Set status='approved', approved_by, approved_at
    Reviewer->>API: POST /api/projects/{id}/execute-approved
    API->>DB: Fetch approved tasks & dependency edges
    API->>API: Cycle check + Kahn's topological sort
    loop For each task (blockers first)
        API->>DB: Insert task_executions (UNIQUE idempotency_key)
        alt Already succeeded
            DB-->>API: Return existing external_issue_url (no API call)
        else New / Failed execution
            API->>GH: Create issue (retry 429/5xx/timeouts with backoff+jitter)
            GH-->>API: 201 Created (issue # / key, url)
            API->>DB: Save succeeded + external_issue_key + url
        end
    end
```

- **Human approval gate**: backend rejects unapproved execution with HTTP `409` and blocks flagged duplicate/ambiguous tasks unless an `admin` explicitly forces execution.
- **Ghost-success recovery**: GitHub issue bodies embed `<!-- m2e-key:<sha256> -->` so a dropped response after a `201` never spawns a duplicate ticket.
- **Error classification**: retries only transient errors (`429`, `500`, `502`, `503`, `504`, timeouts, transport errors), honoring `Retry-After`; aborts immediately on permanent client errors (`400`, `401`, `403`, `404`, `422`).

### 4. Authentication & RBAC
- Passwords hashed with **bcrypt** (12 rounds).
- Stateless **JWT (`HS256`)** bearer tokens.
- Bootstrap rule: first registered user becomes `admin`; subsequent signups default to `member`.
- Role matrix:

| Capability | `member` | `reviewer` | `admin` |
| :--- | :---: | :---: | :---: |
| View projects, meetings, tasks, memory, DAG, PRs | Yes | Yes | Yes |
| Upload & analyze transcripts, edit task text/criteria | Yes | Yes | Yes |
| Approve / reject tasks, resolve duplicate/ambiguity flags | — | Yes | Yes |
| Execute approved tasks, retry failures, manage DAG, sync PRs | — | Yes | Yes |
| Create/edit projects, configure integrations, force-execute, manage roles | — | — | Yes |

### 5. PR Lifecycle Tracking
- `POST /api/webhooks/github` verifies `X-Hub-Signature-256` (HMAC-SHA256 in constant time).
- `POST /api/projects/{id}/sync-prs` polls GitHub PRs manually for local dev (or simulates PRs in mock mode).
- Links PRs to tasks via `#<issue_number>` (`Closes #N`, `Fixes #N`, `Resolves #N`) or `m2e-task-<id>` in the title, body, or branch name.
- When a linked PR transitions to `merged`, the corresponding task automatically moves to `status = "completed"`.

## Database Schema

- `users` — accounts and RBAC roles (`admin`, `reviewer`, `member`)
- `projects` — workspace containers isolating memory & integrations
- `meetings` — uploaded transcripts, summaries, timestamps
- `meeting_chunks` — overlapping transcript chunks + 384d embeddings
- `decisions` — extracted decisions, evidence, confidence, embeddings
- `tasks` — action items, acceptance criteria, duplicate/ambiguity flags, approval audit trail, embeddings
- `project_integrations` — per-project GitHub/Jira target config & mock flags (secrets stay in env vars)
- `task_dependencies` — acyclic directed graph edges (`task_id` waits on `depends_on_task_id`)
- `task_executions` — idempotency lock (`UNIQUE idempotency_key`), attempt history, external IDs/URLs
- `pull_requests` — PR state (`open`, `merged`, `closed`), branch, author, linked task/issue
