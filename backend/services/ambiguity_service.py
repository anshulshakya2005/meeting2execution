import re
from typing import Optional

_VAGUE_DEADLINE_PATTERNS = re.compile(
    r"\b(soon|asap|later|eventually|tbd|sometime|next\s+few|shortly|when\s+possible|if\s+possible|no\s+rush)\b",
    re.IGNORECASE,
)

_HEDGING_PATTERNS = re.compile(
    r"\b(maybe|might|probably|perhaps|possibly|figuring\s+out|unclear|tbd|look\s+into|explore|consider|somehow|roughly)\b",
    re.IGNORECASE,
)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        cleaned = (item or "").strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def analyze_task_ambiguity(
    title: str,
    description: Optional[str],
    assignee: Optional[str],
    deadline: Optional[str],
    evidence: Optional[str],
    llm_is_ambiguous: bool = False,
    llm_reasons: Optional[list[str]] = None,
    llm_questions: Optional[list[str]] = None,
) -> dict:
    """
    Combine deterministic clarity checks with LLM-detected ambiguity signals.
    """
    reasons: list[str] = list(llm_reasons or [])
    questions: list[str] = list(llm_questions or [])

    desc_clean = (description or "").strip()
    ev_clean = (evidence or "").strip()
    combined = f"{title} {desc_clean} {ev_clean}"

    # 1. Missing owner
    if not assignee or not assignee.strip() or assignee.strip().lower() in {"tbd", "unassigned", "team", "someone", "anyone"}:
        reasons.append("No clear single owner/assignee was identified.")
        questions.append(f"Who is specifically responsible for '{title}'?")

    # 2. Missing or vague deadline
    if not deadline:
        if _VAGUE_DEADLINE_PATTERNS.search(ev_clean):
            reasons.append("Deadline is expressed vaguely (e.g., 'soon', 'ASAP', or 'later') instead of a concrete date.")
            questions.append(f"What is the exact target due date for '{title}'?")
        else:
            reasons.append("No target deadline was specified.")
            questions.append(f"When should '{title}' be completed?")

    # 3. Very short / underspecified scope
    if len(desc_clean.split()) < 6:
        reasons.append("Task description is too brief to define clear scope or deliverables.")
        questions.append(f"What exact deliverables and scope are included in '{title}'?")

    # 4. Hedging or undecided language in evidence
    if _HEDGING_PATTERNS.search(combined) and len(reasons) < 6:
        reasons.append("Evidence contains hedging or tentative wording suggesting scope or commitment is not finalized.")
        questions.append(f"Is '{title}' definitely committed, and are there unresolved design choices?")

    reasons = _dedupe(reasons)
    questions = _dedupe(questions)

    # Mark ambiguous if the LLM flagged it OR we have 2+ deterministic gaps
    # (or any severe hedging/vague deadline/brief scope gap).
    severe_deterministic = any(
        "vaguely" in r or "too brief" in r or "hedging" in r or "owner" in r
        for r in reasons
    )
    is_ambiguous = bool(llm_is_ambiguous or len(reasons) >= 2 or severe_deterministic)

    return {
        "is_ambiguous": is_ambiguous,
        "ambiguity_reasons": reasons,
        "clarifying_questions": questions,
    }
