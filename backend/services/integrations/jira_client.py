import base64
import hashlib
import os
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv

from backend.models import ProjectIntegration, Task
from backend.services.integrations.base import CreatedIssue
from backend.services.retry import PermanentProviderError, classify_http_error

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def _paragraph(text: str) -> dict:
    return {
        "type": "paragraph",
        "content": [{"type": "text", "text": text}],
    }


def _heading(text: str, level: int = 3) -> dict:
    return {
        "type": "heading",
        "attrs": {"level": level},
        "content": [{"type": "text", "text": text}],
    }


def _bullet_list(items: list[str]) -> dict:
    return {
        "type": "bulletList",
        "content": [
            {
                "type": "listItem",
                "content": [_paragraph(item)],
            }
            for item in items
        ],
    }


def build_jira_adf_description(
    task: Task,
    idempotency_key: str,
    blocker_refs: Optional[list[dict]] = None,
    meeting_title: Optional[str] = None,
) -> dict:
    """
    Build valid Atlassian Document Format (ADF) JSON required by Jira Cloud REST API v3.
    """
    content: list[dict] = []

    if task.description:
        content.append(_paragraph(task.description.strip()))

    meta_items: list[str] = []
    if meeting_title:
        meta_items.append(f"Source Meeting: {meeting_title}")
    if task.assignee:
        meta_items.append(f"Assignee (from meeting): {task.assignee}")
    if task.deadline:
        meta_items.append(f"Target Deadline: {task.deadline.isoformat()}")
    if task.approved_by:
        meta_items.append(f"Approved By: {task.approved_by}")
    if task.related_decision_ids:
        refs = ", ".join(f"Decision #{did}" for did in task.related_decision_ids)
        meta_items.append(f"Related Decisions: {refs}")
    if meta_items:
        content.append(_heading("Task Metadata", 3))
        content.append(_bullet_list(meta_items))

    if task.acceptance_criteria:
        content.append(_heading("Acceptance Criteria", 3))
        content.append(_bullet_list([f"[ ] {c}" for c in task.acceptance_criteria]))

    if blocker_refs:
        dep_items = []
        for ref in blocker_refs:
            if ref.get("external_issue_key"):
                dep_items.append(f"Blocked by {ref['external_issue_key']} ({ref.get('title', '')})")
            else:
                dep_items.append(f"Depends on task #{ref['task_id']}: {ref.get('title', '')}")
        content.append(_heading("Dependencies", 3))
        content.append(_bullet_list(dep_items))

    if task.evidence:
        content.append(_heading("Meeting Evidence", 3))
        content.append(
            {
                "type": "blockquote",
                "content": [_paragraph(task.evidence.strip())],
            }
        )

    content.append(_paragraph(f"Idempotency Key: {idempotency_key}"))

    return {
        "type": "doc",
        "version": 1,
        "content": content or [_paragraph(task.title)],
    }


def _resolve_config(config: ProjectIntegration) -> tuple[str, str, str, str, str, bool]:
    base_url = (
        config.jira_base_url or os.getenv("JIRA_BASE_URL") or "https://example.atlassian.net"
    ).rstrip("/")
    project_key = (
        config.jira_project_key or os.getenv("JIRA_DEFAULT_PROJECT_KEY") or "M2E"
    ).strip().upper()
    issue_type = (
        config.jira_issue_type or os.getenv("JIRA_DEFAULT_ISSUE_TYPE") or "Task"
    ).strip()
    email = (os.getenv("JIRA_EMAIL") or "").strip()
    api_token = (os.getenv("JIRA_API_TOKEN") or "").strip()
    mock_mode = bool(config.mock_mode)
    return base_url, project_key, issue_type, email, api_token, mock_mode


