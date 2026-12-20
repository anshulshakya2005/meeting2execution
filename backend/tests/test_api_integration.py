 
import hashlib
import hmac
import json
import os
from backend.models import Meeting, Task
from backend.tests.conftest import register_and_login


def test_health_public(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "healthy"


def test_auth_required_for_protected_routes(client):
    assert client.get("/api/projects/").status_code == 401
    assert client.get("/api/meetings/").status_code == 401


def test_rbac_first_user_admin_second_user_member(client):
    admin, admin_headers = register_and_login(client, "admin@example.com", "Admin User")
    assert admin["role"] == "admin"

    member, member_headers = register_and_login(client, "member@example.com", "Member User")
    assert member["role"] == "member"

    # Member cannot create projects or list users
    assert client.post("/api/projects/", json={"name": "Nope"}, headers=member_headers).status_code == 403
    assert client.get("/api/auth/users", headers=member_headers).status_code == 403

    # Admin can create projects and promote member to reviewer
    proj_res = client.post("/api/projects/", json={"name": "Alpha"}, headers=admin_headers)
    assert proj_res.status_code == 201

    promote = client.patch(
        f"/api/auth/users/{member['id']}/role",
        json={"role": "reviewer"},
        headers=admin_headers,
    )
    assert promote.status_code == 200
    assert promote.json()["user"]["role"] == "reviewer"


def test_full_approval_dag_idempotency_and_pr_merge_flow(client, db_session):
    _, admin_headers = register_and_login(client, "owner@example.com", "Owner Admin")
    _, member_headers = register_and_login(client, "dev@example.com", "Dev Member")

    proj = client.post("/api/projects/", json={"name": "Integration Test"}, headers=admin_headers).json()
    pid = proj["id"]

    # Ensure GitHub & Jira run in mock mode for CI-safe testing
    client.put(
        f"/api/projects/{pid}/integrations/github",
        json={"mock_mode": True, "github_owner": "test-org", "github_repo": "test-repo"},
        headers=admin_headers,
    )
    client.put(
        f"/api/projects/{pid}/integrations/jira",
        json={"mock_mode": True, "jira_project_key": "INT"},
        headers=admin_headers,
    )

    meeting = Meeting(project_id=pid, title="Sprint Sync", transcript="A before B", summary="Summary")
    db_session.add(meeting)
    db_session.flush()

    task_a = Task(
        project_id=pid,
        meeting_id=meeting.id,
        title="Build backend API",
        description="Backend API for auth",
        assignee="Naitik",
        acceptance_criteria=["Returns JWT"],
        status="pending_review",
    )
    task_b = Task(
        project_id=pid,
        meeting_id=meeting.id,
        title="Build frontend UI",
        description="UI calling backend API",
        assignee="Ashish",
        acceptance_criteria=["Calls callback"],
        status="pending_review",
    )
    db_session.add_all([task_a, task_b])
    db_session.commit()
    db_session.refresh(task_a)
    db_session.refresh(task_b)

    # Member cannot approve tasks (403)
    assert (
        client.post(f"/api/tasks/{task_a.id}/approve", json={}, headers=member_headers).status_code == 403
    )

    # Unapproved execution blocked (409)
    assert (
        client.post(f"/api/tasks/{task_a.id}/execute", json={"provider": "jira"}, headers=admin_headers).status_code == 409
    )

    # Add DAG edge + verify cycle rejection
    assert (
        client.post(
            f"/api/tasks/{task_b.id}/dependencies",
            json={"depends_on_task_id": task_a.id},
            headers=admin_headers,
        ).status_code == 201
    )
    assert (
        client.post(
            f"/api/tasks/{task_a.id}/dependencies",
            json={"depends_on_task_id": task_b.id},
            headers=admin_headers,
        ).status_code == 400
    )

    # Approve clean tasks & execute ordered batch on GitHub mock
    approve_res = client.post(
        f"/api/meetings/{meeting.id}/approve-all",
        json={"include_flagged": False},
        headers=admin_headers,
    )
    assert approve_res.status_code == 200
    assert approve_res.json()["approved_count"] == 2

    batch1 = client.post(
        f"/api/projects/{pid}/execute-approved",
        json={"provider": "github"},
        headers=admin_headers,
    ).json()
    assert batch1["ordered_task_ids"] == [task_a.id, task_b.id]
    assert batch1["summary"]["created"] == 2

    # Idempotency on re-run
    batch2 = client.post(
        f"/api/projects/{pid}/execute-approved",
        json={"provider": "github"},
        headers=admin_headers,
    ).json()
    assert batch2["summary"]["created"] == 0
    assert batch2["summary"]["already_synced"] == 2

    # Simulate merged PR webhook -> auto-completes Task A
    gh_key_a = batch1["results"][0]["execution"]["external_issue_key"].lstrip("#")
    webhook_payload = {
        "action": "closed",
        "repository": {"owner": {"login": "test-org"}, "name": "test-repo"},
        "pull_request": {
            "number": 77,
            "title": f"feat: backend API (Closes #{gh_key_a})",
            "body": f"Closes #{gh_key_a}",
            "html_url": "https://github.com/test-org/test-repo/pull/77",
            "state": "closed",
            "merged_at": "2026-12-20T12:00:00Z",
            "draft": False,
            "head": {"ref": "feat/backend-api"},
            "user": {"login": "naitik"},
        },
    }
    raw = json.dumps(webhook_payload).encode("utf-8")
    secret = os.environ["GITHUB_WEBHOOK_SECRET"].encode("utf-8")
    sig = "sha256=" + hmac.new(secret, raw, hashlib.sha256).hexdigest()
    # Invalid signature rejected
    bad_wh = client.post(
        "/api/webhooks/github",
        content=raw,
        headers={"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": "sha256=invalid"},
    )
    assert bad_wh.status_code == 401

    good_wh = client.post(
        "/api/webhooks/github",
        content=raw,
        headers={"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": sig},
    )
    assert good_wh.status_code == 200
    assert task_a.id in good_wh.json()["tasks_marked_completed"]

    # Confirm Task A is now completed in API
    m_res = client.get(f"/api/meetings/{meeting.id}", headers=admin_headers).json()
    task_a_data = next(t for t in m_res["tasks"] if t["id"] == task_a.id)
    assert task_a_data["status"] == "completed"
    assert len(task_a_data["pull_requests"]) == 1
    assert task_a_data["pull_requests"][0]["state"] == "merged"
