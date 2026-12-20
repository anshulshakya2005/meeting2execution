from typing import Optional

from sqlalchemy.orm import Session

from backend.models import Decision, Meeting, MeetingChunk, Project, Task
from backend.services.embedding_service import chunk_text, embed_text, embed_texts
from backend.services.vector_store import get_vector_backend_info, sync_embedding_column

DEFAULT_PROJECT_NAME = "Default Project"
DEFAULT_PROJECT_DESCRIPTION = (
    "Default workspace project holding meetings without an explicit project assignment."
)


def get_or_create_default_project(db: Session) -> Project:
    project = (
        db.query(Project)
        .filter(Project.name == DEFAULT_PROJECT_NAME)
        .order_by(Project.id.asc())
        .first()
    )
    if project:
        return project

    project = Project(
        name=DEFAULT_PROJECT_NAME,
        description=DEFAULT_PROJECT_DESCRIPTION,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def task_embedding_text(title: str, description: Optional[str]) -> str:
    return f"{title}\n{description or ''}".strip()


def index_meeting_chunks(db: Session, meeting: Meeting) -> int:
    """Chunk and embed a meeting transcript into project-scoped MeetingChunk rows."""
    if not meeting.project_id:
        return 0

    db.query(MeetingChunk).filter(
        MeetingChunk.meeting_id == meeting.id
    ).delete(synchronize_session=False)

    chunks = chunk_text(meeting.transcript, chunk_size=600, overlap=100)
    if not chunks:
        return 0

    vectors = embed_texts(chunks)
    created_chunks: list[tuple[MeetingChunk, list[float]]] = []

    for idx, (content, vec) in enumerate(zip(chunks, vectors)):
        chunk = MeetingChunk(
            project_id=meeting.project_id,
            meeting_id=meeting.id,
            chunk_index=idx,
            content=content,
            embedding_json=vec,
        )
        db.add(chunk)
        created_chunks.append((chunk, vec))

    db.flush()
    for chunk, vec in created_chunks:
        sync_embedding_column(db, "meeting_chunks", chunk.id, vec)

    return len(created_chunks)


def index_decisions(db: Session, decisions: list[Decision]) -> int:
    if not decisions:
        return 0

    texts = [
        f"{d.decision_text}\n{d.evidence or ''}".strip()
        for d in decisions
    ]
    vectors = embed_texts(texts)
    for decision, vec in zip(decisions, vectors):
        decision.embedding_json = vec
        sync_embedding_column(db, "decisions", decision.id, vec)

    return len(decisions)


def index_task_embedding(db: Session, task: Task, embedding: Optional[list[float]] = None) -> list[float]:
    vec = embedding if embedding is not None else embed_text(task_embedding_text(task.title, task.description))
    task.embedding_json = vec
    db.flush()
    sync_embedding_column(db, "tasks", task.id, vec)
    return vec


def reindex_project_memory(db: Session, project_id: int) -> dict:
    """Re-embed all meetings, decisions, and tasks belonging to a project."""
    meetings = db.query(Meeting).filter(Meeting.project_id == project_id).all()
    total_chunks = 0
    total_decisions = 0
    total_tasks = 0

    for meeting in meetings:
        total_chunks += index_meeting_chunks(db, meeting)

        decisions = db.query(Decision).filter(Decision.meeting_id == meeting.id).all()
        for d in decisions:
            d.project_id = project_id
        total_decisions += index_decisions(db, decisions)

        tasks = db.query(Task).filter(Task.meeting_id == meeting.id).all()
        if tasks:
            texts = [task_embedding_text(t.title, t.description) for t in tasks]
            vectors = embed_texts(texts)
            for t, vec in zip(tasks, vectors):
                t.project_id = project_id
                t.embedding_json = vec
                sync_embedding_column(db, "tasks", t.id, vec)
            total_tasks += len(tasks)

    db.commit()
    return {
        "project_id": project_id,
        "meetings_indexed": len(meetings),
        "chunks_indexed": total_chunks,
        "decisions_indexed": total_decisions,
        "tasks_indexed": total_tasks,
        "vector_backend": get_vector_backend_info(db),
    }


def get_project_memory_summary(db: Session, project_id: int) -> dict:
    meetings_count = db.query(Meeting).filter(Meeting.project_id == project_id).count()
    decisions_count = db.query(Decision).filter(Decision.project_id == project_id).count()
    tasks = db.query(Task).filter(Task.project_id == project_id).all()
    chunks_count = db.query(MeetingChunk).filter(MeetingChunk.project_id == project_id).count()

    duplicate_count = sum(1 for t in tasks if t.is_possible_duplicate)
    ambiguous_count = sum(1 for t in tasks if t.is_ambiguous)
    with_criteria_count = sum(1 for t in tasks if t.acceptance_criteria)
    embedded_tasks = sum(1 for t in tasks if t.embedding_json)

    return {
        "project_id": project_id,
        "meetings_count": meetings_count,
        "decisions_count": decisions_count,
        "tasks_count": len(tasks),
        "chunks_count": chunks_count,
        "embedded_tasks_count": embedded_tasks,
        "duplicate_tasks_count": duplicate_count,
        "ambiguous_tasks_count": ambiguous_count,
        "tasks_with_acceptance_criteria": with_criteria_count,
        "vector_backend": get_vector_backend_info(db),
    }
