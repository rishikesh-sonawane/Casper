"""Unit tests for the RAM rule (L5 ModelManager) and its call sites."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from src.l5_orchestration import model_manager as mm
from src.l5_orchestration.model_manager import ModelManager


class _Response:
    def __init__(self, content: str = "ok") -> None:
        self._content = content
        self.text = ""

    def json(self) -> dict[str, Any]:
        return {"message": {"content": self._content}}

    def raise_for_status(self) -> None:
        return None


class _Post:
    """Records Ollama /api/chat posts instead of talking to a server."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(self, url: str, json: dict[str, Any], timeout: float) -> _Response:
        self.calls.append({"url": url, "json": json})
        return _Response()

    def models(self) -> list[tuple[str, Any]]:
        return [(c["json"]["model"], c["json"]["keep_alive"]) for c in self.calls]


@pytest.fixture
def posts(monkeypatch: pytest.MonkeyPatch) -> _Post:
    recorder = _Post()
    monkeypatch.setattr("requests.post", recorder)
    return recorder


@pytest.fixture(autouse=True)
def _fresh_manager(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mm, "_manager", None)


def test_config_drives_the_rule() -> None:
    """The numbers come from config/models.yaml, not code defaults."""
    manager = ModelManager()

    assert manager.max_active_models == 1
    assert manager.ram_budget_gb == 16.0
    assert manager.unload_strategy == "keep_alive_zero"
    assert manager.ram_gb("deepseek-r1:14b") == 9.0
    assert manager.keep_alive("qwen3:8b") == "5m"
    assert manager.keep_alive("qwen2.5-coder:7b") == 0


def test_switching_models_unloads_the_previous_one(posts: _Post) -> None:
    """Research and coder never stay resident together (16GB budget)."""
    manager = ModelManager()

    assert manager.prepare("deepseek-r1:14b") is False
    assert posts.calls == []

    assert manager.prepare("qwen2.5-coder:7b") is True
    assert posts.models() == [("deepseek-r1:14b", 0)]
    assert manager.active_model == "qwen2.5-coder:7b"


def test_same_model_is_not_reloaded(posts: _Post) -> None:
    manager = ModelManager()
    manager.prepare("qwen3:8b")
    manager.prepare("qwen3:8b")

    assert posts.calls == []


def test_rule_can_be_disabled_from_config(monkeypatch: pytest.MonkeyPatch, posts: _Post) -> None:
    monkeypatch.setattr(
        mm,
        "_concurrency_block",
        lambda: ({}, {"max_active_models": 0, "ram_budget_gb": 16}),
    )
    manager = ModelManager()

    assert manager.prepare("qwen3:8b") is False
    assert manager.prepare("deepseek-r1:14b") is False
    assert posts.calls == []


def test_model_above_budget_is_reported(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(
        mm,
        "_concurrency_block",
        lambda: ({"research": {"name": "big:70b", "ram_gb": 20.0}}, {"ram_budget_gb": 16}),
    )
    manager = ModelManager()

    with caplog.at_level(logging.WARNING, logger="casper.l5.models"):
        manager.prepare("big:70b")

    assert "above the 16.0 GB budget" in caplog.text


def test_unknown_model_uses_keep_alive_default(posts: _Post) -> None:
    manager = ModelManager()
    manager.load("mystery:1b")

    assert posts.models() == [("mystery:1b", mm._DEFAULT_KEEP_ALIVE)]


def test_ollama_agent_completion_prepares_the_model(posts: _Post) -> None:
    """AgentLLM's local path swaps models before its own request."""
    from src.l3_llm.agent_llm import AgentLLM

    first = AgentLLM("research", model="deepseek-r1:14b")
    assert first._complete_ollama([{"role": "user", "content": "hi"}]) == "ok"

    posts.calls.clear()
    second = AgentLLM("coding", model="qwen2.5-coder:7b")
    assert second._complete_ollama([{"role": "user", "content": "hi"}]) == "ok"

    assert posts.calls[0]["json"] == {
        "model": "deepseek-r1:14b",
        "messages": [],
        "keep_alive": 0,
    }
    assert posts.calls[1]["json"]["model"] == "qwen2.5-coder:7b"
