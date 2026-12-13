"""Embedding generation with sentence-transformers (FR-02).

The model is loaded lazily on first use so application startup stays fast and
unit tests can run without torch installed. Query and document embeddings use
the same model (FR-02.4) and are L2-normalized, matching the Vespa field's
`prenormalized-angular` distance metric.
"""

from __future__ import annotations

from typing import Any

from app.core.errors import AppError

EMBEDDING_DIMENSIONS = 384


class EmbeddingUnavailableError(AppError):
    status_code = 503
    code = "embedding_model_unavailable"


class EmbeddingService:
    """Thread-safe-ish wrapper around a lazily loaded SentenceTransformer.

    encode() is CPU-bound and must be called via anyio.to_thread.run_sync
    from async code to avoid blocking the event loop.
    """

    def __init__(self, model_name: str) -> None:
        self._model_name = model_name
        self._model: Any = None
        self._load_failed = False

    @property
    def model_name(self) -> str:
        return self._model_name

    def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model
        if self._load_failed:
            raise EmbeddingUnavailableError(
                f"Embedding model '{self._model_name}' failed to load earlier"
            )
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            self._load_failed = True
            raise EmbeddingUnavailableError(
                "sentence-transformers is not installed",
                detail=str(exc),
            ) from exc
        try:
            self._model = SentenceTransformer(self._model_name)
        except Exception as exc:
            self._load_failed = True
            raise EmbeddingUnavailableError(
                f"Could not load embedding model '{self._model_name}'",
                detail=str(exc),
            ) from exc
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts; returns L2-normalized float vectors."""
        if not texts:
            return []
        model = self._ensure_model()
        vectors = model.encode(
            texts,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return [vector.tolist() for vector in vectors]

    def embed_document(self, title: str, content: str) -> list[float]:
        """Document embedding: title and content are embedded together."""
        return self.embed_texts([f"{title}\n\n{content}"])[0]

    def embed_query(self, text: str) -> list[float]:
        """Query embedding — same model and dimensionality (FR-02.4)."""
        return self.embed_texts([text])[0]
