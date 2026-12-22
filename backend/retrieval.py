"""Hybrid retrieval engine combining ChromaDB dense search + BM25 keyword search with RRF."""

from __future__ import annotations

import json
import logging
import pickle
import re
from typing import Any

import numpy as np

from .config import (
    BM25_CACHE_PATH,
    BM25_TOP_K,
    CHROMA_COLLECTION_NAME,
    CHROMA_DIR,
    CHUNKS_CACHE_PATH,
    DENSE_TOP_K,
    EMBEDDING_MODEL_NAME,
    FINAL_TOP_K,
    RRF_K,
    VECTORSTORE_DIR,
)
from .ingestion import load_ingestion_meta, tokenize_for_bm25

logger = logging.getLogger(__name__)


def _expand_query_for_retrieval(query: str) -> str:
    """Light, domain-neutral query synonym expansion to bridge student phrasing to regulation terms."""
    q = query.strip()
    ql = q.lower()
    extras: list[str] = []

    if any(w in ql for w in ("split", "weightage", "marks", "calculate", "internal", "external")):
        extras.append("Semester-In Evaluation Semester-End Examination weightage pass percent")
    if "attendance" in ql and any(w in ql for w in ("minimum", "required", "requirement", "mandatory", "need", "percent", "percentage", "promotion", "exam", "shortage")):
        extras.append("Attendance requirements leading to promotion minimum attendance course promotion appearing semester-end exam")
    if "72%" in ql or re.search(r"\b\d{1,3}\s*%", ql):
        if "grade" in ql or "letter" in ql or "point" in ql or "absolute" in ql:
            extras.append("Absolute Grading Letter Grade Grade Point Percentage of marks 70 - 79")
    if "medical" in ql or "condonation" in ql:
        extras.append("Attendance requirements leading to promotion Attendance-based marks condonation medical emergencies zero marks even with condonation below 85% 75%")
    if (
        any(w in ql for w in ("credit", "credits"))
        and not any(w in ql for w in ("minor", "double major", "honor", "honours"))
        and any(w in ql for w in ("register", "limit", "maximum", "max", "load", "more than", "24", "30", "overload"))
    ):
        extras.append("Registration Process Key Guidelines recommended credit load maximum credit load summer term")
    if "copying" in ql or "cheat" in ql or "impersonat" in ql or "malpractice" in ql:
        extras.append("Malpractice penalty policy Clause 3 Clause 6 unauthorized material Rs. 1000")
    if "distinction" in ql or "first class" in ql:
        extras.append("First class with Distinction CGPA 7.75 first attempt Supplementary")
    if "betterment" in ql:
        extras.append("Betterment reappear 6.75 C grade Honors degree not eligible")
    if "branch" in ql and ("change" in ql or "transfer" in ql or "switch" in ql):
        extras.append("Branch Transfer Top 1% CGPA 8 third semester discretion seats")
    if "minor" in ql or "double major" in ql or "honor" in ql:
        extras.append("Academic Flexibilities additional credits 20 credits 40 credits")
    if "detain" in ql or "dt" in ql:
        extras.append("detention policy DT re-register summer term")
    if "prerequisite" in ql or "pre-requisite" in ql:
        extras.append("Course Precedence pre-requisite promoted register")
    if "waiver" in ql:
        extras.append("Attendance waiver 9.00 CGPA SGPA three courses sports")
    if "summer" in ql:
        extras.append("Summer Term Registration maximum credit load 12")
    if "graduate" in ql or "graduation" in ql or "minimum cgpa" in ql:
        extras.append("Requirements for the award of Degree minimum CGPA 5.25")

    return f"{q} {' '.join(extras)}".strip() if extras else q


