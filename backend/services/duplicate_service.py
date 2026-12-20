from typing import Optional

from sqlalchemy.orm import Session

from backend.services.vector_store import search_similar_records

# Thresholds for semantic cosine similarity on bge-small-en-v1.5 embeddings
HIGH_DUPLICATE_THRESHOLD = 0.84
BORDERLINE_DUPLICATE_THRESHOLD = 0.72


def find_similar_tasks(
    db: Session,
    project_id: int,
    query_embedding: list[float],
    exclude_task_id: Optional[int] = None,
    exclude_meeting_id: Optional[int] = None,
    top_k: int = 5,
    min_similarity: float = 0.55,
) -> list[dict]:
    """Find semantically similar tasks inside the same project."""
    return search_similar_records(
        db=db,
        project_id=project_id,
        query_embedding=query_embedding,
        top_k=top_k,
        source_types=["task"],
        exclude_task_id=exclude_task_id,
        exclude_meeting_id=exclude_meeting_id,
        min_similarity=min_similarity,
    )


async def detect_duplicate_for_task(
    db: Session,
    project_id: int,
    title: str,
    description: Optional[str],
    embedding: list[float],
    exclude_task_id: Optional[int] = None,
    exclude_meeting_id: Optional[int] = None,
    high_threshold: float = HIGH_DUPLICATE_THRESHOLD,
    borderline_threshold: float = BORDERLINE_DUPLICATE_THRESHOLD,
    verify_borderline_with_llm: bool = True,
) -> dict:
    """
    Detect whether a task duplicates an existing task in the same project.

    - similarity >= high_threshold -> flagged as possible duplicate immediately
    - borderline_threshold <= similarity < high_threshold -> optional LLM check
    """
    matches = find_similar_tasks(
        db=db,
        project_id=project_id,
        query_embedding=embedding,
        exclude_task_id=exclude_task_id,
        exclude_meeting_id=exclude_meeting_id,
        top_k=3,
        min_similarity=borderline_threshold,
    )

    if not matches:
        return {
            "is_possible_duplicate": False,
            "duplicate_of_task_id": None,
            "duplicate_similarity": None,
            "duplicate_reason": None,
            "matches": [],
        }

    top = matches[0]
    sim = float(top["similarity"])
    matched_id = int(top["source_id"])
    matched_title = (top.get("metadata") or {}).get("title") or top["text"]

    if sim >= high_threshold:
        return {
            "is_possible_duplicate": True,
            "duplicate_of_task_id": matched_id,
            "duplicate_similarity": round(sim, 4),
            "duplicate_reason": (
                f"High semantic similarity ({sim:.0%}) with existing task "
                f"#{matched_id}: '{matched_title}'."
            ),
            "matches": matches,
        }

    # Borderline zone: optionally confirm with LLM to avoid false positives
    if verify_borderline_with_llm:
        try:
            from backend.services.llm_service import verify_duplicate_pair

            new_text = f"{title}: {description or ''}".strip(": ")
            check = await verify_duplicate_pair(new_text, top["text"])
            if check.is_duplicate:
                return {
                    "is_possible_duplicate": True,
                    "duplicate_of_task_id": matched_id,
                    "duplicate_similarity": round(sim, 4),
                    "duplicate_reason": (
                        check.reason
                        or f"Semantically overlaps ({sim:.0%}) with task #{matched_id}: '{matched_title}'."
                    ),
                    "matches": matches,
                }
        except Exception:
            # Fail open gracefully: treat high borderline score as non-blocking warning only
            pass

    return {
        "is_possible_duplicate": False,
        "duplicate_of_task_id": None,
        "duplicate_similarity": round(sim, 4),
        "duplicate_reason": None,
        "matches": matches,
    }
