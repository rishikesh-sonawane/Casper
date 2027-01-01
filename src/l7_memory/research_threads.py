"""Obsidian-backed research thread memory.

Threads keep a bounded, resumable record of recent research topics so the
assistant can switch topics and later return to an earlier thread without
losing its query, answer, or sources.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import TypedDict

from src.shared.data_structures import ResearchSource
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, load_json, project_path

logger = get_logger("casper.l7.research_threads")


class ResearchThread(TypedDict):
    key: str
    topic: str
    query: str
    answer: str
    sources: list[ResearchSource]
    updated_at: float


class ResearchThreadStore:
    """Store research threads as a JSON block in an Obsidian note."""

    def __init__(self, note_path: Path | None = None) -> None:
        self._lock = threading.RLock()
        self._path = note_path or self._default_path()
        self._threads: list[ResearchThread] = self._load()

    @staticmethod
    def _default_path() -> Path:
        vault = Path(
            str(get_setting("storage", "obsidian_vault_path", default="data/obsidian_vault"))
        )
        if not vault.is_absolute():
            vault = project_path(str(vault))
        return vault / str(
            get_setting("storage", "research_threads_note", default="Research Threads.md")
        )

    def _config(self) -> dict[str, object]:
        config = get_setting("memory", "research_threads", default={}) or {}
        return config if isinstance(config, dict) else {}

    def _load(self) -> list[ResearchThread]:
        try:
            text = self._path.read_text(encoding="utf-8")
        except OSError:
            return []
        match = re.search(r"```json\s*\n(.*?)\n```", text, re.DOTALL)
        if not match:
            return []
        try:
            data = json.loads(match.group(1))
        except (ValueError, TypeError):
            logger.warning("Ignoring malformed research thread note: %s", self._path)
            return []
        if not isinstance(data, list):
            return []
        threads: list[ResearchThread] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key", ""))
            if not key:
                continue
            threads.append(
                ResearchThread(
                    key=key,
                    topic=str(item.get("topic", key)),
                    query=str(item.get("query", "")),
                    answer=str(item.get("answer", "")),
                    sources=[
                        ResearchSource(
                            title=str(source.get("title", "Source")),
                            url=str(source.get("url", "")),
                            confidence=float(source.get("confidence", 0.0)),
                        )
                        for source in item.get("sources", [])
                        if isinstance(source, dict)
                    ],
                    updated_at=float(item.get("updated_at", 0.0)),
                )
            )
        return threads

    def _save(self) -> None:
        payload = json.dumps(self._threads, indent=2, ensure_ascii=False)
        text = (
            "# Research Threads\n\n"
            "Casper stores recent research threads here so it can resume them later.\n\n"
            f"```json\n{payload}\n```\n"
        )
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(text, encoding="utf-8")

    def _prune(self) -> None:
        config = self._config()
        max_threads = int(str(config.get("max_threads", 6)))
        ttl_days = int(str(config.get("ttl_days", 30)))
        cutoff = time.time() - ttl_days * 86400
        self._threads = [t for t in self._threads if t["updated_at"] >= cutoff][:max_threads]

    def upsert(
        self,
        *,
        key: str,
        topic: str,
        query: str,
        answer: str,
        sources: list[ResearchSource],
    ) -> None:
        with self._lock:
            thread = ResearchThread(
                key=key,
                topic=topic,
                query=query,
                answer=answer,
                sources=list(sources),
                updated_at=time.time(),
            )
            self._threads = [t for t in self._threads if t["key"] != key]
            self._threads.insert(0, thread)
            self._prune()
            self._save()

    @staticmethod
    def _copy(thread: ResearchThread) -> ResearchThread:
        return ResearchThread(
            key=thread["key"],
            topic=thread["topic"],
            query=thread["query"],
            answer=thread["answer"],
            sources=list(thread["sources"]),
            updated_at=thread["updated_at"],
        )

    def latest(self) -> ResearchThread | None:
        with self._lock:
            return self._copy(self._threads[0]) if self._threads else None

    def find(self, text: str, *, explicit: bool = False) -> ResearchThread | None:
        config = self._config()
        threshold = float(str(config.get("match_threshold", 0.3)))
        if explicit:
            threshold *= 0.5
        try:
            stopwords = {
                str(word)
                for word in load_json(project_path("config", "research_topics.json")).get(
                    "stopwords", []
                )
            }
        except (OSError, ValueError):
            stopwords = set()
        # Interjections and acknowledgements carry no topic: "yeah sure" once
        # scored 1.0 against a garbled thread and re-ran its query.
        ignored_config = self._config().get("ignored_tokens", [])
        ignored = (
            {str(word).lower() for word in ignored_config}
            if isinstance(ignored_config, list)
            else set()
        )
        tokens = {
            word
            for word in re.findall(r"[a-z0-9]+", text.lower())
            if word not in stopwords and word not in ignored and len(word) > 1
        }
        if not tokens:
            return None
        best: ResearchThread | None = None
        best_score = 0.0
        with self._lock:
            for thread in self._threads:
                topic_tokens = {
                    word
                    for word in re.findall(
                        r"[a-z0-9]+", f"{thread['topic']} {thread['query']}".lower()
                    )
                    if word not in stopwords and len(word) > 1
                }
                score = len(tokens & topic_tokens) / max(1, len(tokens))
                if score > best_score:
                    best, best_score = thread, score
        return self._copy(best) if best and best_score >= threshold else None
