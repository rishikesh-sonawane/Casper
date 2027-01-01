"""Unit tests for the research agent (L6)."""

from __future__ import annotations

from importlib import import_module
from typing import Any

import pytest

from src.l6_agents.research_agent import ResearchAgent
from src.shared.utils import get_system_prompt


@pytest.fixture(autouse=True)
def _snippet_path(monkeypatch):
    """These tests cover the snippet heuristics; the cited pipeline is tested separately."""
    real = import_module("src.l6_agents.research_agent").get_setting

    def fake(*keys: str, default: Any = None) -> Any:
        if keys[:2] == ("research", "pipeline"):
            return False
        return real(*keys, default=default)

    monkeypatch.setattr("src.l6_agents.research_agent.get_setting", fake)
    yield


class TestResearchAgent:
    def test_normalizes_common_typos(self):
        assert (
            ResearchAgent._normalize_query("benefits of AI code developement")
            == "benefits of AI code development"
        )
        assert (
            ResearchAgent._normalize_query("can you do some reseach on clove")
            == "can you do some research on clove"
        )

    def test_search_returns_empty_when_all_sources_fail(self, monkeypatch):
        monkeypatch.setattr("src.l6_agents.research_agent.DDGS", None)

        def fake_get(url, **kwargs):
            raise OSError("network down")

        monkeypatch.setattr("src.l6_agents.research_agent.requests.get", fake_get)
        agent = ResearchAgent()
        assert agent.search("anything") == []

    def test_search_returns_snippets(self, monkeypatch):
        class _FakeDDGS:
            def __init__(self):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def text(self, query, max_results=5):
                return [{"body": "snippet one"}, {"title": "snippet two"}]

        monkeypatch.setattr("src.l6_agents.research_agent.DDGS", _FakeDDGS)
        monkeypatch.setattr(ResearchAgent, "_search_keyless", lambda self, q, n, **kwargs: [])
        agent = ResearchAgent()
        assert agent.search("anything") == ["snippet one", "snippet two"]

    def test_run_appends_followup_question(self, monkeypatch):
        agent = ResearchAgent()
        monkeypatch.setattr(agent, "search", lambda q, n=5, **kwargs: ["A relevant snippet."])
        monkeypatch.setattr(agent._llm, "complete", lambda messages: "A grounded answer.")

        result = agent.run("tell me about cloves")
        assert result.endswith(get_system_prompt("agents", "research", "followup_question"))

    def test_unrelated_snippets_trigger_one_broader_retry(self, monkeypatch):
        agent = ResearchAgent()
        calls: list[tuple[str, bool]] = []

        def fake_search(query, max_results=5, *, alternate=False):
            calls.append((query, alternate))
            if alternate:
                return ["Walking 10,000 steps a day is linked to lower mortality."]
            return ["The Charleston is a dance with quick steps and kicks."]

        monkeypatch.setattr(agent, "search", fake_search)
        answers = iter(["NO_RELEVANT_INFO", "It is a useful target, not a hard rule."])
        monkeypatch.setattr(agent._llm, "complete", lambda messages: next(answers))

        result = agent.run("is walking 10000 steps a day necessary?")

        assert len(calls) == 2
        assert calls[1] == ("walking 10000 steps", True)
        assert result.startswith("It is a useful target")

    def test_unrelated_snippets_refuse_after_the_retry(self, monkeypatch):
        agent = ResearchAgent()
        monkeypatch.setattr(agent, "search", lambda query, max_results=5, **kwargs: ["dance steps"])
        monkeypatch.setattr(agent._llm, "complete", lambda messages: "NO_RELEVANT_INFO")

        result = agent.run("is walking 10000 steps a day necessary?")

        assert result == get_system_prompt("agents", "research", "no_relevant_results")
        assert agent.last_sources == []

    def test_a_flaky_first_search_is_retried_before_refusing(self, monkeypatch):
        # Live: "strawberries" was refused, then answered on the same query a
        # turn later — the backend sometimes returns unrelated hits first.
        agent = ResearchAgent()
        calls: list[str] = []

        def fake_search(query, max_results=5, *, alternate=False):
            calls.append(query)
            if len(calls) == 1:
                return ["The Charleston is a dance with quick steps."]
            return ["Strawberries are rich in vitamin C and antioxidants."]

        monkeypatch.setattr(agent, "search", fake_search)
        answers = iter(["NO_RELEVANT_INFO", "They are rich in vitamin C."])
        monkeypatch.setattr(agent._llm, "complete", lambda messages: next(answers))

        result = agent.run("health benefits of eating strawberries daily")

        assert calls == [
            "health benefits of eating strawberries daily",
            "health benefits of eating strawberries daily",
        ]
        assert result.startswith("They are rich in vitamin C")

    def test_run_merges_refinement_search(self, monkeypatch):
        agent = ResearchAgent()
        queries: list[tuple[str, bool]] = []

        def fake_search(query, max_results=5, *, alternate=False):
            queries.append((query, alternate))
            return [f"snippet for {query}"]

        captured: dict[str, object] = {}

        def fake_complete(messages):
            captured["messages"] = messages
            return "A grounded answer?"

        monkeypatch.setattr(agent, "search", fake_search)
        monkeypatch.setattr(agent._llm, "complete", fake_complete)
        agent.run("compare kaju katli and rasmalai", refinement="regional variations")
        assert queries == [
            ("compare kaju katli and rasmalai", False),
            ("regional variations kaju katli", False),
            ("regional variations rasmalai", False),
        ]
        messages = captured["messages"]
        assert isinstance(messages, list)
        assert "regional variations" in str(messages[-1])
        # The refinement must lead the answer, not recap the original one.
        assert "lead with that angle" in str(messages[-1])

    def test_refinement_searches_the_new_angle(self, monkeypatch):
        agent = ResearchAgent()
        queries: list[str] = []

        def fake_search(query, max_results=5, *, alternate=False):
            queries.append(query)
            return ["Strawberries contain vitamin C."]

        monkeypatch.setattr(agent, "search", fake_search)
        monkeypatch.setattr(agent._llm, "complete", lambda messages: "NO_RELEVANT_INFO")
        agent.run("health strawberries", refinement="the downsides")

        assert any("downsides" in query for query in queries)
        # The summary task's "User's additional focus:" scaffolding must never
        # become a search term (it once produced "health strawberries User").
        assert all("User" not in query for query in queries)
        assert all("additional focus" not in query for query in queries)

    def test_a_provider_failure_refuses_instead_of_echoing_snippets(self, monkeypatch):
        from src.l3_llm.provider import ProviderError
        from src.shared.utils import get_system_prompt

        agent = ResearchAgent()
        monkeypatch.setattr(
            agent, "search", lambda q, n=5, **kwargs: ["Scraped fragment about berries."]
        )

        def failing_complete(messages):
            raise ProviderError("rate limited", status_code=429, retry_after_s=30.0)

        monkeypatch.setattr(agent._llm, "complete", failing_complete)
        result = agent.run("health benefits of strawberries")

        assert result == get_system_prompt("agents", "research", "failed")
        assert "Scraped fragment" not in result
        assert agent.failed is True
        assert agent.last_sources == []

    def test_run_keeps_model_followup(self, monkeypatch):
        agent = ResearchAgent()
        monkeypatch.setattr(agent, "search", lambda q, n=5, **kwargs: ["A relevant snippet."])
        monkeypatch.setattr(
            agent._llm,
            "complete",
            lambda messages: "A grounded answer. Should I also check another angle?",
        )

        assert (
            agent.run("tell me about cloves")
            == "A grounded answer. Should I also check another angle?"
        )

    def test_run_returns_message_without_results(self, monkeypatch):
        monkeypatch.setattr("src.l6_agents.research_agent.DDGS", None)

        def fake_get(url, **kwargs):
            raise OSError("network down")

        monkeypatch.setattr("src.l6_agents.research_agent.requests.get", fake_get)
        agent = ResearchAgent()
        assert "No search results" in agent.run("test query")


