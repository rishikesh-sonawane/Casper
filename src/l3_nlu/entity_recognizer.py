"""Layer 3: spaCy NER + custom pattern matcher.

Extracts entities (dates, files, apps, websites, languages) from text.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.shared.logging_config import get_logger

if TYPE_CHECKING:
    from spacy.language import Language

logger: logging.Logger = get_logger("casper.l3.entity")

try:
    import spacy
except ImportError:  # pragma: no cover
    spacy = None  # type: ignore[assignment]


class EntityRecognizer:
    """NER over the user's text using spaCy plus custom phrase patterns."""

    def __init__(self) -> None:
        self._nlp: Language | None = None

    def load_model(self) -> None:
        if spacy is None:
            logger.warning("spacy not installed")
            return
        self._nlp = spacy.load("en_core_web_sm")
        logger.info("spaCy model loaded")

    def recognize(self, text: str) -> list[str]:
        if self._nlp is None:
            return []
        doc = self._nlp(text)
        return [ent.text for ent in doc.ents]
