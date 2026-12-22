"""Configuration for the KLH Academic Rules RAG Assistant backend."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
PDF_PATH = DATA_DIR / "KLH_Document.pdf"
PROBLEM_STATEMENT_PATH = DATA_DIR / "Problem_Statement.pdf"
VECTORSTORE_DIR = BASE_DIR / "vectorstore"
CHROMA_DIR = VECTORSTORE_DIR / "chroma_db"
CHUNKS_CACHE_PATH = VECTORSTORE_DIR / "chunks.json"
BM25_CACHE_PATH = VECTORSTORE_DIR / "bm25_index.pkl"
INGEST_META_PATH = VECTORSTORE_DIR / "ingestion_meta.json"
OCR_CACHE_PATH = VECTORSTORE_DIR / "image_ocr_cache.json"

DOCUMENT_NAME = "KLH_Document.pdf"
CHROMA_COLLECTION_NAME = "klh_academic_regulations_y25"

# Embedding & Retrieval settings
EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2")
CHUNK_TARGET_TOKENS = int(os.getenv("CHUNK_TARGET_TOKENS", "560"))
CHUNK_MAX_TOKENS = int(os.getenv("CHUNK_MAX_TOKENS", "780"))
CHUNK_OVERLAP_TOKENS = int(os.getenv("CHUNK_OVERLAP_TOKENS", "100"))

DENSE_TOP_K = int(os.getenv("DENSE_TOP_K", "8"))
BM25_TOP_K = int(os.getenv("BM25_TOP_K", "8"))
FINAL_TOP_K = int(os.getenv("FINAL_TOP_K", "6"))
RRF_K = 60

# Gemini LLM settings (read strictly from environment — never expose to frontend)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_FALLBACK_MODELS = [
    m.strip()
    for m in os.getenv(
        "GEMINI_FALLBACK_MODELS",
        "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-flash-lite,gemini-2.5-flash",
    ).split(",")
    if m.strip()
]

# Server settings
BACKEND_HOST = os.getenv("BACKEND_HOST", "0.0.0.0")
BACKEND_PORT = int(os.getenv("BACKEND_PORT", "8000"))
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
    ).split(",")
    if origin.strip()
]

NOT_FOUND_MESSAGE = (
    "I couldn't find this information in the provided KLH academic regulations document. "
    "Please contact the academic office for clarification."
)
