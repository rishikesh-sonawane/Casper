"""Offline tests for deep research (last-plan.md P5).

The planner and the section writer are stubs that return fixed text, the gather
step is a stub that returns fixed passages, and the report is assembled for
real — so these tests check the machinery, not a model's mood.
"""

from __future__ import annotations

import time
from typing import Any, cast

import pytest

from src.l3_llm.agent_llm import AgentLLM
from src.l6_agents.research import plan as deep
from src.l6_agents.research.extract import Passage


class FakeLLM:
    """Answers each prompt by role: plan first, then one cited section per call."""

    def __init__(self, plan_reply: str, sections: list[str] | None = None) -> None:
        self.plan_reply = plan_reply
        self.sections = sections or []
        self.calls = 0
        self.prompts: list[str] = []
        self.model = "fake/research"

    def complete(self, messages: list[dict[str, Any]], **kwargs: Any) -> str:
        self.calls += 1
        self.prompts.append(str(messages[-1].get("content", "")))
        if len(self.prompts) == 1:
            return self.plan_reply
        index = len(self.prompts) - 2
        return self.sections[index % len(self.sections)] if self.sections else ""


def _passages(prefix: str, count: int = 2, url: str | None = None) -> list[Passage]:
    return [
        Passage(
            url=url or f"https://example.test/{prefix}-{position}",
            title=f"{prefix} {position}",
            text=f"Passage {position} about {prefix}. " * 6,
            start=0,
            end=200,
        )
        for position in range(count)
    ]


@pytest.fixture(autouse=True)
def _no_save(monkeypatch, tmp_path):
    """Reports go to the temp dir, never into data/artifacts."""
    monkeypatch.setattr(
        deep, "save_report", lambda markdown, query, directory=None: tmp_path / "r.md"
    )


class TestParseQuestions:
    def test_reads_a_json_array(self):
        assert deep.parse_questions('["What is X?", "How does X compare?"]', limit=4) == [
            "What is X?",
            "How does X compare?",
        ]

    def test_reads_a_bullet_list_when_there_is_no_json(self):
        reply = "1. What is X?\n2. Why does X matter?\n- How is X measured?"
        assert deep.parse_questions(reply, limit=4) == [
            "What is X?",
            "Why does X matter?",
            "How is X measured?",
        ]

    def test_ignores_noise_and_duplicates(self):
        reply = '["What is X?", "what is x", "  ", "short"]'
        assert deep.parse_questions(reply, limit=4) == ["What is X?"]

    def test_caps_at_the_limit(self):
        reply = '["One question here?", "Two question here?", "Three question here?"]'
        assert len(deep.parse_questions(reply, limit=2)) == 2

    def test_prefers_json_numbers(self):
        assert deep.parse_questions("```json\n[1]\n```\nA question about tea?", limit=3) == [
            "A question about tea?"
        ]


class TestPlan:
    def test_planner_failure_researches_the_question_as_asked(self, monkeypatch):
        from src.l3_llm.provider import ProviderError

        class Failing:
            def complete(self, messages, **kwargs):
                raise ProviderError("provider down")

        assert deep.plan("what is tea", llm=cast(AgentLLM, Failing())) == ["what is tea"]

    def test_empty_plan_falls_back_to_the_question(self):
        assert deep.plan("what is tea", llm=cast(AgentLLM, FakeLLM("[]"))) == ["what is tea"]

    def test_plan_is_capped_by_config(self):
        reply = '["One question here?", "Two question here?", "Three question here?"]'
        assert len(deep.plan("q", llm=cast(AgentLLM, FakeLLM(reply)), limit=2)) == 2


class TestNumbering:
    def test_one_index_space_for_the_whole_report(self):
        sections = [
            deep.Section(question="a", passages=_passages("alpha")),
            deep.Section(question="b", passages=_passages("beta")),
        ]
        table = deep.number_sections(sections)
        assert [passage.index for passage in sections[0].passages] == [1, 2]
        assert [passage.index for passage in sections[1].passages] == [3, 4]
        assert len(table) == 4

    def test_a_shared_url_keeps_one_row(self):
        sections = [
            deep.Section(
                question="a", passages=_passages("alpha", url="https://example.test/shared")
            ),
            deep.Section(
                question="b", passages=_passages("beta", url="https://example.test/shared")
            ),
        ]
        table = deep.number_sections(sections)
        assert len(table) == 1
        assert [passage.index for passage in sections[1].passages] == [1, 1]