class _FakeResponse:
    def __init__(self, data: object) -> None:
        self._data = data

    def raise_for_status(self) -> None:
        pass

    def json(self) -> object:
        return self._data


class TestWikipediaExtract:
    def test_extract_uses_subject_word_and_returns_summary(self, monkeypatch):
        captured: dict[str, Any] = {}

        def fake_get(url, **kwargs):
            captured["url"] = url
            captured["params"] = kwargs["params"]
            if kwargs["params"].get("prop") == "extracts":
                return _FakeResponse(
                    {
                        "query": {
                            "pages": {
                                "1": {
                                    "title": "Clove",
                                    "extract": (
                                        "== Uses ==\nCloves have been used traditionally "
                                        "for their aromatic and medicinal properties, "
                                        "including digestive and antimicrobial uses."
                                    ),
                                }
                            }
                        }
                    }
                )
            return _FakeResponse({"query": {"search": []}})

        monkeypatch.setattr("src.l6_agents.research_agent.requests.get", fake_get)
        result = ResearchAgent()._wikipedia_extract("benefits of eating clove regularly", 5)
        assert result and "antimicrobial" in result[0]
        assert "Clove" in captured["params"]["titles"]
        agent = ResearchAgent()
        monkeypatch.setattr(agent, "_search_duckduckgo", lambda q, n: [])
        assert agent.search("benefits of eating clove regularly") == result
        assert agent.last_sources
        assert agent.last_sources[0]["title"] == "Clove"
        assert agent.last_sources[0]["url"].endswith("/wiki/Clove")
        assert 0 <= agent.last_sources[0]["confidence"] <= 1

    def test_extract_resolves_the_phrase_before_single_words(self, monkeypatch):
        # Live regression: "health benefits of green tea" fetched the colour
        # **Green** because single query words were used as article titles
        # and the first non-empty fallback short-circuited the search API.
        captured: list[dict[str, Any]] = []

        def fake_get(url, **kwargs):
            params = kwargs["params"]
            captured.append(params)
            if params.get("list") == "search":
                return _FakeResponse({"query": {"search": [{"title": "Green tea"}]}})
            return _FakeResponse(
                {
                    "query": {
                        "pages": {
                            "1": {
                                "title": "Green tea",
                                "extract": (
                                    "== Health effects ==\nGreen tea contains "
                                    "polyphenols and caffeine; studies examine "
                                    "its health benefits, including heart and "
                                    "metabolic effects. Green tea is consumed "
                                    "as a beverage across Asia and is also used "
                                    "in supplements, extracts and flavoured "
                                    "drinks throughout the world today. The "
                                    "term can refer to several preparations "
                                    "later in the article."
                                ),
                            }
                        }
                    }
                }
            )

        monkeypatch.setattr("src.l6_agents.research_agent.requests.get", fake_get)
        result = ResearchAgent()._wikipedia_extract("health benefits of green tea", 5)
        titles = captured[-1]["titles"].split("|")
        assert "Green tea" in titles
        assert "Green" not in titles
        assert result and "polyphenols" in result[0]


