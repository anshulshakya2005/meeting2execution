import asyncio
import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from groq import AsyncGroq
from pydantic import ValidationError

from backend.schemas import (
    ActionItem,
    Decision,
    DuplicateVerification,
    GeneratedAcceptanceCriteria,
    MeetingAnalysis,
    OpenQuestion,
)


# ==========================================
# Load Environment Variables
# ==========================================
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


# ==========================================
# Create Groq Client
# ==========================================
if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY is missing. Check your .env file.")

client = AsyncGroq(api_key=GROQ_API_KEY)


# ==========================================
# System Prompts
# ==========================================
SYSTEM_PROMPT = """
You are an expert AI meeting analyst and technical product manager.

Analyze the meeting transcript (and any supplied PROJECT CONTEXT from prior meetings)
and return structured JSON.

You MUST follow this exact JSON structure:

{
    "summary": "Short summary of the meeting",

    "action_items": [
        {
            "title": "Short task name",
            "description": "Detailed task description",
            "assignee": "Person responsible or null",
            "deadline": "YYYY-MM-DD or null",
            "acceptance_criteria": [
                "Specific, testable condition grounded in the transcript and relevant project decisions"
            ],
            "acceptance_criteria_context": "Brief note referencing which prior decision(s) or context shaped the criteria, or null",
            "evidence": "Exact statement from transcript",
            "evidence_start_seconds": null,
            "evidence_end_seconds": null,
            "confidence": 0.95,
            "is_ambiguous": false,
            "ambiguity_reasons": [],
            "clarifying_questions": [],
            "related_decision_ids": [],
            "depends_on_titles": []
        }
    ],

    "decisions": [
        {
            "decision_text": "Decision made during meeting",
            "evidence": "Exact supporting statement",
            "confidence": 0.95
        }
    ],

    "open_questions": [
        {
            "question": "Unresolved question",
            "context": null,
            "evidence": null,
            "confidence": 0.90
        }
    ]
}

IMPORTANT RULES:

1. Use exactly the field names shown above.
2. Never use "task" instead of "title".
3. Never use "decision" instead of "decision_text".
4. Always generate 2 to 5 concrete, testable `acceptance_criteria` per task grounded in the transcript AND any relevant historical decisions/tasks in PROJECT CONTEXT. Do not fabricate unrelated facts.
5. Only put integer Decision IDs that literally appeared in `HISTORICAL DECISIONS` inside `related_decision_ids`. If none apply, use [].
6. Set `is_ambiguous` to true if the task has unclear scope, missing owner, vague deadline (like "soon"/"later"/"ASAP"), unresolved dependencies, hedging wording, OR appears to conflict with a historical decision. Explain why in `ambiguity_reasons` and propose concrete questions in `clarifying_questions`.
7. Do not invent assignees or deadlines that are not explicitly stated. Use null when unavailable.
8. If a task explicitly depends on another task finishing first, list that prerequisite task's short title in `depends_on_titles`; otherwise use [].
9. Confidence must be a number between 0 and 1.
10. Return valid JSON only. Do not include Markdown or explanations.
"""


CRITERIA_SYSTEM_PROMPT = """
You are an expert technical product manager writing testable acceptance criteria.

Given a task, its meeting transcript evidence, and relevant PROJECT CONTEXT
(historical decisions, related tasks, and past meeting excerpts), generate
clear, concrete, testable acceptance criteria.

Return valid JSON only matching this exact structure:

{
    "acceptance_criteria": [
        "Specific, verifiable criterion grounded in project decisions and task scope"
    ],
    "context_summary": "1-2 sentence explanation of how historical decisions/context informed these criteria"
}

RULES:
1. Generate 3 to 6 concise, testable, non-redundant criteria.
2. Reflect constraints from historical decisions when relevant (for example, chosen database, auth provider, API contract, or deployment requirements).
3. Do not invent names, dates, or technologies not present in the task or project context.
4. Return JSON only, with no markdown fences or extra prose.
"""


