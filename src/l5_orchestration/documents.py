"""A file the user attached, to ask about in this conversation."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

from src.l7_memory.retrieval import content_tokens
from src.shared.utils import get_setting

_CHUNK = 1500


@dataclass(frozen=True)
class Document:
    name: str
    text: str
    pages: int = 0


class UnreadableDocument(ValueError):
    """The message names a ``system_messages`` key that says why."""


def _limit(key: str, default: int) -> int:
    return int(get_setting("documents", key, default=default))


def read(name: str, data: bytes) -> Document:
    """The text of a PDF, Word or plain text file."""
    if len(data) > _limit("max_bytes", 8_000_000):
        raise UnreadableDocument("document_too_big")
    suffix = Path(name).suffix.lower()
    pages = 0
    try:
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            pages = len(reader.pages)
            parts = (
                reader.pages[i].extract_text() or ""
                for i in range(min(pages, _limit("max_pages", 200)))
            )
            text = "\n".join(parts)
        elif suffix == ".docx":
            from docx import Document as Docx

            text = "\n".join(p.text for p in Docx(io.BytesIO(data)).paragraphs)
        else:
            if b"\0" in data:
                raise UnreadableDocument("document_unknown_type")
            text = data.decode("utf-8")
    except UnreadableDocument:
        raise
    except UnicodeDecodeError as exc:
        raise UnreadableDocument("document_unknown_type") from exc
    except Exception as exc:
        raise UnreadableDocument("document_damaged") from exc
    if not text.strip():
        # A scanned PDF holds pictures of text, not text.
        raise UnreadableDocument("document_no_text")
    return Document(name[:120], text.strip(), pages)


def fits(document: Document) -> bool:
    """Does the whole document go into every prompt?"""
    return len(document.text) <= _limit("context_chars", 12000)


def excerpt(document: Document, question: str) -> str:
    """The whole text, or the parts of a long one that share words with ``question``.

    shortcut: word overlap, no embeddings; use the vector store if long files miss.
    """
    if fits(document):
        return document.text
    chunks = [document.text[i : i + _CHUNK] for i in range(0, len(document.text), _CHUNK)]
    wanted = content_tokens(question)
    # The opening usually says what the file is; then best match, then reading order.
    ranked = sorted(
        range(1, len(chunks)), key=lambda i: (-len(wanted & content_tokens(chunks[i])), i)
    )
    keep = [0, *ranked][: max(1, _limit("context_chars", 12000) // _CHUNK)]
    return "\n[...]\n".join(chunks[i] for i in sorted(keep))