class TestRelevanceGating:
    """Long-run regression: an unrelated article must not end the search."""

    _DANCE = (
        "The Charleston is a dance named after the harbour city of Charleston, "
        "with quick steps, kicks and a swinging rhythm popular in the 1920s."
    )
    _WALKING = (
        "Walking 10,000 steps a day is associated with lower mortality, and the "
        "evidence for a daily step target is discussed in several studies."
    )
    _QUERY = "is walking 10000 steps a day necessary?"

    def test_unrelated_extract_falls_through_to_the_next_source(self, monkeypatch):
        agent = ResearchAgent()
        monkeypatch.setattr(agent, "_search_duckduckgo", lambda q, n: [])
        monkeypatch.setattr(agent, "_wikipedia_extract", lambda q, n: [self._DANCE])
        monkeypatch.setattr(agent, "_ddg_instant_answer", lambda q, n: [])
        monkeypatch.setattr(agent, "_wikipedia_search", lambda q, n: [self._WALKING])

        snippets = agent.search(self._QUERY)

        assert snippets == [self._WALKING]

    def test_weak_material_is_kept_as_a_last_resort(self, monkeypatch):
        agent = ResearchAgent()
        monkeypatch.setattr(agent, "_search_duckduckgo", lambda q, n: [])
        monkeypatch.setattr(agent, "_wikipedia_extract", lambda q, n: [self._DANCE])
        monkeypatch.setattr(agent, "_ddg_instant_answer", lambda q, n: [])
        monkeypatch.setattr(agent, "_wikipedia_search", lambda q, n: [])
        monkeypatch.setattr(agent, "_search_duckduckgo", lambda q, n: [])

        # Nothing relevant exists: the unrelated snippets are still returned
        # so the reply does not claim the search found nothing.
        assert agent.search(self._QUERY) == [self._DANCE]

    def test_broader_query_is_tried_once(self, monkeypatch):
        agent = ResearchAgent()
        queries: list[str] = []

        def extract(query, max_results):
            queries.append(query)
            return [self._DANCE]

        monkeypatch.setattr(agent, "_wikipedia_extract", extract)
        monkeypatch.setattr(agent, "_ddg_instant_answer", lambda q, n: [])
        monkeypatch.setattr(agent, "_wikipedia_search", lambda q, n: [])
        monkeypatch.setattr(agent, "_search_duckduckgo", lambda q, n: [])

        agent.search(self._QUERY)

        assert "walking 10000 steps" in queries
        assert queries.count("walking 10000 steps") == 1

    def test_relevance_uses_query_term_coverage(self):
        agent = ResearchAgent()
        assert not agent._is_relevant(self._QUERY, [self._DANCE])
        assert agent._is_relevant(self._QUERY, [self._WALKING])

    def test_web_search_is_retried_when_it_answers_nothing(self, monkeypatch):
        calls: list[int] = []

        class _FakeDDGS:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def text(self, query, max_results=5):
                calls.append(1)
                if len(calls) == 1:
                    return []
                return [{"body": "The best time to visit Japan is spring."}]

        monkeypatch.setattr("src.l6_agents.research_agent.DDGS", _FakeDDGS)
        agent = ResearchAgent()
        snippets = agent._search_duckduckgo("best time to visit Japan", 5)

        assert len(calls) == 2
        assert snippets == ["The best time to visit Japan is spring."]

    def test_broad_query_is_empty_when_already_short(self):
        agent = ResearchAgent()
        assert agent._broad_query("clove") == ""
        assert agent._broad_query("walking 10000 steps day necessary") == ("walking 10000 steps")


