"""Layer 3: Zero-shot intent classification (transformers).

NOT on the runtime graph's hot path: nlu_parse is a no-op because the
classifier was never loaded in production and always returned chat/0.0.
Kept as an optional experiment; callers must call ``load_model()``
explicitly (downloads typeform/distilbert-base-uncased-mnli).
"""

from __future__ import annotations

import logging
from typing import Any

from src.shared.data_structures import IntentResult
from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l3.intent")

SUPPORTED_INTENTS = {
    "research",
    "coding",
    "browser",
    "mac_control",
    "memory",
    "chat",
}


class IntentExtractor:
    """Zero-shot intent classifier with a confidence threshold."""

    def __init__(self, threshold: float = 0.7) -> None:
        self.threshold = threshold
        self._pipeline: Any | None = None

    def load_model(self) -> None:
        try:
            from transformers import pipeline

            self._pipeline = pipeline(
                "zero-shot-classification", model="typeform/distilbert-base-uncased-mnli"
            )
            logger.info("Intent classifier loaded")
        except ImportError as exc:
            logger.warning("transformers not installed: %s", exc)

    def extract(self, text: str) -> IntentResult:
        if self._pipeline is None:
            return IntentResult(intent="chat", confidence=0.0, entities=[], raw_text=text)
        result = self._pipeline(text, list(SUPPORTED_INTENTS))[0]
        return IntentResult(
            intent=str(result["label"]),
            confidence=float(result["score"]),
            entities=[],
            raw_text=text,
        )
