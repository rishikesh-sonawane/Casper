"""Rolling long-term memory: daily notes → weekly/monthly summaries.

Daily session logs stay the source of truth. This module compiles them into
bounded, deduplicated rollup notes and ranks those bullets for retrieval so
old context can resurface weeks later without replaying every raw turn.
"""

from __future__ import annotations

import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.l7_memory.vault_memory import VaultMemory
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, get_system_prompt, load_json, project_path

logger = get_logger("casper.l7.rolling")


class RollingMemory:
    """Build and query rolled-up memory notes inside the Obsidian vault."""

    def __init__(self, vault: VaultMemory | None = None) -> None:
        self.vault = vault or VaultMemory()
        self._lock = threading.RLock()

    def _config(self) -> dict[str, Any]:
        config = get_setting("memory", "long_term", default={}) or {}
        return config if isinstance(config, dict) else {}

    def _enabled(self) -> bool:
        return bool(self._config().get("enabled", True))

    def _daily_dir(self) -> Path:
        configured = str(get_setting("storage", "daily_log_dir", default="") or "")
        target = self.vault.vault_path / configured if configured else self.vault.vault_path
        return target

    def _daily_notes(self) -> list[tuple[datetime, Path]]:
        notes: list[tuple[datetime, Path]] = []
        for path in self._daily_dir().glob("*.md"):
            stem = path.stem
            try:
                day = datetime.strptime(stem, "%Y-%m-%d").replace(tzinfo=UTC)
            except ValueError:
                continue
            notes.append((day, path))
        return sorted(notes)

    @staticmethod
    def _key(day: datetime, period: str) -> str:
        if period == "weekly":
            iso = day.isocalendar()
            return f"{iso.year:04d}-W{iso.week:02d}"
        return f"{day.year:04d}-{day.month:02d}"

    @staticmethod
    def _key_date(key: str) -> datetime | None:
        try:
            if "W" in key:
                year, week = key.split("-W", 1)
                return datetime.fromisocalendar(int(year), int(week), 1).replace(tzinfo=UTC)
            year, month = key.split("-", 1)
            return datetime(int(year), int(month), 1, tzinfo=UTC)
        except (ValueError, TypeError):
            return None

    def _stopwords(self) -> set[str]:
        try:
            data = load_json(project_path("config", "research_topics.json"))
            return {str(word) for word in data.get("stopwords", [])}
        except (OSError, ValueError):
            return set()

    @staticmethod
    def _dedupe(lines: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for line in lines:
            key = re.sub(r"\W+", " ", line.lower()).strip()
            if key and key not in seen:
                seen.add(key)
                out.append(line)
        return out

    def _summarize(self, notes: str, period: str) -> str:
        prompt = get_system_prompt("memory", f"{period}_summary_prompt").format(notes=notes[:8000])
        reply = ""
        try:
            from src.l3_llm.llm_processor import LLMProcessor

            reply = LLMProcessor().generate(prompt).strip()
        except BaseException as exc:  # noqa: BLE001 — offline fallback below
            logger.debug("Long-term %s summary failed: %s", period, exc)
        bullets = [line.strip() for line in reply.splitlines() if line.strip().startswith("- ")]
        if not bullets:
            bullets = [
                f"- {line.strip()}"
                for line in notes.splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]
        max_bullets = int(str(self._config().get("max_bullets", 8)))
        return "\n".join(self._dedupe(bullets)[:max_bullets])

    def _rollup(self, period: str) -> list[Path]:
        config = self._config()
        prefix = str(config.get(f"{period}_note_prefix", f"Memory - {period.capitalize()}"))
        groups: dict[str, list[Path]] = {}
        for day, path in self._daily_notes():
            groups.setdefault(self._key(day, period), []).append(path)
        written: list[Path] = []
        for key, paths in sorted(groups.items()):
            target = self.vault.vault_path / f"{prefix} {key}.md"
            newest_source = max(path.stat().st_mtime for path in paths)
            if target.exists() and target.stat().st_mtime >= newest_source:
                continue
            content = "\n\n".join(
                path.read_text(encoding="utf-8", errors="replace") for path in paths
            )
            summary = self._summarize(content, period)
            sources = ", ".join(path.stem for path in paths)
            target.write_text(
                f"# {prefix} {key}\n\n{summary}\n\nSources: {sources}\n",
                encoding="utf-8",
            )
            written.append(target)
        return written

    def rollup(self) -> list[Path]:
        """Create/update weekly and monthly rollup notes. Returns written paths."""
        if not self._enabled():
            return []
        with self._lock:
            return self._rollup("weekly") + self._rollup("monthly")

    def retrieve(self, query: str, top_k: int | None = None) -> list[str]:
        """Return the most relevant long-term bullets for ``query``."""
        if not self._enabled():
            return []
        config = self._config()
        if top_k is None:
            top_k = int(str(config.get("top_k", 3)))
        half_life = float(str(config.get("recency_half_life_days", 30)))
        boost = float(str(config.get("importance_boost", 0.35)))
        markers = [str(item).lower() for item in config.get("importance_markers", [])]
        stopwords = self._stopwords()
        query_tokens = {
            word
            for word in re.findall(r"[a-z0-9]+", query.lower())
            if word not in stopwords and len(word) > 1
        }
        if not query_tokens:
            return []
        now = datetime.now(UTC)
        scored: list[tuple[float, str]] = []
        prefixes = [
            str(config.get("weekly_note_prefix", "Memory - Week")),
            str(config.get("monthly_note_prefix", "Memory - Month")),
        ]
        for path in sorted(self.vault.vault_path.glob("Memory - *.md")):
            if not any(path.name.startswith(prefix) for prefix in prefixes):
                continue
            key = path.stem.rsplit(" ", 1)[-1]
            key_date = self._key_date(key)
            recency = 0.0
            if key_date is not None:
                age = max(0.0, (now - key_date).days)
                recency = 0.5 ** (age / max(1.0, half_life))
            text = path.read_text(encoding="utf-8", errors="replace")
            for line in text.splitlines():
                if not line.strip().startswith("- "):
                    continue
                bullet = line.strip()
                tokens = {
                    word
                    for word in re.findall(r"[a-z0-9]+", bullet.lower())
                    if word not in stopwords and len(word) > 1
                }
                overlap = len(query_tokens & tokens) / max(1, len(query_tokens))
                if not overlap:
                    continue
                lower = bullet.lower()
                importance = boost if any(marker in lower for marker in markers) else 0.0
                scored.append((overlap + recency * 0.15 + importance, f"{key}: {bullet}"))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [text for _, text in scored[:top_k]]
