"""
Idempotent Week 2 database migration script.

Run from the repository root:
    python -m backend.migrate_week2
    python -m backend.migrate_week2 --backfill

What it does:
1. Creates new tables (`projects`, `meeting_chunks`) if missing.
2. Adds Week 2 columns to `meetings`, `decisions`, and `tasks` safely.
3. Ensures a "Default Project" exists and backfills `project_id` on all existing rows.
4. If the PostgreSQL `pgvector` extension is available on the server:
   - Runs `CREATE EXTENSION IF NOT EXISTS vector;`
   - Adds `embedding vector(384)` columns on `meeting_chunks`, `decisions`, `tasks`
   - Creates HNSW cosine indexes
   - Copies any existing `embedding_json` vectors into the native `vector` columns.
5. With `--backfill`, computes and stores embeddings for any rows missing embeddings.
"""

import argparse
from sqlalchemy import text

from backend.database import Base, SessionLocal, engine
from backend.models import Decision, Meeting, MeetingChunk, Project, Task  # noqa: F401
from backend.services.embedding_service import EMBEDDING_DIM
from backend.services.memory_service import (
    get_or_create_default_project,
    reindex_project_memory,
)
from backend.services.vector_store import (
    _vector_literal,
    is_pgvector_available_in_postgres,
    is_pgvector_enabled,
)

ALTER_STATEMENTS = [
    # meetings
    "ALTER TABLE meetings ADD COLUMN IF NOT EXISTS project_id BIGINT REFERENCES projects(id) ON DELETE SET NULL;",
    "CREATE INDEX IF NOT EXISTS ix_meetings_project_id ON meetings (project_id);",
    # decisions
    "ALTER TABLE decisions ADD COLUMN IF NOT EXISTS project_id BIGINT REFERENCES projects(id) ON DELETE CASCADE;",
    "ALTER TABLE decisions ADD COLUMN IF NOT EXISTS confidence DOUBLE PRECISION;",
    "ALTER TABLE decisions ADD COLUMN IF NOT EXISTS embedding_json JSON;",
    "CREATE INDEX IF NOT EXISTS ix_decisions_project_id ON decisions (project_id);",
    # tasks
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS project_id BIGINT REFERENCES projects(id) ON DELETE CASCADE;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS acceptance_criteria JSON NOT NULL DEFAULT '[]'::json;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS acceptance_criteria_context TEXT;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS confidence DOUBLE PRECISION;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS embedding_json JSON;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS is_possible_duplicate BOOLEAN NOT NULL DEFAULT FALSE;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS duplicate_of_task_id BIGINT REFERENCES tasks(id) ON DELETE SET NULL;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS duplicate_similarity DOUBLE PRECISION;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS duplicate_reason TEXT;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS is_ambiguous BOOLEAN NOT NULL DEFAULT FALSE;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS ambiguity_reasons JSON NOT NULL DEFAULT '[]'::json;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS clarifying_questions JSON NOT NULL DEFAULT '[]'::json;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS related_decision_ids JSON NOT NULL DEFAULT '[]'::json;",
    "CREATE INDEX IF NOT EXISTS ix_tasks_project_id ON tasks (project_id);",
]


def run_migration(backfill: bool = False) -> None:
    print("1. Creating missing tables (projects, meeting_chunks, ...)...")
    Base.metadata.create_all(bind=engine)

    print("2. Adding Week 2 columns to existing tables...")
    with engine.begin() as conn:
        for stmt in ALTER_STATEMENTS:
            conn.execute(text(stmt))

    db = SessionLocal()
    try:
        print("3. Ensuring Default Project and backfilling project_id...")
        default_project = get_or_create_default_project(db)

        updated_meetings = db.execute(
            text("UPDATE meetings SET project_id = :pid WHERE project_id IS NULL"),
            {"pid": default_project.id},
        ).rowcount

        updated_decisions = db.execute(
            text(
                "UPDATE decisions d SET project_id = m.project_id "
                "FROM meetings m WHERE d.meeting_id = m.id AND d.project_id IS NULL"
            )
        ).rowcount

        updated_tasks = db.execute(
            text(
                "UPDATE tasks t SET project_id = m.project_id "
                "FROM meetings m WHERE t.meeting_id = m.id AND t.project_id IS NULL"
            )
        ).rowcount
        db.commit()

        print(
            f"   Backfilled project_id -> meetings: {updated_meetings}, "
            f"decisions: {updated_decisions}, tasks: {updated_tasks} "
            f"(Default Project ID={default_project.id})"
        )

        print("4. Checking pgvector extension availability...")
        if is_pgvector_available_in_postgres(db):
            print("   pgvector is available! Enabling extension, vector columns, and HNSW indexes...")
            with engine.begin() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
                for table in ("meeting_chunks", "decisions", "tasks"):
                    conn.execute(
                        text(
                            f"ALTER TABLE {table} "
                            f"ADD COLUMN IF NOT EXISTS embedding vector({EMBEDDING_DIM});"
                        )
                    )
                    conn.execute(
                        text(
                            f"CREATE INDEX IF NOT EXISTS idx_{table}_embedding_hnsw "
                            f"ON {table} USING hnsw (embedding vector_cosine_ops);"
                        )
                    )
            # Copy existing embedding_json rows into native pgvector columns
            for model_cls, table in (
                (MeetingChunk, "meeting_chunks"),
                (Decision, "decisions"),
                (Task, "tasks"),
            ):
                rows = db.execute(
                    text(
                        f"SELECT id, embedding_json FROM {table} "
                        f"WHERE embedding IS NULL AND embedding_json IS NOT NULL"
                    )
                ).fetchall()
                for row_id, emb in rows:
                    if emb:
                        db.execute(
                            text(
                                f"UPDATE {table} SET embedding = CAST(:vec AS vector) "
                                f"WHERE id = :id"
                            ),
                            {"vec": _vector_literal(emb), "id": row_id},
                        )
                db.commit()
                if rows:
                    print(f"   Synced {len(rows)} existing vectors into {table}.embedding")
            is_pgvector_enabled(db, refresh=True)
            print("   Native pgvector mode is ACTIVE.")
        else:
            print(
                "   pgvector extension is NOT installed on this PostgreSQL server. "
                "Dual-mode NumPy cosine fallback is active using embedding_json. "
                "Re-run `python -m backend.migrate_week2` after installing pgvector to upgrade automatically."
            )

        if backfill:
            print("5. Backfilling embeddings for existing project data...")
            projects = db.query(Project).order_by(Project.id.asc()).all()
            for project in projects:
                stats = reindex_project_memory(db, project.id)
                print(
                    f"   Project '{project.name}' (id={project.id}): "
                    f"{stats['meetings_indexed']} meetings, "
                    f"{stats['chunks_indexed']} chunks, "
                    f"{stats['decisions_indexed']} decisions, "
                    f"{stats['tasks_indexed']} tasks indexed."
                )

        print("Week 2 migration completed successfully!")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Week 2 database migration")
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Generate embeddings for existing meetings, decisions, and tasks.",
    )
    args = parser.parse_args()
    run_migration(backfill=args.backfill)