DUPLICATE_CHECK_SYSTEM_PROMPT = """
You are an engineering project manager detecting duplicate tasks across meetings.

Decide whether Task A and Task B represent the same underlying deliverable or work item
(even if phrased differently, e.g. paraphrased across follow-up meetings).
Do NOT mark tasks as duplicates if one is clearly a distinct phase (e.g., backend API vs login UI vs integration tests).

Return valid JSON only matching this exact structure:

{
    "is_duplicate": true,
    "reason": "Brief 1-sentence explanation"
}
"""


# Conservative input budget (chars) for Groq on-demand 8,000 TPM tier,
# leaving headroom for SYSTEM_PROMPT + PROJECT CONTEXT + JSON completion tokens.
MAX_SINGLE_PASS_CHARS = int(os.getenv("MAX_SINGLE_PASS_CHARS", "14000"))
MAX_CHUNK_CHARS = int(os.getenv("MAX_CHUNK_CHARS", "11000"))


def _split_long_transcript(text: str, max_chars: int = MAX_CHUNK_CHARS, overlap: int = 400) -> list[str]:
    text = text.strip()
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    start = 0
    total = len(text)
    while start < total:
        end = min(total, start + max_chars)
        if end < total:
            # Prefer splitting at a paragraph or sentence boundary
            split_at = text.rfind("\n\n", start + max_chars // 2, end)
            if split_at == -1:
                split_at = text.rfind("\n", start + max_chars // 2, end)
            if split_at == -1:
                split_at = text.rfind(". ", start + max_chars // 2, end)
            if split_at != -1:
                end = split_at + 1
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= total:
            break
        start = max(end - overlap, start + 1)
    return chunks


async def _call_analysis_llm(
    transcript_part: str,
    project_context: Optional[str] = None,
    max_retries: int = 2,
) -> MeetingAnalysis:
    user_parts: list[str] = []
    if project_context and project_context.strip():
        user_parts.append(
            "PROJECT CONTEXT (from earlier meetings in the same project):\n\n"
            + project_context.strip()
            + "\n\n---\n"
        )
    user_parts.append(
        "Analyze the following meeting transcript:\n\n" + transcript_part.strip()
    )
    user_content = "\n".join(user_parts)

    last_error: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        try:
            response = await client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
                response_format={"type": "json_object"},
                temperature=0.1,
            )
            ai_output = response.choices[0].message.content
            if not ai_output:
                raise RuntimeError("The AI returned an empty response.")
            return MeetingAnalysis.model_validate_json(ai_output)
        except ValidationError as error:
            last_error = RuntimeError(f"AI response failed Pydantic validation: {error}")
            if attempt < max_retries:
                await asyncio.sleep(1.0)
                continue
            raise last_error from error
        except Exception as error:
            err_msg = str(error)
            last_error = RuntimeError(f"Failed to communicate with the AI model: {error}")
            # Back off on transient TPM rate limits (429 / 413 rate_limit_exceeded)
            if ("429" in err_msg or "rate_limit_exceeded" in err_msg) and attempt < max_retries:
                await asyncio.sleep(6.0 * (attempt + 1))
                continue
            # Groq intermittently returns empty json_validate_failed (HTTP 400)
            if "json_validate_failed" in err_msg and attempt < max_retries:
                await asyncio.sleep(1.5)
                continue
            raise last_error from error

    raise last_error or RuntimeError("Failed to analyze transcript.")


def _merge_analyses(parts: list[MeetingAnalysis]) -> MeetingAnalysis:
    if len(parts) == 1:
        return parts[0]

    summaries = [p.summary.strip() for p in parts if p.summary and p.summary.strip()]
    merged_summary = " ".join(summaries)

    seen_tasks: set[str] = set()
    merged_tasks: list[ActionItem] = []
    for p in parts:
        for item in p.action_items:
            key = item.title.strip().lower()
            if key and key not in seen_tasks:
                seen_tasks.add(key)
                merged_tasks.append(item)

    seen_decisions: set[str] = set()
    merged_decisions: list[Decision] = []
    for p in parts:
        for d in p.decisions:
            key = d.decision_text.strip().lower()
            if key and key not in seen_decisions:
                seen_decisions.add(key)
                merged_decisions.append(d)

    seen_questions: set[str] = set()
    merged_questions: list[OpenQuestion] = []
    for p in parts:
        for q in p.open_questions:
            key = q.question.strip().lower()
            if key and key not in seen_questions:
                seen_questions.add(key)
                merged_questions.append(q)

    return MeetingAnalysis(
        summary=merged_summary,
        action_items=merged_tasks,
        decisions=merged_decisions,
        open_questions=merged_questions,
    )


# ==========================================
# Analyze Meeting Transcript (Context-Aware)
# ==========================================
async def analyze_transcript(
    transcript: str,
    project_context: Optional[str] = None,
) -> MeetingAnalysis:
    if not transcript or not transcript.strip():
        raise ValueError("Transcript cannot be empty.")

    cleaned = transcript.strip()
    ctx = project_context.strip() if project_context and project_context.strip() else None

    # Single fast pass when comfortably inside token budget
    if len(cleaned) + len(ctx or "") <= MAX_SINGLE_PASS_CHARS:
        return await _call_analysis_llm(cleaned, ctx)

    # Large transcript: chunk and merge so we stay under Groq's 8,000 TPM limit
    # Trim context further per chunk to preserve headroom for transcript + output JSON
    trimmed_ctx = ctx[:1200] if ctx else None
    chunks = _split_long_transcript(cleaned, max_chars=MAX_CHUNK_CHARS, overlap=400)
    partial_results: list[MeetingAnalysis] = []

    for idx, chunk in enumerate(chunks):
        part = await _call_analysis_llm(
            f"[Part {idx + 1} of {len(chunks)}]\n\n{chunk}",
            trimmed_ctx,
        )
        partial_results.append(part)
        # Brief pause between chunks to avoid hitting the per-minute token limit
        if idx < len(chunks) - 1:
            await asyncio.sleep(4.0)

    return _merge_analyses(partial_results)


# ==========================================
# Standalone Context-Aware Acceptance Criteria
# ==========================================
async def generate_acceptance_criteria_for_task(
    title: str,
    description: Optional[str],
    evidence: Optional[str],
    assignee: Optional[str],
    deadline: Optional[str],
    project_context: Optional[str] = None,
) -> GeneratedAcceptanceCriteria:
    prompt_parts = [
        f"TASK TITLE: {title}",
        f"DESCRIPTION: {description or 'Not provided'}",
        f"ASSIGNEE: {assignee or 'Unassigned'}",
        f"DEADLINE: {deadline or 'Not specified'}",
        f"MEETING EVIDENCE: {evidence or 'Not provided'}",
    ]
    if project_context and project_context.strip():
        prompt_parts.append(
            "\nPROJECT CONTEXT:\n" + project_context.strip()
        )
    else:
        prompt_parts.append(
            "\nPROJECT CONTEXT: No prior meetings or decisions found in this project yet."
        )

    try:
        response = await client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": CRITERIA_SYSTEM_PROMPT},
                {"role": "user", "content": "\n".join(prompt_parts)},
            ],
            response_format={"type": "json_object"},
            temperature=0.15,
        )
    except Exception as error:
        raise RuntimeError(
            f"Failed to generate acceptance criteria: {error}"
        ) from error

    ai_output = response.choices[0].message.content
    if not ai_output:
        raise RuntimeError("The AI returned an empty response.")

    try:
        return GeneratedAcceptanceCriteria.model_validate_json(ai_output)
    except ValidationError as error:
        raise RuntimeError(
            f"Acceptance criteria failed validation: {error}"
        ) from error


# ==========================================
# Borderline Duplicate Verification
# ==========================================
async def verify_duplicate_pair(
    new_task_text: str,
    existing_task_text: str,
) -> DuplicateVerification:
    user_content = (
        f"Task A (new):\n{new_task_text}\n\n"
        f"Task B (existing):\n{existing_task_text}"
    )
    response = await client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": DUPLICATE_CHECK_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        response_format={"type": "json_object"},
        temperature=0.0,
    )
    ai_output = response.choices[0].message.content
    if not ai_output:
        return DuplicateVerification(is_duplicate=False, reason="")
    return DuplicateVerification.model_validate_json(ai_output)
