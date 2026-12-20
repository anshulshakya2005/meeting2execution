import hashlib
import hmac
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv
from sqlalchemy.orm import Session

from backend.models import ProjectIntegration, PullRequest, Task, TaskExecution
from backend.services.execution_service import get_or_create_integration
from backend.services.integrations.github_client import GITHUB_API_BASE, _github_headers
from backend.services.retry import PermanentProviderError, classify_http_error

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

_ISSUE_REF_RE = re.compile(
    r"(?:(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|refs?|for)?\s*)?#(\d+)\b",
    re.IGNORECASE,
)
_TASK_REF_RE = re.compile(r"\bm2e[-_]?task[-_]?(\d+)\b", re.IGNORECASE)


def verify_github_webhook_signature(body_bytes: bytes, signature_header: Optional[str]) -> bool:
    """Verify GitHub X-Hub-Signature-256 HMAC-SHA256 digest in constant time."""
    secret = (os.getenv("GITHUB_WEBHOOK_SECRET") or "").strip()
    if not secret:
        return False
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        body_bytes,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def extract_linked_references(
    title: str,
    body: Optional[str],
    branch: Optional[str],
) -> tuple[set[int], set[int]]:
    """Extract referenced GitHub issue numbers and explicit `m2e-task-<id>` tags."""
    combined = f"{title or ''}\n{body or ''}\n{branch or ''}"
    issue_nums = {int(m.group(1)) for m in _ISSUE_REF_RE.finditer(combined)}
    task_ids = {int(m.group(1)) for m in _TASK_REF_RE.finditer(combined)}
    return issue_nums, task_ids


def resolve_pr_state(github_pr: dict) -> tuple[str, Optional[datetime]]:
    """Map GitHub PR JSON fields to internal lifecycle state: open | merged | closed."""
    merged_at_raw = github_pr.get("merged_at")
    if merged_at_raw or github_pr.get("merged") is True:
        merged_at = None
        if merged_at_raw:
            try:
                merged_at = datetime.fromisoformat(merged_at_raw.replace("Z", "+00:00"))
            except ValueError:
                merged_at = datetime.now(timezone.utc)
        return "merged", merged_at

    gh_state = (github_pr.get("state") or "open").lower()
    return ("closed" if gh_state == "closed" else "open"), None


def serialize_pr(pr: PullRequest, task_title: Optional[str] = None) -> dict:
    return {
        "id": pr.id,
        "task_id": pr.task_id,
        "task_title": task_title,
        "project_id": pr.project_id,
        "provider": pr.provider,
        "pr_number": pr.pr_number,
        "title": pr.title,
        "url": pr.url,
        "branch": pr.branch,
        "author": pr.author,
        "state": pr.state,
        "is_draft": bool(pr.is_draft),
        "linked_issue_number": pr.linked_issue_number,
        "is_mock": bool(pr.is_mock),
        "merged_at": pr.merged_at.isoformat() if pr.merged_at else None,
        "last_synced_at": pr.last_synced_at.isoformat() if pr.last_synced_at else None,
    }


def upsert_pull_request_for_project(
    db: Session,
    project_id: int,
    github_pr: dict,
    is_mock: bool = False,
) -> dict:
    """
    Match a GitHub PR payload to tasks in `project_id`, upsert `PullRequest` links,
    and automatically transition tasks to `completed` when their linked PR merges.
    """
    pr_number = int(github_pr["number"])
    pr_title = (github_pr.get("title") or f"PR #{pr_number}")[:500]
    pr_url = github_pr.get("html_url") or ""
    branch = (github_pr.get("head") or {}).get("ref")
    author = (github_pr.get("user") or {}).get("login")
    is_draft = bool(github_pr.get("draft", False))
    state, merged_at = resolve_pr_state(github_pr)

    issue_nums, explicit_task_ids = extract_linked_references(
        pr_title, github_pr.get("body"), branch
    )

    # Map GitHub issue number -> task_id using TaskExecution records in this project
    execs = (
        db.query(TaskExecution)
        .filter(
            TaskExecution.project_id == project_id,
            TaskExecution.provider == "github",
            TaskExecution.status == "succeeded",
        )
        .all()
    )
    issue_to_task: dict[int, int] = {}
    for ex in execs:
        key = (ex.external_issue_key or "").lstrip("#")
        if key.isdigit():
            issue_to_task[int(key)] = ex.task_id

    matched_pairs: list[tuple[int, Optional[int]]] = []
    seen_task_ids: set[int] = set()

    for num in sorted(issue_nums):
        tid = issue_to_task.get(num)
        if tid and tid not in seen_task_ids:
            seen_task_ids.add(tid)
            matched_pairs.append((tid, num))

    for tid in sorted(explicit_task_ids):
        if tid in seen_task_ids:
            continue
        exists = (
            db.query(Task.id)
            .filter(Task.id == tid, Task.project_id == project_id)
            .first()
        )
        if exists:
            seen_task_ids.add(tid)
            matched_pairs.append((tid, None))

    linked_records: list[dict] = []
    tasks_completed: list[int] = []
    now = datetime.now(timezone.utc)

    for task_id, linked_issue_num in matched_pairs:
        record = (
            db.query(PullRequest)
            .filter(
                PullRequest.project_id == project_id,
                PullRequest.provider == "github",
                PullRequest.pr_number == pr_number,
                PullRequest.task_id == task_id,
            )
            .first()
        )
        if record:
            record.title = pr_title
            record.url = pr_url
            record.branch = branch
            record.author = author
            record.state = state
            record.is_draft = is_draft
            record.linked_issue_number = linked_issue_num or record.linked_issue_number
            record.is_mock = is_mock
            record.merged_at = merged_at
            record.last_synced_at = now
        else:
            record = PullRequest(
                task_id=task_id,
                project_id=project_id,
                provider="github",
                pr_number=pr_number,
                title=pr_title,
                url=pr_url,
                branch=branch,
                author=author,
                state=state,
                is_draft=is_draft,
                linked_issue_number=linked_issue_num,
                is_mock=is_mock,
                merged_at=merged_at,
                last_synced_at=now,
            )
            db.add(record)

        # Lifecycle automation: merged PR -> mark task completed
        task = db.query(Task).filter(Task.id == task_id).first()
        if task and state == "merged" and task.status != "completed":
            task.status = "completed"
            tasks_completed.append(task.id)

        db.flush()
        linked_records.append(serialize_pr(record, task.title if task else None))

    return {
        "pr_number": pr_number,
        "state": state,
        "linked_count": len(linked_records),
        "tasks_completed": tasks_completed,
        "records": linked_records,
    }


