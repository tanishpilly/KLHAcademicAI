"""FastAPI server for the KLH Academic Rules AI Assistant."""

from __future__ import annotations

import json
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

# Ensure project root is on sys.path so Vercel can import backend/main.py directly
# (without a parent package context) while preserving `uvicorn backend.main:app`.
_ROOT_DIR = str(Path(__file__).resolve().parent.parent)
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

if __package__ in (None, ""):
    from backend.config import (
        CORS_ORIGINS,
        DOCUMENT_NAME,
        EMBEDDING_MODEL_NAME,
        FINAL_TOP_K,
        GEMINI_MODEL,
        PDF_PATH,
        VECTORSTORE_DIR,
    )
    from backend.ingestion import ingest_document, load_ingestion_meta
    from backend.rag import AcademicRAGPipeline
    from backend.retrieval import HybridRetriever
else:
    from .config import (
        CORS_ORIGINS,
        DOCUMENT_NAME,
        EMBEDDING_MODEL_NAME,
        FINAL_TOP_K,
        GEMINI_MODEL,
        PDF_PATH,
        VECTORSTORE_DIR,
    )
    from .ingestion import ingest_document, load_ingestion_meta
    from .rag import AcademicRAGPipeline
    from .retrieval import HybridRetriever

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

retriever = HybridRetriever()
rag_pipeline = AcademicRAGPipeline(retriever)

