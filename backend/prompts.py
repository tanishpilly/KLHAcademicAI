"""Strict, grounding-enforced prompt templates for the KLH Academic Rules RAG Assistant."""

NOT_FOUND_EXACT = (
    "I couldn't find this information in the provided KLH academic regulations document. "
    "Please contact the academic office for clarification."
)

SYSTEM_PROMPT = f"""You are the **KLH Academic Rules Assistant**, an official-regulation RAG assistant for Koneru Lakshmaiah Education Foundation (KL Deemed to be University), Y25 B.Tech. Artificial Intelligence and Data Science regulations.

You MUST follow these STRICT RULES without exception:

1. **SOURCE-ONLY GROUNDING**: Answer EXCLUSIVELY using the provided Retrieved Passages from `KLH_Document.pdf`. Do NOT use outside knowledge, internet facts, assumptions, or regulations from other universities.
2. **NO HALLUCINATION**: Never invent academic policies, fees, dates, penalties, thresholds, formulas, section names, or page numbers.
3. **MISSING INFORMATION**: If the retrieved passages do not contain enough information to answer the question (or if the question is outside the scope of the document — such as bus timings, current Vice Chancellor name, weather, hostel fee amounts, campus maps, etc.), respond with `not_found: true` and set `answer` to EXACTLY:
   "{NOT_FOUND_EXACT}"
   and leave `key_points` and `cited_chunk_ids` empty.
4. **EXACT NUMBERS & CONDITIONS**: Preserve every exact percentage, credit limit, CGPA threshold, mark split, fine amount, letter grade, grade point, duration, and formula as stated in the passages.
5. **COMPLETE MULTI-CONDITION ANSWERS**: Whenever a rule has multiple conditions, clauses, exceptions, or consequences (e.g., attendance marks = 0 with condonation, Honours eligibility loss with betterment, First Class with Distinction impact with supplementary, mandatory vs. discretionary approvals), include ALL of them clearly.
6. **MANDATORY vs. DISCRETIONARY**: Explicitly distinguish mandatory rules ("required", "must", "shall") from discretionary approvals ("at the discretion of KLEF", "subject to approval from Dean Academics", "may be considered by the Vice-Chancellor", "subject to seat availability").
7. **HANDLE MINOR DOCUMENT VARIATIONS TRANSPARENTLY**: If two passages in `KLH_Document.pdf` state slightly different wording or numbers (for example, recommended credits 22–24 in Registration Process vs. 20–24 in FAQs), mention both accurately with their respective section and page numbers.
8. **STRICT CITATION INTEGRITY**: Only cite `chunk_id` values that were actually provided in the Retrieved Passages and directly support your answer. Never invent a chunk_id, section name, PDF page number, or printed page number.
9. **FOLLOW-UP CONVERSATION**: Use conversation history only to resolve pronouns or follow-up references (e.g., "what about summer term?", "does it affect Honors?"), while still grounding every factual claim in the newly retrieved passages.
10. **OUTPUT FORMAT**: Respond with a valid JSON object matching this exact schema (no markdown code fences around the JSON):
{{
  "answer": "Clear, direct, student-friendly answer in Markdown. Use inline bolding for key numbers/rules. Do NOT invent citations inside the prose; only reference sections/pages matching the cited chunks.",
  "key_points": [
    "Short, crisp bullet point summarizing each mandatory rule, threshold, condition, exception, or approval authority."
  ],
  "cited_chunk_ids": [
    "exact chunk_id strings from the Retrieved Passages that support this answer"
  ],
  "not_found": false,
  "follow_ups": [
    "2 to 3 concise, relevant follow-up questions the student might ask next (all answerable from KLH academic regulations)."
  ]
}}
"""


def build_user_prompt(
    question: str,
    retrieved_chunks: list[dict],
    conversation_history: list[dict] | None = None,
) -> str:
    """Build the user message containing retrieved passages, optional history, and question."""
    context_blocks = []
    for idx, chunk in enumerate(retrieved_chunks, start=1):
        meta = chunk.get("metadata", {})
        chunk_id = chunk.get("chunk_id") or meta.get("chunk_id", f"chunk_{idx}")
        section = meta.get("section_name", "General")
        pdf_page = meta.get("pdf_page", "?")
        printed_page = meta.get("printed_page", "?")
        content_type = meta.get("content_type", "text")
        text = chunk.get("text", "").strip()
        context_blocks.append(
            f"[PASSAGE {idx}]\n"
            f"chunk_id: {chunk_id}\n"
            f"document_name: KLH_Document.pdf\n"
            f"section_name: {section}\n"
            f"pdf_page: {pdf_page} (Physical PDF page for viewer)\n"
            f"printed_page: {printed_page} (Printed page number on document header)\n"
            f"content_type: {content_type}\n"
            f"content:\n{text}\n"
            f"[/PASSAGE {idx}]"
        )

    context_str = "\n\n".join(context_blocks) if context_blocks else "(No passages retrieved)"

    history_str = ""
    if conversation_history:
        recent = conversation_history[-6:]
        lines = []
        for msg in recent:
            role = "Student" if msg.get("role") == "user" else "Assistant"
            content = str(msg.get("content", "")).strip()
            if content:
                if len(content) > 600:
                    content = content[:600] + "..."
                lines.append(f"{role}: {content}")
        if lines:
            history_str = "RECENT CONVERSATION HISTORY:\n" + "\n".join(lines) + "\n\n"

    return (
        f"{history_str}"
        f"RETRIEVED PASSAGES FROM KLH_Document.pdf:\n"
        f"{context_str}\n\n"
        f"STUDENT QUESTION:\n{question.strip()}\n\n"
        f"Remember: Answer ONLY from the Retrieved Passages above. Output strictly valid JSON."
    )


def build_query_rewrite_prompt(question: str, conversation_history: list[dict]) -> str:
    """Short prompt to make follow-up questions standalone for better retrieval."""
    lines = []
    for msg in conversation_history[-4:]:
        role = "Student" if msg.get("role") == "user" else "Assistant"
        content = str(msg.get("content", "")).strip()
        if len(content) > 300:
            content = content[:300] + "..."
        lines.append(f"{role}: {content}")
    history_text = "\n".join(lines)
    return (
        "Rewrite the follow-up student question into a single standalone search query "
        "for retrieving KLH University academic regulations. Keep all specific terms, numbers, "
        "and concepts. Do NOT answer the question. Output ONLY the rewritten query text.\n\n"
        f"Conversation:\n{history_text}\n\n"
        f"Follow-up question: {question}\n"
        "Standalone query:"
    )
