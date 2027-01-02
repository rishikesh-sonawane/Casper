"""Unit tests for the specialist-agent LLM adapter (L3)."""

from __future__ import annotations

from importlib import import_module
from types import SimpleNamespace
from typing import Any

import pytest
import requests

from src.l3_llm.agent_llm import AgentLLM
from src.l3_llm.provider import ProviderError
from src.l6_agents.coding_agent.code_generator import CodeGenerator
from src.l6_agents.coding_agent.self_corrector import SelfCorrector
from src.l6_agents.research_agent import ResearchAgent
from src.shared.utils import get_setting


class _FakeResponse:
    def __init__(self, payload: dict[str, Any], status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = ""
        self.encoding = "utf-8"

    def json(self) -> dict[str, Any]:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError("boom", response=self)


class _FakeAgentLLM(AgentLLM):
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.model = "fake"

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
    ) -> str:
        return self.reply


class TestAgentConfig:
    def test_coding_agent_reads_cloud_settings(self):
        llm = AgentLLM("coding")
        assert llm.provider == "gemini"
        assert llm.model == "gemini-3.1-flash-lite"
        assert llm.gateway is not None
        assert llm.gateway.temperature == 0.2
        assert llm.gateway.max_tokens == 1800
        assert llm.gateway.reasoning_effort == "low"
        # The role's own timeout is the per-attempt deadline of its chain.
        assert llm.gateway.entries[0].timeout_s == 120
        assert llm.gateway.role == "coding"

    def test_research_agent_reads_cloud_settings(self):
        llm = AgentLLM("research")
        assert llm.provider == "gemini"
        assert llm.model == "gemini-3.1-flash-lite"
        assert llm.gateway is not None
        assert llm.gateway.max_tokens == 1000
        assert llm.gateway.entries[0].timeout_s == 90

    def test_agent_keeps_the_fallback_chain_behind_it(self):
        llm = AgentLLM("coding")
        assert llm.gateway is not None
        providers = [entry.provider for entry in llm.gateway.entries]
        assert providers[0] == "gemini"
        assert len(providers) > 1

    def test_cloud_complete_returns_content(self, monkeypatch):
        llm = AgentLLM("coding")
        assert llm.gateway is not None

        llm.gateway.completion_fn = lambda **kwargs: SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="print('hi')"))],
            usage=SimpleNamespace(prompt_tokens=5, completion_tokens=3),
        )
        llm.gateway.ledger = None
        assert llm.complete([{"role": "user", "content": "hi"}]) == "print('hi')"
        assert llm.last_usage is not None
        assert llm.last_usage.tokens_in == 5

    def test_legacy_mode_keeps_the_http_client(self, monkeypatch):
        real = get_setting

        def fake_setting(*keys: str, default: Any = None) -> Any:
            if keys == ("llm", "gateway"):
                return "legacy"
            return real(*keys, default=default)

        def fake_post(url: str, **kwargs: Any) -> _FakeResponse:
            return _FakeResponse({"choices": [{"message": {"content": "print('hi')"}}]})

        monkeypatch.setattr("src.l3_llm.agent_llm.get_setting", fake_setting)
        monkeypatch.setenv("GEMINI_API_KEY", "test-key")
        llm = AgentLLM("coding")
        assert llm.gateway is None
        assert llm._client is not None
        monkeypatch.setattr(llm._client._session, "post", fake_post)
        assert llm.complete([{"role": "user", "content": "hi"}]) == "print('hi')"

    def test_ollama_agent_posts_to_native_api(self, monkeypatch):
        def fake_get_setting(*keys: str, default: Any = None) -> Any:
            values = {
                ("llm", "agents", "coding"): {
                    "provider": "ollama",
                    "temperature": 0.1,
                    "max_tokens": 400,
                    "timeout_s": 12,
                },
                ("llm", "provider"): "groq",
                ("ports", "ollama"): 11434,
            }
            return values.get(keys, default)

        captured: dict[str, Any] = {}

        def fake_post(url: str, **kwargs: Any) -> _FakeResponse:
            captured["url"] = url
            captured.update(kwargs)
            return _FakeResponse({"message": {"content": "local ok"}})

        monkeypatch.setattr("src.l3_llm.agent_llm.get_setting", fake_get_setting)
        monkeypatch.setattr("src.l3_llm.agent_llm.requests.post", fake_post)

        llm = AgentLLM("coding")
        assert llm.provider == "ollama"
        assert llm.model == "qwen2.5-coder:7b"
        assert llm.base_url == "http://localhost:11434"
        assert llm.complete([{"role": "user", "content": "hi"}]) == "local ok"
        assert captured["url"] == "http://localhost:11434/api/chat"
        assert captured["json"]["model"] == "qwen2.5-coder:7b"
        assert captured["json"]["stream"] is False
        assert captured["json"]["options"]["num_predict"] == 400

    def test_ollama_failure_raises_provider_error(self, monkeypatch):
        def fake_get_setting(*keys: str, default: Any = None) -> Any:
            if keys == ("llm", "agents", "coding"):
                return {"provider": "ollama"}
            return default

        def fake_post(url: str, **kwargs: Any) -> _FakeResponse:
            raise requests.ConnectionError("offline")

        monkeypatch.setattr("src.l3_llm.agent_llm.get_setting", fake_get_setting)
        monkeypatch.setattr("src.l3_llm.agent_llm.requests.post", fake_post)

        with pytest.raises(ProviderError, match="Ollama agent 'coding' failed"):
            AgentLLM("coding").complete([{"role": "user", "content": "hi"}])


class TestAgentWiring:
    def test_code_generator_strips_fences(self):
        generator = CodeGenerator(llm=_FakeAgentLLM("```python\nprint('hi')\n```"))
        assert generator.generate("say hi") == "print('hi')"

    def test_self_corrector_uses_configured_llm(self):
        class _Executor:
            def __init__(self) -> None:
                self.calls = 0

            def execute(self, code: str) -> tuple[int, str, str]:
                self.calls += 1
                if self.calls == 1:
                    return 1, "", "SyntaxError"
                return 0, "fixed", ""

        corrector = SelfCorrector(
            max_attempts=2, llm=_FakeAgentLLM("```python\nprint('fixed')\n```")
        )
        assert corrector.run("fix it", "broken", _Executor()) == "fixed"

    def test_research_agent_uses_configured_llm(self, monkeypatch):
        from src.shared.utils import get_system_prompt

        # This checks the LLM adapter, not the P4 pipeline: the snippet path is
        # the one that answers from a single mocked search.
        real_setting = import_module("src.l6_agents.research_agent").get_setting
        monkeypatch.setattr(
            "src.l6_agents.research_agent.get_setting",
            lambda *keys, default=None: (
                False
                if keys[:2] == ("research", "pipeline")
                else real_setting(*keys, default=default)
            ),
        )
        agent = ResearchAgent(llm=_FakeAgentLLM("A short research brief."))
        monkeypatch.setattr(agent, "search", lambda query, max_results=5, **kwargs: ["snippet"])
        assert agent.run("what is casper") == (
            "A short research brief.\n\n"
            + get_system_prompt("agents", "research", "followup_question")
        )
