"""Ollama embedding client for `bge-m3`.

Why a dedicated client instead of calling `ollama.embed` directly?
------------------------------------------------------------------
Three things must hold for a reproducible index:

1. **One dimension.** The pgvector column is `vector(1024)`. A silent model
   swap that returns 768 numbers would fail at insert time, deep inside a
   batch. The client checks the dimension of every returned vector.
2. **Batching.** Embedding 1,092 articles one request at a time is slow.
   Embedding them in batches keeps the GPU busy without blowing memory.
3. **Caching.** Re-running the build must not re-embed 1,092 unchanged
   articles, and the golden-set evaluator re-embeds the same questions
   repeatedly. Vectors are cached on disk, keyed by model + dimension + text.

The cache stores plain JSON. It is derived data (not a source of truth), lives
under `data/`, and is safe to delete at any time.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DEFAULT_BATCH_SIZE = 16
DEFAULT_TIMEOUT = 120.0
DEFAULT_RETRIES = 2
DEFAULT_BACKOFF = 1.0

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class EmbeddingError(RuntimeError):
    """Any failure to obtain a usable, correctly shaped embedding."""


def _safe_name(value: str) -> str:
    """Make a model name usable as a directory name (`bge-m3:latest`)."""
    return _SAFE_NAME.sub("_", value).strip("_") or "model"


class OllamaEmbedder:
    """Batch embedding client with validation, retry, and a disk cache."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        dimension: int,
        cache_dir: Optional[Path] = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_RETRIES,
        backoff_seconds: float = DEFAULT_BACKOFF,
        client: Optional[httpx.Client] = None,
        sleep=time.sleep,
    ) -> None:
        if dimension <= 0:
            raise ValueError("dimension must be positive")
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")

        self.base_url = base_url.rstrip("/")
        self.model = model
        self.dimension = dimension
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        self._sleep = sleep
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)
        self._model_dir = (
            self.cache_dir / _safe_name(model) / f"d{dimension}"
            if self.cache_dir is not None
            else None
        )
        if self._model_dir is not None:
            self._model_dir.mkdir(parents=True, exist_ok=True)

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "OllamaEmbedder":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    # -- cache -------------------------------------------------------------
    def _cache_key(self, text: str) -> str:
        material = f"{self.model}\x00{self.dimension}\x00{text}".encode("utf-8")
        return hashlib.sha256(material).hexdigest()

    def _cache_path(self, key: str) -> Optional[Path]:
        if self._model_dir is None:
            return None
        return self._model_dir / key[:2] / f"{key}.json"

    def _read_cache(self, key: str) -> Optional[List[float]]:
        path = self._cache_path(key)
        if path is None or not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            vector = payload["vector"]
            if payload.get("model") != self.model:
                return None
            if not self._valid_vector(vector):
                return None
            return [float(value) for value in vector]
        except (OSError, ValueError, KeyError, TypeError):
            # A corrupt or partial cache entry is a miss, never a crash.
            return None

    def _write_cache(self, key: str, vector: Sequence[float]) -> None:
        path = self._cache_path(key)
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"model": self.model, "dimension": self.dimension, "vector": list(vector)}
        )
        temp = path.with_suffix(".tmp")
        temp.write_text(payload, encoding="utf-8")
        os.replace(temp, path)  # atomic on Windows and POSIX

    # -- validation --------------------------------------------------------
    def _valid_vector(self, vector: object) -> bool:
        if not isinstance(vector, (list, tuple)) or len(vector) != self.dimension:
            return False
        for value in vector:
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                return False
            if not math.isfinite(value):
                return False
        return True

    def _validate_batch(self, embeddings: object, expected: int) -> List[List[float]]:
        if not isinstance(embeddings, list) or len(embeddings) != expected:
            size = len(embeddings) if isinstance(embeddings, list) else "?"
            raise EmbeddingError(
                f"Ollama returned {size} embeddings for {expected} inputs"
            )
        for index, vector in enumerate(embeddings):
            if not self._valid_vector(vector):
                actual = len(vector) if isinstance(vector, (list, tuple)) else "?"
                raise EmbeddingError(
                    f"embedding {index} has dimension {actual}, "
                    f"expected {self.dimension} (or contains a non-finite value)"
                )
        return [[float(value) for value in vector] for vector in embeddings]

    # -- HTTP --------------------------------------------------------------
    def _request(self, texts: Sequence[str]) -> List[List[float]]:
        url = f"{self.base_url}/api/embed"
        payload = {"model": self.model, "input": list(texts), "truncate": True}

        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self._client.post(url, json=payload)
            except httpx.TransportError as exc:
                last_error = exc
            else:
                if response.status_code < 400:
                    body = response.json()
                    return self._validate_batch(body.get("embeddings"), len(texts))

                last_error = EmbeddingError(
                    f"Ollama {response.status_code}: {response.text[:300]}"
                )
                if response.status_code not in _RETRYABLE_STATUS:
                    raise last_error

            if attempt < self.max_retries:
                self._sleep(self.backoff_seconds * (2**attempt))

        raise EmbeddingError(f"Ollama embedding failed after retries: {last_error}")

    # -- public API --------------------------------------------------------
    def embed_texts(
        self, texts: Iterable[str], *, use_cache: bool = True
    ) -> List[List[float]]:
        """Embed every text, preserving input order.

        Duplicate texts within a call are embedded once. Empty strings are
        rejected: an empty chunk is a bug upstream, not something to embed.
        """
        items = list(texts)
        for index, text in enumerate(items):
            if not isinstance(text, str):
                raise TypeError(f"text {index} is not a string")
            if not text.strip():
                raise ValueError(f"text {index} is empty")

        if not items:
            return []

        # Group identical texts so the API is called once per unique string.
        pending: Dict[str, List[int]] = {}
        results: List[Optional[List[float]]] = [None] * len(items)

        for index, text in enumerate(items):
            if use_cache:
                vector = self._read_cache(self._cache_key(text))
                if vector is not None:
                    results[index] = vector
                    continue
            pending.setdefault(text, []).append(index)

        unique_texts = list(pending)
        for start in range(0, len(unique_texts), self.batch_size):
            batch = unique_texts[start : start + self.batch_size]
            vectors = self._request(batch)
            for text, vector in zip(batch, vectors):
                if use_cache:
                    self._write_cache(self._cache_key(text), vector)
                for index in pending[text]:
                    results[index] = vector

        missing = [index for index, vector in enumerate(results) if vector is None]
        if missing:  # pragma: no cover - defensive; grouping above guarantees it
            raise EmbeddingError(f"no vector produced for inputs {missing}")
        return [vector for vector in results if vector is not None]

    def embed_query(self, text: str) -> List[float]:
        return self.embed_texts([text])[0]


def from_env(**overrides) -> OllamaEmbedder:
    """Build an embedder from `.env` (or the process environment)."""
    params = {
        "base_url": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        "model": os.getenv("EMBEDDING_MODEL", "bge-m3"),
        "dimension": int(os.getenv("EMBEDDING_DIM", "1024")),
        "cache_dir": Path(
            os.getenv("EMBEDDING_CACHE_DIR", str(ROOT / "data" / "cache"))
        ),
    }
    cache_dir = params["cache_dir"]
    if not cache_dir.is_absolute():
        params["cache_dir"] = ROOT / cache_dir
    params.update(overrides)
    return OllamaEmbedder(**params)