class HybridRetriever:
    """Thread-safe lazy loader for embedding model, ChromaDB/NumPy vector store, and BM25 index."""

    def __init__(self) -> None:
        self._chunks_by_id: dict[str, dict[str, Any]] = {}
        self._chunks_list: list[dict[str, Any]] = []
        self._bm25: Any = None
        self._bm25_ids: list[str] = []
        self._embed_model: Any = None
        self._chroma_col: Any = None
        self._numpy_embeddings: np.ndarray | None = None
        self._vector_backend: str = "chromadb"
        self._loaded: bool = False

    def reload(self) -> None:
        """Reload all index artifacts from disk after ingestion."""
        self._loaded = False
        self._chunks_by_id.clear()
        self._chunks_list.clear()
        self._bm25 = None
        self._bm25_ids.clear()
        self._chroma_col = None
        self._numpy_embeddings = None
        self.ensure_loaded()

    def ensure_loaded(self) -> None:
        if self._loaded:
            return
        if not CHUNKS_CACHE_PATH.exists():
            raise RuntimeError("Chunks index not found. Run ingestion first.")

        with open(CHUNKS_CACHE_PATH, "r", encoding="utf-8") as f:
            self._chunks_list = json.load(f)
        self._chunks_by_id = {c["chunk_id"]: c for c in self._chunks_list}

        if BM25_CACHE_PATH.exists():
            with open(BM25_CACHE_PATH, "rb") as f:
                bm25_data = pickle.load(f)
            self._bm25 = bm25_data["bm25"]
            self._bm25_ids = bm25_data["chunk_ids"]

        meta = load_ingestion_meta() or {}
        self._vector_backend = meta.get("vector_backend", "chromadb")

        if self._vector_backend == "chromadb":
            try:
                import chromadb
                client = chromadb.PersistentClient(path=str(CHROMA_DIR))
                self._chroma_col = client.get_collection(name=CHROMA_COLLECTION_NAME)
            except Exception as exc:
                logger.warning("Failed to open ChromaDB (%s); checking NumPy fallback.", exc)
                self._vector_backend = "numpy_cosine"

        if self._vector_backend == "numpy_cosine":
            npy_path = VECTORSTORE_DIR / "embeddings.npy"
            if npy_path.exists():
                self._numpy_embeddings = np.load(npy_path)

        if self._embed_model is None:
            try:
                from .embeddings import MiniLMEmbedder
                self._embed_model = MiniLMEmbedder(EMBEDDING_MODEL_NAME)
            except Exception as exc:
                logger.warning(
                    "Local embedding model unavailable (%s); continuing with BM25 keyword retrieval.",
                    exc,
                )
                self._embed_model = None

        self._loaded = True
        logger.info(
            "HybridRetriever loaded: %d chunks, backend=%s, bm25=%s",
            len(self._chunks_list),
            self._vector_backend,
            self._bm25 is not None,
        )

    def _dense_search(self, query: str, top_k: int) -> list[tuple[str, float]]:
        if self._embed_model is None:
            return []
        try:
            q_vec = self._embed_model.encode([query])[0]
        except (ImportError, ModuleNotFoundError) as exc:
            logger.info("Local dense embedder unavailable (%s); using BM25 retrieval on serverless runtime.", exc)
            self._embed_model = None
            return []
        except Exception as exc:
            logger.warning("Dense query embedding failed (%s); falling back to BM25 results.", exc)
            return []
        if self._vector_backend == "chromadb" and self._chroma_col is not None:
            n_results = min(top_k, self._chroma_col.count())
            if n_results <= 0:
                return []
            res = self._chroma_col.query(
                query_embeddings=[q_vec.tolist()],
                n_results=n_results,
                include=["distances"],
            )
            ids = res.get("ids", [[]])[0]
            dists = res.get("distances", [[]])[0]
            # Chroma cosine distance -> similarity = 1 - distance
            return [(cid, max(0.0, 1.0 - float(d))) for cid, d in zip(ids, dists)]

        if self._numpy_embeddings is not None and len(self._chunks_list) > 0:
            scores = self._numpy_embeddings @ q_vec
            order = np.argsort(-scores)[:top_k]
            return [(self._chunks_list[int(i)]["chunk_id"], float(scores[int(i)])) for i in order]
        return []

    def _bm25_search(self, query: str, top_k: int) -> list[tuple[str, float]]:
        if self._bm25 is None or not self._bm25_ids:
            return []
        query_stops = {
            "is", "am", "are", "be", "in", "on", "at", "by", "of", "to", "as",
            "an", "or", "if", "so", "it", "up", "no", "my", "me", "we", "he",
            "she", "do", "does", "did", "can", "may", "many", "more", "than",
            "about", "tell", "give", "much", "also", "then",
        }
        tokens = [t for t in tokenize_for_bm25(query) if t not in query_stops]
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        order = np.argsort(-scores)[:top_k]
        results: list[tuple[str, float]] = []
        for idx in order:
            sc = float(scores[int(idx)])
            if sc > 0:
                results.append((self._bm25_ids[int(idx)], sc))
        return results

    def _is_near_duplicate(self, text_a: str, text_b: str, threshold: float = 0.85) -> bool:
        ta = set(tokenize_for_bm25(text_a))
        tb = set(tokenize_for_bm25(text_b))
        if not ta or not tb:
            return False
        overlap = len(ta & tb) / min(len(ta), len(tb))
        return overlap >= threshold

    def retrieve(
        self,
        query: str,
        top_k: int = FINAL_TOP_K,
        dense_k: int = DENSE_TOP_K,
        bm25_k: int = BM25_TOP_K,
    ) -> dict[str, Any]:
        """Run hybrid retrieval (Dense + BM25 + Weighted Reciprocal Rank Fusion + Deduplication)."""
        self.ensure_loaded()
        expanded_query = _expand_query_for_retrieval(query)

        # Retrieve using both raw query and expanded query signals cleanly
        dense_hits = self._dense_search(expanded_query, dense_k)
        bm25_hits = self._bm25_search(expanded_query, bm25_k)

        # Also merge direct raw-query dense/BM25 top hits to avoid drift from expansion
        if expanded_query != query:
            raw_dense = self._dense_search(query, max(4, dense_k // 2))
            raw_bm25 = self._bm25_search(query, max(4, bm25_k // 2))
            dense_map = {cid: sc for cid, sc in dense_hits}
            for cid, sc in raw_dense:
                dense_map[cid] = max(dense_map.get(cid, 0.0), sc)
            dense_hits = sorted(dense_map.items(), key=lambda x: -x[1])[:dense_k + 4]

            bm25_map = {cid: sc for cid, sc in bm25_hits}
            for cid, sc in raw_bm25:
                bm25_map[cid] = max(bm25_map.get(cid, 0.0), sc)
            bm25_hits = sorted(bm25_map.items(), key=lambda x: -x[1])[:bm25_k + 4]

        # Weighted Reciprocal Rank Fusion (RRF)
        dense_weight = 0.55
        bm25_weight = 0.45

        rrf_scores: dict[str, float] = {}
        dense_scores: dict[str, float] = {}
        bm25_scores: dict[str, float] = {}
        sources: dict[str, set[str]] = {}

        for rank, (cid, score) in enumerate(dense_hits, start=1):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + dense_weight * (1.0 / (RRF_K + rank))
            dense_scores[cid] = score
            sources.setdefault(cid, set()).add("semantic")

        for rank, (cid, score) in enumerate(bm25_hits, start=1):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + bm25_weight * (1.0 / (RRF_K + rank))
            bm25_scores[cid] = score
            sources.setdefault(cid, set()).add("keyword")

        # Small tie-breaker boost for chunks that appear in BOTH dense and BM25 rankings
        for cid, match_set in sources.items():
            if len(match_set) == 2:
                rrf_scores[cid] *= 1.12

        ranked_ids = sorted(rrf_scores.keys(), key=lambda cid: -rrf_scores[cid])

        selected: list[dict[str, Any]] = []
        for cid in ranked_ids:
            chunk = self._chunks_by_id.get(cid)
            if not chunk:
                continue
            # Deduplicate near-identical overlapping chunks (never drop tables)
            is_table = bool(chunk.get("metadata", {}).get("has_table"))
            if not is_table and any(
                self._is_near_duplicate(chunk.get("raw_text", ""), prev.get("raw_text", ""))
                for prev in selected
            ):
                continue
            match_types = sorted(sources.get(cid, set()))
            selected.append({
                "chunk_id": cid,
                "text": chunk["text"],
                "raw_text": chunk.get("raw_text", chunk["text"]),
                "metadata": chunk["metadata"],
                "rrf_score": round(rrf_scores[cid], 5),
                "dense_score": round(dense_scores.get(cid, 0.0), 4),
                "bm25_score": round(bm25_scores.get(cid, 0.0), 4),
                "match_type": "hybrid" if len(match_types) == 2 else (match_types[0] if match_types else "semantic"),
            })
            if len(selected) >= top_k:
                break

        max_dense = max((c["dense_score"] for c in selected), default=0.0)
        max_bm25 = max((c["bm25_score"] for c in selected), default=0.0)

        return {
            "chunks": selected,
            "stats": {
                "dense_candidates": len(dense_hits),
                "bm25_candidates": len(bm25_hits),
                "fused_unique": len(ranked_ids),
                "returned": len(selected),
                "max_dense_score": round(max_dense, 4),
                "max_bm25_score": round(max_bm25, 4),
                "dense_available": bool(dense_hits),
                "vector_backend": self._vector_backend,
                "embedding_model": EMBEDDING_MODEL_NAME,
            },
        }
