"""Coding artifacts: saved scripts and run history.

Generated scripts are stored under the configured artifacts directory and
indexed in a small JSON history file so the UI can offer downloads and show
recent coding runs.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import UTC, datetime
from pathlib import Path

from src.shared.data_structures import CodingArtifact
from src.shared.logging_config import get_logger
from src.shared.utils import ensure_dir, get_setting, project_path

logger = get_logger("casper.l6.artifacts")


class CodingArtifactStore:
    """Persist generated scripts and a bounded JSON run history."""

    def __init__(
        self,
        scripts_dir: Path | None = None,
        history_file: Path | None = None,
    ) -> None:
        self.scripts_dir = scripts_dir or self._configured_path(
            "coding_artifacts_dir", "data/artifacts/scripts"
        )
        self.history_file = history_file or self._configured_path(
            "coding_history_file", "data/artifacts/coding_history.json"
        )
        self._lock = threading.RLock()

    @staticmethod
    def _configured_path(key: str, default: str) -> Path:
        configured = Path(str(get_setting("storage", key, default=default)))
        return configured if configured.is_absolute() else project_path(str(configured))

    def _config(self) -> dict[str, object]:
        config = get_setting("coding", "artifacts", default={}) or {}
        return config if isinstance(config, dict) else {}

    def _slug(self, task: str) -> str:
        max_words = int(str(self._config().get("filename_max_words", 6)))
        words = re.findall(r"[A-Za-z0-9]+", task.lower())[:max_words]
        slug = "_".join(words) or "script"
        return slug[:48]

    def save(
        self,
        *,
        task: str,
        code: str,
        success: bool,
        output: str = "",
    ) -> CodingArtifact | None:
        if not code.strip():
            return None
        with self._lock:
            try:
                ensure_dir(self.scripts_dir)
                now = datetime.now(UTC)
                name = f"{now:%Y%m%d_%H%M%S}_{self._slug(task)}.py"
                path = self.scripts_dir / name
                path.write_text(code.strip() + "\n", encoding="utf-8")
                artifact = CodingArtifact(
                    name=name,
                    url=f"/artifacts/{name}",
                    task=task.strip(),
                    created_at=now.isoformat(),
                    success=success,
                    output_preview=output.strip()[:200],
                )
                history = [entry for entry in self.history() if entry["name"] != name]
                history.insert(0, artifact)
                max_history = int(str(self._config().get("max_history", 20)))
                self.history_file.parent.mkdir(parents=True, exist_ok=True)
                self.history_file.write_text(
                    json.dumps(history[:max_history], indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                return artifact
            except OSError as exc:
                logger.warning("Could not save coding artifact: %s", exc)
                return None

    def history(self, limit: int | None = None) -> list[CodingArtifact]:
        try:
            data = json.loads(self.history_file.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return []
        if not isinstance(data, list):
            return []
        entries: list[CodingArtifact] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", ""))
            if not name:
                continue
            entries.append(
                CodingArtifact(
                    name=name,
                    url=str(item.get("url", f"/artifacts/{name}")),
                    task=str(item.get("task", "")),
                    created_at=str(item.get("created_at", "")),
                    success=bool(item.get("success", False)),
                    output_preview=str(item.get("output_preview", "")),
                )
            )
        return entries[:limit] if limit else entries

    def path_for(self, name: str) -> Path | None:
        """Resolve a history name to a safe path inside the scripts dir."""
        if name != Path(name).name or not name.endswith(".py"):
            return None
        if not any(entry["name"] == name for entry in self.history()):
            return None
        return self.scripts_dir / name


def get_artifact_store() -> CodingArtifactStore:
    """Process-wide store with config-driven paths."""
    global _store
    if _store is None:
        _store = CodingArtifactStore()
    return _store


_store: CodingArtifactStore | None = None
