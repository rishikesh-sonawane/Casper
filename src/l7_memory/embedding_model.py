"""Layer 7: Embedding generation (384-D).

Uses sentence-transformers all-MiniLM-L6-v2 to produce ChromaDB vectors.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, cast

from src.shared.logging_config import get_logger

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger: logging.Logger = get_logger("casper.l7.embeddings")

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIM = 384


class EmbeddingModel:
    """Generates dense 384-D embeddings for text chunks."""

    def __init__(self) -> None:
        self._encoder: SentenceTransformer | None = None

    def load_model(self) -> None:
        try:
            from sentence_transformers import SentenceTransformer

            self._encoder = SentenceTransformer(EMBEDDING_MODEL)
            logger.info("Embedding model loaded (%d-D)", EMBEDDING_DIM)
        except ImportError as exc:
            logger.warning("sentence-transformers not installed: %s", exc)

    def embed(self, texts: list[str]) -> list[list[float]] | None:
        if self._encoder is None:
            return None
        embeddings = self._encoder.encode(texts)
        return cast("list[list[float]]", embeddings.tolist())
