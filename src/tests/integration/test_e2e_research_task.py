"""Integration test: research workflow (search → brief)."""

from __future__ import annotations

import pytest

from src.l6_agents.research_agent import ResearchAgent


@pytest.mark.integration
class TestE2EResearchTask:
    def test_research_agent_degrades_gracefully_offline(self, monkeypatch):
        monkeypatch.setattr("src.l6_agents.research_agent.DDGS", None)

        def fake_get(url, **kwargs):
            raise OSError("offline")

        monkeypatch.setattr("src.l6_agents.research_agent.requests.get", fake_get)
        agent = ResearchAgent()
        result = agent.run("what is casper")
        assert isinstance(result, str)
        assert len(result) > 0
