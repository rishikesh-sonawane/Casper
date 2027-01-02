"""Layer 5: the single dispatcher.

One place decides which capability handles a turn, and it always says why:

* the **fast-path table** answers explicit requests deterministically (a clock
  command, "what's in my travel note", "forget my passport", a refinement of
  the last research answer) and carries a :class:`ReasonCode`;
* the **model** answers the rest through one small pydantic-ai agent with a
  typed output, falling back to the configured keyword map when the provider
  is unavailable.

``Conductor.run`` executes the chosen route, so nothing else in the stack
needs to know how a specialist is invoked.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.l4_router.router import SmartRouter
from src.l5_orchestration import chain, intent, reminders
from src.l5_orchestration.session import current_session
from src.l7_memory.research_threads import ResearchThread, ResearchThreadStore
from src.shared.data_structures import RouterDecision
from src.shared.logging_config import get_logger
from src.shared.utils import get_env, get_setting

logger: logging.Logger = get_logger("casper.l5.conductor")

Route = Literal[
    "chat",
    "direct",
    "research",
    "coding",
    "browser",
    "mac_control",
    "notes",
    "memory_access",
]

ROUTES: tuple[str, ...] = (
    "chat",
    "direct",
    "research",
    "coding",
    "browser",
    "mac_control",
    "notes",
    "memory_access",
)

# Words that can surround "research" without naming a subject. A clause built
# only from these ("can you do some research for me") must ask for a topic
# instead of searching for its own filler (\"I was just testing you\" once became
# a search for the jazz album \"Just Testing\").
_RESEARCH_SCAFFOLD = frozenset(
    {
        "a",
        "about",
        "an",
        "and",
        "anything",
        "bit",
        "but",
        "can",
        "casper",
        "could",
        "did",
        "do",
        "does",
        "find",
        "for",
        "hey",
        "i",
        "it",
        "little",
        "look",
        "looking",
        "me",
        "now",
        "ok",
        "okay",
        "or",
        "out",
        "please",
        "quick",
        "research",
        "search",
        "sir",
        "so",
        "some",
        "something",
        "that",
        "the",
        "then",
        "this",
        "to",
        "up",
        "us",
        "was",
        "we",
        "will",
        "with",
        "would",
        "you",
    }
)


_ABOUT_DOCUMENT = re.compile(
    r"\b(?:this|the|my|attached)\s+(?:\w+\s+)?(?:document|file|pdf|page|paper|report|resume|contract|letter|invoice)\b"
    r"|\b(?:summari[sz]e|explain|read)\s+(?:this|it)\b",
    re.IGNORECASE,
)


# "code" alone is not a request: dress codes, area codes, "my code word is apple".
_CODE_REQUEST = re.compile(
    r"\b(?:write|fix|debug|run|explain|review|refactor|test|generate|give|show|optimi[sz]e"
    r"|improve|check)\s+(?:(?:me|us|this|that|the|my|some|a|an|following|above|simple|short"
    r"|sample|python|javascript|typescript|html|css|sql|java|swift|shell|bash)\s+){0,3}"
    r"code\b(?!\s+words?\b)"
    r"|(?:^|\bcan you\s+|\bplease\s+|\bhelp me\s+)code\s+(?:a|an|up)\b"
    r"|\bcode\s+me\b|\bwhat does this code\b",
    re.IGNORECASE,
)
_ASKS_FOR_ACTION = re.compile(
    r"\s*(?:(?:please|can you|could you|will you)\s+)*"
    r"(?:remember|forget|note|add|save|delete|open|write|create|code|build|run|search|google)\b",
    re.IGNORECASE,
)


class ReasonCode(str, Enum):
    """Why a turn went where it went. Every route carries one."""

    DIRECT_PATTERN = "direct_pattern"
    VAULT_NOTE = "vault_note"
    NOTES_READ = "notes_read"
    MEMORY_STORE = "memory_store"
    TOOLS = "tools"
    MEMORY_RECALL = "memory_recall"
    MEMORY_FORGET = "memory_forget"
    REMINDER = "reminder"
    DOCUMENT = "document"
    CONFIRMATION = "confirmation"
    TOPICLESS_RESEARCH = "topicless_research"
    RESEARCH_FOLLOWUP = "research_followup"
    RESEARCH_REFINEMENT = "research_refinement"
    MORE_DETAIL = "more_detail"
    MODEL = "model"
    KEYWORD_FALLBACK = "keyword_fallback"
    BROWSER_TARGET = "browser_target"
    ERROR = "error"


@dataclass(frozen=True)
class Decision:
    """The route for one turn, the reason for it, and any payload it needs."""

    route: str
    reason: ReasonCode
    query: str | None = None
    focus: str | None = None
    alternate: bool = False
    topic: str | None = None


class RouteChoice(BaseModel):
    """Typed routing answer the model must produce."""

    agent: Route = Field(description="The specialist that should handle the request")
    reason: str = Field(default="", description="One short clause explaining the choice")


class ModelRouter:
    """Picks a specialist with a pydantic-ai agent, or with keywords offline."""

    def __init__(self, agent: Any | None = None) -> None:
        self._agent = agent

    def route(self, text: str) -> Decision:
        if not get_setting("routing", "llm_dispatch", default=False):
            return self.keyword_route(text)
        try:
            result = self._build_agent().run_sync(text)
            choice = result.output
            route = choice.agent if choice.agent in ROUTES else "chat"
            logger.info("Model routed %r -> %s (%s)", text[:60], route, choice.reason)
            return Decision(route, ReasonCode.MODEL)
        except Exception as exc:  # noqa: BLE001 — routing never blocks a turn
            logger.warning("Model routing failed, using keywords: %s", exc)
            return self.keyword_route(text)

    def _build_agent(self) -> Any:
        if self._agent is not None:
            return self._agent
        from pydantic_ai import Agent
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider

        model_name, base_url, api_key = self._model_config()
        model = OpenAIChatModel(
            model_name, provider=OpenAIProvider(base_url=base_url, api_key=api_key)
        )
        self._agent = Agent(
            model,
            output_type=RouteChoice,
            instructions=str(get_setting("routing", "model_instructions", default="")),
        )
        return self._agent

    @staticmethod
    def _model_config() -> tuple[str, str, str]:
        provider = str(get_setting("llm", "provider", default="ollama")).strip().lower()
        if provider == "ollama":
            port = get_setting("ports", "ollama", default=11434)
            return (
                str(get_setting("models", "supervisor", "name", default="qwen3:8b")),
                f"http://127.0.0.1:{port}/v1",
                "ollama",
            )
        base_url = str(get_setting("llm", provider, "base_url", default="")).strip()
        model_name = str(get_setting("llm", provider, "model", default="")).strip()
        key_env = str(get_setting("llm", provider, "api_key_env", default="")).strip()
        return model_name, base_url, get_env(key_env) if key_env else ""

    @staticmethod
    def keyword_route(text: str) -> Decision:
        mapping = get_setting("routing", "keyword_map", default={}) or {}
        lowered = (text or "").lower()
        for key, route in mapping.items():
            # Checked where the coding words start, so the keywords above still win.
            if route == "coding" and _CODE_REQUEST.search(lowered):
                return Decision("coding", ReasonCode.KEYWORD_FALLBACK)
            if re.search(rf"\b{re.escape(str(key).lower())}(?:s|ing)?\b", lowered):
                return Decision(str(route), ReasonCode.KEYWORD_FALLBACK)
        return Decision("chat", ReasonCode.KEYWORD_FALLBACK)


class Conductor:
    """Decides and executes every turn's route."""

    def __init__(
        self,
        router: SmartRouter | None = None,
        research_threads: ResearchThreadStore | None = None,
        model_router: ModelRouter | None = None,
    ) -> None:
        self.router = router or SmartRouter()
        self.research_threads = research_threads or ResearchThreadStore()
        self.model_router = model_router or ModelRouter()

    # ---------------------------------------------------------------- routing
    def decide(self, text: str, *, previous_agent: str | None = None) -> Decision:
        """Walk the fast-path table in order, then fall back to the model."""
        for reason, matcher in self.fast_paths():
            decision = matcher(text, previous_agent=previous_agent)
            if decision is not None:
                logger.info("Fast path %s -> %s", reason.value, decision.route)
                return decision
        return self.model_router.route(text)

    def fast_paths(self) -> tuple[tuple[ReasonCode, Callable[..., Decision | None]], ...]:
        """The ordered table: first match wins, and it names its reason."""
        return (
            # Before all: two jobs in one sentence, or a yes to what was asked.
            (ReasonCode.TOOLS, self._tools),
            # Then: "remind me to open example.com at five" is not a browser task.
            (ReasonCode.REMINDER, self._reminder),
            (ReasonCode.BROWSER_TARGET, self._browser_target),
            # "Summarise this" is about the attached file, not a search for "this".
            (ReasonCode.DOCUMENT, self._document),
            (ReasonCode.MORE_DETAIL, self._more_detail),
            (ReasonCode.RESEARCH_FOLLOWUP, self._research_followup),
            (ReasonCode.RESEARCH_REFINEMENT, self._research_refinement),
            (ReasonCode.VAULT_NOTE, self._vault_note),
            (ReasonCode.NOTES_READ, self._notes),
            (ReasonCode.MEMORY_STORE, self._memory),
            (ReasonCode.DIRECT_PATTERN, self._direct),
            (ReasonCode.TOPICLESS_RESEARCH, self._topicless_research),
            (ReasonCode.CONFIRMATION, self._confirmation),
        )

    def _tools(self, text: str, *, previous_agent: str | None) -> Decision | None:
        return Decision("tools", ReasonCode.TOOLS) if chain.wants(text) else None

    def _reminder(self, text: str, *, previous_agent: str | None) -> Decision | None:
        return Decision("reminder", ReasonCode.REMINDER) if reminders.is_request(text) else None

    def _document(self, text: str, *, previous_agent: str | None) -> Decision | None:
        if current_session().document is None or not _ABOUT_DOCUMENT.search(text):
            return None
        if _ASKS_FOR_ACTION.match(text):
            return None
        return Decision("chat", ReasonCode.DOCUMENT)

    def _more_detail(self, text: str, *, previous_agent: str | None) -> Decision | None:
        if previous_agent != "research" or not self.is_more_detail_request(text):
            return None
        return Decision("research", ReasonCode.MORE_DETAIL)

    def _research_followup(self, text: str, *, previous_agent: str | None) -> Decision | None:
        if previous_agent != "research":
            return None
        thread = self.research_followup_thread(text)
        if thread is None:
            return None
        return Decision(
            "research",
            ReasonCode.RESEARCH_FOLLOWUP,
            query=str(thread["query"]),
            alternate=True,
            topic=str(thread["topic"]),
        )

    def _research_refinement(self, text: str, *, previous_agent: str | None) -> Decision | None:
        refinement = self.research_refinement(text, previous_agent=previous_agent)
        if refinement is None:
            return None
        query, focus, thread = refinement
        return Decision(
            "research",
            ReasonCode.RESEARCH_REFINEMENT,
            query=query,
            focus=focus,
            topic=thread["topic"],
        )

    def _vault_note(self, text: str, *, previous_agent: str | None) -> Decision | None:
        if intent.is_vault_note_request(text):
            return Decision("memory_access", ReasonCode.VAULT_NOTE)
        return None

    def _notes(self, text: str, *, previous_agent: str | None) -> Decision | None:
        if intent.is_notes_request(text):
            return Decision("notes", ReasonCode.NOTES_READ)
        return None

    def _memory(self, text: str, *, previous_agent: str | None) -> Decision | None:
        if not intent.is_memory_request(text):
            return None
        if intent._is_forget_request(text):
            return Decision("memory_access", ReasonCode.MEMORY_FORGET)
        if intent._is_recall_request(text) or intent._is_recent_facts_question(text):
            return Decision("memory_access", ReasonCode.MEMORY_RECALL)
        return Decision("memory_access", ReasonCode.MEMORY_STORE)

    def _direct(self, text: str, *, previous_agent: str | None) -> Decision | None:
        if self.router.route(text)["route"] == RouterDecision.DIRECT:
            return Decision("direct", ReasonCode.DIRECT_PATTERN)
        return None

    def _topicless_research(self, text: str, *, previous_agent: str | None) -> Decision | None:
        if self.is_topicless_research_request(text):
            return Decision("research", ReasonCode.TOPICLESS_RESEARCH)
        return None

    def _confirmation(self, text: str, *, previous_agent: str | None) -> Decision | None:
        if self.is_confirmation(text):
            return Decision("chat", ReasonCode.CONFIRMATION)
        return None

    def _browser_target(self, text: str, *, previous_agent: str | None) -> Decision | None:
        """`open example.com ...` routes to the browser even without the keyword."""
        from src.l6_agents.browser_agent import extract_web_target, parse_task

        if extract_web_target(text) is None:
            # Browser actions without a web target ("click the search box",
            # "type hello into the search box") still belong to the browser.
            if any(action.kind in ("click", "fill") for action in parse_task(text)):
                return Decision("browser", ReasonCode.BROWSER_TARGET)
            return None
        lowered = (text or "").lower()
        if not any(cue in lowered for cue in ("open", "browser", "go to", "visit")):
            return None
        return Decision("browser", ReasonCode.BROWSER_TARGET)

    # ------------------------------------------------------------ intent bits
    @staticmethod
    def is_confirmation(text: str) -> bool:
        """True for a bare \"yes\"/\"sure\" that carries no topic of its own."""
        lowered = text.strip().lower().rstrip("?.! ")
        return lowered in {
            "yes",
            "yeah",
            "yep",
            "yes please",
            "yeah please",
            "sure",
            "yeah sure",
            "ok",
            "okay",
            "go ahead",
            "please do",
            "do that",
            "try again",
            "got it",
        }

    @staticmethod
    def is_topicless_research_request(text: str) -> bool:
        """True for an explicit research request that names no subject."""
        for clause in re.split(r"[.!?,;]|\bbut\b", text):
            if not re.search(r"\bresearch\b", clause, re.IGNORECASE):
                continue
            words = re.findall(r"[a-z']+", clause.lower())
            if not any(word not in _RESEARCH_SCAFFOLD for word in words):
                return True
        return False

    @staticmethod
    def is_more_detail_request(text: str) -> bool:
        """True for \"tell me more\": a request for the rest of a trimmed answer."""
        lowered = text.strip().lower().rstrip("?.! ")
        if not lowered:
            return False
        starts = tuple(
            str(item).lower().strip()
            for item in get_setting("research", "more_detail_starts", default=[]) or []
        )
        return any(lowered.startswith(start) for start in starts if start)

    def research_followup_thread(self, text: str) -> ResearchThread | None:
        """Return the thread to continue when the user asks for other sources."""
        thread = self.research_threads.latest()
        if not thread:
            return None
        lowered = text.strip().lower().rstrip("?.! ")
        confirmations = {
            "look for other sources",
            "try other sources",
            "find other sources",
            "check other sources",
            "other sources",
            "more sources",
            "try again",
            "yes look for other sources",
            "yes, look for other sources",
        }
        if (
            lowered in confirmations
            or ("other sources" in lowered or "more sources" in lowered)
            and lowered.startswith(("yes", "sure", "ok", "please", "try", "look", "find", "check"))
        ):
            return thread
        return None

    def research_refinement(
        self, text: str, *, previous_agent: str | None
    ) -> tuple[str, str, ResearchThread] | None:
        """Return (query, refinement, thread) for a follow-up to stored research."""
        if self.router.route(text)["route"] == RouterDecision.DIRECT:
            return None
        if (
            intent.is_notes_request(text)
            or intent.is_memory_request(text)
            or intent.is_vault_note_request(text)
        ):
            return None
        config = get_setting("ui", "research_followup", default={}) or {}
        max_words = int(config.get("max_words", 8))
        greetings = {str(item).lower() for item in config.get("greetings", [])}
        non_starts = tuple(str(item).lower() for item in config.get("non_refinement_starts", []))
        cues = tuple(
            str(item).lower()
            for item in get_setting("memory", "research_threads", default={}).get(
                "explicit_cues", []
            )
        )
        stripped = text.strip()
        lowered = stripped.lower().rstrip("?.! ")
        if not stripped or any(lowered.startswith(greeting) for greeting in greetings):
            return None
        followup_starts = tuple(str(item).lower() for item in config.get("followup_starts", []))
        explicit = any(lowered.startswith(cue) for cue in cues)
        if previous_agent == "research":
            # "What about the downsides?" carries no topic of its own; it asks
            # about the thread we just researched, so continue that thread.
            cue = next(
                (start for start in followup_starts if lowered.startswith(start)),
                "",
            )
            if cue:
                thread = self.research_threads.latest()
                if thread:
                    focus = stripped[len(cue) :].strip(" ,.?-")
                    return thread["query"], focus or stripped, thread
        if not explicit and any(lowered.startswith(start) for start in non_starts):
            return None
        if not explicit and self.research_followup_thread(text):
            return None
        # A bare "yeah sure" is not a topic. Only the turn right after a research
        # answer may treat it as a continuation; otherwise it overlaps a stale,
        # noisy thread by token and re-runs an unrelated query.
        if not explicit and self.is_confirmation(text) and previous_agent != "research":
            return None
        routing_terms = {
            "research",
            "reseach",
            "compare",
            "code",
            "write",
            "remember",
            "date",
            "time",
            "screenshot",
            "volume",
            "open",
            "quit",
        }
        if not explicit and any(term in lowered for term in routing_terms):
            return None

        last_answer = current_session().last_research_answer or ""
        immediate = previous_agent == "research" and last_answer.rstrip().endswith("?")
        if immediate and not self.is_confirmation(text) and len(stripped.split()) <= max_words:
            thread = self.research_threads.latest()
            if thread:
                return thread["query"], stripped, thread
        thread = self.research_threads.find(text, explicit=explicit)
        if thread:
            focus = self.focus_text(text, thread, explicit=explicit, cues=cues)
            return thread["query"], focus, thread
        return None

    @staticmethod
    def focus_text(
        text: str, thread: ResearchThread, *, explicit: bool, cues: tuple[str, ...]
    ) -> str:
        from src.shared.utils import load_json, project_path

        if not explicit:
            return text.strip()
        result = text.strip()
        lowered = result.lower()
        for cue in cues:
            if lowered.startswith(cue):
                result = result[len(cue) :].strip(" ,.-")
                break
        try:
            stopwords = {
                str(word)
                for word in load_json(project_path("config", "research_topics.json")).get(
                    "stopwords", []
                )
            }
        except (OSError, ValueError):
            stopwords = set()
        topic_tokens = {
            word
            for word in re.findall(r"[a-z0-9]+", f"{thread['topic']} {thread['query']}".lower())
        }
        focus = [
            word
            for word in re.findall(r"[A-Za-z0-9]+", result)
            if word.lower() not in stopwords and word.lower() not in topic_tokens
        ]
        return " ".join(focus) or result

    # --------------------------------------------------------------- execute
    def run(
        self,
        text: str,
        selected_agent: str | None = None,
        *,
        research_alternate: bool = False,
        research_refinement: str | None = None,
        context: str | None = None,
    ) -> dict[str, Any]:
        """Execute one route and return the turn payload."""
        route = selected_agent or self.decide(text).route
        if route == "tools":
            return {"final_output": chain.handle(text)}
        if route == "reminder":
            return {"final_output": reminders.handle(text) or ""}
        if route == "direct":
            return {"final_output": intent.execute_direct(text)}
        if route == "memory_access":
            return {"final_output": intent.handle_memory_request(text, context or "")}
        if route == "notes":
            return {"final_output": self._notes_answer(text)}
        if route == "research":
            return self._research(
                text,
                alternate=research_alternate,
                refinement=research_refinement,
                deep=research_depth() == "deep"
                and not research_alternate
                and research_refinement is None,
            )
        if route == "coding":
            return self._coding(text)
        if route == "browser":
            return {"final_output": asyncio.run(self._browser(text))}
        if route == "mac_control":
            return {"final_output": self._mac_control(text)}
        return {"final_output": self._chat(text, context)}

    @staticmethod
    def _notes_answer(text: str) -> str:
        from src.l6_agents.notes_agent import NotesAgent

        try:
            return NotesAgent().run(text)
        except Exception:
            logger.exception("Notes route failed")
            return "Sorry, I couldn't access Notes just now."

    @staticmethod
    def _research(
        text: str,
        *,
        alternate: bool = False,
        refinement: str | None = None,
        deep: bool = False,
    ) -> dict[str, Any]:
        from src.l6_agents.research_agent import ResearchAgent

        agent = ResearchAgent()
        output = agent.run(text, alternate_sources=alternate, refinement=refinement, deep=deep)
        report = getattr(agent, "deep_report", None)
        return {
            "final_output": output,
            "sources": list(getattr(agent, "last_sources", [])),
            "research_failed": bool(getattr(agent, "failed", False)),
            "citation_support": getattr(agent, "citation_support", None),
            "research_steps": [step.to_dict() for step in getattr(report, "steps", []) or []],
            "research_report": (
                {
                    "path": str(report.path) if report.path else "",
                    "words": report.words,
                    "sections": len(report.sections),
                    "truncated": report.truncated,
                    "unsourced": report.unsourced,
                }
                if report is not None
                else None
            ),
        }

    @staticmethod
    def _coding(text: str) -> dict[str, Any]:
        from src.l6_agents.coding_agent.coding_agent import CodingAgent

        agent = CodingAgent()
        return {
            "final_output": agent.run(text),
            "artifact": getattr(agent, "last_artifact", None),
        }

    @staticmethod
    async def _browser(text: str) -> str:
        from src.l6_agents.browser_agent import BrowserAgent

        return await BrowserAgent().arun(text)

    @staticmethod
    def _mac_control(text: str) -> str:
        from src.l6_agents.mac_control_agent import MacControlAgent

        return MacControlAgent().run(text)

    @staticmethod
    def _chat(text: str, context: str | None = None) -> str:
        from src.l3_llm.llm_processor import LLMProcessor

        reply = LLMProcessor().generate(text, context=context or None)
        return intent.guard_save_claims(reply)


def research_depth() -> str:
    """`quick` (one pass) or `deep` (planned report) for research turns."""
    return str(get_setting("research", "depth", default="quick") or "quick").strip().lower()


def get_conductor() -> Conductor:
    """Process-wide conductor (the routing tables are read per turn)."""
    global _conductor
    if _conductor is None:
        _conductor = Conductor()
    return _conductor


_conductor: Conductor | None = None


__all__ = [
    "ROUTES",
    "Conductor",
    "Decision",
    "ModelRouter",
    "ReasonCode",
    "RouteChoice",
    "get_conductor",
]
