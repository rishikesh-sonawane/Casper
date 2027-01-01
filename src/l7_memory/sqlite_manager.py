"""Layer 7: SQLite preferences + task history."""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l7.sqlite")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS preferences (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task TEXT NOT NULL,
    result TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


class SQLiteManager:
    """Persists user preferences and task history in ``casper.db``."""

    def __init__(self, db_path: str = "data/sqlite/casper.db") -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def set_preference(self, key: str, value: Any) -> None:
        self._conn.execute(
            "INSERT INTO preferences (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
        self._conn.commit()

    def get_preference(self, key: str, default: Any = None) -> Any:
        row = self._conn.execute("SELECT value FROM preferences WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row[0])
        except json.JSONDecodeError:
            return row[0]

    def all_preferences(self) -> list[tuple[str, Any]]:
        """Return every stored preference as (key, value) pairs."""
        rows = self._conn.execute("SELECT key, value FROM preferences ORDER BY key").fetchall()
        out: list[tuple[str, Any]] = []
        for key, raw in rows:
            try:
                out.append((key, json.loads(raw)))
            except json.JSONDecodeError:
                out.append((key, raw))
        return out

    def record_task(self, task: str, result: str | None = None) -> int:
        cursor = self._conn.execute(
            "INSERT INTO task_history (task, result) VALUES (?, ?)", (task, result)
        )
        self._conn.commit()
        lastrowid = cursor.lastrowid
        assert lastrowid is not None
        return int(lastrowid)

    def recent_tasks(self, limit: int = 20) -> list[tuple[int, str, str | None]]:
        return self._conn.execute(
            "SELECT id, task, result FROM task_history ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()

    def close(self) -> None:
        self._conn.close()
