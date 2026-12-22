"""Pretrained all-MiniLM-L6-v2 embedding encoder.

Loads the local `vectorstore/models/all-MiniLM-L6-v2` copy when available for instant
offline startup. Uses direct HuggingFace `transformers` + `torch` mean-pooling + L2
normalization (producing identical 384-dimensional normalized Sentence-Transformers
embeddings) while gracefully avoiding `pyarrow.dataset` DLL blocks on Windows.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Iterable

import numpy as np

from .config import VECTORSTORE_DIR

logger = logging.getLogger(__name__)


def _resolve_model_source(model_name: str) -> str:
    local_dir = VECTORSTORE_DIR / "models" / model_name.split("/")[-1]
    if local_dir.is_dir() and (local_dir / "config.json").exists():
        return str(local_dir)
    if os.path.isdir(model_name):
        return model_name
    if "/" in model_name:
        return model_name
    return f"sentence-transformers/{model_name}"


class MiniLMEmbedder:
    """Lazy-loading embedder for sentence-transformers/all-MiniLM-L6-v2."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name
        self.model_source = _resolve_model_source(model_name)
        self._st_model = None
        self._tokenizer = None
        self._hf_model = None
        self._backend: str | None = None

    def _ensure_loaded(self) -> None:
        if self._backend is not None:
            return

        # Prefer direct transformers+torch when local snapshot exists (fast, zero pyarrow DLL risk)
        use_direct = Path(self.model_source).is_dir()
        if not use_direct:
            try:
                from sentence_transformers import SentenceTransformer

                self._st_model = SentenceTransformer(self.model_name)
                self._backend = "sentence-transformers"
                logger.info("Loaded embedder via sentence-transformers: %s", self.model_name)
                return
            except Exception as exc:
                logger.info(
                    "sentence-transformers unavailable (%s); falling back to transformers+torch.",
                    type(exc).__name__,
                )

        import torch
        from transformers import AutoModel, AutoTokenizer

        is_local = Path(self.model_source).is_dir()
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_source, local_files_only=is_local)
        self._hf_model = AutoModel.from_pretrained(self.model_source, local_files_only=is_local)
        self._hf_model.eval()
        self._backend = "transformers-mean-pool"
        logger.info("Loaded embedder via transformers+torch mean pooling: %s", self.model_source)

    def encode(self, texts: Iterable[str], batch_size: int = 32) -> np.ndarray:
        """Encode texts into L2-normalized float32 embeddings (N, 384)."""
        items = list(texts)
        if not items:
            return np.zeros((0, 384), dtype=np.float32)

        self._ensure_loaded()

        if self._backend == "sentence-transformers" and self._st_model is not None:
            vecs = self._st_model.encode(
                items,
                batch_size=batch_size,
                show_progress_bar=False,
                normalize_embeddings=True,
            )
            return np.asarray(vecs, dtype=np.float32)

        import torch
        import torch.nn.functional as F

        all_vecs: list[np.ndarray] = []
        with torch.no_grad():
            for start in range(0, len(items), batch_size):
                batch = items[start : start + batch_size]
                encoded = self._tokenizer(
                    batch,
                    padding=True,
                    truncation=True,
                    max_length=512,
                    return_tensors="pt",
                )
                output = self._hf_model(**encoded)
                token_embeddings = output[0]
                mask = encoded["attention_mask"].unsqueeze(-1).expand(token_embeddings.size()).float()
                summed = torch.sum(token_embeddings * mask, dim=1)
                counts = torch.clamp(mask.sum(dim=1), min=1e-9)
                pooled = summed / counts
                normalized = F.normalize(pooled, p=2, dim=1)
                all_vecs.append(normalized.cpu().numpy().astype(np.float32))

        return np.vstack(all_vecs)
