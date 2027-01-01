"""Unit tests: SessionLogger + daily log notes (L7)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.l7_memory.session_logger import SessionLogger
from src.l7_memory.vault_memory import VaultMemory
from src.tests.unit.test_vault_memory import FakeChroma


@pytest.fixture
def logger(tmp_path, monkeypatch) -> SessionLogger:
    from src.l3_llm.llm_processor import LLMProcessor

    vault = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
    monkeypatch.setattr(
        LLMProcessor,
        "generate",
        staticmethod(lambda prompt: "- bullet summary"),
    )
    lg = SessionLogger(vault, idle_seconds=9999, max_turns=10)
    lg.start()
    return lg


class TestSessionLogger:
    def test_flushes_one_summary_to_daily_log(self, logger):
        logger.log_turn("hi", "hello")
        logger.log_turn("how are you", "doing great")
        logger.flush()
        day = datetime.now(UTC).date().isoformat()
        content = (logger.vault.vault_path / f"{day}.md").read_text(encoding="utf-8")
        assert "- bullet summary" in content
        assert "# " in content

    def test_stop_skips_long_term_rollup(self, logger, monkeypatch):
        from src.l7_memory import session_logger as module

        class NoRollup:
            def __init__(self, vault):
                pass

            def rollup(self):
                raise AssertionError("rollup must be deferred on shutdown")

        monkeypatch.setattr(module, "RollingMemory", NoRollup)
        logger.log_turn("hi", "hello")
        logger.stop()

    def test_no_turns_means_no_log(self, logger):
        logger.flush()
        assert not list(logger.vault.vault_path.glob("*.md"))

    def test_flush_clears_buffer(self, logger):
        logger.log_turn("a", "b")
        logger.flush()
        logger.log_turn("c", "d")
        logger.flush()
        day = datetime.now(UTC).date().isoformat()
        content = (logger.vault.vault_path / f"{day}.md").read_text(encoding="utf-8")
        assert content.count("## Session") == 2

    def test_flush_refreshes_timeline_canvas(self, logger):
        logger.log_turn("a", "b")
        logger.flush()
        canvas = logger.vault.vault_path / "Timeline.canvas"
        assert canvas.exists()
        assert "nodes" in canvas.read_text(encoding="utf-8")

    def test_new_day_writes_new_log(self, logger):
        logger.log_turn("a", "b")
        logger.flush()
        logger.log_turn("c", "d")
        logger.flush()
        notes = sorted(
            p.name
            for p in logger.vault.vault_path.glob("*.md")
            if len(p.stem) == 10 and p.stem[4] == "-" and p.stem[7] == "-"
        )
        assert len(notes) == 1

    def test_fallback_summary_when_llm_fails(self, tmp_path, monkeypatch):
        from src.l3_llm.llm_processor import LLMProcessor

        vault = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            staticmethod(lambda prompt: (_ for _ in ()).throw(RuntimeError("offline"))),
        )
        lg = SessionLogger(vault, idle_seconds=9999, max_turns=10)
        lg.start()
        lg.log_turn("my name is Rishi", "noted")
        lg.flush()
        day = datetime.now(UTC).date().isoformat()
        content = (vault.vault_path / f"{day}.md").read_text(encoding="utf-8")
        assert "my name is Rishi" in content
        assert "noted" in content

    def test_fallback_summary_on_keyboard_interrupt(self, tmp_path, monkeypatch):
        from src.l3_llm.llm_processor import LLMProcessor

        vault = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            staticmethod(lambda prompt: (_ for _ in ()).throw(KeyboardInterrupt())),
        )
        lg = SessionLogger(vault, idle_seconds=9999, max_turns=10)
        lg.start()
        lg.log_turn("remember jazz", "saved")
        lg.flush()
        day = datetime.now(UTC).date().isoformat()
        content = (vault.vault_path / f"{day}.md").read_text(encoding="utf-8")
        assert "remember jazz" in content
        assert "saved" in content


class TestAppendSessionSummary:
    def test_appends_sections_to_same_note(self, tmp_path):
        vault = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        vault.append_session_summary("first", date="2026-08-20")
        vault.append_session_summary("second", date="2026-08-20")
        content = (tmp_path / "2026-08-20.md").read_text(encoding="utf-8")
        assert content.count("## Session") == 2

    def test_respects_daily_log_subdir(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "src.l7_memory.vault_memory.get_setting",
            lambda *keys, **kw: (
                "Daily Logs" if keys[0] == "storage" and keys[1] == "daily_log_dir" else None
            ),
        )
        vault = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        vault.append_session_summary("hello", date="2026-08-20")
        assert (tmp_path / "Daily Logs" / "2026-08-20.md").exists()
