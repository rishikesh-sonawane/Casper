"""Offline tests for D12.2: a refinement goes through the cited pipeline."""

from __future__ import annotations

from typing import Any

import pytest

from src.l6_agents.research.extract import Passage
from src.l6_agents.research_agent import ResearchAgent
from src.shared.utils import get_setting as real_get_setting


def _passage(url: str, text: str) -> Passage:
    return Passage(url=url, title=f"Title {url}", text=text, start=0, end=len(text))


@pytest.fixture(autouse=True)
def _pipeline_on(monkeypatch):
    """These tests cover the cited refinement path; the snippet heuristics are patched out."""

    def fake(*keys: str, default: Any = None) -> Any:
        if keys[:2] == ("research", "pipeline"):
            return True
        return real_get_setting(*keys, default=default)

    monkeypatch.setattr("src.l6_agents.research_agent.get_setting", fake)
    yield


class TestRefinementThroughCitedPipeline:
    def test_refinement_merges_base_and_new_passages(self, monkeypatch):
        agent = ResearchAgent()
        base_task = "health benefits of green tea"
        refinement = "the downsides"
        base_passages = [
            _passage(
                "https://example.test/base",
                "Green tea benefits are well documented. " * 5,
            )
        ]
        new_passages = [
            _passage(
                "https://example.test/downsides",
                "Green tea downsides are real. " * 5,
            )
        ]
        calls: list[str] = []

        def fake_cited_passages(task: str) -> list[Passage] | None:
            calls.append(task)
            if task == base_task:
                return base_passages
            return new_passages

        monkeypatch.setattr(agent, "_cited_passages", fake_cited_passages)
        messages_box: list[list[dict[str, Any]]] = []

        def fake_complete(messages: list[dict[str, Any]]) -> str:
            messages_box.append(messages)
            return "Green tea benefits are real.[1] Green tea downsides are real.[2]"

        monkeypatch.setattr(agent._llm, "complete", fake_complete)
        result = agent.run(base_task, refinement=refinement)
        assert base_task in calls
        assert any(refinement in query for query in calls)
        user_content = str(messages_box[0][-1].get("content", ""))
        assert "Sources:" in user_content
        assert "Green tea benefits are well documented." in user_content
        assert "Green tea downsides are real." in user_content
        assert agent.citation_support == 1.0
        assert [source["url"] for source in agent.last_sources] == [
            "https://example.test/base",
            "https://example.test/downsides",
        ]
        assert result.startswith("Green tea benefits are real.[1]")

    def test_refinement_ignores_the_deep_route(self, monkeypatch):
        """With depth deep, a refinement still goes through the cited pipeline."""
        agent = ResearchAgent()
        base_task = "health benefits of green tea"
        refinement = "the downsides"
        base_passages = [
            _passage(
                "https://example.test/base",
                "Green tea benefits are well documented. " * 5,
            )
        ]
        new_passages = [
            _passage(
                "https://example.test/downsides",
                "Green tea downsides are real. " * 5,
            )
        ]

        def fake_cited_passages(task: str) -> list[Passage] | None:
            if task == base_task:
                return base_passages
            return new_passages

        monkeypatch.setattr(agent, "_cited_passages", fake_cited_passages)
        messages_box: list[list[dict[str, Any]]] = []

        def fake_complete(messages: list[dict[str, Any]]) -> str:
            messages_box.append(messages)
            return "Green tea benefits are real.[1] Green tea downsides are real.[2]"

        monkeypatch.setattr(agent._llm, "complete", fake_complete)
        agent.run(base_task, refinement=refinement, deep=True)
        assert messages_box
        assert "Sources:" in str(messages_box[0][-1].get("content", ""))

    def test_refinement_falls_back_to_snippet_path_when_base_has_no_passages(
        self, monkeypatch
    ):
        agent = ResearchAgent()
        base_task = "health benefits of green tea"
        refinement = "the downsides"

        def fake_cited_passages(task: str) -> list[Passage] | None:
            if task == base_task:
                return None
            return []

        monkeypatch.setattr(agent, "_cited_passages", fake_cited_passages)
        queries: list[str] = []

        def fake_search(query, max_results=5, *, alternate=False):
            queries.append(query)
            return ["snippet about green tea"]

        monkeypatch.setattr(agent, "search", fake_search)
        monkeypatch.setattr(
            agent._llm,
            "complete",
            lambda messages: "Green tea benefits are real.",
        )
        agent.run(base_task, refinement=refinement)
        assert queries
        assert any(refinement in query for query in queries)
        assert agent.citation_support is None
