from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Decision, Meeting, Project, PullRequest, Task, TaskExecution, User
from backend.schemas import ApproveAllRequest, BatchExecuteRequest
from backend.services.ambiguity_service import analyze_task_ambiguity
from backend.services.auth_service import get_current_user, require_roles
from backend.services.context_service import retrieve_project_context
from backend.services.dependency_service import (
    get_task_dependency_info,
    resolve_extracted_dependencies,
)
from backend.services.duplicate_service import detect_duplicate_for_task
from backend.services.embedding_service import embed_texts
from backend.services.execution_service import (
    ExecutionConflictError,
    execute_approved_batch,
    serialize_execution,
)
from backend.services.llm_service import analyze_transcript
from backend.services.memory_service import (
    get_or_create_default_project,
    index_decisions,
    index_meeting_chunks,
    task_embedding_text,
)
from backend.services.pr_lifecycle_service import serialize_pr
from backend.services.vector_store import (
    get_vector_backend_info,
    sync_embedding_column,
)

router = APIRouter(
    prefix="/api/meetings",
    tags=["Meetings"]
)

# Allowed transcript file extensions
ALLOWED_EXTENSIONS = {".txt", ".md"}

# Maximum file size: 5 MB
MAX_FILE_SIZE = 5 * 1024 * 1024


def serialize_task(
    task: Task,
    duplicate_of_title: Optional[str] = None,
    db: Optional[Session] = None,
) -> dict:
    data = {
        "id": task.id,
        "project_id": task.project_id,
        "meeting_id": task.meeting_id,
        "title": task.title,
        "description": task.description,
        "assignee": task.assignee,
        "deadline": task.deadline,
        "evidence": task.evidence,
        "confidence": task.confidence,
        "acceptance_criteria": task.acceptance_criteria or [],
        "acceptance_criteria_context": task.acceptance_criteria_context,
        "status": task.status,
        "is_possible_duplicate": bool(task.is_possible_duplicate),
        "duplicate_of_task_id": task.duplicate_of_task_id,
        "duplicate_of_title": duplicate_of_title,
        "duplicate_similarity": task.duplicate_similarity,
        "duplicate_reason": task.duplicate_reason,
        "is_ambiguous": bool(task.is_ambiguous),
        "ambiguity_reasons": task.ambiguity_reasons or [],
        "clarifying_questions": task.clarifying_questions or [],
        "related_decision_ids": task.related_decision_ids or [],
        "approved_by": task.approved_by,
        "approved_at": task.approved_at.isoformat() if task.approved_at else None,
        "rejected_by": task.rejected_by,
        "rejected_at": task.rejected_at.isoformat() if task.rejected_at else None,
        "rejection_reason": task.rejection_reason,
    }
    if db is not None:
        dep_info = get_task_dependency_info(db, task.id)
        executions = (
            db.query(TaskExecution)
            .filter(TaskExecution.task_id == task.id)
            .order_by(TaskExecution.updated_at.desc())
            .all()
        )
        data["blocked_by"] = dep_info["blocked_by"]
        data["blocks"] = dep_info["blocks"]
        data["executions"] = [serialize_execution(ex, task.title) for ex in executions]
        prs = (
            db.query(PullRequest)
            .filter(PullRequest.task_id == task.id)
            .order_by(PullRequest.last_synced_at.desc())
            .all()
        )
        data["pull_requests"] = [serialize_pr(pr, task.title) for pr in prs]
    return data


def _load_duplicate_titles(db: Session, tasks: list[Task]) -> dict[int, str]:
    dup_ids = {t.duplicate_of_task_id for t in tasks if t.duplicate_of_task_id}
    if not dup_ids:
        return {}
    rows = db.query(Task.id, Task.title).filter(Task.id.in_(dup_ids)).all()
    return {row[0]: row[1] for row in rows}


