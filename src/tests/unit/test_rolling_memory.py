"""Unit tests for rolling long-term memory."""

from __future__ import annotations

from src.l3_llm.llm_processor import LLMProcessor
from src.l7_memory.rolling_memory import RollingMemory
from src.l7_memory.vault_memory import VaultMemory
from src.tests.unit.test_vault_memory import FakeChroma


def test_rollup_creates_weekly_and_monthly_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(
        LLMProcessor,
        "generate",
        staticmethod(
            lambda prompt: "- Decision: use Groq for chat\n" "- User likes jazz\n- User likes jazz"
        ),
    )
    (tmp_path / "2026-11-19.md").write_text(
        "# 2026-11-19\n\n## Session 22:00 UTC\n- Decision: use Groq for chat\n"
    )
    vault = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
    memory = RollingMemory(vault)

    written = memory.rollup()
    names = {path.name for path in written}
    assert any(name.startswith("Memory - Week") for name in names)
    assert any(name.startswith("Memory - Month") for name in names)

    monthly = next(path for path in written if "Month" in path.name)
    content = monthly.read_text(encoding="utf-8")
    assert content.count("User likes jazz") == 1
    assert "Sources: 2026-11-19" in content


def test_retrieve_ranks_relevant_bullets(tmp_path, monkeypatch):
    monkeypatch.setattr(
        LLMProcessor,
        "generate",
        staticmethod(lambda prompt: "- Decision: keep Obsidian as memory\n- User likes jazz"),
    )
    (tmp_path / "2026-11-19.md").write_text("# 2026-11-19\n\n- raw session note\n")
    memory = RollingMemory(VaultMemory(chroma=FakeChroma(), vault_path=tmp_path))
    memory.rollup()

    results = memory.retrieve("what did we decide about memory?", top_k=2)
    assert results
    assert any("Obsidian" in result for result in results)
