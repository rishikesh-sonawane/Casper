"""Layer 4: Core routing decision engine (<50ms pre-filter).

Decides whether a command should go DIRECT_EXEC (regex match) or to the
SUPERVISOR for heavy reasoning.
"""

from __future__ import annotations

import logging

from src.l4_router.pattern_matcher import PatternMatcher
from src.shared.data_structures import RouterDecision, RouterResult
from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l4.router")


class SmartRouter:
    """Routes an incoming command to DIRECT_EXEC or SUPERVISOR."""

    def __init__(self) -> None:
        self.matcher = PatternMatcher()

    def route(self, text: str) -> RouterResult:
        match = self.matcher.match(text)
        if match is not None:
            return RouterResult(route=RouterDecision.DIRECT, pattern=match, confidence=1.0)
        return RouterResult(route=RouterDecision.SUPERVISOR, pattern=None, confidence=0.0)
