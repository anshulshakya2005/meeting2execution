import hashlib
import os
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv

from backend.models import ProjectIntegration, Task
from backend.services.integrations.base import CreatedIssue
from backend.services.retry import (
    PermanentProviderError,
    classify_http_error,
)

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

GITHUB_API_BASE = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"


def _github_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
    }


def _resolve_config(config: ProjectIntegration) -> tuple[str, str, str, bool]:
    owner = (config.github_owner or os.getenv("GITHUB_DEFAULT_OWNER") or "").strip()
    repo = (config.github_repo or os.getenv("GITHUB_DEFAULT_REPO") or "").strip()
    token = (os.getenv("GITHUB_TOKEN") or "").strip()
    mock_mode = bool(config.mock_mode)
    return owner, repo, token, mock_mode


def build_github_issue_body(
    task: Task,
    idempotency_key: str,
    blocker_refs: Optional[list[dict]] = None,
    meeting_title: Optional[str] = None,
) -> str:
    sections: list[str] = []

    if task.description:
        sections.append(task.description.strip())

    meta_lines = []
    if meeting_title:
        meta_lines.append(f"- **Source Meeting:** {meeting_title}")
    if task.assignee:
        meta_lines.append(f"- **Assignee (from meeting):** {task.assignee}")
    if task.deadline:
        meta_lines.append(f"- **Target Deadline:** {task.deadline.isoformat()}")
    if task.approved_by:
        meta_lines.append(f"- **Approved By:** {task.approved_by}")
    if task.related_decision_ids:
        refs = ", ".join(f"Decision #{did}" for did in task.related_decision_ids)
        meta_lines.append(f"- **Related Project Decisions:** {refs}")
    if meta_lines:
        sections.append("### Task Metadata\n" + "\n".join(meta_lines))

    if task.acceptance_criteria:
        checklist = "\n".join(f"- [ ] {item}" for item in task.acceptance_criteria)
        sections.append("### Acceptance Criteria\n" + checklist)

    if blocker_refs:
        lines = []
        for ref in blocker_refs:
            if ref.get("external_issue_key"):
                lines.append(f"- Blocked by {ref['external_issue_key']} ({ref.get('title', '')})")
            else:
                lines.append(f"- Depends on task #{ref['task_id']}: {ref.get('title', '')}")
        sections.append("### Dependencies\n" + "\n".join(lines))

    if task.evidence:
        sections.append(f"### Meeting Evidence\n> {task.evidence.strip()}")

    # Hidden idempotency marker for ghost-success recovery
    sections.append(f"<!-- m2e-key:{idempotency_key} -->")
    return "\n\n".join(sections)


class GitHubClient:
    def __init__(self, config: ProjectIntegration):
        self.config = config
        self.owner, self.repo, self.token, self.mock_mode = _resolve_config(config)
        self.labels = list(config.github_labels or ["meeting2execution"])

    def _validate(self) -> None:
        if not self.owner or not self.repo:
            raise PermanentProviderError(
                "GitHub owner and repo must be configured for this project.",
                http_status=400,
            )
        if not self.mock_mode and not self.token:
            raise PermanentProviderError(
                "GITHUB_TOKEN is missing in backend/.env.",
                http_status=401,
            )

    async def test_connection(self) -> dict:
        self._validate()
        if self.mock_mode:
            return {
                "ok": True,
                "provider": "github",
                "mock_mode": True,
                "repo": f"{self.owner}/{self.repo}",
                "issues_enabled": True,
                "message": "GitHub mock mode active (no live API call made).",
            }

        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                f"{GITHUB_API_BASE}/repos/{self.owner}/{self.repo}",
                headers=_github_headers(self.token),
            )
        if response.status_code != 200:
            raise classify_http_error("GitHub", response)
        data = response.json()
        return {
            "ok": True,
            "provider": "github",
            "mock_mode": False,
            "repo": data.get("full_name"),
            "issues_enabled": data.get("has_issues"),
            "private": data.get("private"),
            "html_url": data.get("html_url"),
        }

    def build_payload(
        self,
        task: Task,
        idempotency_key: str,
        blocker_refs: Optional[list[dict]] = None,
        meeting_title: Optional[str] = None,
    ) -> dict:
        body = build_github_issue_body(
            task=task,
            idempotency_key=idempotency_key,
            blocker_refs=blocker_refs,
            meeting_title=meeting_title,
        )
        labels = list(self.labels)
        if task.is_ambiguous and "needs-clarification" not in labels:
            labels.append("needs-clarification")
        return {
            "title": task.title[:250],
            "body": body,
            "labels": labels,
        }

    async def find_existing_issue_by_key(self, idempotency_key: str) -> Optional[CreatedIssue]:
        """Ghost-success recovery: check recent repo issues for our hidden m2e-key marker."""
        if self.mock_mode or not self.token:
            return None
        marker = f"<!-- m2e-key:{idempotency_key} -->"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    f"{GITHUB_API_BASE}/repos/{self.owner}/{self.repo}/issues",
                    params={"state": "all", "per_page": 30, "sort": "created", "direction": "desc"},
                    headers=_github_headers(self.token),
                )
            if response.status_code != 200:
                return None
            for issue in response.json():
                if marker in (issue.get("body") or ""):
                    return CreatedIssue(
                        external_issue_id=str(issue["id"]),
                        external_issue_key=f"#{issue['number']}",
                        external_issue_url=issue["html_url"],
                        payload={"recovered_by_marker": idempotency_key},
                        is_mock=False,
                    )
        except Exception:
            return None
        return None

    async def create_issue(self, payload: dict, idempotency_key: str) -> CreatedIssue:
        self._validate()
        if self.mock_mode:
            num = (int(hashlib.sha256(idempotency_key.encode()).hexdigest()[:6], 16) % 900) + 100
            return CreatedIssue(
                external_issue_id=f"mock-gh-{num}",
                external_issue_key=f"#{num}",
                external_issue_url=f"https://github.com/{self.owner}/{self.repo}/issues/{num}",
                payload=payload,
                is_mock=True,
            )

        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"{GITHUB_API_BASE}/repos/{self.owner}/{self.repo}/issues",
                headers=_github_headers(self.token),
                json=payload,
            )
        if response.status_code not in (200, 201):
            raise classify_http_error("GitHub", response)
        data = response.json()
        return CreatedIssue(
            external_issue_id=str(data["id"]),
            external_issue_key=f"#{data['number']}",
            external_issue_url=data["html_url"],
            payload=payload,
            is_mock=False,
        )

    async def close_issue(self, issue_number: int) -> None:
        if self.mock_mode:
            return
        self._validate()
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.patch(
                f"{GITHUB_API_BASE}/repos/{self.owner}/{self.repo}/issues/{issue_number}",
                headers=_github_headers(self.token),
                json={"state": "closed"},
            )
        if response.status_code != 200:
            raise classify_http_error("GitHub", response)
