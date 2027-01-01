"""Layer 6: Research Agent (configurable LLM + keyless web search)."""

from __future__ import annotations

import html
import logging
import re
import time
from typing import Any
from urllib.parse import quote

import requests

from src.l3_llm.agent_llm import AgentLLM
from src.l3_llm.provider import ProviderError
from src.l6_agents.base_agent import BaseAgent
from src.shared import progress
from src.shared.data_structures import ResearchSource
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, get_system_prompt, load_json, project_path

logger: logging.Logger = get_logger("casper.l6.research")


def _ddgs_class() -> Any:
    """The search client, from ``ddgs`` or its deprecated predecessor."""
    try:
        from ddgs import DDGS as new_ddgs

        return new_ddgs
    except ImportError:  # pragma: no cover
        try:
            from duckduckgo_search import DDGS as legacy_ddgs

            return legacy_ddgs
        except ImportError:
            return None


DDGS: Any = _ddgs_class()

_SEARCH_TIMEOUT_S = 5


def _heuristics() -> tuple[set[str], set[str]]:
    """Load query heuristics from config (no magic word lists in source)."""
    try:
        data = load_json(project_path("config", "research_topics.json"))
    except (OSError, ValueError):
        data = {}
    stopwords = {str(word) for word in data.get("stopwords", [])}
    bonus = {str(word) for word in data.get("relevance_bonus", [])}
    return stopwords, bonus


def _search_config() -> dict[str, Any]:
    try:
        return load_json(project_path("config", "research_topics.json"))
    except (OSError, ValueError):
        return {}


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_RELEVANCE_BONUS = {
    "benefit",
    "benefits",
    "health",
    "medicinal",
    "evidence",
    "effective",
    "used",
    "uses",
    "pain",
    "oil",
    "antimicrobial",
    "digestive",
    "run",
    "running",
    "macos",
    "windows",
    "applications",
    "software",
    "virtual",
    "virtualization",
    "emulation",
    "install",
    "installing",
}
# Wikimedia rejects requests without a descriptive User-Agent (403).
_HEADERS = {"User-Agent": "Casper/0.1 (local personal assistant)"}


class ResearchUnavailable(RuntimeError):
    """The research model could not be reached while summarising results."""