async def sync_project_pull_requests(db: Session, project_id: int) -> dict:
    """Fetch PRs from GitHub for a project and sync lifecycle state onto linked tasks."""
    config: ProjectIntegration = get_or_create_integration(db, project_id, "github")
    owner = (config.github_owner or os.getenv("GITHUB_DEFAULT_OWNER") or "").strip()
    repo = (config.github_repo or os.getenv("GITHUB_DEFAULT_REPO") or "").strip()
    token = (os.getenv("GITHUB_TOKEN") or "").strip()

    if not owner or not repo:
        raise PermanentProviderError(
            "GitHub owner and repo must be configured before syncing PRs.",
            http_status=400,
        )

    if config.mock_mode:
        # Realistic mock PR sync based on existing synced tasks
        execs = (
            db.query(TaskExecution)
            .filter(
                TaskExecution.project_id == project_id,
                TaskExecution.provider == "github",
                TaskExecution.status == "succeeded",
            )
            .limit(3)
            .all()
        )
        prs_synced = 0
        completed_ids: list[int] = []
        for idx, ex in enumerate(execs, start=1):
            issue_num = (ex.external_issue_key or "").lstrip("#")
            fake_pr = {
                "number": 100 + idx,
                "title": f"feat: resolve #{issue_num or ex.task_id} (m2e-task-{ex.task_id})",
                "body": f"Closes #{issue_num}" if issue_num else f"m2e-task-{ex.task_id}",
                "html_url": f"https://github.com/{owner}/{repo}/pull/{100 + idx}",
                "state": "closed" if idx == 1 else "open",
                "merged_at": datetime.now(timezone.utc).isoformat() if idx == 1 else None,
                "draft": False,
                "head": {"ref": f"feat/task-{ex.task_id}"},
                "user": {"login": "mock-dev"},
            }
            res = upsert_pull_request_for_project(db, project_id, fake_pr, is_mock=True)
            prs_synced += res["linked_count"]
            completed_ids.extend(res["tasks_completed"])
        db.commit()
        return {
            "project_id": project_id,
            "mock_mode": True,
            "prs_scanned": len(execs),
            "links_synced": prs_synced,
            "tasks_marked_completed": completed_ids,
        }

    if not token:
        raise PermanentProviderError("GITHUB_TOKEN is missing in backend/.env.", http_status=401)

    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(
            f"{GITHUB_API_BASE}/repos/{owner}/{repo}/pulls",
            params={"state": "all", "per_page": 50, "sort": "updated", "direction": "desc"},
            headers=_github_headers(token),
        )
    if response.status_code != 200:
        raise classify_http_error("GitHub", response)

    prs = response.json()
    links_synced = 0
    completed_ids: list[int] = []
    for gh_pr in prs:
        res = upsert_pull_request_for_project(db, project_id, gh_pr, is_mock=False)
        links_synced += res["linked_count"]
        completed_ids.extend(res["tasks_completed"])

    db.commit()
    return {
        "project_id": project_id,
        "mock_mode": False,
        "repo": f"{owner}/{repo}",
        "prs_scanned": len(prs),
        "links_synced": links_synced,
        "tasks_marked_completed": completed_ids,
    }