class TestComparisonSearch:
    def test_splits_comparison_query(self):
        agent = ResearchAgent()
        assert agent._split_comparison("compare Netflix and Prime Video") == [
            "Netflix",
            "Prime Video",
        ]
        assert agent._split_comparison("Netflix vs Prime Video") == [
            "Netflix",
            "Prime Video",
        ]

    def test_context_alias_expands_ambiguous_prime(self):
        agent = ResearchAgent()
        assert agent._split_comparison("compare netflix and prime") == [
            "netflix",
            "Amazon Prime Video",
        ]
        assert agent._split_comparison("is 7 a prime number") == ["is 7 a prime number"]

    def test_search_researches_each_entity(self, monkeypatch):
        agent = ResearchAgent()
        calls: list[str] = []

        def fake_keyless(self, query, max_results, *, alternate=False):
            calls.append(query)
            return [f"snippet for {query}"]

        monkeypatch.setattr(ResearchAgent, "_search_keyless", fake_keyless)
        monkeypatch.setattr(agent, "_search_duckduckgo", lambda q, n: [])
        snippets = agent.search("compare Netflix and Prime Video", 4)
        assert calls == ["Netflix", "Prime Video"]
        assert snippets == ["snippet for Netflix", "snippet for Prime Video"]


class TestAlternateSearch:
    def test_alternate_mode_tries_ddg_before_wikipedia_extract(self, monkeypatch):
        agent = ResearchAgent()
        order: list[str] = []

        def extract(query, max_results):
            order.append("extract")
            return []

        def ddg(query, max_results):
            order.append("ddg")
            return ["alternate snippet"]

        def wiki(query, max_results):
            order.append("wiki")
            return []

        monkeypatch.setattr(agent, "_wikipedia_extract", extract)
        monkeypatch.setattr(agent, "_ddg_instant_answer", ddg)
        monkeypatch.setattr(agent, "_wikipedia_search", wiki)
        assert agent.search("benefits of clove", alternate=True) == ["alternate snippet"]
        assert order[0] == "ddg"


