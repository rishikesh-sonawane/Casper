"""Research citations: number the passages, then hold the answer to them.

The model is asked to write ``[n]`` after every claim. That request is not
trusted: this module resolves every marker against the passages it was given,
drops every sentence whose markers do not resolve, and reports what fraction of
the answer survived. The number in the trace is therefore measured, not claimed.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from src.l6_agents.research.extract import Passage
from src.shared.data_structures import ResearchSource
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l6.research.cite")

_MARKER = re.compile(r"\[(\d{1,2})\]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_MAX_PASSAGE_CHARS_IN_CONTEXT = 1200


def _setting(*keys: str, default: Any = None) -> Any:
    return get_setting("research", "cite", *keys, default=default)


@dataclass(frozen=True)
class CitationReport:
    """What the post-check found in one answer."""

    text: str
    support: float
    cited: int
    total: int
    dropped: int
    used: list[int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "support": round(self.support, 3),
            "sentences": self.total,
            "cited": self.cited,
            "dropped": self.dropped,
            "used": list(self.used),
        }


def number(passages: list[Passage], *, start: int = 1) -> list[Passage]:
    """Assign the citation index each passage is referred to by.

    ``start`` lets a caller number one section's passages inside a larger
    report, so a marker keeps pointing at the same row of the source table.
    """
    return [
        Passage(
            url=passage.url,
            title=passage.title,
            text=passage.text,
            start=passage.start,
            end=passage.end,
            index=position,
        )
        for position, passage in enumerate(passages, start=start)
    ]


def build_context(passages: list[Passage], *, start: int = 1) -> str:
    """The labelled material the model is allowed to use."""
    blocks: list[str] = []
    for passage in number(passages, start=start):
        text = passage.text[:_MAX_PASSAGE_CHARS_IN_CONTEXT]
        blocks.append(f"[{passage.index}] {passage.title or passage.url}\n{text}")
    return "\n\n".join(blocks)


def sentence_citations(sentence: str, count: int, *, low: int = 1) -> list[int]:
    """Markers in one sentence that point at a passage that exists."""
    found: list[int] = []
    for match in _MARKER.finditer(sentence):
        index = int(match.group(1))
        if low <= index <= count and index not in found:
            found.append(index)
    return found


def audit(
    answer: str, count: int, *, required: bool | None = None, low: int = 1
) -> CitationReport:
    """Drop uncited claims and measure support.

    ``support`` is the share of the answer's sentences that carried a resolvable
    marker *before* pruning, so an answer that had to have half its sentences
    deleted cannot look fully supported. When ``required`` is off the text is
    returned untouched and only the measurement happens.
    """
    require = _setting("required", default=True) if required is None else required
    text = answer.strip()
    if not text:
        return CitationReport(text="", support=0.0, cited=0, total=0, dropped=0, used=[])
    sentences = [part for part in _SENTENCE_END.split(text) if part.strip()]
    kept: list[str] = []
    used: list[int] = []
    cited = 0
    for sentence in sentences:
        markers = sentence_citations(sentence, count, low=low)
        if markers:
            cited += 1
            kept.append(sentence)
            used.extend(index for index in markers if index not in used)
    total = len(sentences)
    support = cited / total if total else 0.0
    dropped = total - len(kept)
    if not require:
        return CitationReport(
            text=text, support=support, cited=cited, total=total, dropped=0, used=used
        )
    if dropped:
        logger.info("Citation post-check dropped %d of %d sentences", dropped, total)
    return CitationReport(
        text=" ".join(kept).strip(),
        support=support,
        cited=cited,
        total=total,
        dropped=dropped,
        used=used,
    )


def sources(
    passages: list[Passage], report: CitationReport, *, start: int = 1
) -> list[ResearchSource]:
    """The pages the answer actually used, in citation order."""
    numbered = number(passages, start=start)
    by_index = {passage.index: passage for passage in numbered}
    ordered = [by_index[index] for index in report.used if index in by_index] or [
        passage for passage in numbered
    ]
    unique: dict[str, ResearchSource] = {}
    for position, passage in enumerate(ordered, start=1):
        if passage.url in unique:
            continue
        unique[passage.url] = ResearchSource(
            title=passage.title or passage.url,
            url=passage.url,
            # Later passages of the same page are cited less prominently.
            confidence=round(max(0.3, 1.0 - (position - 1) * 0.1), 2),
        )
    return list(unique.values())


__all__ = [
    "CitationReport",
    "audit",
    "build_context",
    "number",
    "sentence_citations",
    "sources",
]
