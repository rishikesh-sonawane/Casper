"""Tests for the configurable Jarvis-style address style."""

from __future__ import annotations

from src.l3_llm.llm_processor import LLMProcessor
from src.shared.utils import apply_persona_address, get_system_prompt


def test_chat_prompt_addresses_user_by_configured_style():
    prompt = LLMProcessor().system_prompt
    assert "sir" in prompt.lower()
    assert "never as the user's name" in prompt.lower()


def test_address_instruction_is_appended_once():
    base = get_system_prompt("chat", "system_prompt")
    once = apply_persona_address(base)
    twice = apply_persona_address(once)
    assert twice == once
    assert once.count("Address the user as") == 1