@router.post("/upload")
async def upload_meeting(
    file: UploadFile = File(...),
    project_id: Optional[int] = Form(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # 1. Check file extension
    file_extension = Path(file.filename or "").suffix.lower()

    if file_extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only .txt and .md files are allowed"
        )

    # 2. Resolve project (default project if omitted)
    if project_id is not None:
        project = db.query(Project).filter(Project.id == project_id).first()
        if not project:
            raise HTTPException(
                status_code=404,
                detail="Project not found"
            )
    else:
        project = get_or_create_default_project(db)

    # 3. Read file content, allowing at most 5 MB
    content = await file.read(MAX_FILE_SIZE + 1)

    # 4. Validate file size
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="File size exceeds the 5 MB limit"
        )

    # 5. Decode transcript content
    try:
        transcript = content.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail="File must contain valid UTF-8 text"
        )

    # 6. Check if transcript is empty
    transcript = transcript.strip()

    if not transcript:
        raise HTTPException(
            status_code=400,
            detail="Transcript file cannot be empty"
        )

    # 7. Extract title from filename
    title = Path(file.filename or "Untitled Meeting").stem

    # 8. Create Meeting record linked to project
    new_meeting = Meeting(
        project_id=project.id,
        title=title,
        transcript=transcript,
        summary=None
    )

    try:
        db.add(new_meeting)
        db.commit()
        db.refresh(new_meeting)

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to save meeting to database"
        )

    return {
        "meeting_id": new_meeting.id,
        "project_id": project.id,
        "project_name": project.name,
        "title": new_meeting.title,
        "status": "uploaded"
    }


