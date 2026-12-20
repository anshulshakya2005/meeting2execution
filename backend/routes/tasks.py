from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Task, TaskDependency, User
from backend.routes.meetings import serialize_task
from backend.schemas import (
    ApprovalRequest,
    DependencyCreate,
    ExecuteTaskRequest,
    RejectRequest,
)
from backend.services.auth_service import get_current_user, require_roles
from backend.services.context_service import retrieve_project_context
from backend.services.dependency_service import (
    add_dependency,
    get_task_dependency_info,
)
from backend.services.duplicate_service import find_similar_tasks
from backend.services.embedding_service import embed_text
from backend.services.execution_service import (
    ExecutionConflictError,
    build_execution_preview,
    execute_single_task,
)
from backend.services.llm_service import generate_acceptance_criteria_for_task
from backend.services.memory_service import index_task_embedding, task_embedding_text
from backend.services.vector_store import get_vector_backend_info

router = APIRouter(prefix="/api/tasks", tags=["Tasks"])


# Request body schema
class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    assignee: str | None = None
    deadline: date | None = None
    acceptance_criteria: list[str] | None = None
    status: str | None = None
    is_ambiguous: bool | None = None
    is_possible_duplicate: bool | None = None


def _load_dup_title(db: Session, task: Task) -> str | None:
    if not task.duplicate_of_task_id:
        return None
    ref = db.query(Task.title).filter(Task.id == task.duplicate_of_task_id).first()
    return ref[0] if ref else None


