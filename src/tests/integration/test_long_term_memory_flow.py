"""End-to-end test for long-term rolling memory."""

from __future__ import annotations

from src.l3_llm.llm_processor import LLMProcessor
from src.l7_memory.rolling_memory import RollingMemory
from src.l7_memory.session_logger import SessionLogger
from src.l7_memory.vault_memory import VaultMemory
from src.shared.conversation_context import build_context
from src.tests.unit.test_vault_memory import FakeChroma


def test_session_flush_rolls_up_and_retrieves_long_term_context(tmp_path, monkeypatch):
    monkeypatch.setattr(
        LLMProcessor,
        "generate",
        staticmethod(
            lambda prompt: "- Decision: keep long-term memory in Obsidian\n" "- User likes jazz"
        ),
    )
    vault = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
    logger = SessionLogger(vault, idle_seconds=9999, max_turns=10)
    logger.start()
    logger.log_turn("remember we keep memory in Obsidian", "noted")
    logger.flush()

    rollups = list(tmp_path.glob("Memory - *.md"))
    assert any("Week" in path.name for path in rollups)
    assert any("Month" in path.name for path in rollups)

    hits = RollingMemory(vault).retrieve("where do we keep long-term memory?")
    assert hits
    assert any("Obsidian" in hit for hit in hits)

    context = build_context(long_term=hits)
    assert "LONG-TERM SUMMARIES" in context
    assert "Obsidian" in context
