from typing import Optional

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.models import Decision, Meeting, MeetingChunk, Task
from backend.services.embedding_service import (
    EMBEDDING_DIM,
    EMBEDDING_MODEL_NAME,
    cosine_similarity,
)

# Tables that carry embeddings in dual-mode storage
_ALLOWED_TABLES = {"meeting_chunks", "decisions", "tasks"}

_pgvector_status_cache: dict[str, bool] = {}


def is_pgvector_available_in_postgres(db: Session) -> bool:
    """True if pgvector DLL/control files are available to install on this server."""
    row = db.execute(
        text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
    ).first()
    return row is not None


def is_pgvector_enabled(db: Session, refresh: bool = False) -> bool:
    """True if the `vector` extension is installed AND native vector columns exist."""
    if not refresh and "enabled" in _pgvector_status_cache:
        return _pgvector_status_cache["enabled"]

    try:
        ext = db.execute(
            text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        ).first()
        if not ext:
            _pgvector_status_cache["enabled"] = False
            return False

        cols = db.execute(
            text(
                "SELECT table_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND column_name = 'embedding' "
                "AND table_name IN ('meeting_chunks', 'decisions', 'tasks')"
            )
        ).fetchall()
        enabled = len({r[0] for r in cols}) == 3
        _pgvector_status_cache["enabled"] = enabled
        return enabled
    except Exception:
        _pgvector_status_cache["enabled"] = False
        return False


def get_vector_backend_info(db: Session) -> dict:
    enabled = is_pgvector_enabled(db)
    return {
        "mode": "pgvector" if enabled else "numpy_fallback",
        "pgvector_installed": enabled,
        "dimension": EMBEDDING_DIM,
        "model": EMBEDDING_MODEL_NAME,
    }


def _vector_literal(embedding: list[float]) -> str:
    return "[" + ",".join(f"{float(x):.8f}" for x in embedding) + "]"


def sync_embedding_column(
    db: Session,
    table: str,
    row_id: int,
    embedding: list[float],
) -> None:
    """Persist embedding into native pgvector column when extension is active."""
    if table not in _ALLOWED_TABLES:
        raise ValueError(f"Unsupported table for vector sync: {table}")

    if not is_pgvector_enabled(db):
        return

    db.execute(
        text(f"UPDATE {table} SET embedding = CAST(:vec AS vector) WHERE id = :id"),
        {"vec": _vector_literal(embedding), "id": row_id},
    )


def search_similar_records(
    db: Session,
    project_id: int,
    query_embedding: list[float],
    top_k: int = 8,
    source_types: Optional[list[str]] = None,
    exclude_meeting_id: Optional[int] = None,
    exclude_task_id: Optional[int] = None,
    min_similarity: float = 0.0,
) -> list[dict]:
    """
    Search project memory across transcript chunks, decisions, and tasks.

    Uses native PostgreSQL pgvector cosine distance (`<=>`) when the `vector`
    extension and `embedding` columns are enabled, and seamlessly falls back
    to exact NumPy cosine similarity over `embedding_json` otherwise.
    """
    allowed = set(source_types) if source_types else {"transcript", "decision", "task"}

    if is_pgvector_enabled(db):
        return _search_with_pgvector(
            db=db,
            project_id=project_id,
            query_embedding=query_embedding,
            top_k=top_k,
            allowed=allowed,
            exclude_meeting_id=exclude_meeting_id,
            exclude_task_id=exclude_task_id,
            min_similarity=min_similarity,
        )

    return _search_with_numpy(
        db=db,
        project_id=project_id,
        query_embedding=query_embedding,
        top_k=top_k,
        allowed=allowed,
        exclude_meeting_id=exclude_meeting_id,
        exclude_task_id=exclude_task_id,
        min_similarity=min_similarity,
    )


