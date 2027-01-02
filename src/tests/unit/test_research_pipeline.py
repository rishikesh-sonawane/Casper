"""Offline tests for the research pipeline (last-plan.md P4).

Every test here runs without a network, a browser or a model download: the
search responses, pages and scores are recorded or faked, because a pipeline
whose tests need the internet is a pipeline nobody can trust at 3 a.m.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest

from src.l6_agents.research import cite, extract, fetch, rerank, search
from src.l6_agents.research.extract import Passage
from src.l6_agents.research.fetch import FetchedPage
from src.shared.utils import get_system_prompt

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "research"
ARTICLE_HTML = (FIXTURES / "article.html").read_text(encoding="utf-8")

_REAL_DDGS_SEARCH = search.ddgs_search


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Any unmocked HTTP or browser call fails loudly instead of going out."""

    def explode(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError(f"test tried to reach the network: {args[:1]}")

    monkeypatch.setattr("src.l6_agents.research.search.requests.get", explode)
    monkeypatch.setattr(search, "ddgs_search", explode)
    monkeypatch.setattr("curl_cffi.requests.get", explode)
    monkeypatch.setattr("playwright.sync_api.sync_playwright", explode)
    yield


def _page(url: str = "https://example.test/tea", title: str = "Tea") -> FetchedPage:
    return FetchedPage(
        url=url, final_url=url, status=200, html=ARTICLE_HTML, engine="static", title=title
    )


class TestSearch:
    def test_normalize_url_drops_tracking_and_fragment(self):
        assert (
            search.normalize_url("https://Example.test/a/b/?utm_source=x&id=7#frag")
            == "https://example.test/a/b?id=7"
        )

    def test_normalize_url_rejects_non_http(self):
        assert search.normalize_url("file:///etc/passwd") == ""
        assert search.normalize_url("not a url") == ""

    def test_article_url_rejects_binaries(self):
        assert not search.is_article_url("https://example.test/paper.pdf")
        assert search.is_article_url("https://example.test/story")

    def test_searxng_parses_json_and_normalizes(self, monkeypatch):
        class FakeResponse:
            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict[str, Any]:
                return {
                    "results": [
                        {
                            "title": "Tea",
                            "url": "https://example.test/tea?utm_source=news",
                            "content": "Snippet",
                            "score": 2.5,
                        },
                        {"title": "PDF", "url": "https://example.test/a.pdf", "content": "x"},
                        {"title": "Bad", "url": "ftp://example.test/x", "content": "x"},
                    ],
                    "unresponsive_engines": [],
                }

        monkeypatch.setattr(
            "src.l6_agents.research.search.requests.get", lambda *a, **k: FakeResponse()
        )
        hits = search.searxng_search("tea", max_results=5)
        assert [hit.url for hit in hits] == ["https://example.test/tea"]
        assert hits[0].provider == "searxng"

    def test_search_falls_over_to_ddgs(self, monkeypatch):
        def dead(*args: Any, **kwargs: Any) -> Any:
            raise OSError("searxng down")

        monkeypatch.setattr(search, "searxng_search", dead)
        monkeypatch.setattr(
            search,
            "ddgs_search",
            lambda query, max_results: [
                search.SearchHit("Tea", "https://example.test/tea", "s", "ddgs", 1.0)
            ],
        )
        hits = search.search("tea", providers=["searxng", "ddgs"])
        assert [hit.provider for hit in hits] == ["ddgs"]

    def test_search_raises_only_when_every_provider_failed(self, monkeypatch):
        def dead(*args: Any, **kwargs: Any) -> Any:
            raise OSError("down")

        monkeypatch.setattr(search, "searxng_search", dead)
        monkeypatch.setattr(search, "ddgs_search", dead)
        with pytest.raises(search.SearchUnavailable):
            search.search("tea", providers=["searxng", "ddgs"])

    def test_empty_results_are_not_a_failure(self, monkeypatch):
        monkeypatch.setattr(search, "searxng_search", lambda *a, **k: [])
        monkeypatch.setattr(search, "ddgs_search", lambda *a, **k: [])
        assert search.search("tea", providers=["searxng", "ddgs"]) == []

    def test_ddgs_no_results_is_empty_but_a_rate_limit_is_a_failure(self, monkeypatch):
        from ddgs.exceptions import DDGSException, RatelimitException

        error: list[Exception] = [DDGSException("No results found.")]

        def text(self, *args, **kwargs):
            raise error[0]

        monkeypatch.setattr("ddgs.ddgs.DDGS.text", text)
        monkeypatch.setattr(search, "ddgs_search", _REAL_DDGS_SEARCH)
        assert search.search("tea", providers=["ddgs"]) == []
        error[0] = RatelimitException("202 Ratelimit")
        with pytest.raises(search.SearchUnavailable):
            search.search("tea", providers=["ddgs"])

    def test_dedupe_keeps_best_score_and_order(self):
        hits = [
            search.SearchHit("A", "https://e.test/a", "", "searxng", 0.5),
            search.SearchHit("B", "https://e.test/b", "", "searxng", 2.0),
            search.SearchHit("A2", "https://e.test/a", "", "ddgs", 0.9),
        ]
        ordered = search.dedupe(hits, 5)
        assert [hit.title for hit in ordered] == ["B", "A2"]

    def test_vendor_is_silent_without_a_key(self, monkeypatch):
        monkeypatch.setattr(search, "get_env", lambda key, default="": "")
        assert search.vendor_search("tea", max_results=3) == []


class TestExtract:
    def test_page_text_drops_navigation_and_footer(self):
        text = extract.page_text(ARTICLE_HTML, url="https://example.test/tea")
        assert "Camellia sinensis" in text
        assert "Accept all cookies" not in text
        assert "All rights reserved" not in text
        assert "Related" not in text

    def test_passages_respect_length_bounds_and_offsets(self):
        text = extract.page_text(ARTICLE_HTML, url="https://example.test/tea")
        passages = extract.split_passages(text, url="https://example.test/tea", title="Tea")
        assert passages
        for passage in passages:
            assert len(passage.text) >= 120
            # The cap is soft: a paragraph is not cut in the middle of a word
            # just to reach it, so the tolerance is one sentence or so.
            assert len(passage.text) <= 1500
            assert 0 <= passage.start < passage.end <= len(text)
            assert text[passage.start : passage.end].split()[0] == passage.text.split()[0]
            assert passage.text.split()[-1] in text[passage.start : passage.end]

    def test_offsets_are_monotonic(self):
        passages = extract.split_passages(
            "\n".join(["A sentence about tea. " * 8, "Another paragraph about coffee. " * 8])
        )
        starts = [passage.start for passage in passages]
        assert starts == sorted(starts)

    def test_extract_page_ignores_failed_fetch(self):
        assert extract.extract_page(FetchedPage(url="https://e.test", error="boom")) == []

    def test_extract_pages_collects_from_every_page(self):
        pages = [_page("https://e.test/a"), _page("https://e.test/b")]
        passages = extract.extract_pages(pages)
        assert {passage.url for passage in passages} == {"https://e.test/a", "https://e.test/b"}


class TestFetch:
    def test_static_page_is_not_rendered(self, monkeypatch):
        monkeypatch.setattr(
            fetch,
            "fetch_static",
            lambda url, timeout_s: FetchedPage(
                url=url, status=200, html=ARTICLE_HTML, engine="static"
            ),
        )
        monkeypatch.setattr(
            fetch,
            "fetch_browser",
            lambda *a, **k: pytest.fail("browser must not run for a readable page"),
        )
        page = fetch.fetch_page("https://e.test/tea")
        assert page.engine == "static"

    def test_empty_shell_escalates_to_browser(self, monkeypatch):
        monkeypatch.setattr(
            fetch,
            "fetch_static",
            lambda url, timeout_s: FetchedPage(
                url=url, status=200, html="<div id=app></div>", engine="static"
            ),
        )
        monkeypatch.setattr(
            fetch,
            "fetch_browser",
            lambda url, timeout_s: FetchedPage(
                url=url, status=200, html=ARTICLE_HTML, engine="browser"
            ),
        )
        page = fetch.fetch_page("https://e.test/tea")
        assert page.engine == "browser"

    def test_browser_disabled_keeps_static_result(self, monkeypatch):
        monkeypatch.setattr(
            fetch,
            "_setting",
            lambda *keys, default=None: False if keys == ("browser",) else default,
        )
        monkeypatch.setattr(
            fetch,
            "fetch_static",
            lambda url, timeout_s: FetchedPage(
                url=url, status=200, html="<div id=app></div>", engine="static"
            ),
        )
        page = fetch.fetch_page("https://e.test/tea")
        assert page.engine == "static"

    def test_failed_fetch_reports_the_error(self, monkeypatch):
        def boom(url: str, timeout_s: float) -> FetchedPage:
            return FetchedPage(url=url, engine="static", error="Timeout: slow")

        # A static failure escalates to the browser; both failing is the case
        # that must come back as an error rather than an exception.
        monkeypatch.setattr(fetch, "fetch_static", boom)
        monkeypatch.setattr(
            fetch,
            "fetch_browser",
            lambda url, timeout_s: FetchedPage(url=url, engine="browser", error="Timeout: slow"),
        )
        page = fetch.fetch_page("https://e.test/slow")
        assert not page.ok
        assert "Timeout" in page.error

    def test_pages_are_capped(self):
        seen: list[str] = []

        def record(url: str, timeout_s: float | None = None) -> FetchedPage:
            seen.append(url)
            return FetchedPage(url=url, status=200, html=ARTICLE_HTML, engine="static")

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(fetch, "fetch_page", record)
            pages = fetch.fetch_pages([f"https://e.test/{n}" for n in range(9)])
        assert len(pages) == 5
        assert len(seen) == 5

    def test_only_one_browser_runs_at_a_time(self, monkeypatch):
        active = 0
        peak = 0
        lock = threading.Lock()

        class FakePage:
            url = "https://e.test/tea"

            def set_default_timeout(self, value: int) -> None:
                return None

            def goto(self, url: str, timeout: int, wait_until: str) -> Any:
                nonlocal active, peak
                with lock:
                    active += 1
                    peak = max(peak, active)
                time.sleep(0.15)
                with lock:
                    active -= 1
                return type("Response", (), {"status": 200})()

            def content(self) -> str:
                return ARTICLE_HTML

        class FakeBrowser:
            def new_page(self, user_agent: str) -> FakePage:
                return FakePage()

            def close(self) -> None:
                return None

        class FakeChromium:
            def launch(self, headless: bool) -> FakeBrowser:
                return FakeBrowser()

        class FakePlaywright:
            def __enter__(self) -> Any:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            chromium = FakeChromium()

        import playwright.sync_api as playwright_api

        monkeypatch.setattr(playwright_api, "sync_playwright", lambda: FakePlaywright())
        threads = [
            threading.Thread(
                target=fetch.fetch_browser, args=(f"https://e.test/{n}",), kwargs={"timeout_s": 5}
            )
            for n in range(3)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert peak == 1


class TestRerank:
    def _passages(self) -> list[Passage]:
        return [
            Passage("https://e.test/a", "A", "coffee and blood pressure", 0, 26),
            Passage("https://e.test/b", "B", "green tea and cholesterol", 0, 26),
            Passage("https://e.test/c", "C", "green tea and diabetes", 0, 23),
        ]

    def test_orders_by_score_and_caps(self):
        def scorer(query: str, texts: list[str]) -> list[float]:
            return [text.count("green tea") for text in texts]

        ranker = rerank.Reranker(scorer=scorer, idle_unload_s=0)
        ordered = ranker.rerank("green tea", self._passages(), top_k=2)
        assert [passage.title for passage in ordered] == ["B", "C"]

    def test_all_zero_scores_keep_search_order(self):
        ranker = rerank.Reranker(scorer=lambda query, texts: [0.0] * len(texts), idle_unload_s=0)
        ordered = ranker.rerank("green tea", self._passages(), top_k=2)
        assert [passage.title for passage in ordered] == ["A", "B"]

    def test_unavailable_model_falls_back_to_input(self, monkeypatch):
        ranker = rerank.Reranker(model_name="does/not-exist", idle_unload_s=0)
        ranker._unavailable = True
        assert ranker.rerank("green tea", self._passages(), top_k=2) == self._passages()[:2]

    def test_disabled_rerank_keeps_order(self, monkeypatch):
        monkeypatch.setattr(
            rerank,
            "_setting",
            lambda *keys, default=None: False if keys == ("enabled",) else default,
        )
        passages = self._passages()
        assert rerank.rerank("green tea", passages, top_k=2) == passages[:2]

    def test_unload_releases_the_model(self):
        ranker = rerank.Reranker(scorer=lambda q, t: [1.0] * len(t), idle_unload_s=0)
        ranker._model = object()
        ranker.unload()
        assert not ranker.loaded()


class TestCite:
    def _passages(self) -> list[Passage]:
        return [
            Passage("https://e.test/a", "Tea", "Green tea contains caffeine.", 0, 28),
            Passage("https://e.test/b", "Trials", "Trials show lower LDL cholesterol.", 0, 33),
        ]

    def test_context_numbers_passages(self):
        context = cite.build_context(self._passages())
        assert context.startswith("[1] Tea")
        assert "[2] Trials" in context

    def test_audit_drops_uncited_sentences(self):
        report = cite.audit(
            "Tea contains caffeine [1]. It is delicious. Trials show lower LDL [2].",
            count=2,
        )
        assert report.text == "Tea contains caffeine [1]. Trials show lower LDL [2]."
        assert report.dropped == 1
        assert report.support == pytest.approx(2 / 3)
        assert report.used == [1, 2]

    def test_out_of_range_marker_does_not_count(self):
        report = cite.audit("Tea contains caffeine [9].", count=2)
        assert report.support == 0.0
        assert report.text == ""

    def test_required_false_keeps_text_but_still_measures(self):
        report = cite.audit("Tea has caffeine [1]. Uncited sentence.", count=2, required=False)
        assert report.dropped == 0
        assert "Uncited sentence." in report.text
        assert report.support == 0.5

    def test_sources_follow_used_order_without_duplicates(self):
        passages = cite.number(self._passages())
        report = cite.audit("Lower LDL [2]. Caffeine [1]. More LDL [2].", count=2)
        sources = cite.sources(passages, report)
        assert [source["url"] for source in sources] == ["https://e.test/b", "https://e.test/a"]
        assert sources[0]["confidence"] >= sources[1]["confidence"]

    def test_empty_answer_has_no_support(self):
        report = cite.audit("", count=3)
        assert report.support == 0.0
        assert report.text == ""


class TestAgentWiring:
    def test_pipeline_off_uses_the_snippet_path(self, monkeypatch):
        from src.l6_agents import research_agent

        monkeypatch.setattr(
            research_agent,
            "get_setting",
            lambda *keys, default=None: False if keys == ("research", "pipeline") else default,
        )
        agent = research_agent.ResearchAgent()
        monkeypatch.setattr(agent, "search", lambda q, n=5, **kwargs: ["A relevant snippet."])
        monkeypatch.setattr(agent._llm, "complete", lambda messages: "A grounded answer.")
        monkeypatch.setattr(
            search,
            "search",
            lambda *a, **k: pytest.fail("the cited pipeline must not run when disabled"),
        )
        assert "grounded" in agent.run("tell me about cloves")
        assert agent.citation_support is None

    def test_cited_path_sets_sources_and_support(self, monkeypatch):
        from src.l6_agents import research_agent

        agent = research_agent.ResearchAgent()
        monkeypatch.setattr(
            search,
            "search",
            lambda q, **k: [
                search.SearchHit("Tea", "https://e.test/tea", "snippet " * 20, "searxng", 1.0)
            ],
        )
        monkeypatch.setattr(fetch, "fetch_pages", lambda urls, timeout_s=None: [_page()])
        monkeypatch.setattr(
            rerank,
            "rerank",
            lambda query, passages, top_k=None: passages,
        )
        monkeypatch.setattr(
            agent._llm,
            "complete",
            lambda messages: "Green tea contains caffeine [1]. It may lower LDL [1].",
        )
        answer = agent.run("what is in green tea")
        assert agent.citation_support == 1.0
        assert agent.failed is False
        assert [source["url"] for source in agent.last_sources] == ["https://example.test/tea"]
        assert "[1]" in answer

    def test_uncited_answer_becomes_a_refusal(self, monkeypatch):
        from src.l6_agents import research_agent

        agent = research_agent.ResearchAgent()
        monkeypatch.setattr(
            search,
            "search",
            lambda q, **k: [
                search.SearchHit("Tea", "https://e.test/tea", "snippet " * 20, "searxng", 1.0)
            ],
        )
        monkeypatch.setattr(fetch, "fetch_pages", lambda urls, timeout_s=None: [_page()])
        monkeypatch.setattr(rerank, "rerank", lambda query, passages, top_k=None: passages)
        monkeypatch.setattr(agent._llm, "complete", lambda messages: "Tea is lovely all day long.")
        answer = agent.run("what is in green tea")
        assert agent.last_sources == []
        no_answer = get_system_prompt("agents", "research", "no_relevant_results")
        assert answer == no_answer

    def test_pipeline_falls_back_to_snippets_when_nothing_is_readable(self, monkeypatch):
        from src.l6_agents import research_agent

        agent = research_agent.ResearchAgent()
        monkeypatch.setattr(search, "search", lambda q, **k: [])
        monkeypatch.setattr(agent, "search", lambda q, n=5, **kwargs: ["A relevant snippet."])
        monkeypatch.setattr(agent._llm, "complete", lambda messages: "A grounded answer.")
        assert "grounded" in agent.run("tell me about cloves")
        assert agent.citation_support is None
