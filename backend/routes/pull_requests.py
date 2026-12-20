from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Project, ProjectIntegration, PullRequest, Task, User
from backend.services.auth_service import get_current_user, require_roles
from backend.services.pr_lifecycle_service import (
    serialize_pr,
    sync_project_pull_requests,
    upsert_pull_request_for_project,
    verify_github_webhook_signature,
)
from backend.services.retry import ProviderError

router = APIRouter(tags=["PR Lifecycle & Webhooks"])


@router.get("/api/projects/{project_id}/pull-requests")
def list_project_pull_requests(
    project_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    rows = (
        db.query(PullRequest, Task.title)
        .join(Task, Task.id == PullRequest.task_id)
        .filter(PullRequest.project_id == project_id)
        .order_by(PullRequest.last_synced_at.desc())
        .all()
    )
    return {
        "project_id": project_id,
        "count": len(rows),
        "pull_requests": [serialize_pr(pr, title) for pr, title in rows],
    }


@router.post("/api/projects/{project_id}/sync-prs")
async def sync_prs_endpoint(
    project_id: int,
    _: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    try:
        return await sync_project_pull_requests(db, project_id)
    except ProviderError as exc:
        raise HTTPException(status_code=exc.http_status or 502, detail=str(exc))


@router.post("/api/webhooks/github")
async def github_webhook(
    request: Request,
    x_github_event: str | None = Header(default=None),
    x_hub_signature_256: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()

    if not verify_github_webhook_signature(raw_body, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="Invalid or missing GitHub webhook signature.")

    payload = await request.json()
    if x_github_event == "ping":
        return {"ok": True, "event": "ping"}

    if x_github_event != "pull_request":
        return {"ok": True, "ignored_event": x_github_event}

    gh_pr = payload.get("pull_request")
    repo = payload.get("repository") or {}
    owner = (repo.get("owner") or {}).get("login")
    repo_name = repo.get("name")

    if not gh_pr or not owner or not repo_name:
        return {"ok": True, "skipped": "Missing pull_request or repository metadata"}

    configs = (
        db.query(ProjectIntegration)
        .filter(
            ProjectIntegration.provider == "github",
            ProjectIntegration.github_owner == owner,
            ProjectIntegration.github_repo == repo_name,
        )
        .all()
    )

    total_linked = 0
    completed_tasks: list[int] = []
    for cfg in configs:
        res = upsert_pull_request_for_project(db, cfg.project_id, gh_pr, is_mock=False)
        total_linked += res["linked_count"]
        completed_tasks.extend(res["tasks_completed"])

    db.commit()
    return {
        "ok": True,
        "event": "pull_request",
        "action": payload.get("action"),
        "pr_number": gh_pr.get("number"),
        "links_synced": total_linked,
        "tasks_marked_completed": completed_tasks,
    }
