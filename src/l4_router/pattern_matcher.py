"""Layer 4: Regex-based command pattern definitions.

Defines the fast, deterministic patterns that route commands directly to
system execution without invoking a model.
"""

from __future__ import annotations

import logging
import re

from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l4.patterns")

# Something the user wants read, not launched: a URL, or a domain.
_WEB_TARGET = re.compile(
    r"https?://|www\.|\b[a-z0-9-]+\.(?:com|org|net|io|dev|ai|co|uk|in)\b",
    re.IGNORECASE,
)

# Voice transcripts arrive with filler in front ("Okay, ignore that part. Uh...").
# Strip it before the anchored patterns run so the command behind it still lands.
_LEADING_FILLER = re.compile(
    r"^(?:(?:ok(?:ay)?|so|um+|uh+|er+|ah+|well|right|anyway|actually|hmm+|hey|hi|hello|yo)"
    r"\b[\s,.;!?]*\s*)+",
    re.IGNORECASE,
)
_LEADING_DISCARD = re.compile(
    r"^(?:(?:(?:ignore|forget|scratch|disregard|never\s*mind)\s+(?:that|it|this)\b"
    r"|never\s*mind\b)[^.!?]*[.!?]?\s*)+",
    re.IGNORECASE,
)


# Voice transcripts also lead with a whole conversational clause ("Nothing much
# for you tell me the date and time", "Quick question, what time is it"). These
# phrasings are unambiguous clock requests wherever they sit, so they are
# searched anywhere in the transcript instead of only at the start.
_CLOCK_REQUEST = re.compile(
    r"(?:"
    r"(?:tell|give|remind)\s+me\s+(?:the\s+|today'?s\s+|current\s+)*(?:date|time|day)\b"
    r"(?:\s+(?:and|&)\s+(?:the\s+)?(?:date|time|day)\b)?"
    r"|what(?:'s|\s+is)\s+(?:the\s+)?(?:current\s+|today'?s\s+)?(?:date|time|day)\b"
    r"(?:\s+(?:and|&)\s+(?:the\s+)?(?:date|time|day)\b)?"
    r"|what\s+time\s+is\s+it\b"
    r"|what\s+day\s+is\s+(?:it|today)\b"
    r")"
    # Only the clock, never "the time of the meeting" / "the time difference".
    r"(?:\s+(?:is\s+it|it\s+is|now|right\s+now|today|tonight|currently|please|sir)){0,2}"
    r"\s*[?.!,]*$",
    re.IGNORECASE,
)


def _strip_leading_noise(text: str) -> str:
    """Remove leading interjections and discarded clauses from a transcript."""
    cleaned = text.strip()
    while True:
        stripped = _LEADING_FILLER.sub("", cleaned, count=1)
        stripped = _LEADING_DISCARD.sub("", stripped, count=1).strip()
        if stripped == cleaned or not stripped:
            return cleaned
        cleaned = stripped


class PatternMatcher:
    """Matches incoming text against direct-exec command patterns."""

    def __init__(self) -> None:
        self._patterns: list[tuple[str, re.Pattern[str]]] = [
            ("open_app", re.compile(r"^(open|launch|start)\s+(.+)$", re.IGNORECASE)),
            ("quit_app", re.compile(r"^(quit|close|kill)\s+(.+)$", re.IGNORECASE)),
            ("volume", re.compile(r"^(set|change|adjust)?\s*volume.*$", re.IGNORECASE)),
            ("screenshot", re.compile(r"^(take\s+a\s+)?screenshot$", re.IGNORECASE)),
            ("sleep", re.compile(r"^(go\s+to\s+)?sleep$", re.IGNORECASE)),
            (
                # "What time is it in Tokyo?" — must precede date_time, whose
                # permissive tail would otherwise answer with local time.
                "time_in_place",
                re.compile(
                    r"^(?:(?:and|but|also)[,\s]+)?(?:(?:hey|hi|hello)[,\s]+)?"
                    r"(?:casper[,\s]+)?(?:please\s+)?"
                    r"(?:"
                    r"what\s+time\s+is\s+it(?:\s+there)?"
                    r"|what(?:'s|\s+is)\s+the\s+time"
                    r"|(?:can|could|would)\s+you\s+tell\s+me\s+the\s+time"
                    r"|(?:tell|remind)\s+me\s+the\s+time"
                    r"|(?:the\s+|current\s+)?time"
                    r")"
                    r"\s+(?:right\s+now\s+)?in\s+(?:the\s+)?"
                    r"(?P<place>.+?)\s*(?:right\s+now|now|currently|please)?\s*[?.!]*$",
                    re.IGNORECASE,
                ),
            ),
            (
                "date_time",
                re.compile(
                    # Optional greeting + politeness prefix, so "can you tell me
                    # what is today's date and time" still reaches the clock.
                    r"^(?:(?:hey|hi|hello|ok|okay|yo)[,\s]+)?(?:casper[,\s]+)?"
                    r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?"
                    r"(?:(?:tell|remind)\s+me|let\s+me\s+know)\s+"
                    r"|(?:do|would)\s+you\s+know\s+"
                    r"|(?:tell|remind)\s+me\s+)?"
                    r"(?:what(?:'s|\s+is)?\s+)?(?:the\s+)?(?:current\s+|today'?s\s+)?"
                    r"(?:date|time|day)"
                    r"(?:\s+(?:and|&)\s+(?:the\s+)?(?:date|time|day))?"
                    r"(?:\s+(?:is\s+it|it\s+is|is|now|right\s+now|today|tonight|currently|please)){0,2}"
                    r"\s*[?.!]*$"
                    # "tell me the current date", "current time", "today's date"
                    r"|^(?:(?:hey|hi|hello|ok|okay|yo)[,\s]+)?(?:casper[,\s]+)?(?:tell\s+me\s+)?(?:the\s+)?"
                    r"(?:current|today'?s)\s+(?:date|time|day)\b.*$"
                    r"|^what\s+time\s+(?:is\s+it|it\s+is)\b.*$"
                    r"|^what\s+day\s+(?:is\s+it|is\s+today)\b.*$"
                    r"|^what\s+the\s+(?:date|time|day)\s+is\b.*$"
                    r"|^date\s+and\s+time\b.*$",
                    re.IGNORECASE,
                ),
            ),
        ]

    def match(self, text: str) -> str | None:
        """Return the matched pattern name, or None if no direct match."""
        cleaned = _strip_leading_noise(text)
        for name, pattern in self._patterns:
            found = pattern.match(cleaned)
            if not found:
                continue
            if name in ("open_app", "quit_app") and _WEB_TARGET.search(found.group(2)):
                # "open example.com and tell me the page title" is a page, not an
                # app: AppleScript answered with "Can't get application
                # example.com and tell me the page title". The request belongs to
                # a route that can read the web.
                logger.info("Not an app launch, a web request: %s", cleaned[:80])
                continue
            return name
        if _CLOCK_REQUEST.search(cleaned):
            return "date_time"
        return None
