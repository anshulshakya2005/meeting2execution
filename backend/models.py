
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import relationship
from backend.database import Base


# ==========================================
# Project Model (Week 2: Project-level Memory)
# ==========================================
class Project(Base):
    __tablename__ = "projects"

    id = Column(BigInteger, Identity(), primary_key=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )

    # Relationships
    meetings = relationship(
        "Meeting",
        back_populates="project",
    )

    decisions = relationship(
        "Decision",
        back_populates="project",
    )

    tasks = relationship(
        "Task",
        back_populates="project",
    )

    chunks = relationship(
        "MeetingChunk",
        back_populates="project",
        cascade="all, delete-orphan"
    )


# ==========================================
# Meeting Model
# ==========================================
class Meeting(Base):
    __tablename__ = "meetings"

    id = Column(BigInteger, Identity(), primary_key=True)
    project_id = Column(
        BigInteger,
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )
    title = Column(String(255), nullable=False)
    transcript = Column(Text, nullable=False)
    summary = Column(Text, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    # Relationships
    project = relationship(
        "Project",
        back_populates="meetings"
    )

    decisions = relationship(
        "Decision",
        back_populates="meeting",
        cascade="all, delete-orphan"
    )

    tasks = relationship(
        "Task",
        back_populates="meeting",
        cascade="all, delete-orphan"
    )

    chunks = relationship(
        "MeetingChunk",
        back_populates="meeting",
        cascade="all, delete-orphan"
    )


# ==========================================
# MeetingChunk Model (Semantic Memory)
# ==========================================
class MeetingChunk(Base):
    __tablename__ = "meeting_chunks"

    id = Column(BigInteger, Identity(), primary_key=True)

    project_id = Column(
        BigInteger,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    meeting_id = Column(
        BigInteger,
        ForeignKey("meetings.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)

    # Always persisted so dual-mode vector search works with or without
    # the native pgvector extension installed in PostgreSQL.
    # When pgvector IS installed, vector_store.py also syncs an
    # `embedding vector(384)` column with an HNSW cosine index.
    embedding_json = Column(JSON, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    project = relationship("Project", back_populates="chunks")
    meeting = relationship("Meeting", back_populates="chunks")


# ==========================================
# Decision Model
# ==========================================
class Decision(Base):
    __tablename__ = "decisions"

    id = Column(BigInteger, Identity(), primary_key=True)

    project_id = Column(
        BigInteger,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True
    )

    meeting_id = Column(
        BigInteger,
        ForeignKey("meetings.id", ondelete="CASCADE"),
        nullable=False
    )

    decision_text = Column(Text, nullable=False)
    evidence = Column(Text, nullable=True)
    confidence = Column(Float, nullable=True)
    embedding_json = Column(JSON, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    # Relationships
    project = relationship("Project", back_populates="decisions")
    meeting = relationship(
        "Meeting",
        back_populates="decisions"
    )


# ==========================================
# Task Model
# ==========================================
class Task(Base):
    __tablename__ = "tasks"

    id = Column(BigInteger, Identity(), primary_key=True)

    project_id = Column(
        BigInteger,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True
    )

    meeting_id = Column(
        BigInteger,
        ForeignKey("meetings.id", ondelete="CASCADE"),
        nullable=False
    )

    acceptance_criteria = Column(
        JSON,
        nullable=False,
        default=list
    )

    acceptance_criteria_context = Column(Text, nullable=True)

    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    assignee = Column(String(255), nullable=True)
    deadline = Column(Date, nullable=True)
    evidence = Column(Text, nullable=True)
    confidence = Column(Float, nullable=True)

    # Vector embedding (fallback JSON + synced to native pgvector when available)
    embedding_json = Column(JSON, nullable=True)

    # Duplicate detection fields
    is_possible_duplicate = Column(
        Boolean,
        nullable=False,
        server_default="false",
        default=False
    )
    duplicate_of_task_id = Column(
        BigInteger,
        ForeignKey("tasks.id", ondelete="SET NULL"),
        nullable=True
    )
    duplicate_similarity = Column(Float, nullable=True)
    duplicate_reason = Column(Text, nullable=True)

    # Ambiguity detection fields
    is_ambiguous = Column(
        Boolean,
        nullable=False,
        server_default="false",
        default=False
    )
    ambiguity_reasons = Column(
        JSON,
        nullable=False,
        default=list
    )
    clarifying_questions = Column(
        JSON,
        nullable=False,
        default=list
    )

    # Historical decision references
    related_decision_ids = Column(
        JSON,
        nullable=False,
        default=list
    )

    # Week 3: Human approval audit trail
    approved_by = Column(String(255), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    rejected_by = Column(String(255), nullable=True)
    rejected_at = Column(DateTime(timezone=True), nullable=True)
    rejection_reason = Column(Text, nullable=True)

    status = Column(
        String(30),
        nullable=False,
        server_default="pending_review"
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )

    # Restrict allowed task statuses
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_review', 'approved', 'rejected', 'completed')",
            name="chk_tasks_status"
        ),
    )

    # Relationships
    project = relationship("Project", back_populates="tasks")
    meeting = relationship(
        "Meeting",
        back_populates="tasks"
    )
    duplicate_of = relationship(
        "Task",
        remote_side=[id],
        uselist=False
    )
    executions = relationship(
        "TaskExecution",
        back_populates="task",
        cascade="all, delete-orphan"
    )
    pull_requests = relationship(
        "PullRequest",
        back_populates="task",
        cascade="all, delete-orphan"
    )


# ==========================================
# Week 3: Project Integration Settings
# ==========================================
class ProjectIntegration(Base):
    __tablename__ = "project_integrations"

    id = Column(BigInteger, Identity(), primary_key=True)
    project_id = Column(
        BigInteger,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider = Column(String(30), nullable=False)  # 'github' | 'jira'
    enabled = Column(Boolean, nullable=False, server_default="true", default=True)
    mock_mode = Column(Boolean, nullable=False, server_default="false", default=False)

    # GitHub fields
    github_owner = Column(String(255), nullable=True)
    github_repo = Column(String(255), nullable=True)
    github_labels = Column(JSON, nullable=False, default=list)

    # Jira fields
    jira_base_url = Column(String(500), nullable=True)
    jira_project_key = Column(String(50), nullable=True)
    jira_issue_type = Column(String(100), nullable=True, server_default="Task")
    jira_labels = Column(JSON, nullable=False, default=list)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint("project_id", "provider", name="uq_project_integration_provider"),
        CheckConstraint("provider IN ('github', 'jira')", name="chk_integration_provider"),
    )


# ==========================================
# Week 3: Task Dependency Graph (DAG)
# ==========================================
class TaskDependency(Base):
    __tablename__ = "task_dependencies"

    id = Column(BigInteger, Identity(), primary_key=True)
    task_id = Column(
        BigInteger,
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    depends_on_task_id = Column(
        BigInteger,
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    reason = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("task_id", "depends_on_task_id", name="uq_task_dependency_edge"),
        CheckConstraint("task_id != depends_on_task_id", name="chk_no_self_dependency"),
    )


# ==========================================
# Week 3: Task Execution & Idempotency Log
# ==========================================
class TaskExecution(Base):
    __tablename__ = "task_executions"

    id = Column(BigInteger, Identity(), primary_key=True)
    task_id = Column(
        BigInteger,
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id = Column(
        BigInteger,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    provider = Column(String(30), nullable=False)  # 'github' | 'jira'
    idempotency_key = Column(String(128), nullable=False, unique=True, index=True)
    status = Column(
        String(30),
        nullable=False,
        server_default="pending",
    )  # pending | in_progress | succeeded | failed
    is_mock = Column(Boolean, nullable=False, server_default="false", default=False)

    attempt_count = Column(Integer, nullable=False, server_default="0", default=0)
    max_attempts = Column(Integer, nullable=False, server_default="3", default=3)
    http_status = Column(Integer, nullable=True)
    last_error = Column(Text, nullable=True)
    next_retry_at = Column(DateTime(timezone=True), nullable=True)

    external_issue_id = Column(String(128), nullable=True)
    external_issue_key = Column(String(128), nullable=True)
    external_issue_url = Column(String(1000), nullable=True)
    request_payload = Column(JSON, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint("provider IN ('github', 'jira')", name="chk_execution_provider"),
        CheckConstraint(
            "status IN ('pending', 'in_progress', 'succeeded', 'failed')",
            name="chk_execution_status",
        ),
    )

    task = relationship("Task", back_populates="executions")


# ==========================================
# Week 4: Users & RBAC Authentication
# ==========================================
class User(Base):
    __tablename__ = "users"

    id = Column(BigInteger, Identity(), primary_key=True)
    email = Column(String(255), nullable=False, unique=True, index=True)
    full_name = Column(String(255), nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(30), nullable=False, server_default="member", default="member")
    is_active = Column(Boolean, nullable=False, server_default="true", default=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "role IN ('admin', 'reviewer', 'member')",
            name="chk_users_role"
        ),
    )


# ==========================================
# Week 4: Pull Request Lifecycle Tracking
# ==========================================
class PullRequest(Base):
    __tablename__ = "pull_requests"

    id = Column(BigInteger, Identity(), primary_key=True)
    task_id = Column(
        BigInteger,
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id = Column(
        BigInteger,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    provider = Column(String(30), nullable=False, server_default="github", default="github")
    pr_number = Column(Integer, nullable=False)
    title = Column(String(500), nullable=False)
    url = Column(String(1000), nullable=False)
    branch = Column(String(255), nullable=True)
    author = Column(String(255), nullable=True)
    state = Column(String(30), nullable=False, server_default="open", default="open")  # open | merged | closed
    is_draft = Column(Boolean, nullable=False, server_default="false", default=False)
    linked_issue_number = Column(Integer, nullable=True)
    is_mock = Column(Boolean, nullable=False, server_default="false", default=False)
    merged_at = Column(DateTime(timezone=True), nullable=True)
    last_synced_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("project_id", "provider", "pr_number", "task_id", name="uq_pr_task_link"),
        CheckConstraint("state IN ('open', 'merged', 'closed')", name="chk_pr_state"),
    )

    task = relationship("Task", back_populates="pull_requests")