# PATCH: Edit task details or update status
@router.patch("/{task_id}")
def update_task(
    task_id: int,
    request: TaskUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    updates = request.model_dump(exclude_unset=True)

    # RBAC check on privileged actions via PATCH
    if any(k in updates for k in ("status", "is_possible_duplicate", "is_ambiguous")):
        if user.role not in ("admin", "reviewer"):
            raise HTTPException(
                status_code=403,
                detail="Only reviewers or admins can change approval status or resolve flags.",
            )

    if "title" in updates:
        if updates["title"] is None or not updates["title"].strip():
            raise HTTPException(status_code=400, detail="Title cannot be empty")
        updates["title"] = updates["title"].strip()

    if "acceptance_criteria" in updates:
        if updates["acceptance_criteria"] is None:
            raise HTTPException(
                status_code=400,
                detail="Acceptance criteria must be a list"
            )
        updates["acceptance_criteria"] = [
            c.strip() for c in updates["acceptance_criteria"] if c and c.strip()
        ]

    if "status" in updates:
        allowed_statuses = [
            "pending_review",
            "approved",
            "rejected",
            "completed"
        ]
        if updates["status"] not in allowed_statuses:
            raise HTTPException(status_code=400, detail="Invalid task status")

        now = datetime.now(timezone.utc)
        if updates["status"] == "approved":
            task.approved_by = user.full_name or user.email
            task.approved_at = now
            task.rejected_by = None
            task.rejected_at = None
            task.rejection_reason = None
        elif updates["status"] == "rejected":
            task.rejected_by = user.full_name or user.email
            task.rejected_at = now

    text_changed = (
        ("title" in updates and updates["title"] != task.title)
        or ("description" in updates and updates["description"] != task.description)
    )

    for field, value in updates.items():
        setattr(task, field, value)

    if updates.get("is_possible_duplicate") is False:
        task.duplicate_of_task_id = None
        task.duplicate_similarity = None
        task.duplicate_reason = None

    try:
        if text_changed:
            index_task_embedding(db, task)
        db.commit()
        db.refresh(task)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to update task")

    return {
        "message": "Task updated successfully",
        **serialize_task(task, _load_dup_title(db, task), db=db),
    }


@router.post("/{task_id}/approve")
def approve_task(
    task_id: int,
    payload: ApprovalRequest,
    user: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.status == "completed":
        raise HTTPException(status_code=409, detail="Completed tasks cannot be re-approved.")

    task.status = "approved"
    task.approved_by = user.full_name or user.email
    task.approved_at = datetime.now(timezone.utc)
    task.rejected_by = None
    task.rejected_at = None
    task.rejection_reason = None
    db.commit()
    db.refresh(task)
    return {
        "message": "Task approved",
        "task": serialize_task(task, _load_dup_title(db, task), db=db),
    }


@router.post("/{task_id}/reject")
def reject_task(
    task_id: int,
    payload: RejectRequest,
    user: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.status == "completed":
        raise HTTPException(status_code=409, detail="Completed tasks cannot be rejected.")

    task.status = "rejected"
    task.rejected_by = user.full_name or user.email
    task.rejected_at = datetime.now(timezone.utc)
    task.rejection_reason = (payload.reason or "").strip() or None
    db.commit()
    db.refresh(task)
    return {
        "message": "Task rejected",
        "task": serialize_task(task, _load_dup_title(db, task), db=db),
    }


@router.get("/{task_id}/execution-preview")
def preview_task_execution(
    task_id: int,
    provider: Literal["github", "jira"] = Query(default="github"),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    try:
        return build_execution_preview(db, task, provider)
    except ExecutionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/{task_id}/execute")
async def execute_task_endpoint(
    task_id: int,
    payload: ExecuteTaskRequest,
    user: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    if payload.force and user.role != "admin":
        raise HTTPException(status_code=403, detail="Only admins can force-execute flagged tasks.")
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    try:
        return await execute_single_task(
            db=db,
            task=task,
            provider=payload.provider,
            force=payload.force,
            custom_idempotency_key=payload.idempotency_key,
        )
    except ExecutionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/{task_id}/dependencies")
def list_task_dependencies(
    task_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {
        "task_id": task.id,
        **get_task_dependency_info(db, task.id),
    }


@router.post("/{task_id}/dependencies", status_code=201)
def create_task_dependency(
    task_id: int,
    payload: DependencyCreate,
    _: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    try:
        edge = add_dependency(
            db=db,
            task_id=task_id,
            depends_on_task_id=payload.depends_on_task_id,
            reason=payload.reason,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "id": edge.id,
        "task_id": edge.task_id,
        "depends_on_task_id": edge.depends_on_task_id,
        "reason": edge.reason,
    }


@router.delete("/{task_id}/dependencies/{depends_on_task_id}")
def delete_task_dependency(
    task_id: int,
    depends_on_task_id: int,
    _: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    deleted = (
        db.query(TaskDependency)
        .filter(
            TaskDependency.task_id == task_id,
            TaskDependency.depends_on_task_id == depends_on_task_id,
        )
        .delete(synchronize_session=False)
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Dependency edge not found")
    db.commit()
    return {"message": "Dependency removed"}


@router.get("/{task_id}/duplicates")
def get_task_duplicates(
    task_id: int,
    top_k: int = Query(default=5, ge=1, le=20),
    min_similarity: float = Query(default=0.50, ge=0.0, le=1.0),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if not task.project_id:
        return {
            "task_id": task.id,
            "vector_backend": get_vector_backend_info(db),
            "matches": [],
        }

    emb = task.embedding_json or embed_text(task_embedding_text(task.title, task.description))
    matches = find_similar_tasks(
        db=db,
        project_id=task.project_id,
        query_embedding=emb,
        exclude_task_id=task.id,
        top_k=top_k,
        min_similarity=min_similarity,
    )
    return {
        "task_id": task.id,
        "is_possible_duplicate": bool(task.is_possible_duplicate),
        "duplicate_of_task_id": task.duplicate_of_task_id,
        "duplicate_similarity": task.duplicate_similarity,
        "duplicate_reason": task.duplicate_reason,
        "vector_backend": get_vector_backend_info(db),
        "matches": matches,
    }


@router.post("/{task_id}/dismiss-duplicate")
def dismiss_duplicate_flag(
    task_id: int,
    _: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    task.is_possible_duplicate = False
    task.duplicate_of_task_id = None
    task.duplicate_similarity = None
    task.duplicate_reason = None
    db.commit()
    db.refresh(task)
    return {
        "message": "Duplicate flag dismissed",
        "task": serialize_task(task, db=db),
    }


@router.post("/{task_id}/generate-acceptance-criteria")
async def regenerate_acceptance_criteria(
    task_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    query_text = "\n".join(
        part for part in [task.title, task.description or "", task.evidence or ""] if part
    )
    project_context = {
        "decisions": [],
        "tasks": [],
        "transcript_excerpts": [],
        "formatted_prompt_context": "",
    }
    if task.project_id:
        project_context = retrieve_project_context(
            db=db,
            project_id=task.project_id,
            query_text=query_text,
            exclude_task_id=task.id,
            decision_limit=5,
            task_limit=4,
            chunk_limit=3,
        )

    try:
        generated = await generate_acceptance_criteria_for_task(
            title=task.title,
            description=task.description,
            evidence=task.evidence,
            assignee=task.assignee,
            deadline=task.deadline.isoformat() if task.deadline else None,
            project_context=project_context["formatted_prompt_context"] or None,
        )
    except Exception as e:
        print("CRITERIA GENERATION ERROR:", repr(e))
        raise HTTPException(
            status_code=502,
            detail="Failed to generate acceptance criteria"
        )

    task.acceptance_criteria = generated.acceptance_criteria
    task.acceptance_criteria_context = generated.context_summary
    if project_context["decisions"]:
        existing_ids = {int(x) for x in (task.related_decision_ids or [])}
        new_ids = {int(d["source_id"]) for d in project_context["decisions"]}
        task.related_decision_ids = sorted(existing_ids | new_ids)

    db.commit()
    db.refresh(task)

    return {
        "message": "Acceptance criteria generated from project context",
        "task": serialize_task(task, _load_dup_title(db, task), db=db),
        "decisions_used": project_context["decisions"],
        "vector_backend": get_vector_backend_info(db),
    }