def _search_with_pgvector(
    db: Session,
    project_id: int,
    query_embedding: list[float],
    top_k: int,
    allowed: set[str],
    exclude_meeting_id: Optional[int],
    exclude_task_id: Optional[int],
    min_similarity: float,
) -> list[dict]:
    vec_str = _vector_literal(query_embedding)
    results: list[dict] = []

    if "transcript" in allowed:
        params: dict = {"project_id": project_id, "vec": vec_str, "limit": top_k}
        extra = ""
        if exclude_meeting_id is not None:
            extra = "AND c.meeting_id != :exclude_meeting_id"
            params["exclude_meeting_id"] = exclude_meeting_id

        rows = db.execute(
            text(
                f"""
                SELECT
                    c.id,
                    c.meeting_id,
                    m.title AS meeting_title,
                    c.content,
                    c.chunk_index,
                    m.created_at,
                    1 - (c.embedding <=> CAST(:vec AS vector)) AS similarity
                FROM meeting_chunks c
                JOIN meetings m ON m.id = c.meeting_id
                WHERE c.project_id = :project_id
                  AND c.embedding IS NOT NULL
                  {extra}
                ORDER BY c.embedding <=> CAST(:vec AS vector)
                LIMIT :limit
                """
            ),
            params,
        ).mappings()

        for r in rows:
            sim = float(r["similarity"])
            if sim >= min_similarity:
                results.append(
                    {
                        "source_type": "transcript",
                        "source_id": int(r["id"]),
                        "meeting_id": int(r["meeting_id"]),
                        "meeting_title": r["meeting_title"],
                        "text": r["content"],
                        "metadata": {"chunk_index": r["chunk_index"]},
                        "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                        "similarity": round(sim, 4),
                    }
                )

    if "decision" in allowed:
        params = {"project_id": project_id, "vec": vec_str, "limit": top_k}
        extra = ""
        if exclude_meeting_id is not None:
            extra = "AND d.meeting_id != :exclude_meeting_id"
            params["exclude_meeting_id"] = exclude_meeting_id

        rows = db.execute(
            text(
                f"""
                SELECT
                    d.id,
                    d.meeting_id,
                    m.title AS meeting_title,
                    d.decision_text,
                    d.evidence,
                    d.confidence,
                    d.created_at,
                    1 - (d.embedding <=> CAST(:vec AS vector)) AS similarity
                FROM decisions d
                JOIN meetings m ON m.id = d.meeting_id
                WHERE d.project_id = :project_id
                  AND d.embedding IS NOT NULL
                  {extra}
                ORDER BY d.embedding <=> CAST(:vec AS vector)
                LIMIT :limit
                """
            ),
            params,
        ).mappings()

        for r in rows:
            sim = float(r["similarity"])
            if sim >= min_similarity:
                results.append(
                    {
                        "source_type": "decision",
                        "source_id": int(r["id"]),
                        "meeting_id": int(r["meeting_id"]),
                        "meeting_title": r["meeting_title"],
                        "text": r["decision_text"],
                        "metadata": {
                            "evidence": r["evidence"],
                            "confidence": r["confidence"],
                        },
                        "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                        "similarity": round(sim, 4),
                    }
                )

    if "task" in allowed:
        params = {"project_id": project_id, "vec": vec_str, "limit": top_k}
        clauses = []
        if exclude_meeting_id is not None:
            clauses.append("AND t.meeting_id != :exclude_meeting_id")
            params["exclude_meeting_id"] = exclude_meeting_id
        if exclude_task_id is not None:
            clauses.append("AND t.id != :exclude_task_id")
            params["exclude_task_id"] = exclude_task_id
        extra = " ".join(clauses)

        rows = db.execute(
            text(
                f"""
                SELECT
                    t.id,
                    t.meeting_id,
                    m.title AS meeting_title,
                    t.title,
                    t.description,
                    t.assignee,
                    t.status,
                    t.deadline,
                    t.created_at,
                    1 - (t.embedding <=> CAST(:vec AS vector)) AS similarity
                FROM tasks t
                JOIN meetings m ON m.id = t.meeting_id
                WHERE t.project_id = :project_id
                  AND t.embedding IS NOT NULL
                  {extra}
                ORDER BY t.embedding <=> CAST(:vec AS vector)
                LIMIT :limit
                """
            ),
            params,
        ).mappings()

        for r in rows:
            sim = float(r["similarity"])
            if sim >= min_similarity:
                results.append(
                    {
                        "source_type": "task",
                        "source_id": int(r["id"]),
                        "meeting_id": int(r["meeting_id"]),
                        "meeting_title": r["meeting_title"],
                        "text": f"{r['title']}: {r['description'] or ''}".strip(": "),
                        "metadata": {
                            "title": r["title"],
                            "description": r["description"],
                            "assignee": r["assignee"],
                            "status": r["status"],
                            "deadline": r["deadline"].isoformat() if r["deadline"] else None,
                        },
                        "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                        "similarity": round(sim, 4),
                    }
                )

    results.sort(key=lambda item: item["similarity"], reverse=True)
    return results[:top_k]


