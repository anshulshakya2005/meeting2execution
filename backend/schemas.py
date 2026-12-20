
from typing import Literal, Optional

from pydantic import BaseModel, Field


# ==========================================
# Action Item Schema
# ==========================================

class ActionItem(BaseModel):
    title: str = Field(
        description="Short name of the task"
    )

    description: str = Field(
        description="Detailed explanation of what needs to be done"
    )

    assignee: Optional[str] = Field(
        default=None,
        description="Person responsible for completing the task"
    )

    deadline: Optional[str] = Field(
        default=None,
        description="Task deadline in YYYY-MM-DD format, if mentioned"
    )

    acceptance_criteria: list[str] = Field(
        default_factory=list,
        description="Testable conditions grounded in transcript and project context"
    )

    acceptance_criteria_context: Optional[str] = Field(
        default=None,
        description="Brief note summarizing which project decisions or context shaped the criteria"
    )

    evidence: str = Field(
        description="Original statement from the meeting transcript supporting this task"
    )

    evidence_start_seconds: Optional[int] = Field(
        default=None,
        description="Start timestamp of the evidence in seconds, if available"
    )

    evidence_end_seconds: Optional[int] = Field(
        default=None,
        description="End timestamp of the evidence in seconds, if available"
    )

    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="AI confidence score between 0 and 1"
    )

    is_ambiguous: bool = Field(
        default=False,
        description="True if task lacks clear owner, deadline, scope, or conflicts with prior decisions"
    )

    ambiguity_reasons: list[str] = Field(
        default_factory=list,
        description="Specific reasons why the task is ambiguous"
    )

    clarifying_questions: list[str] = Field(
        default_factory=list,
        description="Concrete questions to ask the team to resolve ambiguity"
    )

    related_decision_ids: list[int] = Field(
        default_factory=list,
        description="IDs of historical project decisions relevant to this task"
    )

    depends_on_titles: list[str] = Field(
        default_factory=list,
        description="Short titles of prerequisite tasks that must happen before this task"
    )


# ==========================================
# Decision Schema
# ==========================================

class Decision(BaseModel):
    decision_text: str = Field(
        description="Important decision made during the meeting"
    )

    evidence: str = Field(
        description="Original transcript statement supporting the decision"
    )

    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="AI confidence score between 0 and 1"
    )


# ==========================================
# Open Question Schema
# ==========================================

class OpenQuestion(BaseModel):
    question: str = Field(
        description="Question that remains unresolved after the meeting"
    )

    context: Optional[str] = Field(
        default=None,
        description="Additional context explaining why the question is unresolved"
    )

    evidence: Optional[str] = Field(
        default=None,
        description="Transcript statement showing that the question is unresolved"
    )

    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="AI confidence score between 0 and 1"
    )


# ==========================================
# Complete Meeting Analysis Schema
# ==========================================

class MeetingAnalysis(BaseModel):
    summary: str = Field(
        description="Concise summary of the entire meeting"
    )

    action_items: list[ActionItem] = Field(
        default_factory=list,
        description="All tasks identified during the meeting"
    )

    decisions: list[Decision] = Field(
        default_factory=list,
        description="All important decisions made during the meeting"
    )

    open_questions: list[OpenQuestion] = Field(
        default_factory=list,
        description="Questions and issues that remain unresolved"
    )


# ==========================================
# Week 2: Project & Intelligence Schemas
# ==========================================

class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: Optional[str] = None


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=8, ge=1, le=50)
    source_types: Optional[list[Literal["transcript", "decision", "task"]]] = None


class GeneratedAcceptanceCriteria(BaseModel):
    acceptance_criteria: list[str] = Field(default_factory=list)
    context_summary: Optional[str] = None


class DuplicateVerification(BaseModel):
    is_duplicate: bool = False
    reason: str = ""


# ==========================================
# Week 3: Integrations, Approval & Execution
# ==========================================

class IntegrationUpdate(BaseModel):
    enabled: Optional[bool] = None
    mock_mode: Optional[bool] = None
    github_owner: Optional[str] = None
    github_repo: Optional[str] = None
    github_labels: Optional[list[str]] = None
    jira_base_url: Optional[str] = None
    jira_project_key: Optional[str] = None
    jira_issue_type: Optional[str] = None
    jira_labels: Optional[list[str]] = None


class DependencyCreate(BaseModel):
    depends_on_task_id: int
    reason: Optional[str] = None


class ApprovalRequest(BaseModel):
    approved_by: str = Field(default="reviewer", min_length=1, max_length=255)


class RejectRequest(BaseModel):
    rejected_by: str = Field(default="reviewer", min_length=1, max_length=255)
    reason: Optional[str] = None


class ApproveAllRequest(BaseModel):
    approved_by: str = Field(default="reviewer", min_length=1, max_length=255)
    include_flagged: bool = False


class ExecuteTaskRequest(BaseModel):
    provider: Literal["github", "jira"]
    force: bool = False
    idempotency_key: Optional[str] = None


class BatchExecuteRequest(BaseModel):
    provider: Literal["github", "jira"]
    force: bool = False


# ==========================================
# Week 4: Auth & PR Lifecycle Schemas
# ==========================================

class UserRegister(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    email: str
    password: str


class RoleUpdate(BaseModel):
    role: Literal["admin", "reviewer", "member"]
