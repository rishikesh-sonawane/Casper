"""Layer 7: relevance policy for memory retrieval.

Vector distance alone cannot separate "related" from "random" in this vault:
the Chroma collections use L2 space, so a genuine recall can score 1.28 while
an unrelated note scores 1.23. Injecting the top-k unconditionally is what let
stale research threads and old session logs leak into every prompt.

Every retrieved item must therefore pass a gate: a strong distance, or a
weaker distance backed by a shared content token. Anything else is dropped —
an empty context is cheaper than an unrelated one.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from src.shared.data_structures import VectorSearchResult
from src.shared.utils import get_setting

_STOPWORDS = frozenset(
    {
        "about",
        "again",
        "all",
        "also",
        "and",
        "any",
        "anything",
        "are",
        "been",
        "before",
        "being",
        "both",
        "but",
        "by",
        "can",
        "casper",
        "could",
        "did",
        "does",
        "doing",
        "done",
        "each",
        "few",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "here",
        "how",
        "however",
        "into",
        "its",
        "just",
        "know",
        "like",
        "many",
        "may",
        "me",
        "might",
        "more",
        "most",
        "much",
        "must",
        "not",
        "now",
        "of",
        "off",
        "once",
        "only",
        "other",
        "our",
        "out",
        "over",
        "own",
        "please",
        "remember",
        "remind",
        "said",
        "same",
        "say",
        "shall",
        "should",
        "since",
        "sir",
        "some",
        "something",
        "such",
        "tell",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "think",
        "this",
        "those",
        "through",
        "too",
        "under",
        "until",
        "very",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "whose",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
    }
)


def _config() -> dict[str, object]:
    config = get_setting("memory", "retrieval", default={}) or {}
    return config if isinstance(config, dict) else {}


def _setting(name: str, default: Any) -> Any:
    value = _config().get(name, default)
    return default if value is None else value


def _string_list(name: str) -> list[str]:
    value = _config().get(name, [])
    return [str(item) for item in value] if isinstance(value, list) else []


def max_distance() -> float:
    """Weakest distance still considered relevant (with token evidence)."""
    return float(str(_setting("max_distance", 1.3)))


def strong_distance() -> float:
    """Distance close enough to be relevant on its own, no token evidence."""
    return float(str(_setting("strong_distance", 1.05)))


def min_overlap_tokens() -> int:
    return int(str(_setting("min_overlap_tokens", 1)))


def max_chars() -> int:
    return int(str(_setting("max_chars", 600)))


def max_explicit_chars() -> int:
    return int(str(_setting("max_explicit_chars", 2000)))


def chat_top_k() -> int:
    return int(str(_setting("chat_top_k", 3)))


def vault_top_k() -> int:
    return int(str(_setting("vault_top_k", 2)))


def content_tokens(text: str) -> set[str]:
    """Meaningful words in ``text`` (lowercase, no stopwords, length > 3)."""
    return {
        word
        for word in re.findall(r"[a-z0-9]+", str(text).lower())
        if len(word) > 3 and word not in _STOPWORDS
    }


def states_fact(document: str, fact: str) -> bool:
    """Does one sentence of ``document`` contain every meaningful word of ``fact``?

    A match deletes a past turn, so a fact with a single such word ("I like
    tea") matches nothing rather than everything that mentions it.
    """

    def words(text: str) -> set[str]:
        found = re.findall(r"[a-z0-9]+", text.lower())
        skip = _STOPWORDS | {"my", "your", "me", "you", "is", "am"}
        return {word for word in found if len(word) > 1 and word not in skip}

    wanted = words(fact)
    sentences = re.split(r"(?<=[.!?])\s+|\n", document)
    return len(wanted) > 1 and any(wanted <= words(sentence) for sentence in sentences)


def is_relevant(query: str, document: str, distance: float) -> bool:
    """Does a retrieved item deserve a place in the prompt?

    Strong distance (nearly identical) always passes; a weaker distance needs
    at least ``min_overlap_tokens`` shared content words with the query.
    """
    if distance <= strong_distance():
        return True
    if distance > max_distance():
        return False
    shared = content_tokens(query) & content_tokens(document)
    return len(shared) >= min_overlap_tokens()


def filtered(
    query: str, results: Sequence[VectorSearchResult], *, limit: int
) -> list[VectorSearchResult]:
    """Keep only relevant results, capped at ``limit``."""
    kept = [
        result
        for result in results
        if is_relevant(query, str(result.get("document") or ""), float(result["distance"]))
    ]
    return kept[:limit]


def excluded_note(source: str) -> bool:
    """True for structural notes that must never be injected as background.

    ``Research Threads.md`` holds raw JSON of past answers and the daily /
    weekly notes are already supplied through their own sections, so letting
    them into generic retrieval recycles stale text as if it were knowledge.
    """
    name = source.rsplit("/", 1)[-1]
    excluded = set(_string_list("exclude_notes"))
    if source in excluded or name in excluded:
        return True
    for pattern in _string_list("exclude_note_patterns"):
        try:
            if re.search(pattern, name):
                return True
        except re.error:
            continue
    return False


def trimmed(text: str, limit: int | None = None) -> str:
    """Collapse whitespace and cut ``text`` to the configured size."""
    cap = limit if limit is not None else max_chars()
    collapsed = re.sub(r"\s+", " ", str(text)).strip()
    return collapsed if len(collapsed) <= cap else collapsed[: cap - 1].rstrip() + "…"