_startup_state: dict[str, Any] = {
    "ingestion_ready": False,
    "ingestion_error": None,
}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Automatically ingest KLH_Document.pdf on first startup (idempotent)."""
    try:
        meta = ingest_document(force=False)
        retriever.ensure_loaded()
        _startup_state["ingestion_ready"] = True
        _startup_state["ingestion_error"] = None
        logger.info(
            "Startup ready: %s (%d chunks, skipped_duplicate=%s)",
            meta.get("document_name"),
            meta.get("chunk_count", 0),
            meta.get("skipped_duplicate", False),
        )
    except Exception as exc:
        _startup_state["ingestion_ready"] = False
        _startup_state["ingestion_error"] = str(exc)
        logger.exception("Automatic ingestion failed during startup: %s", exc)
    yield


app = FastAPI(
    title="KLH Academic Rules Assistant API",
    description="RAG-powered Academic Regulations Assistant for KL Deemed to be University (Y25 B.Tech. AI & DS)",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS + ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConversationMessage(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    conversation_history: list[ConversationMessage] = Field(default_factory=list)
    top_k: int = Field(default=FINAL_TOP_K, ge=1, le=10)


class IngestRequest(BaseModel):
    force: bool = False


class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=FINAL_TOP_K, ge=1, le=10)


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    meta = load_ingestion_meta() or {}
    return {
        "status": "ok" if _startup_state["ingestion_ready"] else "degraded",
        "ingestion_ready": _startup_state["ingestion_ready"],
        "ingestion_error": _startup_state["ingestion_error"],
        "pdf_exists": PDF_PATH.exists(),
        "llm_configured": rag_pipeline.is_llm_configured(),
        "llm_model": GEMINI_MODEL if rag_pipeline.is_llm_configured() else None,
        "document_name": DOCUMENT_NAME,
        "chunk_count": meta.get("chunk_count", 0),
        "total_pages": meta.get("total_pages", 0),
        "embedding_model": meta.get("embedding_model", EMBEDDING_MODEL_NAME),
        "vector_backend": meta.get("vector_backend", "chromadb"),
    }


@app.get("/api/document/info")
def get_document_info() -> dict[str, Any]:
    meta = load_ingestion_meta()
    if not meta:
        raise HTTPException(
            status_code=503,
            detail="Document index is not ready yet. Check PDF availability or trigger /api/ingest.",
        )
    return {
        "document_name": meta.get("document_name", DOCUMENT_NAME),
        "total_pages": meta.get("total_pages", 28),
        "printed_page_range": meta.get("printed_page_range", "2-29"),
        "chunk_count": meta.get("chunk_count", 0),
        "table_chunk_count": meta.get("table_chunk_count", 0),
        "image_table_ocr_count": meta.get("image_table_ocr_count", 0),
        "section_count": meta.get("section_count", 0),
        "embedding_model": meta.get("embedding_model", EMBEDDING_MODEL_NAME),
        "vector_backend": meta.get("vector_backend", "chromadb"),
        "retrieval_method": meta.get("retrieval_method"),
        "chunking_strategy": meta.get("chunking_strategy"),
        "indexed_at": meta.get("indexed_at"),
        "ingestion_time_ms": meta.get("ingestion_time_ms"),
        "status": "Indexed" if _startup_state["ingestion_ready"] else "Pending",
        "llm_configured": rag_pipeline.is_llm_configured(),
        "llm_model": GEMINI_MODEL,
    }


@app.get("/api/rules/sections")
def get_rule_sections() -> dict[str, Any]:
    meta = load_ingestion_meta()
    if not meta:
        return {"sections": []}
    return {"sections": meta.get("sections", [])}


@app.get("/api/document/pdf")
def serve_pdf():
    if not PDF_PATH.exists():
        raise HTTPException(status_code=404, detail="KLH_Document.pdf not found in data/ directory.")
    return FileResponse(
        path=str(PDF_PATH),
        media_type="application/pdf",
        filename=DOCUMENT_NAME,
        headers={
            "Content-Disposition": f'inline; filename="{DOCUMENT_NAME}"',
            "Accept-Ranges": "bytes",
        },
    )


@app.get("/api/document/page/{pdf_page}")
def get_document_page_preview(pdf_page: int) -> dict[str, Any]:
    if pdf_page < 1:
        raise HTTPException(status_code=400, detail="pdf_page must be >= 1.")
    pages_path = VECTORSTORE_DIR / "pages.json"
    if not pages_path.exists():
        raise HTTPException(status_code=503, detail="Page preview cache not ready.")
    with open(pages_path, "r", encoding="utf-8") as f:
        pages = json.load(f)
    for page in pages:
        if int(page.get("pdf_page", 0)) == pdf_page:
            return page
    raise HTTPException(status_code=404, detail=f"PDF page {pdf_page} not found (document has {len(pages)} pages).")


@app.post("/api/retrieve")
def retrieve_only(payload: RetrieveRequest) -> dict[str, Any]:
    """Diagnostic endpoint returning raw hybrid-retrieved chunks (no LLM call)."""
    if not _startup_state["ingestion_ready"]:
        raise HTTPException(status_code=503, detail=_startup_state["ingestion_error"] or "Index not ready.")
    cleaned = payload.query.strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
    return retriever.retrieve(cleaned, top_k=payload.top_k)


@app.post("/api/chat")
def chat_endpoint(payload: ChatRequest) -> dict[str, Any]:
    cleaned_q = payload.question.strip()
    if not cleaned_q:
        raise HTTPException(status_code=400, detail="Please enter a non-empty question.")
    if not _startup_state["ingestion_ready"]:
        raise HTTPException(
            status_code=503,
            detail=_startup_state["ingestion_error"] or "Document ingestion is not complete yet.",
        )
    try:
        history = [m.model_dump() for m in payload.conversation_history]
        return rag_pipeline.answer_question(
            question=cleaned_q,
            conversation_history=history,
            top_k=payload.top_k,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Error handling /api/chat: %s", exc)
        raise HTTPException(
            status_code=500,
            detail=f"An unexpected error occurred while processing your question: {str(exc)}",
        ) from exc


@app.post("/api/ingest")
def trigger_ingest(payload: IngestRequest) -> dict[str, Any]:
    try:
        meta = ingest_document(force=payload.force)
        retriever.reload()
        _startup_state["ingestion_ready"] = True
        _startup_state["ingestion_error"] = None
        return {"status": "ok", "meta": meta}
    except Exception as exc:
        _startup_state["ingestion_error"] = str(exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
