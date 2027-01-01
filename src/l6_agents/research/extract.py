"""Research extraction: HTML → clean passages with offsets.

trafilatura decides what the article actually says (boilerplate, nav and ad
blocks out); this module decides where a passage starts and ends inside that
text and remembers the offsets, so a citation can point at a span rather than
at "somewhere on that page".
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from src.l6_agents.research.fetch import FetchedPage
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l6.research.extract")

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Passage:
    """One quotable span of one page.

    ``start``/``end`` address the text returned by :func:`page_text` for this
    page, so a citation can be checked against the page it came from instead of
    trusting the model's copy of it.
    """

    url: str
    title: str
    text: str
    start: int
    end: int
    index: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "url": self.url,
            "title": self.title,
            "start": self.start,
            "end": self.end,
            "text": self.text,
        }


def _setting(*keys: str, default: Any = None) -> Any:
    return get_setting("research", "extract", *keys, default=default)


def page_text(html: str, *, url: str = "") -> str:
    """The main content of a page as plain text ("" when nothing is readable)."""
    try:
        import trafilatura

        text = trafilatura.extract(
            html,
            url=url or None,
            output_format="txt",
            include_comments=False,
            include_tables=True,
            favor_precision=True,
        )
    except Exception as exc:  # noqa: BLE001 — extraction failure is an outcome
        logger.warning("trafilatura failed for %s: %s", url, exc)
        return ""
    return _collapse(str(text or ""))


def _collapse(text: str) -> str:
    """Tidy whitespace without changing what the text says."""
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _split_long(paragraph: str, limit: int) -> list[str]:
    """Break an oversized paragraph on sentence boundaries, then on words."""
    pieces: list[str] = []
    for sentence in _SENTENCE_END.split(paragraph):
        if len(sentence) <= limit:
            pieces.append(sentence)
            continue
        current: list[str] = []
        for word in sentence.split():
            if current and len(" ".join(current)) + len(word) + 1 > limit:
                pieces.append(" ".join(current))
                current = []
            current.append(word)
        if current:
            pieces.append(" ".join(current))
    return pieces


def split_passages(text: str, *, url: str = "", title: str = "") -> list[Passage]:
    """Cut page text into passages of quotable size, keeping exact offsets.

    Paragraphs are the unit, because a paragraph is what a person would quote.
    Short paragraphs are merged up to ``min_passage_chars`` and long ones are
    split at sentence boundaries, so no passage is a stray heading or a wall of
    text the model would paraphrase in one breath.
    """
    minimum = int(_setting("min_passage_chars", default=120))
    maximum = int(_setting("max_passage_chars", default=1200))
    per_page = int(_setting("max_passages_per_page", default=12))
    # (text, start, end) for every paragraph that carries content.
    blocks: list[tuple[str, int, int]] = []
    cursor = 0
    for raw in text.splitlines():
        paragraph = raw.strip()
        if not paragraph:
            continue
        offset = cursor
        cursor += len(paragraph) + 1
        if len(paragraph) <= maximum:
            blocks.append((paragraph, offset, offset + len(paragraph)))
            continue
        for piece in _split_long(paragraph, maximum):
            local = paragraph.find(piece)
            start = offset + (max(local, 0))
            blocks.append((piece, start, start + len(piece)))

    passages: list[Passage] = []
    buffer: list[tuple[str, int, int]] = []

    def flush() -> None:
        nonlocal buffer
        if buffer:
            chunk = " ".join(block[0] for block in buffer)
            if len(chunk) >= minimum:
                passages.append(
                    Passage(
                        url=url,
                        title=title,
                        text=chunk,
                        start=buffer[0][1],
                        end=buffer[-1][2],
                    )
                )
            buffer = []

    for block in blocks:
        buffer.append(block)
        if len(" ".join(item[0] for item in buffer)) >= maximum:
            flush()
    flush()
    return passages[:per_page]


def extract_page(page: FetchedPage) -> list[Passage]:
    """Passages from one fetched page; empty when nothing readable survived."""
    if not page.ok:
        return []
    text = page_text(page.html, url=page.final_url or page.url)
    if not text:
        return []
    passages = split_passages(text, url=page.final_url or page.url, title=page.title)
    logger.info("Extracted %d passages from %s", len(passages), page.url)
    return passages


def extract_pages(pages: list[FetchedPage]) -> list[Passage]:
    """Passages from every page that had one, in page order."""
    passages: list[Passage] = []
    for page in pages:
        passages.extend(extract_page(page))
    return passages


__all__ = ["Passage", "extract_page", "extract_pages", "page_text", "split_passages"]
