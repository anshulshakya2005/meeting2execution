import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import Meeting, ProjectIntegration, Task, TaskDependency, TaskExecution
from backend.services.dependency_service import topological_sort_tasks
from backend.services.integrations.github_client import GitHubClient
from backend.services.integrations.jira_client import JiraClient
from backend.services.retry import (
    PermanentProviderError,
    ProviderError,
    execute_with_retry,
)

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


class ExecutionConflictError(RuntimeError):
    """Raised when execution violates approval, safety, or concurrency guardrails."""


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def make_idempotency_key(task_id: int, provider: str) -> str:
    raw = f"meeting2execution:task:{task_id}:provider:{provider}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def get_or_create_integration(
    db: Session,
    project_id: int,
    provider: str,
) -> ProjectIntegration:
    row = (
        db.query(ProjectIntegration)
        .filter(
            ProjectIntegration.project_id == project_id,
            ProjectIntegration.provider == provider,
        )
        .first()
    )
    if row:
        return row

    if provider == "github":
        row = ProjectIntegration(
            project_id=project_id,
            provider="github",
            enabled=True,
            mock_mode=_env_bool("GITHUB_MOCK_MODE", False),
            github_owner=os.getenv("GITHUB_DEFAULT_OWNER") or None,
            github_repo=os.getenv("GITHUB_DEFAULT_REPO") or None,
            github_labels=["meeting2execution"],
        )
    else:
        row = ProjectIntegration(
            project_id=project_id,
            provider="jira",
            enabled=True,
            mock_mode=_env_bool("JIRA_MOCK_MODE", True),
            jira_base_url=os.getenv("JIRA_BASE_URL") or "https://example.atlassian.net",
            jira_project_key=os.getenv("JIRA_DEFAULT_PROJECT_KEY") or "M2E",
            jira_issue_type=os.getenv("JIRA_DEFAULT_ISSUE_TYPE") or "Task",
            jira_labels=["meeting2execution"],
        )

    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def serialize_integration(config: ProjectIntegration) -> dict:
    has_token = bool(
        os.getenv("GITHUB_TOKEN") if config.provider == "github" else os.getenv("JIRA_API_TOKEN")
    )
    return {
        "id": config.id,
        "project_id": config.project_id,
        "provider": config.provider,
        "enabled": bool(config.enabled),
        "mock_mode": bool(config.mock_mode),
        "has_credentials_in_env": has_token,
        "github_owner": config.github_owner,
        "github_repo": config.github_repo,
        "github_labels": config.github_labels or [],
        "jira_base_url": config.jira_base_url,
        "jira_project_key": config.jira_project_key,
        "jira_issue_type": config.jira_issue_type,
        "jira_labels": config.jira_labels or [],
        "updated_at": config.updated_at.isoformat() if config.updated_at else None,
    }


def serialize_execution(ex: TaskExecution, task_title: Optional[str] = None) -> dict:
    return {
        "id": ex.id,
        "task_id": ex.task_id,
        "task_title": task_title,
        "project_id": ex.project_id,
        "provider": ex.provider,
        "idempotency_key": ex.idempotency_key,
        "status": ex.status,
        "is_mock": bool(ex.is_mock),
        "attempt_count": ex.attempt_count,
        "max_attempts": ex.max_attempts,
        "http_status": ex.http_status,
        "last_error": ex.last_error,
        "next_retry_at": ex.next_retry_at.isoformat() if ex.next_retry_at else None,
        "external_issue_id": ex.external_issue_id,
        "external_issue_key": ex.external_issue_key,
        "external_issue_url": ex.external_issue_url,
        "created_at": ex.created_at.isoformat() if ex.created_at else None,
        "updated_at": ex.updated_at.isoformat() if ex.updated_at else None,
    }


