"""Shared text utilities.

``split_chunks`` is the single sentence-splitting core used by both the
streaming path (L3) and the full-reply path (L8). One core, two adapters,
so the two layers can never drift apart again.
"""

from __future__ import annotations

import re

# Words that end with a period but do not end a sentence.
_ABBREVIATIONS = frozenset(
    {
        "dr",
        "mr",
        "mrs",
        "ms",
        "prof",
        "sr",
        "jr",
        "st",
        "mt",
        "vs",
        "etc",
        "e.g",
        "i.e",
        "cf",
        "no",
        "vol",
        "fig",
        "dept",
        "approx",
        "appt",
        "gov",
        "sen",
        "rep",
        "gen",
        "col",
        "capt",
        "lt",
        "sgt",
        "govt",
        "inc",
        "ltd",
        "co",
        "corp",
        "jan",
        "feb",
        "mar",
        "apr",
        "jun",
        "jul",
        "aug",
        "sep",
        "sept",
        "oct",
        "nov",
        "dec",
        "mon",
        "tue",
        "wed",
        "thu",
        "fri",
        "sat",
        "sun",
        "a.m",
        "p.m",
        "u.s",
        "u.k",
        "u.s.a",
        "ph.d",
        "b.a",
        "m.a",
    }
)

_PUNCT = frozenset(".!?。！？")
_CLOSERS = frozenset("\"'”’)]")
_LIST_NUMBER = re.compile(r"(?:^|\n)\s*\d+$")
_CLAUSE_END = re.compile(r"[,;:—–]\s+")
_WORD_BEFORE = re.compile(r"([A-Za-z.]+)$")


def _is_abbreviation(text: str, punct_index: int) -> bool:
    """True if the period at ``punct_index`` follows an abbreviation."""
    match = _WORD_BEFORE.search(text[:punct_index])
    return match is not None and match.group(1).lower() in _ABBREVIATIONS


def split_chunks(text: str) -> list[str]:
    """Split ``text`` into prefix-preserving chunks.

    ``"".join(result) == text`` always holds. A chunk ends at a sentence
    boundary (``. ! ?`` plus CJK stops, or a newline — the newline is kept
    in the chunk). Boundaries are suppressed after abbreviations
    (``Dr.`` ``etc.``), in numbers and list markers (``3.14`` ``1. item``), and
    inside URLs and filenames (``example.com``), so none of them split. A closing
    quote or bracket stays with its sentence. The final chunk may be an
    incomplete trailing fragment.

    ``;`` and ``:`` are deliberately NOT boundaries.
    """
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        char = text[i]
        if char == "\n":
            chunks.append(text[start : i + 1])
            start = i + 1
        elif char in _CLOSERS and i > start and text[i - 1] in _PUNCT:
            if i + 1 < n and text[i + 1].isspace():
                chunks.append(text[start : i + 1])
                start = i + 1
        elif char in _PUNCT:
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt in _PUNCT:
                pass  # punctuation run ("..." / "?!"): split at the last one
            elif nxt in _CLOSERS and nxt:
                pass  # the closing quote or bracket ends the sentence
            elif char == "." and _LIST_NUMBER.search(text[start:i]):
                pass  # "1. item": a list marker
            elif char in ".!?" and nxt.isascii() and (nxt.isalnum() or nxt in "/_"):
                pass  # inside a URL or filename ("example.com", "watch?v=1")
            elif char == "." and _is_abbreviation(text, i):
                pass  # "Dr." / "e.g." etc.
            else:
                chunks.append(text[start : i + 1])
                start = i + 1
        i += 1
    if start < n:
        chunks.append(text[start:])
    return chunks


def split_complete_sentences(text: str) -> tuple[list[str], str]:
    """Streaming contract: return ``(done, remainder)``.

    ``done`` never contains the trailing partial sentence — it stays in
    ``remainder`` for the next call. Leading/trailing spaces around the
    split are consumed; newlines inside a sentence are kept.
    """
    chunks = split_chunks(text)
    if len(chunks) <= 1:
        return [], text
    done = [chunk.lstrip(" \t") for chunk in chunks[:-1]]
    rest = chunks[-1].lstrip(" \t")
    return done, rest


def split_first_clause(text: str, min_chars: int) -> list[str]:
    """Cut ``text`` once, at the first clause break past ``min_chars``.

    Returns the text whole when there is no such break, or when either part
    would be too short to sound natural on its own.
    """
    if min_chars > 0:
        for match in _CLAUSE_END.finditer(text, min_chars):
            if len(text) - match.end() < min_chars:
                break
            return [text[: match.end()].rstrip(), text[match.end() :]]
    return [text]


def split_speech_sentences(text: str) -> list[str]:
    """Full-reply contract: complete sentences only.

    The trailing partial fragment is excluded (same as the historic
    ``TTSEngine.split_sentences`` behaviour).
    """
    chunks = split_chunks(text)
    if not chunks:
        return []
    complete = chunks[:-1]
    last = chunks[-1]
    if last and (last.rstrip("".join(_CLOSERS))[-1:] in _PUNCT or last.endswith("\n")):
        complete.append(last)
    return complete
