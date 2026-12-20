from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Decision, Meeting, Project, Task, User
from backend.schemas import ProjectCreate, ProjectUpdate, SearchRequest
from backend.services.auth_service import get_current_user, require_roles
from backend.services.context_service import retrieve_historical_decisions
from backend.services.embedding_service import embed_text
from backend.services.memory_service import (
    get_or_create_default_project,
    get_project_memory_summary,
    reindex_project_memory,
)
from backend.services.vector_store import (
    get_vector_backend_info,
    search_similar_records,
)

router = APIRouter(prefix="/api/projects", tags=["Projects"])


def _serialize_project(db: Session, project: Project) -> dict:
    meetings_count = db.query(Meeting).filter(Meeting.project_id == project.id).count()
    decisions_count = db.query(Decision).filter(Decision.project_id == project.id).count()
    tasks_count = db.query(Task).filter(Task.project_id == project.id).count()
    return {
        "id": project.id,
        "name": project.name,
        "description": project.description,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
        "meetings_count": meetings_count,
        "decisions_count": decisions_count,
        "tasks_count": tasks_count,
    }


@router.get("/")
def list_projects(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    projects = db.query(Project).order_by(Project.created_at.asc()).all()
    if not projects:
        default_project = get_or_create_default_project(db)
        projects = [default_project]
    return [_serialize_project(db, p) for p in projects]


@router.post("/", status_code=201)
def create_project(
    payload: ProjectCreate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Project name cannot be empty")

    project = Project(
        name=name,
        description=payload.description.strip() if payload.description else None,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return _serialize_project(db, project)


@router.get("/{project_id}")
def get_project(
    project_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    data = _serialize_project(db, project)
    data["vector_backend"] = get_vector_backend_info(db)
    return data


@router.patch("/{project_id}")
def update_project(
    project_id: int,
    payload: ProjectUpdate,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates:
        if not updates["name"] or not updates["name"].strip():
            raise HTTPException(status_code=400, detail="Project name cannot be empty")
        project.name = updates["name"].strip()
    if "description" in updates:
        project.description = updates["description"].strip() if updates["description"] else None

    db.commit()
    db.refresh(project)
    return _serialize_project(db, project)


@router.get("/{project_id}/meetings")
def get_project_meetings(
    project_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    meetings = (
        db.query(Meeting)
        .filter(Meeting.project_id == project_id)
        .order_by(Meeting.created_at.desc())
        .all()
    )
    return [
        {
            "id": m.id,
            "project_id": m.project_id,
            "project_name": project.name,
            "title": m.title,
            "summary": m.summary,
            "created_at": m.created_at,
            "tasks_count": len(m.tasks),
            "decisions_count": len(m.decisions),
            "duplicate_tasks_count": sum(1 for t in m.tasks if t.is_possible_duplicate),
            "ambiguous_tasks_count": sum(1 for t in m.tasks if t.is_ambiguous),
        }
        for m in meetings
    ]


@router.get("/{project_id}/memory")
def get_project_memory(
    project_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    summary = get_project_memory_summary(db, project_id)
    summary["project_name"] = project.name
    return summary


@router.get("/{project_id}/decisions")
def get_project_decisions(
    project_id: int,
    q: Optional[str] = Query(default=None, description="Optional semantic search query"),
    top_k: int = Query(default=10, ge=1, le=50),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if q and q.strip():
        matches = retrieve_historical_decisions(
            db=db,
            project_id=project_id,
            query_text=q.strip(),
            top_k=top_k,
            min_similarity=0.0,
        )
        return {
            "project_id": project_id,
            "query": q.strip(),
            "vector_backend": get_vector_backend_info(db),
            "decisions": [
                {
                    "id": m["source_id"],
                    "meeting_id": m["meeting_id"],
                    "meeting_title": m["meeting_title"],
                    "decision_text": m["text"],
                    "evidence": (m.get("metadata") or {}).get("evidence"),
                    "confidence": (m.get("metadata") or {}).get("confidence"),
                    "created_at": m["created_at"],
                    "similarity": m["similarity"],
                }
                for m in matches
            ],
        }

    rows = (
        db.query(Decision, Meeting.title)
        .join(Meeting, Meeting.id == Decision.meeting_id)
        .filter(Decision.project_id == project_id)
        .order_by(Decision.created_at.desc())
        .all()
    )
    return {
        "project_id": project_id,
        "query": None,
        "vector_backend": get_vector_backend_info(db),
        "decisions": [
            {
                "id": d.id,
                "meeting_id": d.meeting_id,
                "meeting_title": meeting_title,
                "decision_text": d.decision_text,
                "evidence": d.evidence,
                "confidence": d.confidence,
                "created_at": d.created_at.isoformat() if d.created_at else None,
                "similarity": None,
            }
            for d, meeting_title in rows
        ],
    }


@router.post("/{project_id}/search")
def semantic_search_project(
    project_id: int,
    payload: SearchRequest,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    query_embedding = embed_text(payload.query)
    results = search_similar_records(
        db=db,
        project_id=project_id,
        query_embedding=query_embedding,
        top_k=payload.top_k,
        source_types=payload.source_types,
    )
    return {
        "project_id": project_id,
        "query": payload.query,
        "vector_backend": get_vector_backend_info(db),
        "count": len(results),
        "results": results,
    }


@router.post("/{project_id}/reindex")
def reindex_project(
    project_id: int,
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return reindex_project_memory(db, project_id)