def _collect_blocker_refs(
    db: Session,
    task_id: int,
    provider: str,
) -> list[dict]:
    edges = (
        db.query(TaskDependency, Task)
        .join(Task, Task.id == TaskDependency.depends_on_task_id)
        .filter(TaskDependency.task_id == task_id)
        .all()
    )
    refs: list[dict] = []
    for _, blocker in edges:
        ex = (
            db.query(TaskExecution)
            .filter(
                TaskExecution.task_id == blocker.id,
                TaskExecution.provider == provider,
                TaskExecution.status == "succeeded",
            )
            .first()
        )
        refs.append(
            {
                "task_id": blocker.id,
                "title": blocker.title,
                "status": blocker.status,
                "external_issue_key": ex.external_issue_key if ex else None,
                "external_issue_url": ex.external_issue_url if ex else None,
            }
        )
    return refs


def _build_client(config: ProjectIntegration):
    if config.provider == "github":
        return GitHubClient(config)
    return JiraClient(config)


def build_execution_preview(
    db: Session,
    task: Task,
    provider: str,
) -> dict:
    if not task.project_id:
        raise ExecutionConflictError("Task is not linked to a project.")

    config = get_or_create_integration(db, task.project_id, provider)
    client = _build_client(config)
    idempotency_key = make_idempotency_key(task.id, provider)
    blocker_refs = _collect_blocker_refs(db, task.id, provider)

    meeting = db.query(Meeting.title).filter(Meeting.id == task.meeting_id).first()
    meeting_title = meeting[0] if meeting else None
    payload = client.build_payload(
        task=task,
        idempotency_key=idempotency_key,
        blocker_refs=blocker_refs,
        meeting_title=meeting_title,
    )

    warnings: list[str] = []
    if task.status != "approved":
        warnings.append(f"Task status is '{task.status}'. Human approval is required before execution.")
    if task.is_possible_duplicate:
        warnings.append("Task is flagged as a possible duplicate.")
    if task.is_ambiguous:
        warnings.append("Task is flagged as ambiguous / needing clarification.")
    if not config.enabled:
        warnings.append(f"{provider.title()} integration is disabled for this project.")

    existing = (
        db.query(TaskExecution)
        .filter(TaskExecution.idempotency_key == idempotency_key)
        .first()
    )

    return {
        "task_id": task.id,
        "provider": provider,
        "mock_mode": bool(config.mock_mode),
        "idempotency_key": idempotency_key,
        "already_executed": bool(existing and existing.status == "succeeded"),
        "existing_execution": serialize_execution(existing, task.title) if existing else None,
        "blocker_refs": blocker_refs,
        "warnings": warnings,
        "can_execute": (
            task.status == "approved"
            and bool(config.enabled)
            and not task.is_possible_duplicate
            and not task.is_ambiguous
        ),
        "payload": payload,
    }


