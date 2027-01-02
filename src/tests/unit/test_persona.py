"""Tests for the configurable Jarvis-style address style."""

from __future__ import annotations

import pytest

from src.l3_llm.llm_processor import LLMProcessor
from src.shared import utils
from src.shared.utils import apply_persona_address, get_setting, get_system_prompt


@pytest.fixture
def sir(monkeypatch):
    monkeypatch.setitem(utils.settings()["ui"], "address_style", "sir")


def test_no_form_of_address_unless_chosen():
    assert get_system_prompt("agents", "research", "missing_topic").startswith("Of course. ")
    assert "Address the user as" not in apply_persona_address("Hello.")


def test_local_file_overrides_only_what_it_names(monkeypatch, tmp_path):
    local = tmp_path / "mine.yaml"
    local.write_text("briefing:\n  city: Pune\naudio:\n  qwen3:\n    voice: Vivian\nui:\n")
    monkeypatch.setattr(utils, "local_settings_path", lambda: local)
    monkeypatch.setattr(utils, "_SETTINGS", None)
    assert get_setting("briefing", "city") == "Pune"
    assert get_setting("audio", "qwen3", "voice") == "Vivian"
    assert get_setting("audio", "qwen3", "language") == "English"
    assert get_setting("ui", "fallback_name") == "there"


def test_fixed_lines_use_the_chosen_address(sir):
    assert get_system_prompt("agents", "research", "missing_topic").startswith("Of course, sir. ")


def test_chat_prompt_addresses_user_by_configured_style(sir):
    prompt = LLMProcessor().system_prompt
    assert "sir" in prompt.lower()
    assert "never as the user's name" in prompt.lower()


def test_address_instruction_is_appended_once(sir):
    base = get_system_prompt("chat", "system_prompt")
    once = apply_persona_address(base)
    twice = apply_persona_address(once)
    assert twice == once
    assert once.count("Address the user as") == 1