class TestDeepResearch:
    def _run(self, monkeypatch, questions: list[str], sections: list[str], elapsed: float = 0.0):
        monkeypatch.setattr(
            deep,
            "gather",
            lambda question, max_pages=None, max_results=None: _passages(
                question.split()[0].lower()
            ),
        )
        plan_reply = '["' + '", "'.join(questions) + '"]'
        fake = FakeLLM(plan_reply, sections)
        monkeypatch.setattr(time, "monotonic", _clock(elapsed))
        return deep.deep_research(
            "does tea help", llm=cast(AgentLLM, fake), budget_s=240, save=False
        )

    def test_each_section_is_cited_and_the_table_lists_sources(self, monkeypatch):
        report = self._run(
            monkeypatch,
            ["What is tea?", "How does tea work?"],
            [
                "Tea is brewed from leaves [1]. It contains caffeine [2].",
                "Tea works by steeping [3].",
            ],
        )
        assert report.words > 0
        assert [section.cited for section in report.sections] == [True, True]
        assert report.support == 1.0
        assert len(report.sources) == 4
        assert "## Sources" in report.markdown
        assert "1. [what 0](https://example.test/what-0)" in report.markdown

    def test_an_uncited_section_is_emptied_and_named(self, monkeypatch):
        report = self._run(
            monkeypatch,
            ["What is tea?", "How does tea work?"],
            ["Tea is brewed from leaves [1].", "Tea is lovely all day long."],
        )
        assert report.sections[1].answer == ""
        assert report.sections[1].cited is False
        assert report.unsourced == ["How does tea work?"]
        assert report.support == 0.5
        assert "_No cited evidence was found" in report.markdown

    def test_steps_are_ordered_and_complete(self, monkeypatch):
        report = self._run(
            monkeypatch,
            ["What is tea?", "How does tea work?"],
            ["Tea is brewed from leaves [1].", "Tea works by steeping [3]."],
        )
        names = [step.name for step in report.steps]
        assert names[0] == "plan"
        assert names[-1] == "assemble"
        assert names.count("gather") == 2
        assert names.count("synthesize") == 2
        assert all(step.duration_ms >= 0 for step in report.steps)

    def test_budget_stops_between_sections(self, monkeypatch):
        report = self._run(
            monkeypatch,
            ["What is tea?", "How does tea work?"],
            ["Tea is brewed from leaves [1].", "Tea works by steeping [3]."],
            elapsed=500.0,
        )
        assert report.truncated is True
        assert any(step.status == "skipped" for step in report.steps)
        assert "## Sources" in report.markdown or report.sections

    def test_a_dead_sub_question_does_not_fail_the_run(self, monkeypatch):
        def boom(question, max_pages=None, max_results=None):
            if "work" in question:
                raise OSError("search down")
            return _passages("tea")

        monkeypatch.setattr(deep, "gather", boom)
        fake = FakeLLM('["What is tea?", "How does tea work?"]', ["Tea is brewed [1]."])
        report = deep.deep_research("tea", llm=cast(AgentLLM, fake), save=False)
        assert len(report.sections) == 2
        assert report.sections[1].passages == []
        assert any(step.status == "error" for step in report.steps)

    def test_source_threads_see_the_turn_so_stop_reaches_them(self, monkeypatch):
        from src.shared import progress

        turn = progress.track()
        fetched: list[str] = []

        def gather(question, **_kwargs):
            turn.cancelled.set()  # Stop pressed while sources are being read
            progress.report("searching")
            fetched.append(question)
            return []

        monkeypatch.setattr(deep, "gather", gather)
        fake = FakeLLM('["one?", "two?"]')
        try:
            with pytest.raises(progress.TurnCancelled):
                deep.deep_research("tea", llm=cast(AgentLLM, fake), save=False)
        finally:
            progress._current.set(None)
        assert fetched == []

    def test_report_markdown_has_a_heading_per_question(self, monkeypatch):
        report = self._run(
            monkeypatch,
            ["What is tea?"],
            ["Tea is brewed from leaves [1]."],
        )
        assert report.markdown.startswith("# does tea help")
        assert "## What is tea?" in report.markdown
        assert report.headings == ["What is tea?"]


class TestAgentDeepPath:
    def test_agent_sets_support_sources_and_report(self, monkeypatch):
        from src.l6_agents import research_agent

        monkeypatch.setattr(
            deep,
            "save_report",
            lambda markdown, query, directory=None: None,
        )
        monkeypatch.setattr(
            deep,
            "gather",
            lambda question, max_pages=None, max_results=None: _passages("tea"),
        )
        agent = research_agent.ResearchAgent(
            llm=cast(AgentLLM, FakeLLM('["What is tea?"]', ["Tea is brewed [1]."]))
        )
        answer = agent.run("does tea help", deep=True)
        assert agent.citation_support == 1.0
        assert agent.failed is False
        assert agent.last_sources
        assert "## What is tea?" in answer
        assert agent.deep_report is not None

    def test_shallow_run_leaves_no_report(self, monkeypatch):
        from src.l6_agents import research_agent

        monkeypatch.setattr(
            research_agent,
            "get_setting",
            lambda *keys, default=None: False if keys[:2] == ("research", "pipeline") else default,
        )
        agent = research_agent.ResearchAgent(llm=cast(AgentLLM, FakeLLM("[]")))
        monkeypatch.setattr(agent, "search", lambda q, n=5, **kwargs: ["snippet"])
        monkeypatch.setattr(agent._llm, "complete", lambda messages: "An answer.")
        agent.run("does tea help")
        assert agent.deep_report is None


def _clock(step: float):
    """A monotonic clock that jumps `step` seconds on every read."""

    state = {"now": 0.0}

    def tick() -> float:
        state["now"] += step
        return state["now"]

    return tick