@router.post("/{meeting_id}/analyze")
async def analyze_meeting(
    meeting_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # 1. Find meeting
    meeting = db.query(Meeting).filter(Meeting.id == meeting_id).first()
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")

    # Ensure meeting belongs to a project for project-level intelligence
    if meeting.project_id is None:
        default_project = get_or_create_default_project(db)
        meeting.project_id = default_project.id
        db.commit()
        db.refresh(meeting)

    # 2. Retrieve project context (historical decisions, related tasks, prior excerpts)
    project_context = retrieve_project_context(
        db=db,
        project_id=meeting.project_id,
        query_text=meeting.transcript,
        exclude_meeting_id=meeting.id,
    )
    allowed_decision_ids = {
        int(d["source_id"]) for d in project_context["decisions"]
    }

    # 3. Call LLM with project context
    try:
        analysis = await analyze_transcript(
            transcript=meeting.transcript,
            project_context=project_context["formatted_prompt_context"] or None,
        )
    except Exception as e:
        print("AI ANALYSIS ERROR:", repr(e))
        msg = str(e)
        if "rate_limit_exceeded" in msg or "413" in msg or "429" in msg:
            raise HTTPException(
                status_code=429,
                detail="AI token limit reached for this transcript. Please retry in a few seconds."
            )
        raise HTTPException(
            status_code=502,
            detail="Failed to analyze meeting using AI"
        )

    # 4. Pre-compute task embeddings for duplicate detection & semantic search
    task_texts = [
        task_embedding_text(item.title, item.description)
        for item in analysis.action_items
    ]
    task_embeddings = embed_texts(task_texts) if task_texts else []

    # Run duplicate detection BEFORE replacing current meeting tasks
    # (and exclude this meeting's prior tasks so re-analyzing doesn't flag itself)
    duplicate_results: list[dict] = []
    for item, emb in zip(analysis.action_items, task_embeddings):
        dup = await detect_duplicate_for_task(
            db=db,
            project_id=meeting.project_id,
            title=item.title,
            description=item.description,
            embedding=emb,
            exclude_meeting_id=meeting.id,
            verify_borderline_with_llm=True,
        )
        duplicate_results.append(dup)

    # 5. Save everything in a transaction
    duplicates_found = 0
    ambiguous_found = 0

    try:
        meeting.summary = analysis.summary

        # Clear previous analysis for this meeting (idempotent re-analysis)
        db.query(Decision).filter(
            Decision.meeting_id == meeting.id
        ).delete(synchronize_session=False)

        db.query(Task).filter(
            Task.meeting_id == meeting.id
        ).delete(synchronize_session=False)

        # Save decisions + embeddings
        new_decisions: list[Decision] = []
        for item in analysis.decisions:
            decision = Decision(
                project_id=meeting.project_id,
                meeting_id=meeting.id,
                decision_text=item.decision_text,
                evidence=item.evidence,
                confidence=item.confidence,
            )
            db.add(decision)
            new_decisions.append(decision)

        db.flush()
        index_decisions(db, new_decisions)

        # Save tasks with acceptance criteria, duplicate flags, ambiguity checks, & embeddings
        new_tasks: list[tuple[Task, list[float]]] = []
        for item, emb, dup in zip(analysis.action_items, task_embeddings, duplicate_results):
            deadline_date = None
            if item.deadline:
                try:
                    deadline_date = date.fromisoformat(item.deadline)
                except ValueError:
                    deadline_date = None

            ambiguity = analyze_task_ambiguity(
                title=item.title,
                description=item.description,
                assignee=item.assignee,
                deadline=item.deadline,
                evidence=item.evidence,
                llm_is_ambiguous=item.is_ambiguous,
                llm_reasons=item.ambiguity_reasons,
                llm_questions=item.clarifying_questions,
            )

            # Keep only real historical decision IDs that were supplied in context
            valid_decision_ids = [
                int(did)
                for did in (item.related_decision_ids or [])
                if int(did) in allowed_decision_ids
            ]

            if dup["is_possible_duplicate"]:
                duplicates_found += 1
            if ambiguity["is_ambiguous"]:
                ambiguous_found += 1

            new_task = Task(
                project_id=meeting.project_id,
                meeting_id=meeting.id,
                title=item.title,
                description=item.description,
                assignee=item.assignee,
                deadline=deadline_date,
                evidence=item.evidence,
                confidence=item.confidence,
                acceptance_criteria=item.acceptance_criteria or [],
                acceptance_criteria_context=item.acceptance_criteria_context,
                embedding_json=emb,
                is_possible_duplicate=dup["is_possible_duplicate"],
                duplicate_of_task_id=dup["duplicate_of_task_id"],
                duplicate_similarity=dup["duplicate_similarity"],
                duplicate_reason=dup["duplicate_reason"],
                is_ambiguous=ambiguity["is_ambiguous"],
                ambiguity_reasons=ambiguity["ambiguity_reasons"],
                clarifying_questions=ambiguity["clarifying_questions"],
                related_decision_ids=valid_decision_ids,
                status="pending_review",
            )
            db.add(new_task)
            new_tasks.append((new_task, emb))

        db.flush()
        for task_row, emb in new_tasks:
            sync_embedding_column(db, "tasks", task_row.id, emb)

        # Week 3: resolve LLM-extracted task dependencies into DAG edges
        deps_created = resolve_extracted_dependencies(
            db=db,
            meeting_tasks_with_refs=[
                (task_row, item.depends_on_titles or [])
                for (task_row, _), item in zip(new_tasks, analysis.action_items)
            ],
            project_id=meeting.project_id,
        )

        # Index transcript chunks into project memory
        chunks_indexed = index_meeting_chunks(db, meeting)

        db.commit()

    except Exception as e:
        db.rollback()
        print("SAVE ANALYSIS ERROR:", repr(e))
        raise HTTPException(
            status_code=500,
            detail="Failed to save meeting analysis"
        )

    return {
        "meeting_id": meeting.id,
        "project_id": meeting.project_id,
        "status": "analysis_completed",
        "intelligence_summary": {
            "vector_backend": get_vector_backend_info(db),
            "chunks_indexed": chunks_indexed,
            "historical_decisions_retrieved": len(project_context["decisions"]),
            "related_tasks_retrieved": len(project_context["tasks"]),
            "duplicates_found": duplicates_found,
            "ambiguous_tasks_found": ambiguous_found,
            "dependencies_created": deps_created,
        },
        "historical_decisions_used": project_context["decisions"],
        "analysis": analysis.model_dump(mode="json")
    }


@router.get("/")
def get_all_meetings(
    project_id: Optional[int] = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(Meeting).order_by(Meeting.created_at.desc())
    if project_id is not None:
        query = query.filter(Meeting.project_id == project_id)
    meetings = query.all()

    return [
        {
            "id": meeting.id,
            "project_id": meeting.project_id,
            "project_name": meeting.project.name if meeting.project else None,
            "title": meeting.title,
            "transcript": meeting.transcript,
            "summary": meeting.summary,
            "created_at": meeting.created_at,
            "tasks": [
                {
                    "id": task.id,
                    "title": task.title,
                    "status": task.status,
                    "is_possible_duplicate": bool(task.is_possible_duplicate),
                    "is_ambiguous": bool(task.is_ambiguous),
                }
                for task in meeting.tasks
            ],
            "decisions": [
                {
                    "id": decision.id,
                    "decision_text": decision.decision_text
                }
                for decision in meeting.decisions
            ]
        }
        for meeting in meetings
    ]


@router.get("/{meeting_id}")
def get_meeting(
    meeting_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    meeting = db.query(Meeting).filter(Meeting.id == meeting_id).first()
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")

    dup_titles = _load_duplicate_titles(db, meeting.tasks)

    # Load historical decision records referenced by any task in this meeting
    ref_ids = {
        int(did)
        for task in meeting.tasks
        for did in (task.related_decision_ids or [])
    }
    referenced_decisions = []
    if ref_ids:
        rows = (
            db.query(Decision, Meeting.title)
            .join(Meeting, Meeting.id == Decision.meeting_id)
            .filter(Decision.id.in_(ref_ids))
            .all()
        )
        referenced_decisions = [
            {
                "id": d.id,
                "meeting_id": d.meeting_id,
                "meeting_title": m_title,
                "decision_text": d.decision_text,
                "evidence": d.evidence,
            }
            for d, m_title in rows
        ]

    return {
        "id": meeting.id,
        "project_id": meeting.project_id,
        "project_name": meeting.project.name if meeting.project else None,
        "title": meeting.title,
        "transcript": meeting.transcript,
        "summary": meeting.summary,
        "created_at": meeting.created_at,
        "tasks": [
            serialize_task(task, dup_titles.get(task.duplicate_of_task_id), db=db)
            for task in meeting.tasks
        ],
        "decisions": [
            {
                "id": decision.id,
                "meeting_id": decision.meeting_id,
                "decision_text": decision.decision_text,
                "evidence": decision.evidence,
                "confidence": decision.confidence,
            }
            for decision in meeting.decisions
        ],
        "referenced_historical_decisions": referenced_decisions,
    }


@router.get("/{meeting_id}/tasks")
def get_meeting_tasks(
    meeting_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    meeting = db.query(Meeting).filter(Meeting.id == meeting_id).first()
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")

    dup_titles = _load_duplicate_titles(db, meeting.tasks)
    return [
        serialize_task(task, dup_titles.get(task.duplicate_of_task_id), db=db)
        for task in meeting.tasks
    ]


@router.post("/{meeting_id}/approve-all")
def approve_all_meeting_tasks(
    meeting_id: int,
    payload: ApproveAllRequest,
    user: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    meeting = db.query(Meeting).filter(Meeting.id == meeting_id).first()
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")

    now = datetime.now(timezone.utc)
    approved_ids: list[int] = []
    skipped: list[dict] = []
    actor = user.full_name or user.email

    for task in meeting.tasks:
        if task.status != "pending_review":
            continue
        if not payload.include_flagged and (task.is_possible_duplicate or task.is_ambiguous):
            reasons = []
            if task.is_possible_duplicate:
                reasons.append("possible duplicate")
            if task.is_ambiguous:
                reasons.append("needs clarification")
            skipped.append({"task_id": task.id, "title": task.title, "reasons": reasons})
            continue
        task.status = "approved"
        task.approved_by = actor
        task.approved_at = now
        task.rejected_by = None
        task.rejected_at = None
        task.rejection_reason = None
        approved_ids.append(task.id)

    db.commit()
    return {
        "meeting_id": meeting.id,
        "approved_count": len(approved_ids),
        "approved_task_ids": approved_ids,
        "skipped_flagged_tasks": skipped,
    }


@router.post("/{meeting_id}/execute-approved")
async def execute_meeting_approved(
    meeting_id: int,
    payload: BatchExecuteRequest,
    user: User = Depends(require_roles("admin", "reviewer")),
    db: Session = Depends(get_db),
):
    if payload.force and user.role != "admin":
        raise HTTPException(status_code=403, detail="Only admins can force-execute flagged tasks.")
    meeting = db.query(Meeting).filter(Meeting.id == meeting_id).first()
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")

    try:
        return await execute_approved_batch(
            db=db,
            tasks=list(meeting.tasks),
            provider=payload.provider,
            force=payload.force,
        )
    except ExecutionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
