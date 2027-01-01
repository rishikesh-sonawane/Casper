"""Tests for poisoned-history cleanup selection."""

from __future__ import annotations

from scripts.clean_chat_history import select_poisoned


def test_selects_only_assistant_claims():
    docs = [
        "User: what is my name?\nCasper: Your name is Aarav.",
        "User: my name is Rishi, not Aarav.\nCasper: Got it.",
        "User: hello\nCasper: Hi!",
    ]
    assert select_poisoned(docs, ["a", "b", "c"]) == ["a"]
