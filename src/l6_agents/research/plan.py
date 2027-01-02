"""Deep research: one question becomes sub-questions, evidence, and a report.

A single search answers a single question. A deep run plans up to four
sub-questions, researches each one through the P4 pipeline, writes a cited
section per sub-question from that section's own passages, and assembles a
Markdown report with one source table. Nothing is assembled from memory: a
section whose sentences do not resolve to a passage in the table is emptied and
reported as unsourced, so the report can be checked against itself.
"""

from __future__ import annotations

import contextvars
import logging
import re
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.l3_llm.agent_llm import AgentLLM
from src.l3_llm.provider import ProviderError
from src.l6_agents.research import cite, extract, fetch, rerank, search
from src.l6_agents.research.extract import Passage
from src.shared import progress
from src.shared.data_structures import ResearchSource
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, get_system_prompt, project_path

logger: logging.Logger = get_logger("casper.l6.research.plan")

_JSON_LIST = re.compile(r"\[[^\]]*\]", re.DOTALL)
_QUESTION_START = re.compile(
    r"^(?:what|how|why|when|where|which|who|whose|does|do|did|is|are|was|were|can|could|should|would|will)\b[\s,:]*",
    re.IGNORECASE,
)
_PUNCT = ",;: "


class PlanningError(RuntimeError):
    """The planner produced nothing usable and no fallback applies."""


@dataclass(frozen=True)
class Step:
    """One timed action in a deep run, in the order it happened."""

    name: str
    detail: str
    duration_ms: float
    status: str = "ok"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "detail": self.detail,
            "duration_ms": round(self.duration_ms, 1),
            "status": self.status,
        }


@dataclass
class Section:
    """One sub-question's evidence and the cited answer written from it."""

    question: str
    passages: list[Passage] = field(default_factory=list)
    first_index: int = 1
    answer: str = ""
    support: float = 0.0
    sources: list[ResearchSource] = field(default_factory=list)

    @property
    def cited(self) -> bool:
        return bool(self.answer.strip()) and self.support > 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "answer": self.answer,
            "support": round(self.support, 3),
            "sources": [source["url"] for source in self.sources],
        }


@dataclass
class Report:
    """A finished deep run."""

    query: str
    sections: list[Section] = field(default_factory=list)
    sources: list[ResearchSource] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    markdown: str = ""
    path: Path | None = None
    elapsed_s: float = 0.0
    truncated: bool = False
    headings: list[str] = field(default_factory=list)

    @property
    def words(self) -> int:
        return sum(len(section.answer.split()) for section in self.sections)

    @property
    def support(self) -> float:
        """Share of sections that carry at least one resolvable citation."""
        if not self.sections:
            return 0.0
        return sum(1 for section in self.sections if section.cited) / len(self.sections)

    @property
    def unsourced(self) -> list[str]:
        return [section.question for section in self.sections if not section.cited]

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "words": self.words,
            "support": round(self.support, 3),
            "sections": len(self.sections),
            "sources": len(self.sources),
            "unsourced": self.unsourced,
            "truncated": self.truncated,
            "elapsed_s": round(self.elapsed_s, 1),
            "steps": [step.to_dict() for step in self.steps],
        }


def _setting(*keys: str, default: Any = None) -> Any:
    return get_setting("research", "deep", *keys, default=default)


def _clean_question(text: str) -> str:
    return text.strip().strip("\"'*").strip().rstrip(_PUNCT).strip()


def parse_questions(reply: str, *, limit: int) -> list[str]:
    """Sub-questions from a planner reply, however the model formatted them.

    Models return a JSON array, a numbered list, or a bare list of lines, and a
    plan is not worth failing a research run over: every shape is read, then
    deduplicated case-insensitively and capped.
    """
    candidates: list[str] = []
    match = _JSON_LIST.search(reply)
    if match:
        import json

        try:
            parsed = json.loads(match.group(0))
        except ValueError:
            parsed = []
        if isinstance(parsed, list):
            candidates = [str(item) for item in parsed if isinstance(item, (str, int, float))]

    def from_lines(text: str) -> list[str]:
        found: list[str] = []
        for line in text.splitlines():
            stripped = re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s*", "", line).strip()
            if stripped and not stripped.startswith("```"):
                found.append(stripped)
        return found

    def collect(items: list[str]) -> list[str]:
        seen: set[str] = set()
        questions: list[str] = []
        for candidate in items:
            question = _clean_question(candidate)
            key = re.sub(r"[^a-z0-9 ]+", "", question.lower()).strip()
            if len(question) < 8 or key in seen:
                continue
            seen.add(key)
            questions.append(question)
            if len(questions) >= limit:
                break
        return questions

    questions = collect(candidates)
    if not questions:
        # A JSON array of numbers, an empty array, or prose around one: the
        # lines outside the JSON are the real plan.
        questions = collect(from_lines(reply))
    return questions