def _basic_auth_header(email: str, token: str) -> dict[str, str]:
    encoded = base64.b64encode(f"{email}:{token}".encode("utf-8")).decode("ascii")
    return {
        "Authorization": f"Basic {encoded}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


class JiraClient:
    def __init__(self, config: ProjectIntegration):
        self.config = config
        (
            self.base_url,
            self.project_key,
            self.issue_type,
            self.email,
            self.api_token,
            self.mock_mode,
        ) = _resolve_config(config)
        self.labels = list(config.jira_labels or ["meeting2execution"])

    def _validate(self) -> None:
        if not self.project_key:
            raise PermanentProviderError("Jira project key is required.", http_status=400)
        if not self.mock_mode and (not self.base_url or not self.email or not self.api_token):
            raise PermanentProviderError(
                "JIRA_BASE_URL, JIRA_EMAIL, and JIRA_API_TOKEN must be set in backend/.env when Jira mock mode is disabled.",
                http_status=401,
            )

    async def test_connection(self) -> dict:
        self._validate()
        if self.mock_mode:
            return {
                "ok": True,
                "provider": "jira",
                "mock_mode": True,
                "project_key": self.project_key,
                "issue_type": self.issue_type,
                "base_url": self.base_url,
                "message": "Jira mock mode active (simulates Jira Cloud REST API v3 with ADF payloads).",
            }

        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                f"{self.base_url}/rest/api/3/project/{self.project_key}",
                headers=_basic_auth_header(self.email, self.api_token),
            )
        if response.status_code != 200:
            raise classify_http_error("Jira", response)
        data = response.json()
        return {
            "ok": True,
            "provider": "jira",
            "mock_mode": False,
            "project_key": data.get("key"),
            "project_name": data.get("name"),
            "base_url": self.base_url,
        }

    def build_payload(
        self,
        task: Task,
        idempotency_key: str,
        blocker_refs: Optional[list[dict]] = None,
        meeting_title: Optional[str] = None,
    ) -> dict:
        labels = list(self.labels)
        labels.append(f"m2e-task-{task.id}")
        if task.is_ambiguous and "needs-clarification" not in labels:
            labels.append("needs-clarification")

        fields: dict = {
            "project": {"key": self.project_key},
            "issuetype": {"name": self.issue_type},
            "summary": task.title[:250],
            "description": build_jira_adf_description(
                task=task,
                idempotency_key=idempotency_key,
                blocker_refs=blocker_refs,
                meeting_title=meeting_title,
            ),
            "labels": labels,
        }
        if task.deadline:
            fields["duedate"] = task.deadline.isoformat()
        return {"fields": fields}

    async def create_issue(self, payload: dict, idempotency_key: str) -> CreatedIssue:
        self._validate()
        if self.mock_mode:
            num = (int(hashlib.sha256(idempotency_key.encode()).hexdigest()[:6], 16) % 900) + 1
            key = f"{self.project_key}-{num}"
            return CreatedIssue(
                external_issue_id=f"mock-jira-{num}",
                external_issue_key=key,
                external_issue_url=f"{self.base_url}/browse/{key}",
                payload=payload,
                is_mock=True,
            )

        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"{self.base_url}/rest/api/3/issue",
                headers=_basic_auth_header(self.email, self.api_token),
                json=payload,
            )
        if response.status_code not in (200, 201):
            raise classify_http_error("Jira", response)
        data = response.json()
        key = data["key"]
        return CreatedIssue(
            external_issue_id=str(data["id"]),
            external_issue_key=key,
            external_issue_url=f"{self.base_url}/browse/{key}",
            payload=payload,
            is_mock=False,
        )

    async def link_blocker(self, blocker_key: str, blocked_key: str) -> bool:
        """Create a 'Blocks' issue link (blocker_key blocks blocked_key)."""
        if self.mock_mode:
            return True
        self._validate()
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"{self.base_url}/rest/api/3/issueLink",
                headers=_basic_auth_header(self.email, self.api_token),
                json={
                    "type": {"name": "Blocks"},
                    "inwardIssue": {"key": blocker_key},
                    "outwardIssue": {"key": blocked_key},
                },
            )
        if response.status_code not in (200, 201, 204):
            raise classify_http_error("Jira", response)
        return True
