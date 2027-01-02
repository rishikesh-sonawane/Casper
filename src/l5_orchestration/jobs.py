"""Durable job rows for long tasks (last-plan.md P1).

A deep-research run or a long coding task must survive a restart or a deadline.
Rows live in the existing SQLite database, so the only new thing here is the
bookkeeping, not another store.
"""

from __future__ import annotations

import json
import logging
import queue
import sqlite3
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.shared.utils import get_setting, project_path

logger = logging.getLogger("casper.l5.jobs")

PENDING = "pending"
RUNNING = "running"
DONE = "done"
FAILED = "failed"

_ACTIVE = (PENDING, RUNNING)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    payload     TEXT NOT NULL DEFAULT '{}',
    state       TEXT NOT NULL,
    attempts    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    started_at  TEXT,
    finished_at TEXT,
    result      TEXT,
    error       TEXT
)
"""


def default_db_path() -> Path:
    configured = str(get_setting("storage", "sqlite_db_path", default="data/sqlite/casper.db"))
    return Path(configured) if configured.startswith("/") else project_path(configured)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Job:
    id: str
    kind: str
    payload: dict[str, Any]
    state: str
    attempts: int
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    result: str | None = None
    error: str | None = None

    @property
    def resumable(self) -> bool:
        return self.state in _ACTIVE


class JobStore:
    """Thin SQLite-backed job table. One connection per call keeps it thread-safe."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_db_path()

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        connection.execute(_SCHEMA)
        return connection

    def create(self, kind: str, payload: dict[str, Any] | None = None) -> Job:
        job_id = uuid.uuid4().hex[:12]
        created = _now()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO jobs (id, kind, payload, state, created_at) VALUES (?, ?, ?, ?, ?)",
                (job_id, kind, json.dumps(payload or {}), PENDING, created),
            )
        return Job(
            id=job_id,
            kind=kind,
            payload=payload or {},
            state=PENDING,
            attempts=0,
            created_at=created,
        )

    def start(self, job_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE jobs SET state = ?, attempts = attempts + 1, started_at = ? WHERE id = ?",
                (RUNNING, _now(), job_id),
            )

    def finish(self, job_id: str, result: str = "") -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE jobs SET state = ?, finished_at = ?, result = ?, error = NULL WHERE id = ?",
                (DONE, _now(), result, job_id),
            )

    def fail(self, job_id: str, error: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE jobs SET state = ?, finished_at = ?, error = ? WHERE id = ?",
                (FAILED, _now(), error[:2000], job_id),
            )

    def get(self, job_id: str) -> Job | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._row_to_job(row) if row else None

    def all(self, kind: str | None = None) -> list[Job]:
        query = "SELECT * FROM jobs"
        params: list[Any] = []
        if kind:
            query += " WHERE kind = ?"
            params.append(kind)
        query += " ORDER BY created_at"
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._row_to_job(row) for row in rows]

    def resumable(self, kind: str | None = None) -> list[Job]:
        """Jobs a restart should pick up: pending or left running."""
        query = "SELECT * FROM jobs WHERE state IN (?, ?)"
        params: list[Any] = [PENDING, RUNNING]
        if kind:
            query += " AND kind = ?"
            params.append(kind)
        query += " ORDER BY created_at"
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._row_to_job(row) for row in rows]

    @staticmethod
    def _row_to_job(row: tuple[Any, ...]) -> Job:
        (
            job_id,
            kind,
            payload,
            state,
            attempts,
            created_at,
            started_at,
            finished_at,
            result,
            error,
        ) = row
        try:
            decoded = json.loads(payload)
        except (TypeError, ValueError):
            decoded = {}
        return Job(
            id=str(job_id),
            kind=str(kind),
            payload=decoded if isinstance(decoded, dict) else {},
            state=str(state),
            attempts=int(attempts),
            created_at=str(created_at),
            started_at=started_at,
            finished_at=finished_at,
            result=result,
            error=error,
        )


class JobRunner:
    """One worker thread, one job at a time — the device budget allows no more."""

    def __init__(self, store: JobStore, handlers: dict[str, Callable[[Job], str]]) -> None:
        self.store = store
        self.handlers = handlers
        self._queue: queue.Queue[Job] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def submit(self, job: Job) -> None:
        self._queue.put(job)
        self._ensure_thread()

    def _ensure_thread(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._work, name="casper-jobs", daemon=True)
        self._thread.start()

    def _work(self) -> None:
        while not self._stop.is_set():
            try:
                job = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            self._run_one(job)

    def _run_one(self, job: Job) -> None:
        handler = self.handlers.get(job.kind)
        if handler is None:
            self.store.fail(job.id, f"no handler for kind {job.kind!r}")
            return
        self.store.start(job.id)
        try:
            result = handler(job)
        except Exception as exc:  # noqa: BLE001 - a job failure is recorded, not raised
            logger.warning("Job %s (%s) failed: %s", job.id, job.kind, exc)
            self.store.fail(job.id, f"{type(exc).__name__}: {exc}")
            return
        self.store.finish(job.id, result or "")

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=timeout)
