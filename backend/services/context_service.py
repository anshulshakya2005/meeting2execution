from typing import Optional

from sqlalchemy.orm import Session

from backend.services.embedding_service import embed_text
from backend.services.vector_store import search_similar_records


def retrieve_historical_decisions(
    db: Session,
    project_id: int,
    query_text: str,
    top_k: int = 6,
    exclude_meeting_id: Optional[int] = None,
    min_similarity: float = 0.28,
) -> list[dict]:
    """Retrieve semantically relevant historical decisions within a project."""
    if not query_text or not query_text.strip():
        return []

    query_embedding = embed_text(query_text)
    return search_similar_records(
        db=db,
        project_id=project_id,
        query_embedding=query_embedding,
        top_k=top_k,
        source_types=["decision"],
        exclude_meeting_id=exclude_meeting_id,
        min_similarity=min_similarity,
    )


def retrieve_project_context(
    db: Session,
    project_id: int,
    query_text: str,
    exclude_meeting_id: Optional[int] = None,
    exclude_task_id: Optional[int] = None,
    decision_limit: int = 6,
    task_limit: int = 6,
    chunk_limit: int = 4,
) -> dict:
    """
    Gather relevant project memory (historical decisions, existing tasks, and
    past transcript excerpts) to ground contextual LLM analysis and criteria generation.
    """
    if not query_text or not query_text.strip():
        return {
            "decisions": [],
            "tasks": [],
            "transcript_excerpts": [],
            "formatted_prompt_context": "",
        }

    # Truncate overly long transcripts for embedding query representation
    query_embedding = embed_text(query_text[:3000])

    decisions = search_similar_records(
        db=db,
        project_id=project_id,
        query_embedding=query_embedding,
        top_k=decision_limit,
        source_types=["decision"],
        exclude_meeting_id=exclude_meeting_id,
        min_similarity=0.25,
    )

    tasks = search_similar_records(
        db=db,
        project_id=project_id,
        query_embedding=query_embedding,
        top_k=task_limit,
        source_types=["task"],
        exclude_meeting_id=exclude_meeting_id,
        exclude_task_id=exclude_task_id,
        min_similarity=0.30,
    )

    chunks = search_similar_records(
        db=db,
        project_id=project_id,
        query_embedding=query_embedding,
        top_k=chunk_limit,
        source_types=["transcript"],
        exclude_meeting_id=exclude_meeting_id,
        min_similarity=0.30,
    )

    formatted = format_context_for_prompt(decisions, tasks, chunks)

    return {
        "decisions": decisions,
        "tasks": tasks,
        "transcript_excerpts": chunks,
        "formatted_prompt_context": formatted,
    }


def format_context_for_prompt(
    decisions: list[dict],
    tasks: list[dict],
    chunks: list[dict],
    max_chars: int = 1800,
) -> str:
    sections: list[str] = []

    if decisions:
        lines = [
            f"- [Decision ID {d['source_id']} | {d['meeting_title']} | sim={d['similarity']:.2f}] {d['text'][:220]}"
            for d in decisions[:5]
        ]
        sections.append("HISTORICAL DECISIONS:\n" + "\n".join(lines))

    if tasks:
        lines = []
        for t in tasks[:5]:
            meta = t.get("metadata") or {}
            status = meta.get("status", "unknown")
            assignee = meta.get("assignee") or "unassigned"
            lines.append(
                f"- [Task ID {t['source_id']} | {status} | {assignee}] {t['text'][:180]}"
            )
        sections.append("EXISTING RELATED TASKS:\n" + "\n".join(lines))

    if chunks:
        lines = [
            f"- [{c['meeting_title']}] {c['text'][:220]}"
            for c in chunks[:3]
        ]
        sections.append("RELEVANT PAST EXCERPTS:\n" + "\n".join(lines))

    combined = "\n\n".join(sections)
    if len(combined) > max_chars:
        combined = combined[:max_chars].rsplit("\n", 1)[0]
    return combined