class ResearchAgent(BaseAgent):
    agent_name = "research"

    def __init__(
        self,
        model: str | None = None,
        llm: AgentLLM | None = None,
    ) -> None:
        super().__init__()
        self._llm = llm or AgentLLM("research", model=model)
        self.model = self._llm.model
        self.last_sources: list[ResearchSource] = []
        # True when the answer could not be produced (provider failure), so
        # callers can answer honestly instead of storing or citing the attempt.
        self.failed = False
        # Share of the last answer's sentences that carried a resolvable [n]
        # marker, measured by the citation post-check; None when the answer came
        # from the snippet path, which has no per-sentence citations.
        self.citation_support: float | None = None
        # The deep run's report (P5): ordered steps, artifact path, word count.
        self.deep_report: Any = None
        # Non-empty results that failed the relevance check; returned only
        # when every source and the broader retry are equally weak.
        self._weak_results: list[str] = []
        # Curated titles for the full request, which survive the stopword strip
        # that drops "a day" from "10,000 steps a day".
        self._alias_titles: list[str] = []

    @staticmethod
    def _source(title: str, url: str, confidence: float) -> ResearchSource:
        return ResearchSource(
            title=title.strip() or "Source",
            url=url,
            confidence=round(max(0.0, min(1.0, confidence)), 2),
        )

    @staticmethod
    def _wiki_url(title: str) -> str:
        return f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"

    @staticmethod
    def _dedupe_sources(sources: list[ResearchSource]) -> list[ResearchSource]:
        best: dict[str, ResearchSource] = {}
        for source in sources:
            current = best.get(source["url"])
            if current is None or source["confidence"] > current["confidence"]:
                best[source["url"]] = source
        try:
            minimum = float(
                load_json(project_path("config", "research_topics.json")).get(
                    "min_source_confidence", 0.6
                )
            )
        except (OSError, ValueError, TypeError):
            minimum = 0.6
        return [source for source in best.values() if source["confidence"] >= minimum]

    @staticmethod
    def _normalize_query(query: str) -> str:
        """Fix common typos before building search terms."""
        try:
            typos = load_json(project_path("config", "research_topics.json")).get("typos", {})
        except (OSError, ValueError):
            typos = {}
        normalized = query
        for wrong, right in typos.items():
            normalized = re.sub(
                rf"\b{re.escape(str(wrong))}\b", str(right), normalized, flags=re.IGNORECASE
            )
        return normalized

    @staticmethod
    def _subject_query(query: str) -> str:
        stopwords, _ = _heuristics()
        words = [
            word
            for word in re.findall(r"[A-Za-z][A-Za-z0-9-]+", query)
            if word.lower() not in stopwords
        ]
        return " ".join(words) or query.strip()

    @staticmethod
    def topic_key(query: str) -> str:
        """Stable key for the research thread derived from the query subject."""
        subject = ResearchAgent._subject_query(ResearchAgent._normalize_query(query))
        key = re.sub(r"[^a-z0-9]+", "_", subject.lower()).strip("_")
        return key or "research"

    def _split_comparison(self, query: str) -> list[str]:
        """Split "A vs B" / "compare A and B" into independent research queries."""
        try:
            config = load_json(project_path("config", "research_topics.json"))
        except (OSError, ValueError):
            config = {}
        connectors = [str(c) for c in config.get("comparison_connectors", [])]
        joiners = [str(j) for j in config.get("comparison_joiners", [])]
        lowered = query.lower()
        parts: list[str] = []
        for connector in sorted(connectors, key=len, reverse=True):
            if re.search(rf"\b{re.escape(connector)}\b", lowered):
                parts = [
                    part.strip(" ,.?!")
                    for part in re.split(rf"\b{re.escape(connector)}\b", query, flags=re.IGNORECASE)
                    if part.strip(" ,.?!")
                ]
                break
        if len(parts) == 1:
            for joiner in joiners:
                if re.search(rf"\b{re.escape(joiner)}\b", parts[0].lower()):
                    parts = [
                        part.strip(" ,.?!")
                        for part in re.split(
                            rf"\b{re.escape(joiner)}\b", parts[0], flags=re.IGNORECASE
                        )
                        if part.strip(" ,.?!")
                    ]
                    break
        if len(parts) > 1:
            for rule in config.get("context_aliases", []):
                triggers = [str(item) for item in rule.get("requires_any", [])]
                if not any(trigger in lowered for trigger in triggers):
                    continue
                term = str(rule.get("term", "")).lower()
                expansion = str(rule.get("expansion", ""))
                if term and expansion:
                    parts = [expansion if part.lower() == term else part for part in parts]
        return parts if len(parts) > 1 else [query]

    def search(self, query: str, max_results: int = 5, *, alternate: bool = False) -> list[str]:
        """Pull live snippets; ``alternate`` skips the primary Wikipedia extract."""
        self.last_sources = []
        subqueries = self._split_comparison(query)
        if len(subqueries) > 1:
            snippets: list[str] = []
            sources: list[ResearchSource] = []
            for subquery in subqueries:
                snippets.extend(self.search(subquery, max_results, alternate=alternate))
                sources.extend(self.last_sources)
            self.last_sources = self._dedupe_sources(sources)
            return snippets
        query = self._normalize_query(query)
        self._alias_titles = self._alias_titles_for(query)
        subject = self._subject_query(query)
        self._weak_results = []
        weak: list[str] = []

        # The plain web search answers natural questions ("best time of year
        # to visit Japan") that the keyword article lookup cannot; it gets the
        # full query, because stripping words produces unsearchable strings.
        if not alternate:
            results = self._search_duckduckgo(query, max_results)
            if results and self._is_relevant(subject, results):
                return results
            weak = list(results)

        results = self._search_keyless(subject, max_results, alternate=alternate)
        if results:
            return results
        weak = weak or list(self._weak_results)

        if not alternate:
            results = self._search_keyless(query, max_results, alternate=True)
            if results:
                return results
            weak = weak or self._weak_results

        # Every source returned something unrelated to the subject: one
        # broader attempt before answering with the weak material. Built from
        # the full query so numbers ("10000 steps") survive the stopword strip.
        broader = self._broad_query(query)
        if broader:
            results = self._search_keyless(broader, max_results, alternate=alternate)
            if results:
                return results
            weak = weak or self._weak_results
        return weak

    @staticmethod
    def _alias_titles_for(query: str) -> list[str]:
        """Curated article titles whose cue phrases appear in the request."""
        try:
            aliases = load_json(project_path("config", "research_topics.json")).get("aliases", [])
        except (OSError, ValueError):
            return []
        lowered = query.lower()
        for alias in aliases:
            if any(str(term) in lowered for term in alias.get("any", [])):
                return [str(title) for title in alias.get("titles", []) if title]
        return []

    def _query_terms(self, query: str) -> list[str]:
        stopwords, _ = _heuristics()
        return [
            word.lower()
            for word in re.findall(r"[A-Za-z][A-Za-z0-9-]+", query)
            if word.lower() not in stopwords
        ]

    def _is_relevant(self, query: str, snippets: list[str]) -> bool:
        """Does the material actually cover the query, or just share a word?"""
        terms = self._query_terms(query)
        if not terms:
            return bool(snippets)
        text = " ".join(snippets).lower()
        matched = sum(1 for term in terms if term in text)
        coverage = float(_search_config().get("min_query_term_coverage", 0.5) or 0.5)
        return matched / len(terms) >= coverage

    def _focus_topic(self, text: str) -> str:
        """The searchable subject of ``text``, without its claim words.

        "health benefits of eating strawberries daily" -> "strawberries", so a
        follow-up's angle is not buried behind the original question's framing.
        """
        stopwords, bonus = _heuristics()
        connectors = {
            str(word).lower()
            for key in ("comparison_connectors", "comparison_joiners")
            for word in _search_config().get(key, [])
        }
        # Numbers survive ("walking 10000 steps"); the subject helper drops them.
        terms = [
            word
            for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9-]*", text)
            if word.lower() not in stopwords
            and word.lower() not in bonus
            and word.lower() not in connectors
        ]
        return " ".join(terms) or self._subject_query(text)

    def _broad_query(self, query: str) -> str:
        """A shorter core of the query for one retry ('' when already short)."""
        limit = int(_search_config().get("broad_query_max_terms", 3) or 3)
        stopwords, _ = _heuristics()
        # Numbers stay here ("walking 10000 steps" is the searchable core),
        # though they never count as query terms for the relevance check.
        tokens = [
            word
            for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9-]*", query)
            if word.lower() not in stopwords
        ]
        if len(tokens) <= limit:
            return ""
        return " ".join(tokens[:limit])

    def _search_duckduckgo(self, query: str, max_results: int) -> list[str]:
        if DDGS is None:
            logger.warning("duckduckgo-search not installed")
            return []
        # The web backend intermittently answers "No results found" for a
        # perfectly normal query; one short retry usually returns real hits.
        attempts = int(_search_config().get("web_retry_attempts", 2) or 2)
        delay = float(_search_config().get("web_retry_delay_s", 1.0) or 1.0)
        results: list[dict[str, Any]] = []
        for attempt in range(1, max(1, attempts) + 1):
            try:
                with DDGS() as ddgs:
                    results = list(ddgs.text(query, max_results=max_results))
            except Exception as exc:  # noqa: BLE001 — fall back to other sources
                logger.warning("DuckDuckGo search failed (attempt %d): %s", attempt, exc)
                results = []
            if results or attempt >= max(1, attempts):
                break
            time.sleep(delay)
        try:
            snippets: list[str] = []
            sources: list[ResearchSource] = []
            for result in results:
                text = str(result.get("body") or result.get("title") or "")
                if not text:
                    continue
                snippets.append(text)
                sources.append(
                    self._source(
                        str(result.get("title", "DuckDuckGo")),
                        str(result.get("href") or f"https://duckduckgo.com/?q={quote(query)}"),
                        0.5,
                    )
                )
            self.last_sources = sources[:max_results]
            return snippets[:max_results]
        except Exception as exc:  # noqa: BLE001
            logger.error("DuckDuckGo search failed: %s", exc)
            return []

    def _search_keyless(
        self, query: str, max_results: int, *, alternate: bool = False
    ) -> list[str]:
        """Keyless fallbacks that keep working when the DDG package is blocked."""
        sources = (
            (self._ddg_instant_answer, self._wikipedia_search, self._wikipedia_extract)
            if alternate
            else (self._wikipedia_extract, self._ddg_instant_answer, self._wikipedia_search)
        )
        self._weak_results = []
        for source in sources:
            try:
                snippets = source(query, max_results)
            except Exception as exc:  # noqa: BLE001
                logger.warning("%s failed: %s", source.__name__, exc)
                continue
            if not snippets:
                continue
            if self._is_relevant(query, snippets):
                return snippets[:max_results]
            # Shares a word with the query but does not cover it (a "steps"
            # match on a dance article): keep looking, remember it weakly.
            logger.info(
                "%s returned weakly related snippets for %r",
                source.__name__,
                query,
            )
            self._weak_results = self._weak_results or snippets[:max_results]
        return []

    def _ddg_instant_answer(self, query: str, max_results: int) -> list[str]:
        params: dict[str, str | int] = {
            "q": query,
            "format": "json",
            "no_html": 1,
            "skip_disambig": 1,
        }
        response = requests.get(
            "https://api.duckduckgo.com/",
            params=params,
            headers=_HEADERS,
            timeout=_SEARCH_TIMEOUT_S,
        )
        response.raise_for_status()
        data = response.json()
        snippets: list[str] = []
        sources: list[ResearchSource] = []
        abstract = data.get("AbstractText")
        if abstract:
            snippets.append(str(abstract))
            sources.append(
                self._source(
                    str(data.get("Heading") or "DuckDuckGo"),
                    str(data.get("AbstractURL") or f"https://duckduckgo.com/?q={quote(query)}"),
                    0.65,
                )
            )
        for topic in data.get("RelatedTopics", []):
            if len(snippets) >= max_results:
                break
            if isinstance(topic, dict) and topic.get("Text"):
                snippets.append(str(topic["Text"]))
                sources.append(
                    self._source(
                        str(topic.get("Text", "")).split(" - ", 1)[0][:60],
                        str(topic.get("FirstURL") or f"https://duckduckgo.com/?q={quote(query)}"),
                        0.55,
                    )
                )
        self.last_sources = sources[:max_results]
        return snippets[:max_results]

    def _wikipedia_titles(self, query: str, limit: int = 3) -> list[str]:
        """Resolve relevance-ranked article titles through the search API.

        Using single query words as titles resolved "health benefits of green
        tea" to the colour **Green**, so the search engine picks the article
        for the whole phrase instead.
        """
        params: dict[str, str | int] = {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "format": "json",
            "srlimit": limit,
        }
        response = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params=params,
            headers=_HEADERS,
            timeout=_SEARCH_TIMEOUT_S,
        )
        response.raise_for_status()
        hits = response.json().get("query", {}).get("search", [])
        return [str(hit.get("title", "")).strip() for hit in hits if hit.get("title")]

    def _wikipedia_extract(self, query: str, max_results: int) -> list[str]:
        """Fetch relevant paragraphs from Wikipedia in one batched request."""
        stopwords, bonus_terms = _heuristics()
        words = [
            word.lower()
            for word in re.findall(r"[A-Za-z][A-Za-z0-9-]+", query)
            if word.lower() not in stopwords
        ]
        try:
            resolved = self._wikipedia_titles(query)
        except Exception as exc:  # noqa: BLE001 — fall back to word titles
            logger.debug("Wikipedia title lookup failed: %s", exc)
            resolved = []
        # Curated titles win over whatever the search engine guessed; they are
        # kept apart from the word titles so an alias cannot be buried.
        titles: list[str] = list(self._alias_titles)
        try:
            aliases = load_json(project_path("config", "research_topics.json")).get("aliases", [])
        except (OSError, ValueError):
            aliases = []
        lowered = query.lower()
        for alias in aliases:
            if any(str(term) in lowered for term in alias.get("any", [])):
                titles.extend(str(title) for title in alias.get("titles", []))
        # A curated alias names the article for this topic; mixing in words the
        # search engine guessed ("Baby Steps", "The Walking Dead") buries it.
        if not titles:
            titles.extend(resolved[:3])
            if not resolved:
                titles.extend(sorted(set(words), key=len, reverse=True)[:4])
        titles.append(query.strip().rstrip("?"))
        titles = list(dict.fromkeys(t for t in titles if t))[:8]
        if not titles:
            return []

        params: dict[str, str | int] = {
            "action": "query",
            "prop": "extracts",
            "explaintext": 1,
            "titles": "|".join(titles),
            "format": "json",
            "redirects": 1,
        }
        response = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params=params,
            headers=_HEADERS,
            timeout=_SEARCH_TIMEOUT_S,
        )
        response.raise_for_status()
        pages = (response.json().get("query") or {}).get("pages") or {}
        query_terms = set(words)
        scored: list[tuple[float, str, dict[str, object]]] = []
        for page in pages.values():
            extract = str(page.get("extract", "")).strip()
            try:
                disambiguation = load_json(project_path("config", "research_topics.json")).get(
                    "disambiguation_phrases", []
                )
            except (OSError, ValueError):
                disambiguation = ["may refer to"]
            # Only the opening of a disambiguation page says "X may refer to";
            # matching the whole article dropped valid pages whose body happens
            # to contain the phrase (the Green tea article does).
            intro = extract.lower()[:300]
            if any(str(phrase) in intro for phrase in disambiguation):
                continue
            for paragraph in extract.split("\n"):
                paragraph = paragraph.strip()
                if len(paragraph) < 80:
                    continue
                text = paragraph.lower()
                score = sum(1.0 for term in query_terms if term in text)
                score += 0.5 * sum(1 for term in bonus_terms if term in text)
                if score:
                    scored.append((score, paragraph[:1200], page))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        selected = scored[:max_results]
        self.last_sources = self._dedupe_sources(
            [
                self._source(
                    str(page.get("title", "Wikipedia")),
                    self._wiki_url(str(page.get("title", ""))),
                    0.5 + score * 0.1,
                )
                for score, _, page in selected
            ]
        )
        return [paragraph for _, paragraph, _ in selected]

    def _wikipedia_search(self, query: str, max_results: int) -> list[str]:
        params: dict[str, str | int] = {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "format": "json",
            "srlimit": max_results,
        }
        response = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params=params,
            headers=_HEADERS,
            timeout=_SEARCH_TIMEOUT_S,
        )
        response.raise_for_status()
        hits = response.json().get("query", {}).get("search", [])
        self.last_sources = self._dedupe_sources(
            [
                self._source(
                    str(hit.get("title", "Wikipedia")),
                    self._wiki_url(str(hit.get("title", ""))),
                    0.55,
                )
                for hit in hits[:max_results]
            ]
        )
        return [
            html.unescape(_HTML_TAG_RE.sub("", str(hit.get("snippet", ""))))
            for hit in hits[:max_results]
        ]

    def _summarize(self, task: str, snippets: list[str]) -> str:
        messages = [
            {
                "role": "system",
                "content": get_system_prompt("agents", "research", "summarize_prompt"),
            },
            {
                "role": "user",
                "content": f"Task: {task}\n\nSnippets:\n" + "\n".join(snippets),
            },
        ]
        try:
            return str(self._llm.complete(messages)).strip()
        except ProviderError as exc:
            # Never answer with the raw snippets: they are scraped fragments,
            # not an answer, and a voice assistant would read them aloud.
            logger.error("Research failed: %s", exc)
            raise ResearchUnavailable(str(exc)) from exc

    @staticmethod
    def _no_relevant_info(answer: str) -> bool:
        marker = str(get_system_prompt("agents", "research", "no_relevant_marker", default=""))
        if not marker:
            return False
        return answer.strip().upper().startswith(marker.upper())

    @staticmethod
    def _pipeline_enabled() -> bool:
        """Is search → fetch → extract → rerank → cite in use for this turn?"""
        return bool(get_setting("research", "pipeline", default=False))

    def _summarize_cited(self, task: str, context: str) -> str:
        """Answer from numbered passages, asking for a marker after each claim."""
        progress.report("writing")
        messages = [
            {
                "role": "system",
                "content": get_system_prompt("agents", "research", "cited_prompt"),
            },
            {"role": "user", "content": f"Question: {task}\n\nSources:\n{context}"},
        ]
        try:
            return str(self._llm.complete(messages)).strip()
        except ProviderError as exc:
            logger.error("Cited research failed: %s", exc)
            raise ResearchUnavailable(str(exc)) from exc

    def _cited_passages(self, task: str) -> list[Any] | None:
        """The P4 pipeline's passages for ``task`` (search -> fetch -> extract
        -> rerank), or None when the pipeline has nothing to cite.

        A pipeline that finds no readable page is not a failure: the caller then
        runs the snippet path, which is what research did before this phase.
        """
        from src.l6_agents.research import extract, fetch, rerank, search

        query = self._normalize_query(task)
        progress.report("searching")
        try:
            hits = search.search(query)
        except search.SearchUnavailable as exc:
            logger.warning("Every search provider failed: %s", exc)
            return None
        if not hits:
            return None
        passages: list[extract.Passage] = []
        if get_setting("research", "fetch", "enabled", default=True):
            title_by_url = {hit.url: hit.title for hit in hits}
            pages = fetch.fetch_pages([hit.url for hit in hits])
            for page in pages:
                page.title = title_by_url.get(page.url, "")
            passages = extract.extract_pages(pages)
        if not passages:
            # Rollback path (`research.fetch.enabled: false`) and the case where
            # no fetched page was readable: cite the search snippets instead.
            passages = [
                extract.Passage(
                    url=hit.url,
                    title=hit.title,
                    text=hit.snippet,
                    start=0,
                    end=len(hit.snippet),
                )
                for hit in hits
                if len(hit.snippet) >= 80
            ]
        if not passages:
            return None
        passages = rerank.rerank(query, passages)
        if not passages:
            return None
        return passages

    def _refine_cited(
        self, base_task: str, refinement: str, base_passages: list[Any]
    ) -> str | None:
        """A refinement through the cited pipeline (D12.2).

        The refinement's new angle is searched (leading the query), the base
        (thread) passages are context, and one cited answer is written over the
        merged passage set.
        """
        from src.l6_agents.research import cite

        task = f"{base_task}\n\nUser's additional focus: {refinement}"
        focus_hint = get_system_prompt("agents", "research", "refinement_focus")
        if focus_hint:
            task = f"{task}\n{focus_hint}"
        queries = [f"{refinement} {self._focus_topic(base_task)}".strip()]
        for subquery in self._split_comparison(base_task):
            queries.append(f"{refinement} {self._focus_topic(subquery)}".strip())
        passages = list(base_passages)
        seen = {(passage.url, passage.start, passage.end) for passage in passages}
        for query in queries:
            new = self._cited_passages(query)
            if not new:
                continue
            for passage in new:
                key = (passage.url, passage.start, passage.end)
                if key not in seen:
                    seen.add(key)
                    passages.append(passage)
        if not passages:
            return None
        answer = self._summarize_cited(task, cite.build_context(passages))
        if self._no_relevant_info(answer):
            self.last_sources = []
            self.citation_support = 0.0
            return get_system_prompt("agents", "research", "no_relevant_results")
        report = cite.audit(answer, len(passages))
        self.citation_support = report.support
        if not report.text:
            # Every claim was uncited: that is a refusal, not an answer.
            logger.info("Cited answer had no resolvable citations (%s)", report.to_dict())
            self.last_sources = []
            return get_system_prompt("agents", "research", "no_relevant_results")
        self.last_sources = cite.sources(passages, report)
        text = report.text
        followup = get_system_prompt("agents", "research", "followup_question")
        if followup and not text.endswith("?"):
            text = f"{text}\n\n{followup}"
        return text

    def _cited_research(self, task: str) -> str | None:
        """The P4 pipeline, or None when it has nothing to cite.

        A pipeline that finds no readable page is not a failure: the caller then
        runs the snippet path, which is what research did before this phase.
        """
        from src.l6_agents.research import cite

        passages = self._cited_passages(task)
        if passages is None:
            return None
        answer = self._summarize_cited(task, cite.build_context(passages))
        if self._no_relevant_info(answer):
            self.last_sources = []
            self.citation_support = 0.0
            return get_system_prompt("agents", "research", "no_relevant_results")
        report = cite.audit(answer, len(passages))
        self.citation_support = report.support
        if not report.text:
            # Every claim was uncited: that is a refusal, not an answer.
            logger.info("Cited answer had no resolvable citations (%s)", report.to_dict())
            self.last_sources = []
            return get_system_prompt("agents", "research", "no_relevant_results")
        self.last_sources = cite.sources(passages, report)
        text = report.text
        followup = get_system_prompt("agents", "research", "followup_question")
        if followup and not text.endswith("?"):
            text = f"{text}\n\n{followup}"
        return text

    def deep(self, task: str) -> str:
        """Plan → research each sub-question → assemble a cited report (P5)."""
        from src.l6_agents.research import plan as deep_plan

        self.failed = False
        self.citation_support = None
        self.deep_report = None
        try:
            report = deep_plan.deep_research(task, llm=self._llm)
        except Exception:
            logger.exception("Deep research failed")
            self.failed = True
            return get_system_prompt("agents", "research", "failed")
        self.deep_report = report
        self.citation_support = report.support
        self.last_sources = list(report.sources) if report.sources else []
        heading = f"Deep research: {report.words} words, {len(report.sources)} sources"
        logger.info("%s (%s)", heading, "truncated" if report.truncated else "complete")
        return report.markdown.strip()

    def run(
        self,
        task: str,
        *,
        alternate_sources: bool = False,
        refinement: str | None = None,
        deep: bool = False,
    ) -> str:
        if deep and refinement is None:
            return self.deep(task)
        self.failed = False
        self.citation_support = None
        self.deep_report = None
        try:
            return self._research(task, alternate_sources=alternate_sources, refinement=refinement)
        except ResearchUnavailable:
            self.failed = True
            self.last_sources = []
            self.citation_support = None
            return get_system_prompt("agents", "research", "failed")

    def _research(
        self,
        task: str,
        *,
        alternate_sources: bool = False,
        refinement: str | None = None,
    ) -> str:
        base_task = task
        query = base_task
        if self._pipeline_enabled() and not alternate_sources:
            if refinement is None:
                cited = self._cited_research(base_task)
                if cited is not None:
                    return cited
            else:
                # D12.2: a refinement goes through the cited pipeline with the
                # refinement leading the new queries and the base (thread)
                # passages as context.
                base_passages = self._cited_passages(base_task)
                if base_passages is not None:
                    refined = self._refine_cited(base_task, refinement, base_passages)
                    if refined is not None:
                        return refined
        progress.report("searching")
        snippets = self.search(base_task, alternate=alternate_sources)
        if refinement:
            sources = list(self.last_sources)
            # A follow-up names a new angle ("What about the downsides?"), so
            # that angle has to be searched, not merely appended to the summary
            # task. It also has to *lead* the query: trailing it behind the
            # original claim returns the same benefits pages, while
            # "downsides strawberries" returns the side-effect articles.
            query = f"{refinement} {self._focus_topic(base_task)}".strip()
            for subquery in self._split_comparison(base_task):
                snippets.extend(self.search(f"{refinement} {self._focus_topic(subquery)}".strip()))
                sources.extend(self.last_sources)
            snippets = list(dict.fromkeys(snippets))
            self.last_sources = self._dedupe_sources(sources)
            task = f"{task}\n\nUser's additional focus: {refinement}"
            focus_hint = get_system_prompt("agents", "research", "refinement_focus")
            if focus_hint:
                task = f"{task}\n{focus_hint}"
        if not snippets:
            return get_system_prompt("agents", "research", "no_results")
        progress.report("writing")
        answer = self._summarize(task, snippets)
        if self._no_relevant_info(answer):
            # The material was found but does not address the task (a "steps"
            # match on a dance article): one broader search before refusing.
            broader = self._broad_query(self._normalize_query(query))
            if broader:
                sources = list(self.last_sources)
                extra = self.search(broader, alternate=True)
                merged = list(dict.fromkeys([*snippets, *extra]))
                if len(merged) > len(snippets):
                    logger.info("Research snippets were unrelated; retried with %r", broader)
                    snippets = merged
                    self.last_sources = self._dedupe_sources([*sources, *self.last_sources])
                    progress.report("writing")
                    answer = self._summarize(task, snippets)
        if self._no_relevant_info(answer):
            # The web backend intermittently returns unrelated hits for a query
            # it answers correctly a moment later ("strawberries" was refused,
            # then answered on the same query): one fresh round before giving
            # up, so a flaky result page does not become a refusal.
            retries = int(_search_config().get("final_retry_rounds", 1) or 0)
            for _ in range(max(0, retries)):
                fresh = self.search(self._normalize_query(query))
                merged = list(dict.fromkeys([*snippets, *fresh]))
                if len(merged) == len(snippets):
                    break
                logger.info("Research found no answer; retried a fresh search")
                snippets = merged
                answer = self._summarize(task, snippets)
                if not self._no_relevant_info(answer):
                    break
        if self._no_relevant_info(answer):
            # Nothing answered the task: do not show unrelated citations.
            self.last_sources = []
            return get_system_prompt("agents", "research", "no_relevant_results")
        if answer and not answer.endswith("?"):
            followup = get_system_prompt("agents", "research", "followup_question")
            if followup:
                answer = f"{answer}\n\n{followup}"
        return answer