class TestKeylessSearch:
    """A2: search must work without the (blocked) duckduckgo_search package."""

    def test_ddg_instant_api_parsed(self, monkeypatch):
        monkeypatch.setattr("src.l6_agents.research_agent.DDGS", None)

        def fake_get(url, **kwargs):
            if "wikipedia.org" in url:
                return _FakeResponse({"query": {"search": []}})
            assert "duckduckgo.com" in url
            return _FakeResponse(
                {
                    "AbstractText": "An abstract answer.",
                    "RelatedTopics": [
                        {"Text": "Related one"},
                        {"Topics": [{"Text": "nested"}]},
                        {"Text": "Related two"},
                    ],
                }
            )

        monkeypatch.setattr("src.l6_agents.research_agent.requests.get", fake_get)
        assert ResearchAgent().search("anything") == [
            "An abstract answer.",
            "Related one",
            "Related two",
        ]

    def test_ddg_fallback_when_wikipedia_empty(self, monkeypatch):
        monkeypatch.setattr("src.l6_agents.research_agent.DDGS", None)

        def fake_get(url, **kwargs):
            if "wikipedia.org" in url:
                return _FakeResponse({"query": {"search": []}})
            return _FakeResponse({"AbstractText": "DDG answer."})

        monkeypatch.setattr("src.l6_agents.research_agent.requests.get", fake_get)
        assert ResearchAgent().search("anything") == ["DDG answer."]

    def test_wikipedia_snippets_strip_html(self, monkeypatch):
        monkeypatch.setattr("src.l6_agents.research_agent.DDGS", None)

        def fake_get(url, **kwargs):
            if "duckduckgo.com" in url:
                return _FakeResponse({})
            return _FakeResponse(
                {
                    "query": {
                        "search": [
                            {
                                "snippet": 'The <span class="searchmatch">Caspar</span> '
                                "&amp; friends"
                            }
                        ]
                    }
                }
            )

        monkeypatch.setattr("src.l6_agents.research_agent.requests.get", fake_get)
        assert ResearchAgent().search("caspar") == ["The Caspar & friends"]

    def test_all_sources_failing_returns_empty(self, monkeypatch):
        monkeypatch.setattr("src.l6_agents.research_agent.DDGS", None)

        def fake_get(url, **kwargs):
            raise OSError("network down")

        monkeypatch.setattr("src.l6_agents.research_agent.requests.get", fake_get)
        assert ResearchAgent().search("anything") == []


def test_refinement_focus_leads_and_drops_the_claim_words(monkeypatch):
    agent = ResearchAgent()
    queries: list[str] = []

    def fake_search(query, max_results=5, *, alternate=False):
        queries.append(query)
        return ["Strawberries contain vitamin C."]

    monkeypatch.setattr(agent, "search", fake_search)
    monkeypatch.setattr(agent._llm, "complete", lambda messages: "An answer?")
    agent.run("health benefits of eating strawberries daily", refinement="the downsides")

    # Measured against the live search: the focus has to lead the query, and the
    # topic has to lose its claim words, or the same benefits pages come back.
    assert "the downsides strawberries" in queries
    refinement_queries = [query for query in queries if "downsides" in query]
    assert refinement_queries == ["the downsides strawberries"]
