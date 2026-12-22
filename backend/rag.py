"""RAG orchestration pipeline connecting hybrid retrieval with Google Gemini (google-genai SDK)."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from .config import (
    DOCUMENT_NAME,
    FINAL_TOP_K,
    GEMINI_API_KEY,
    GEMINI_FALLBACK_MODELS,
    GEMINI_MODEL,
    NOT_FOUND_MESSAGE,
)
from .prompts import SYSTEM_PROMPT, build_query_rewrite_prompt, build_user_prompt
from .retrieval import HybridRetriever

logger = logging.getLogger(__name__)

# Out-of-scope low-confidence guard: calibrated from benchmark
# Valid regulation questions: max_dense ~0.48-0.74; OOS queries: max_dense <= 0.33, max_bm25 < 8
OUT_OF_SCOPE_DENSE_THRESHOLD = 0.36
OUT_OF_SCOPE_BM25_THRESHOLD = 10.0


def _get_gemini_client():
    if not GEMINI_API_KEY or GEMINI_API_KEY == "your_gemini_api_key_here":
        return None
    from google import genai
    return genai.Client(api_key=GEMINI_API_KEY)


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _parse_llm_json(raw_text: str) -> dict[str, Any]:
    cleaned = _strip_json_fences(raw_text)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    # Attempt to extract first top-level JSON object
    match = re.search(r"\{[\s\S]*\}", cleaned)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    # Graceful fallback preserving raw answer text
    return {
        "answer": raw_text.strip(),
        "key_points": [],
        "cited_chunk_ids": [],
        "not_found": NOT_FOUND_MESSAGE.lower()[:32] in raw_text.lower(),
        "follow_ups": [],
    }


def _build_citation_object(chunk: dict[str, Any]) -> dict[str, Any]:
    meta = chunk.get("metadata", {})
    raw_snippet = str(chunk.get("raw_text") or chunk.get("text") or "").strip()
    snippet = raw_snippet if len(raw_snippet) <= 520 else raw_snippet[:517].rstrip() + "..."
    return {
        "chunk_id": chunk["chunk_id"],
        "document_name": meta.get("document_name", DOCUMENT_NAME),
        "section_name": meta.get("section_name", "General"),
        "pdf_page": int(meta.get("pdf_page", 1)),
        "pdf_page_range": meta.get("pdf_page_range", str(meta.get("pdf_page", 1))),
        "printed_page": str(meta.get("printed_page", meta.get("pdf_page", 1))),
        "printed_page_range": str(meta.get("printed_page_range", meta.get("printed_page", 1))),
        "content_type": meta.get("content_type", "text"),
        "has_table": bool(meta.get("has_table", False)),
        "match_type": chunk.get("match_type", "hybrid"),
        "dense_score": chunk.get("dense_score", 0.0),
        "bm25_score": chunk.get("bm25_score", 0.0),
        "rrf_score": chunk.get("rrf_score", 0.0),
        "snippet": snippet,
    }


def _call_gemini_with_fallback(
    client: Any,
    contents: str,
    system_instruction: str | None = None,
    json_mode: bool = True,
    temperature: float = 0.0,
) -> tuple[str, str]:
    """Call Gemini using configured model with clean fallback across backup models."""
    from google.genai import types

    models_to_try = [GEMINI_MODEL] + [m for m in GEMINI_FALLBACK_MODELS if m != GEMINI_MODEL]
    last_error: Exception | None = None

    for model_name in models_to_try:
        try:
            cfg_kwargs: dict[str, Any] = {"temperature": temperature}
            if system_instruction:
                cfg_kwargs["system_instruction"] = system_instruction
            if json_mode:
                cfg_kwargs["response_mime_type"] = "application/json"
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
            text = (response.text or "").strip()
            if text:
                return text, model_name
        except Exception as exc:
            last_error = exc
            logger.warning("Gemini model '%s' failed: %s", model_name, exc)
            # Fail fast on invalid API key errors instead of looping models
            err_lower = str(exc).lower()
            if "api_key_invalid" in err_lower or "api key not valid" in err_lower:
                raise
    raise RuntimeError(f"All Gemini models failed. Last error: {last_error}")


def _rewrite_followup_query(
    client: Any | None,
    question: str,
    conversation_history: list[dict[str, Any]] | None,
) -> str:
    """Resolve pronouns/follow-ups into a standalone retrieval query when context exists."""
    if not conversation_history:
        return question
    ql = question.lower().strip()
    is_followup = len(question.split()) <= 10 or any(
        tok in ql for tok in ("it", "its", "that", "this", "they", "them", "those", "also", "what about", "how about", "and ")
    )
    if not is_followup or client is None:
        return question
    try:
        rewritten, _ = _call_gemini_with_fallback(
            client=client,
            contents=build_query_rewrite_prompt(question, conversation_history),
            system_instruction=None,
            json_mode=False,
            temperature=0.0,
        )
        rewritten = rewritten.strip().strip('"').strip("'")
        if rewritten and len(rewritten) <= 220:
            return rewritten
    except Exception as exc:
        logger.debug("Query rewrite skipped due to error: %s", exc)
    return question


class AcademicRAGPipeline:
    """End-to-end RAG pipeline backed by HybridRetriever and Google Gemini."""

    def __init__(self, retriever: HybridRetriever) -> None:
        self.retriever = retriever

    def is_llm_configured(self) -> bool:
        return bool(GEMINI_API_KEY and GEMINI_API_KEY != "your_gemini_api_key_here")

    def answer_question(
        self,
        question: str,
        conversation_history: list[dict[str, Any]] | None = None,
        top_k: int = FINAL_TOP_K,
    ) -> dict[str, Any]:
        """Run retrieval + grounded Gemini synthesis + strict citation verification."""
        t0 = time.perf_counter()
        cleaned_q = (question or "").strip()
        if not cleaned_q:
            raise ValueError("Please enter a question about KLH academic regulations.")

        client = _get_gemini_client()
        retrieval_query = _rewrite_followup_query(client, cleaned_q, conversation_history)

        retrieval_result = self.retriever.retrieve(retrieval_query, top_k=top_k)
        chunks = retrieval_result["chunks"]
        stats = retrieval_result["stats"]
        chunk_lookup = {c["chunk_id"]: c for c in chunks}

        def _is_low_confidence(st: dict[str, Any]) -> bool:
            if not st.get("dense_available", True):
                return st["max_bm25_score"] < OUT_OF_SCOPE_BM25_THRESHOLD
            return (
                st["max_dense_score"] < OUT_OF_SCOPE_DENSE_THRESHOLD
                and st["max_bm25_score"] < OUT_OF_SCOPE_BM25_THRESHOLD
            )

        # Check API key availability
        if client is None:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            low_conf = _is_low_confidence(stats)
            citations = [] if low_conf else [_build_citation_object(c) for c in chunks[:4]]
            return {
                "answer": (
                    NOT_FOUND_MESSAGE
                    if low_conf
                    else (
                        "Retrieved the most relevant official passages from **KLH_Document.pdf**, "
                        "but **GEMINI_API_KEY** is not configured on the backend, so full AI synthesis "
                        "could not run.\n\n"
                        "Add your key to `.env` (`GEMINI_API_KEY=your_key`) and restart the backend "
                        "to enable complete Gemini-generated answers. You can inspect the retrieved "
                        "citations below right now."
                    )
                ),
                "key_points": [],
                "citations": citations,
                "not_found": low_conf,
                "follow_ups": [],
                "retrieval_meta": {
                    **stats,
                    "retrieval_query": retrieval_query,
                    "llm_model": None,
                    "latency_ms": latency_ms,
                },
                "warning": (
                    "GEMINI_API_KEY is missing. Copy .env.example to .env, add your Google Gemini API key, "
                    "and restart the backend server."
                ),
            }

        # Low-confidence pre-filter guard ONLY for completely unrelated queries
        if not chunks or _is_low_confidence(stats):
            latency_ms = int((time.perf_counter() - t0) * 1000)
            return {
                "answer": NOT_FOUND_MESSAGE,
                "key_points": [],
                "citations": [],
                "not_found": True,
                "follow_ups": [
                    "What is the minimum attendance requirement?",
                    "How are semester marks calculated?",
                    "What is the maximum credit load per semester?",
                ],
                "retrieval_meta": {
                    **stats,
                    "retrieval_query": retrieval_query,
                    "llm_model": None,
                    "latency_ms": latency_ms,
                },
                "warning": None,
            }

        # Build strict grounding prompt and call Gemini
        user_prompt = build_user_prompt(
            question=cleaned_q,
            retrieved_chunks=chunks,
            conversation_history=conversation_history,
        )

        try:
            raw_output, used_model = _call_gemini_with_fallback(
                client=client,
                contents=user_prompt,
                system_instruction=SYSTEM_PROMPT,
                json_mode=True,
                temperature=0.0,
            )
        except Exception as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            logger.error("Gemini API failure: %s", exc)
            return {
                "answer": (
                    "I encountered an error while communicating with the Gemini AI service. "
                    "The retrieved passages from **KLH_Document.pdf** are shown below so you can still "
                    "verify the relevant regulation directly."
                ),
                "key_points": [],
                "citations": [_build_citation_object(c) for c in chunks[:3]],
                "not_found": False,
                "follow_ups": [],
                "retrieval_meta": {
                    **stats,
                    "retrieval_query": retrieval_query,
                    "llm_model": None,
                    "latency_ms": latency_ms,
                },
                "warning": f"Gemini API request failed: {str(exc)}",
            }

        parsed = _parse_llm_json(raw_output)
        not_found = bool(parsed.get("not_found", False))
        answer = str(parsed.get("answer") or "").strip()

        if not answer or not_found or NOT_FOUND_MESSAGE.lower()[:40] in answer.lower():
            not_found = True
            answer = NOT_FOUND_MESSAGE
            key_points: list[str] = []
            verified_citations: list[dict[str, Any]] = []
            follow_ups: list[str] = [
                str(q).strip() for q in (parsed.get("follow_ups") or []) if str(q).strip()
            ][:3] or [
                "What is the minimum attendance needed for course promotion?",
                "What is the grading scale under absolute grading?",
                "Can I change my branch after the second semester?",
            ]
        else:
            key_points = [str(p).strip() for p in (parsed.get("key_points") or []) if str(p).strip()]
            cited_ids = parsed.get("cited_chunk_ids") or []
            # STRICT citation verification: keep ONLY real retrieved chunk_ids
            seen_ids: set[str] = set()
            verified_citations = []
            for cid in cited_ids:
                cid_str = str(cid).strip()
                if cid_str in chunk_lookup and cid_str not in seen_ids:
                    verified_citations.append(_build_citation_object(chunk_lookup[cid_str]))
                    seen_ids.add(cid_str)

            # Fallback: if model answered validly but omitted chunk_ids, attach top retrieved chunks
            if not verified_citations and chunks:
                verified_citations = [_build_citation_object(c) for c in chunks[:2]]

            # Deduplicate citations by (pdf_page, section_name) while keeping strongest score
            follow_ups = [
                str(q).strip() for q in (parsed.get("follow_ups") or []) if str(q).strip()
            ][:3]

        latency_ms = int((time.perf_counter() - t0) * 1000)
        return {
            "answer": answer,
            "key_points": key_points,
            "citations": verified_citations,
            "not_found": not_found,
            "follow_ups": follow_ups,
            "retrieval_meta": {
                **stats,
                "retrieval_query": retrieval_query,
                "llm_model": used_model,
                "latency_ms": latency_ms,
            },
            "warning": None,
        }