async def execute_single_task(
    db: Session,
    task: Task,
    provider: str,
    force: bool = False,
    custom_idempotency_key: Optional[str] = None,
    max_attempts: int = 3,
    base_delay: float = 1.0,
) -> dict:
    """
    Execute an approved task against GitHub or Jira (live or mock) with:
    - Human approval gate (409 if not approved)
    - Duplicate/ambiguity safety guardrail (unless force=True)
    - Deterministic DB-locked idempotency
    - Exponential backoff + jitter retry on transient errors only
    - Ghost-success marker lookup on GitHub
    - Ordered Jira 'Blocks' linking when blockers already exist
    """
    if not task.project_id:
        raise ExecutionConflictError("Task must belong to a project before executing.")

    # 1. Human approval gate (strictly enforced backend-side)
    if task.status != "approved":
        raise ExecutionConflictError(
            f"Human approval required: task #{task.id} has status '{task.status}', expected 'approved'."
        )

    # 2. Safety guardrail for duplicates & ambiguous tasks
    if not force:
        if task.is_possible_duplicate:
            raise ExecutionConflictError(
                "Task is flagged as a possible duplicate. Dismiss the duplicate flag or pass force=true."
            )
        if task.is_ambiguous:
            raise ExecutionConflictError(
                "Task is flagged as ambiguous. Clarify it first or pass force=true."
            )

    config = get_or_create_integration(db, task.project_id, provider)
    if not config.enabled:
        raise ExecutionConflictError(
            f"{provider.title()} integration is disabled for this project."
        )

    idempotency_key = (custom_idempotency_key or make_idempotency_key(task.id, provider)).strip()

    # 3. Idempotency check + DB concurrency lock
    existing = (
        db.query(TaskExecution)
        .filter(TaskExecution.idempotency_key == idempotency_key)
        .first()
    )
    if existing:
        if existing.status == "succeeded":
            return {
                "outcome": "already_synced",
                "execution": serialize_execution(existing, task.title),
                "message": "Idempotent hit: issue was already created for this task and provider.",
            }
        if existing.status == "in_progress":
            raise ExecutionConflictError(
                "An execution for this task and provider is already in progress."
            )
        # Resume failed execution record cleanly
        execution = existing
        execution.status = "in_progress"
        execution.last_error = None
        execution.http_status = None
        execution.next_retry_at = None
        execution.is_mock = bool(config.mock_mode)
        db.commit()
    else:
        execution = TaskExecution(
            task_id=task.id,
            project_id=task.project_id,
            provider=provider,
            idempotency_key=idempotency_key,
            status="in_progress",
            is_mock=bool(config.mock_mode),
            attempt_count=0,
            max_attempts=max_attempts,
        )
        db.add(execution)
        try:
            db.commit()
            db.refresh(execution)
        except IntegrityError:
            db.rollback()
            other = (
                db.query(TaskExecution)
                .filter(TaskExecution.idempotency_key == idempotency_key)
                .first()
            )
            if other and other.status == "succeeded":
                return {
                    "outcome": "already_synced",
                    "execution": serialize_execution(other, task.title),
                    "message": "Idempotent hit: issue was already created concurrently.",
                }
            raise ExecutionConflictError("Concurrent execution detected for this task.")

    client = _build_client(config)
    blocker_refs = _collect_blocker_refs(db, task.id, provider)
    meeting = db.query(Meeting.title).filter(Meeting.id == task.meeting_id).first()
    meeting_title = meeting[0] if meeting else None

    payload = client.build_payload(
        task=task,
        idempotency_key=idempotency_key,
        blocker_refs=blocker_refs,
        meeting_title=meeting_title,
    )
    execution.request_payload = payload
    db.commit()

    # 4. Ghost-success check before calling GitHub create
    if provider == "github" and not config.mock_mode:
        recovered = await client.find_existing_issue_by_key(idempotency_key)
        if recovered:
            execution.status = "succeeded"
            execution.external_issue_id = recovered.external_issue_id
            execution.external_issue_key = recovered.external_issue_key
            execution.external_issue_url = recovered.external_issue_url
            execution.attempt_count = max(1, execution.attempt_count)
            db.commit()
            db.refresh(execution)
            return {
                "outcome": "already_synced",
                "execution": serialize_execution(execution, task.title),
                "message": "Recovered existing GitHub issue matching idempotency marker.",
            }

    # 5. Dispatch with exponential backoff + jitter retry
    def _record_attempt(attempt: int, err: Optional[Exception], delay: Optional[float]) -> None:
        execution.attempt_count = attempt
        if err is not None:
            execution.last_error = str(err)[:1000]
            if isinstance(err, ProviderError):
                execution.http_status = err.http_status
            if delay is not None:
                execution.next_retry_at = datetime.fromtimestamp(
                    datetime.now(timezone.utc).timestamp() + delay,
                    tz=timezone.utc,
                )
        db.commit()

    try:
        result = await execute_with_retry(
            operation=lambda: client.create_issue(payload, idempotency_key),
            max_attempts=max_attempts,
            base_delay=base_delay,
            on_attempt=_record_attempt,
        )
        created = result.value

        execution.status = "succeeded"
        execution.is_mock = created.is_mock
        execution.attempt_count = result.attempts
        execution.external_issue_id = created.external_issue_id
        execution.external_issue_key = created.external_issue_key
        execution.external_issue_url = created.external_issue_url
        execution.http_status = 201
        execution.last_error = None
        execution.next_retry_at = None
        db.commit()
        db.refresh(execution)

        # 6. Ordered dependency cross-linking (Jira 'Blocks' links)
        links_created: list[str] = []
        if provider == "jira":
            for ref in blocker_refs:
                blocker_key = ref.get("external_issue_key")
                if blocker_key:
                    try:
                        await client.link_blocker(blocker_key, created.external_issue_key)
                        links_created.append(f"{blocker_key} blocks {created.external_issue_key}")
                    except Exception:
                        pass

        return {
            "outcome": "created",
            "execution": serialize_execution(execution, task.title),
            "links_created": links_created,
            "message": f"Created {provider} issue {created.external_issue_key}"
            + (" (mock)" if created.is_mock else ""),
        }
    except PermanentProviderError as exc:
        execution.status = "failed"
        execution.http_status = exc.http_status
        execution.last_error = str(exc)[:1000]
        execution.next_retry_at = None
        db.commit()
        db.refresh(execution)
        return {
            "outcome": "failed",
            "retryable": False,
            "execution": serialize_execution(execution, task.title),
            "message": str(exc),
        }
    except Exception as exc:
        execution.status = "failed"
        if isinstance(exc, ProviderError):
            execution.http_status = exc.http_status
        execution.last_error = str(exc)[:1000]
        execution.next_retry_at = None
        db.commit()
        db.refresh(execution)
        return {
            "outcome": "failed",
            "retryable": True,
            "execution": serialize_execution(execution, task.title),
            "message": str(exc),
        }