def plan(
    question: str,
    *,
    llm: AgentLLM | None = None,
    limit: int | None = None,
) -> list[str]:
    """Break a question into research sub-questions (the question itself if not).

    Any planner failure returns the question unchanged: a deep run with one
    sub-question is a slower quick run, which is a result; a crash is not.
    """
    maximum = int(limit if limit is not None else _setting("max_questions", default=4))
    prompt = get_system_prompt("agents", "research", "plan_prompt")
    if not prompt:
        return [question]
    model = llm or AgentLLM("research")
    try:
        reply = str(
            model.complete(
                [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": question},
                ]
            )
        )
    except ProviderError as exc:
        logger.warning("Planner unavailable, researching the question as asked: %s", exc)
        return [question]
    questions = parse_questions(reply, limit=maximum)
    if not questions:
        logger.info("Planner returned no usable sub-questions; using the question itself")
        return [question]
    logger.info("Deep research plan for %r: %s", question[:60], questions)
    return questions


def search_query(question: str, *, max_terms: int = 12) -> str:
    """A sub-question shaped like something a search engine will answer.

    A planner writes "What physical principles enable noise-cancelling
    headphones to attenuate low-frequency sounds?", which search backends often
    return nothing for. Dropping the question word and the question mark is
    enough to turn it into terms without losing what is being asked.
    """
    stripped = _QUESTION_START.sub("", question.strip()).strip()
    stripped = stripped.rstrip("?.!;: ").strip()
    words = stripped.split()
    return " ".join(words[:max_terms]) if words else question


def gather(
    question: str,
    *,
    max_pages: int | None = None,
    max_results: int | None = None,
) -> list[Passage]:
    """The P4 pipeline for one sub-question: search → fetch → extract → rerank."""
    hits = search.search(question, max_results=max_results)
    if not hits:
        # The full sentence found nothing; the terms are the second attempt.
        terms = search_query(question)
        if terms and terms != question:
            logger.info("No hits for %r; retrying as %r", question[:60], terms)
            hits = search.search(terms, max_results=max_results)
    if not hits:
        return []
    titles = {hit.url: hit.title for hit in hits}
    passages: list[Passage] = []
    if get_setting("research", "fetch", "enabled", default=True):
        pages = fetch.fetch_pages([hit.url for hit in hits], max_pages=max_pages)
        for page in pages:
            page.title = titles.get(page.url, "")
        passages = extract.extract_pages(pages)
    if not passages:
        passages = [
            Passage(
                url=hit.url,
                title=hit.title,
                text=hit.snippet,
                start=0,
                end=len(hit.snippet),
            )
            for hit in hits
            if len(hit.snippet) >= 80
        ]
    return rerank.rerank(question, passages)


def write_section(
    question: str,
    passages: list[Passage],
    *,
    llm: AgentLLM,
    start: int,
    prompt_key: str = "section_prompt",
) -> str:
    """The cited answer for one sub-question, from that sub-question's passages."""
    prompt = get_system_prompt("agents", "research", prompt_key)
    if not prompt:
        return ""
    material = cite.build_context(passages, start=start)
    try:
        return str(
            llm.complete(
                [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": f"Question: {question}\n\nSources:\n{material}"},
                ]
            )
        ).strip()
    except ProviderError as exc:
        logger.warning("Section synthesis failed for %r: %s", question[:60], exc)
        return ""


def cited_section(
    question: str,
    passages: list[Passage],
    *,
    llm: AgentLLM,
    start: int,
) -> cite.CitationReport:
    """Write a section, and rewrite it once if nothing it said could be cited.

    The post-check is deliberately unforgiving; a model that drifts into an
    uncited sentence loses it. A single stricter retry recovers most of those
    sections, and after that an empty section is the honest answer.
    """
    top = start + len(passages) - 1
    report = cite.CitationReport("", 0.0, 0, 0, 0, [])
    for attempt in ("section_prompt", "section_retry_prompt"):
        raw = write_section(question, passages, llm=llm, start=start, prompt_key=attempt)
        report = cite.audit(raw, top, low=start)
        if report.text:
            return report
        logger.info("Section %r had no resolvable citations on %s", question[:60], attempt)
    return report


def number_sections(sections: Iterable[Section]) -> list[ResearchSource]:
    """Number every passage once, in section order, and return the source table.

    One index space for the whole report is what lets a marker in any section
    point at one row of one table; the same URL appearing under two
    sub-questions keeps a single row.
    """
    table: list[ResearchSource] = []
    by_url: dict[str, int] = {}
    next_index = 1
    for section in sections:
        numbered: list[Passage] = []
        for passage in section.passages:
            if passage.url not in by_url:
                by_url[passage.url] = len(table) + 1
                table.append(
                    ResearchSource(
                        title=passage.title or passage.url,
                        url=passage.url,
                        confidence=round(max(0.3, 1.0 - len(table) * 0.05), 2),
                    )
                )
            numbered.append(
                Passage(
                    url=passage.url,
                    title=passage.title,
                    text=passage.text,
                    start=passage.start,
                    end=passage.end,
                    index=by_url[passage.url],
                )
            )
        section.passages = numbered
        section.first_index = next_index
        next_index += len(numbered)
    return table