def _search_with_numpy(
    db: Session,
    project_id: int,
    query_embedding: list[float],
    top_k: int,
    allowed: set[str],
    exclude_meeting_id: Optional[int],
    exclude_task_id: Optional[int],
    min_similarity: float,
) -> list[dict]:
    results: list[dict] = []
    q = np.asarray(query_embedding, dtype=np.float32)

    if "transcript" in allowed:
        query = (
            db.query(MeetingChunk, Meeting.title, Meeting.created_at)
            .join(Meeting, Meeting.id == MeetingChunk.meeting_id)
            .filter(
                MeetingChunk.project_id == project_id,
                MeetingChunk.embedding_json.isnot(None),
            )
        )
        if exclude_meeting_id is not None:
            query = query.filter(MeetingChunk.meeting_id != exclude_meeting_id)

        for chunk, meeting_title, meeting_created in query.all():
            sim = cosine_similarity(q.tolist(), chunk.embedding_json)
            if sim >= min_similarity:
                results.append(
                    {
                        "source_type": "transcript",
                        "source_id": chunk.id,
                        "meeting_id": chunk.meeting_id,
                        "meeting_title": meeting_title,
                        "text": chunk.content,
                        "metadata": {"chunk_index": chunk.chunk_index},
                        "created_at": meeting_created.isoformat() if meeting_created else None,
                        "similarity": round(sim, 4),
                    }
                )

    if "decision" in allowed:
        query = (
            db.query(Decision, Meeting.title)
            .join(Meeting, Meeting.id == Decision.meeting_id)
            .filter(
                Decision.project_id == project_id,
                Decision.embedding_json.isnot(None),
            )
        )
        if exclude_meeting_id is not None:
            query = query.filter(Decision.meeting_id != exclude_meeting_id)

        for decision, meeting_title in query.all():
            sim = cosine_similarity(q.tolist(), decision.embedding_json)
            if sim >= min_similarity:
                results.append(
                    {
                        "source_type": "decision",
                        "source_id": decision.id,
                        "meeting_id": decision.meeting_id,
                        "meeting_title": meeting_title,
                        "text": decision.decision_text,
                        "metadata": {
                            "evidence": decision.evidence,
                            "confidence": decision.confidence,
                        },
                        "created_at": decision.created_at.isoformat() if decision.created_at else None,
                        "similarity": round(sim, 4),
                    }
                )

    if "task" in allowed:
        query = (
            db.query(Task, Meeting.title)
            .join(Meeting, Meeting.id == Task.meeting_id)
            .filter(
                Task.project_id == project_id,
                Task.embedding_json.isnot(None),
            )
        )
        if exclude_meeting_id is not None:
            query = query.filter(Task.meeting_id != exclude_meeting_id)
        if exclude_task_id is not None:
            query = query.filter(Task.id != exclude_task_id)

        for task, meeting_title in query.all():
            sim = cosine_similarity(q.tolist(), task.embedding_json)
            if sim >= min_similarity:
                results.append(
                    {
                        "source_type": "task",
                        "source_id": task.id,
                        "meeting_id": task.meeting_id,
                        "meeting_title": meeting_title,
                        "text": f"{task.title}: {task.description or ''}".strip(": "),
                        "metadata": {
                            "title": task.title,
                            "description": task.description,
                            "assignee": task.assignee,
                            "status": task.status,
                            "deadline": task.deadline.isoformat() if task.deadline else None,
                        },
                        "created_at": task.created_at.isoformat() if task.created_at else None,
                        "similarity": round(sim, 4),
                    }
                )

    results.sort(key=lambda item: item["similarity"], reverse=True)
    return results[:top_k]
