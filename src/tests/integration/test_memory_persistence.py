"""Integration test: memory persistence across sessions (L7)."""

from __future__ import annotations

import pytest

from src.l7_memory.sqlite_manager import SQLiteManager


@pytest.mark.integration
class TestMemoryPersistence:
    def test_preferences_survive_reopen(self, tmp_path):
        db = tmp_path / "casper.db"
        manager = SQLiteManager(str(db))
        manager.set_preference("framework", "tailwind")
        manager.close()

        reopened = SQLiteManager(str(db))
        assert reopened.get_preference("framework") == "tailwind"
        reopened.close()

    def test_task_history_records(self, tmp_path):
        db = tmp_path / "casper.db"
        manager = SQLiteManager(str(db))
        task_id = manager.record_task("test task", "ok")
        tasks = manager.recent_tasks(limit=5)
        assert any(t[0] == task_id for t in tasks)
        manager.close()
