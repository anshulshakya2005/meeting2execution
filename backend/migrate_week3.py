"""
Idempotent Week 3 database migration script.

Run from the repository root:
    python -m backend.migrate_week3

What it does:
1. Creates Week 3 tables (`project_integrations`, `task_dependencies`, `task_executions`) if missing.
2. Adds human approval audit columns to `tasks` safely.
3. Seeds default GitHub (live) and Jira (mock) integration settings for every project
   that does not have them yet, reading defaults from `backend/.env` without storing secrets in DB.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

from backend.database import Base, SessionLocal, engine
from backend.models import (  # noqa: F401
    Decision,
    Meeting,
    MeetingChunk,
    Project,
    ProjectIntegration,
    Task,
    TaskDependency,
    TaskExecution,
)

load_dotenv(Path(__file__).resolve().parent / ".env")

ALTER_STATEMENTS = [
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS approved_by VARCHAR(255);",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS approved_at TIMESTAMP WITH TIME ZONE;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS rejected_by VARCHAR(255);",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS rejected_at TIMESTAMP WITH TIME ZONE;",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS rejection_reason TEXT;",
]


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def run_migration() -> None:
    print("1. Creating missing Week 3 tables...")
    Base.metadata.create_all(bind=engine)

    print("2. Adding approval audit columns to tasks...")
    with engine.begin() as conn:
        for stmt in ALTER_STATEMENTS:
            conn.execute(text(stmt))

    print("3. Seeding default GitHub & Jira integration configs per project...")
    db = SessionLocal()
    try:
        gh_owner = os.getenv("GITHUB_DEFAULT_OWNER") or None
        gh_repo = os.getenv("GITHUB_DEFAULT_REPO") or None
        gh_mock = _env_bool("GITHUB_MOCK_MODE", False)

        jira_base_url = os.getenv("JIRA_BASE_URL") or "https://example.atlassian.net"
        jira_project_key = os.getenv("JIRA_DEFAULT_PROJECT_KEY") or "M2E"
        jira_issue_type = os.getenv("JIRA_DEFAULT_ISSUE_TYPE") or "Task"
        jira_mock = _env_bool("JIRA_MOCK_MODE", True)

        projects = db.query(Project).order_by(Project.id.asc()).all()
        created = 0
        for project in projects:
            existing = {
                row.provider
                for row in db.query(ProjectIntegration)
                .filter(ProjectIntegration.project_id == project.id)
                .all()
            }
            if "github" not in existing:
                db.add(
                    ProjectIntegration(
                        project_id=project.id,
                        provider="github",
                        enabled=True,
                        mock_mode=gh_mock,
                        github_owner=gh_owner,
                        github_repo=gh_repo,
                        github_labels=["meeting2execution"],
                    )
                )
                created += 1

            if "jira" not in existing:
                db.add(
                    ProjectIntegration(
                        project_id=project.id,
                        provider="jira",
                        enabled=True,
                        mock_mode=jira_mock,
                        jira_base_url=jira_base_url,
                        jira_project_key=jira_project_key,
                        jira_issue_type=jira_issue_type,
                        jira_labels=["meeting2execution"],
                    )
                )
                created += 1

        db.commit()
        print(f"   Seeded {created} integration config row(s) across {len(projects)} project(s).")
        print("Week 3 migration completed successfully!")
    finally:
        db.close()


if __name__ == "__main__":
    run_migration()
