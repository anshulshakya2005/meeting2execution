"""
Idempotent Week 4 database migration script.

Run from the repository root:
    python -m backend.migrate_week4

What it does:
1. Creates Week 4 tables (`users`, `pull_requests`) if missing.
2. Ensures `JWT_SECRET_KEY` exists in `backend/.env` (generating a strong random
   secret if missing — never prints secret values).
"""

import secrets
from pathlib import Path

from backend.database import Base, engine
from backend.models import (  # noqa: F401
    Decision,
    Meeting,
    MeetingChunk,
    Project,
    ProjectIntegration,
    PullRequest,
    Task,
    TaskDependency,
    TaskExecution,
    User,
)

ENV_PATH = Path(__file__).resolve().parent / ".env"


def _ensure_jwt_secret() -> None:
    if not ENV_PATH.exists():
        return
    content = ENV_PATH.read_text(encoding="utf-8")
    if "JWT_SECRET_KEY=" in content:
        print("   JWT_SECRET_KEY already configured in backend/.env.")
        return

    secret = secrets.token_urlsafe(48)
    suffix = "\n" if content.endswith("\n") else "\n\n"
    ENV_PATH.write_text(
        content + suffix + f"# Week 4 Auth\nJWT_SECRET_KEY={secret}\nJWT_EXPIRE_MINUTES=1440\n",
        encoding="utf-8",
    )
    print("   Added newly generated JWT_SECRET_KEY to backend/.env.")


def run_migration() -> None:
    print("1. Creating missing Week 4 tables (users, pull_requests)...")
    Base.metadata.create_all(bind=engine)
    print("2. Checking JWT configuration...")
    _ensure_jwt_secret()
    print("Week 4 migration completed successfully!")


if __name__ == "__main__":
    run_migration()