def assemble(query: str, sections: list[Section], table: list[ResearchSource]) -> str:
    """The report as Markdown: one section per sub-question, then the sources."""
    # The request word is not part of the title; the query itself stays as asked.
    title = re.sub(
        r"^(?:please\s+)?research(?:\s+(?:about|on))?\s+", "", query.strip(), flags=re.IGNORECASE
    )
    lines = [f"# {title.rstrip('.')}", ""]
    for section in sections:
        lines.append(f"## {section.question}")
        lines.append("")
        if section.cited:
            lines.append(section.answer.strip())
        else:
            lines.append(get_system_prompt("agents", "research", "section_no_evidence"))
        lines.append("")
    if table:
        lines.append("## Sources")
        lines.append("")
        for index, source in enumerate(table, start=1):
            lines.append(f"{index}. [{source['title']}]({source['url']})")
    return "\n".join(lines).strip() + "\n"


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug or "research")[:60]


def save_report(markdown: str, query: str, *, directory: Path | None = None) -> Path:
    """Write the report where artifacts live, one file per run."""
    root = directory or project_path(
        str(get_setting("storage", "artifacts_dir", default="data/artifacts")), "research"
    )
    root.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = root / f"{_slug(query)}-{stamp}.md"
    path.write_text(markdown, encoding="utf-8")
    return path


def deep_research(
    query: str,
    *,
    llm: AgentLLM | None = None,
    on_step: Callable[[Step], None] | None = None,
    budget_s: float | None = None,
    save: bool = True,
) -> Report:
    """Plan, research each sub-question, and assemble one cited report.

    The budget stops the run between sub-questions rather than mid-sentence, and
    what was finished is still assembled and returned: a shorter report beats no
    report, and the caller can see ``truncated``.
    """
    started = time.monotonic()
    limit_s = float(budget_s if budget_s is not None else _setting("budget_s", default=240))
    model = llm or AgentLLM("research")
    report = Report(query=query)

    def record(step: Step) -> None:
        report.steps.append(step)
        if on_step is not None:
            on_step(step)

    def ran(name: str, detail: str, started_at: float, status: str = "ok") -> Step:
        step = Step(name, detail, (time.monotonic() - started_at) * 1000, status)
        record(step)
        return step

    progress.report("searching")
    mark = time.monotonic()
    questions = plan(query, llm=model)
    ran("plan", f"{len(questions)} sub-question(s)", mark)

    sections = [Section(question=question) for question in questions]
    workers = max(1, int(_setting("concurrency", default=2)))
    pages = int(_setting("max_pages_per_question", default=3))
    with ThreadPoolExecutor(max_workers=workers) as pool:

        def collect(section: Section) -> list[Passage]:
            mark = time.monotonic()
            try:
                passages = gather(section.question, max_pages=pages)
            except Exception as exc:  # noqa: BLE001 — one dead sub-question is not the run
                logger.warning("Gather failed for %r: %s", section.question[:60], exc)
                ran("gather", f"{section.question[:60]} — {type(exc).__name__}", mark, "error")
                return []
            ran("gather", f"{section.question[:60]} — {len(passages)} passages", mark)
            return passages

        # Each thread needs the turn's context, or it reports no progress and Stop never reaches it.
        futures = [
            (section, pool.submit(contextvars.copy_context().run, collect, section))
            for section in sections
        ]
        for section, future in futures:
            section.passages = future.result()

    table = number_sections(sections)

    for section in sections:
        if time.monotonic() - started >= limit_s:
            report.truncated = True
            ran(
                "budget",
                "stopped before writing the remaining sections",
                time.monotonic(),
                "skipped",
            )
            logger.info("Deep research budget of %.0fs reached; assembling what is done", limit_s)
            break
        mark = time.monotonic()
        if not section.passages:
            ran("synthesize", f"{section.question[:60]} — no passages", mark, "skipped")
            continue
        progress.report("writing")
        checked = cited_section(
            section.question, section.passages, llm=model, start=section.first_index
        )
        section.answer = checked.text
        section.support = checked.support
        section.sources = cite.sources(section.passages, checked, start=section.first_index)
        ran("synthesize", f"{section.question[:60]} — support {checked.support:.2f}", mark)

    report.sections = sections
    report.sources = table
    report.headings = [section.question for section in sections]
    report.markdown = assemble(query, sections, table)
    mark = time.monotonic()
    if save:
        try:
            report.path = save_report(report.markdown, query)
        except OSError as exc:
            logger.warning("Report not saved: %s", exc)
    ran("assemble", f"{report.words} words, {len(table)} sources", mark)
    report.elapsed_s = time.monotonic() - started
    return report


__all__ = [
    "PlanningError",
    "Report",
    "Section",
    "Step",
    "assemble",
    "cited_section",
    "deep_research",
    "gather",
    "number_sections",
    "parse_questions",
    "plan",
    "save_report",
    "search_query",
    "write_section",
]