async def execute_approved_batch(
    db: Session,
    tasks: list[Task],
    provider: str,
    force: bool = False,
) -> dict:
    """
    Ordered dependency policy:
    Sort all approved tasks in topological order (blockers FIRST) so every
    blocker issue exists and can be cross-linked inside dependent issues.
    """
    approved = [t for t in tasks if t.status == "approved"]
    if not approved:
        return {
            "provider": provider,
            "ordered_task_ids": [],
            "summary": {"created": 0, "already_synced": 0, "skipped": 0, "failed": 0},
            "results": [],
        }

    task_map = {t.id: t for t in approved}
    approved_ids = list(task_map.keys())
    edge_rows = (
        db.query(TaskDependency)
        .filter(
            TaskDependency.task_id.in_(approved_ids),
            TaskDependency.depends_on_task_id.in_(approved_ids),
        )
        .all()
    )
    order, has_cycle, cycle_nodes = topological_sort_tasks(
        approved_ids, [(e.task_id, e.depends_on_task_id) for e in edge_rows]
    )
    if has_cycle:
        raise ExecutionConflictError(
            f"Cannot execute batch: dependency cycle detected among tasks {cycle_nodes}."
        )

    summary = {"created": 0, "already_synced": 0, "skipped": 0, "failed": 0}
    results: list[dict] = []

    for tid in order:
        task = task_map[tid]
        try:
            res = await execute_single_task(
                db=db,
                task=task,
                provider=provider,
                force=force,
            )
            outcome = res["outcome"]
            summary[outcome] = summary.get(outcome, 0) + 1
            results.append({"task_id": tid, "title": task.title, **res})
        except ExecutionConflictError as exc:
            summary["skipped"] += 1
            results.append(
                {
                    "task_id": tid,
                    "title": task.title,
                    "outcome": "skipped",
                    "message": str(exc),
                }
            )

    return {
        "provider": provider,
        "ordered_task_ids": order,
        "summary": summary,
        "results": results,
    }


async def retry_failed_execution(db: Session, execution_id: int) -> dict:
    execution = db.query(TaskExecution).filter(TaskExecution.id == execution_id).first()
    if not execution:
        raise LookupError("Execution record not found.")
    if execution.status == "succeeded":
        return {
            "outcome": "already_synced",
            "execution": serialize_execution(execution),
            "message": "Execution already succeeded.",
        }
    task = db.query(Task).filter(Task.id == execution.task_id).first()
    if not task:
        raise LookupError("Associated task not found.")

    return await execute_single_task(
        db=db,
        task=task,
        provider=execution.provider,
        force=True,
        custom_idempotency_key=execution.idempotency_key,
    )
