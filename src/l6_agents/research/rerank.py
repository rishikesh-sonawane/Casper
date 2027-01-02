"""Research rerank: keep the passages that actually answer the question.

Search ranks pages for clickability, not for answering this turn's question, so
a cross-encoder rescores every passage against the query before anything is sent
to the model. The model is loaded on first use and dropped after five idle
minutes: research must not leave 250 MB of weights resident on a 16 GB machine.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from src.l6_agents.research.extract import Passage
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l6.research.rerank")

Scorer = Callable[[str, list[str]], list[float]]


def _setting(*keys: str, default: Any = None) -> Any:
    return get_setting("research", "rerank", *keys, default=default)


class Reranker:
    """Cross-encoder scoring with lazy load and idle unload.

    ``scorer`` exists for tests: a fake that returns numbers keeps the suite
    offline and keeps a 90 MB model download out of CI.
    """

    def __init__(
        self,
        *,
        model_name: str | None = None,
        idle_unload_s: float | None = None,
        scorer: Scorer | None = None,
    ) -> None:
        self.model_name = str(
            model_name or _setting("model", default="cross-encoder/ms-marco-MiniLM-L-6-v2")
        )
        self.idle_unload_s = float(
            idle_unload_s if idle_unload_s is not None else _setting("idle_unload_s", default=300)
        )
        self._scorer = scorer
        self._model: Any = None
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._unavailable = False

    # ------------------------------------------------------------------ model
    def loaded(self) -> bool:
        return self._model is not None

    def _load(self) -> Any:
        if self._model is not None:
            return self._model
        if self._unavailable:
            return None
        try:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name)
        except Exception as exc:  # noqa: BLE001 — rerank is an optimisation
            # A missing model or weights must not fail a research turn: the
            # pipeline falls back to search order, which is what it had before.
            logger.warning("Reranker %s unavailable: %s", self.model_name, exc)
            self._unavailable = True
            return None
        return self._model

    def unload(self) -> None:
        """Drop the weights (the idle timer calls this too)."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self._model is not None:
                logger.info("Unloading reranker %s after idle", self.model_name)
            self._model = None

    def _arm_timer(self) -> None:
        if self.idle_unload_s <= 0:
            return
        if self._timer is not None:
            self._timer.cancel()
        timer = threading.Timer(self.idle_unload_s, self.unload)
        timer.daemon = True
        timer.start()
        self._timer = timer

    # ------------------------------------------------------------------ score
    def score(self, query: str, passages: list[Passage]) -> list[float]:
        """Relevance of each passage to the query, in the order given.

        One torch model is shared by every thread, and scoring it from two
        threads at once segfaults the interpreter (seen in a deep run, where two
        sub-questions rerank in parallel). The lock serialises load, predict and
        unload, which costs milliseconds because scoring is not the slow part.
        """
        if not passages:
            return []
        if self._scorer is not None:
            return list(self._scorer(query, [passage.text for passage in passages]))
        pairs = [(query, passage.text) for passage in passages]
        with self._lock:
            model = self._load()
            if model is None:
                return [0.0] * len(passages)
            self._arm_timer()
            try:
                raw = model.predict(pairs)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Reranking failed: %s", exc)
                return [0.0] * len(passages)
        return [float(value) for value in raw]

    def rerank(
        self, query: str, passages: list[Passage], *, top_k: int | None = None
    ) -> list[Passage]:
        """Best passages first, capped at ``top_k``."""
        limit = int(top_k if top_k is not None else _setting("top_k", default=6))
        scores = self.score(query, passages)
        if not scores or all(score == 0.0 for score in scores):
            return passages[:limit]
        order = sorted(range(len(passages)), key=lambda position: scores[position], reverse=True)
        return [passages[position] for position in order[:limit]]


_DEFAULT: Reranker | None = None


def get_reranker() -> Reranker:
    """Process-wide reranker, so one model load serves every turn."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Reranker()
    return _DEFAULT


def rerank(query: str, passages: list[Passage], *, top_k: int | None = None) -> list[Passage]:
    """Rerank with the shared reranker (no-op when disabled by config)."""
    if not _setting("enabled", default=True):
        limit = int(top_k if top_k is not None else _setting("top_k", default=6))
        return passages[:limit]
    return get_reranker().rerank(query, passages, top_k=top_k)


__all__ = ["Reranker", "Scorer", "get_reranker", "rerank"]
