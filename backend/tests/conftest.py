import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


# SQLite only auto-increments INTEGER PRIMARY KEY (not BIGINT)
@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(element, compiler, **kw):
    return "INTEGER"

# Ensure repository root is importable
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Safe test defaults so CI runs without external secrets
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("GROQ_API_KEY", "test-key-not-used-in-unit-tests")
os.environ.setdefault("JWT_SECRET_KEY", "unit-test-jwt-secret-key-at-least-32-chars")
os.environ.setdefault("GITHUB_WEBHOOK_SECRET", "unit-test-webhook-secret")
os.environ.setdefault("JIRA_MOCK_MODE", "true")
os.environ.setdefault("GITHUB_MOCK_MODE", "true")

from backend.database import Base, get_db  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models import (  # noqa: E402, F401
    Decision,
    Meeting,
    MeetingChunk,
    Project,
    ProjectIntegration,
    PullRequest,
    Task,
    TaskDependency,
    TaskExecution,
    User,
)


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session):
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def register_and_login(client: TestClient, email: str, full_name: str, password: str = "StrongPass123!"):
    res = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": full_name, "password": password},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return data["user"], headers
