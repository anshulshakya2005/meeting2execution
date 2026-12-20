from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Project, Task, TaskExecution, User
from backend.schemas import BatchExecuteRequest, IntegrationUpdate
from backend.services.auth_service import get_current_user, require_roles
from backend.services.dependency_service import build_project_dependency_graph
from backend.services.execution_service import (
    ExecutionConflictError,
    execute_approved_batch,
    get_or_create_integration,
    retry_failed_execution,
    serialize_execution,
    serialize_integration,
)
from backend.services.integrations.github_client import GitHubClient
from backend.services.integrations.jira_client import JiraClient
from backend.services.retry import ProviderError

router = APIRouter(tags=["Integrations & Execution"])


@router.get("/api/projects/{project_id}/integrations")
def list_project_integrations(
    project_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    gh = get_or_create_integration(db, project_id, "github")
    jira = get_or_create_integration(db, project_id, "jira")
    return {
        "project_id": project_id,
        "integrations": [
            serialize_integration(gh),
            serialize_integration(jira),
        ],
    }


@router.put("/api/projects/{project_id}/integrations/{provider}")
def update_project_integration(
    project_id: int,
    provider: Literal["github", "jira"],
    payload: IntegrationUpdate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    config = get_or_create_integration(db, project_id, provider)
    updates = payload.model_dump(exclude_unset=True)

    for field, value in updates.items():
        if isinstance(value, str):
            value = value.strip() or None
        setattr(config, field, value)

    db.commit()
    db.refresh(config)
    return serialize_integration(config)


@router.post("/api/projects/{project_id}/integrations/{provider}/test")
async def test_project_integration(
    project_id: int,
    provider: Literal["github", "jira"],
    _: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    config = get_or_create_integration(db, project_id, provider)
    client = GitHubClient(config) if provider == "github" else JiraClient(config)
    try:
        return await client.test_connection()
    except ProviderError as exc:
        raise HTTPException(status_code=exc.http_status or 502, detail=str(exc))


@router.get("/api/projects/{project_id}/dependencies")
def get_project_dependencies(
    project_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return build_project_dependency_graph(db, project_id)


@router.get("/api/projects/{project_id}/executions")
def list_project_executions(
    project_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    rows = (
        db.query(TaskExecution, Task.title)
        .join(Task, Task.id == TaskExecution.task_id)
        .filter(TaskExecution.project_id == project_id)
        .order_by(TaskExecution.updated_at.desc())
        .all()
    )
    return {
        "project_id": project_id,
        "count": len(rows),
        "executions": [serialize_execution(ex, title) for ex, title in rows],
    }


@router.post("/api/projects/{project_id}/execute-approved")
async def execute_project_approved(
    project_id: int,
    payload: BatchExecuteRequest,
    user: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    if payload.force and user.role != "admin":
        raise HTTPException(status_code=403, detail="Only admins can force-execute flagged tasks.")
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    tasks = (
        db.query(Task)
        .filter(Task.project_id == project_id, Task.status == "approved")
        .all()
    )
    try:
        return await execute_approved_batch(
            db=db,
            tasks=tasks,
            provider=payload.provider,
            force=payload.force,
        )
    except ExecutionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/api/executions/{execution_id}/retry")
async def retry_execution_endpoint(
    execution_id: int,
    _: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    try:
        return await retry_failed_execution(db, execution_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ExecutionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
