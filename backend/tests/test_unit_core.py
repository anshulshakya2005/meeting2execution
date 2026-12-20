import hashlib
import hmac
import os

import pytest

from backend.services.ambiguity_service import analyze_task_ambiguity
from backend.services.auth_service import hash_password, verify_password
from backend.services.dependency_service import topological_sort_tasks
from backend.services.embedding_service import chunk_text, cosine_similarity
from backend.services.execution_service import make_idempotency_key
from backend.services.pr_lifecycle_service import (
    extract_linked_references,
    resolve_pr_state,
    verify_github_webhook_signature,
)
from backend.services.retry import (
    PermanentProviderError,
    RetryableProviderError,
    execute_with_retry,
)


def test_topological_sort_ordered():
    order, has_cycle, cycle_nodes = topological_sort_tasks(
        task_ids=[1, 2, 3],
        edges=[(2, 1), (3, 2)],  # 2 waits on 1, 3 waits on 2
    )
    assert not has_cycle
    assert cycle_nodes == []
    assert order == [1, 2, 3]


def test_topological_sort_detects_cycle():
    order, has_cycle, cycle_nodes = topological_sort_tasks(
        task_ids=[1, 2],
        edges=[(1, 2), (2, 1)],
    )
    assert has_cycle
    assert set(cycle_nodes) == {1, 2}


def test_ambiguity_flags_vague_unowned_task():
    res = analyze_task_ambiguity(
        title="Improve caching",
        description="Maybe look into it later",
        assignee=None,
        deadline=None,
        evidence="Someone should maybe look into caching soon.",
    )
    assert res["is_ambiguous"] is True
    assert len(res["ambiguity_reasons"]) >= 2
    assert len(res["clarifying_questions"]) >= 1


def test_ambiguity_clean_task():
    res = analyze_task_ambiguity(
        title="Implement Google OAuth callback endpoint",
        description="Verify the Google ID token, issue a 1-hour JWT, and persist the session in PostgreSQL.",
        assignee="Naitik",
        deadline="2026-12-30",
        evidence="Naitik will implement the Google OAuth callback endpoint by 2026-12-30.",
    )
    assert res["is_ambiguous"] is False


def test_chunk_text_overlap():
    text = " ".join([f"Sentence number {i} discusses project requirements." for i in range(40)])
    chunks = chunk_text(text, chunk_size=300, overlap=60)
    assert len(chunks) > 1
    assert all(len(c) > 0 for c in chunks)


def test_cosine_similarity_properties():
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == pytest.approx(0.0)


def test_idempotency_key_deterministic():
    k1 = make_idempotency_key(42, "github")
    k2 = make_idempotency_key(42, "github")
    k3 = make_idempotency_key(42, "jira")
    assert k1 == k2
    assert k1 != k3


def test_password_hashing_and_verification():
    hashed = hash_password("SuperSecret123!")
    assert hashed != "SuperSecret123!"
    assert verify_password("SuperSecret123!", hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_pr_reference_extraction_and_state():
    issues, tasks = extract_linked_references(
        title="feat: OAuth callback (Closes #12)",
        body="Implements m2e-task-55 and resolves #15",
        branch="feat/m2e-task-55-oauth",
    )
    assert issues == {12, 15}
    assert tasks == {55}

    state, merged_at = resolve_pr_state({"state": "closed", "merged_at": "2026-12-20T10:00:00Z"})
    assert state == "merged" and merged_at is not None

    state2, _ = resolve_pr_state({"state": "open", "merged_at": None})
    assert state2 == "open"


def test_github_webhook_signature_verification():
    body = b'{"action":"opened"}'
    secret = os.environ["GITHUB_WEBHOOK_SECRET"].encode("utf-8")
    valid_sig = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    assert verify_github_webhook_signature(body, valid_sig) is True
    assert verify_github_webhook_signature(body, "sha256=bad") is False
    assert verify_github_webhook_signature(body, None) is False


@pytest.mark.asyncio
async def test_retry_backoff_transient_vs_permanent():
    calls = {"count": 0}

    async def flaky():
        calls["count"] += 1
        if calls["count"] < 3:
            raise RetryableProviderError("rate limited", http_status=429, retry_after=0.0)
        return "done"

    res = await execute_with_retry(flaky, max_attempts=3, base_delay=0.0)
    assert res.value == "done" and res.attempts == 3

    perm_calls = {"count": 0}

    async def bad_auth():
        perm_calls["count"] += 1
        raise PermanentProviderError("unauthorized", http_status=401)

    with pytest.raises(PermanentProviderError):
        await execute_with_retry(bad_auth, max_attempts=3, base_delay=0.0)
    assert perm_calls["count"] == 1
