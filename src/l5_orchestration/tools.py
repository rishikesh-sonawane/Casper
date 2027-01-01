"""Layer 5: the typed tool registry.

Every capability Casper can exercise is a :class:`Tool`: a name, a
description, a pydantic parameter model and one handler returning a
:class:`ToolResult`. The registry is the model's tool surface (it produces
JSON schemas) and the conductor's execution surface (``registry.call``
validates arguments before any side effect runs).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Literal

import requests
from pydantic import BaseModel, Field

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, get_system_prompt

logger: logging.Logger = get_logger("casper.l5.tools")

_BLOCK_TAGS = frozenset({"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "section"})
_SKIP_TAGS = frozenset({"script", "style", "noscript", "nav", "footer"})


class WebSearchArgs(BaseModel):
    query: str = Field(description="What to research")
    focus: str | None = Field(default=None, description="An angle to concentrate on")
    alternate: bool = Field(default=False, description="Look for sources beyond the first pass")


class FetchPageArgs(BaseModel):
    url: str = Field(description="Absolute http(s) URL to read")
    max_chars: int = Field(default=4000, ge=200, le=20000)


class ReadNoteArgs(BaseModel):
    title: str = Field(description="Vault note title, without the .md suffix")


class WriteFactArgs(BaseModel):
    fact: str = Field(description="The fact to remember, written in the first person")
    note: str | None = Field(default=None, description="Vault note to write it into")


class ForgetFactArgs(BaseModel):
    fact: str = Field(description="The stored fact to remove")


class RunScriptArgs(BaseModel):
    task: str = Field(description="What the script should do")


class ControlAppArgs(BaseModel):
    action: Literal["open", "quit", "volume", "screenshot", "sleep"] = Field(
        description="The macOS action to perform"
    )
    target: str | None = Field(default=None, description="Application name or volume level")


class ListNotesArgs(BaseModel):
    source: Literal["vault", "apple"] = Field(default="vault", description="Where to list from")


class AskUserArgs(BaseModel):
    question: str = Field(description="The short question to ask the user")


class ToolResult(BaseModel):
    """What a tool produced: the spoken text plus any structured evidence."""

    output: str
    sources: list[Any] = Field(default_factory=list)
    artifact: dict[str, Any] | None = None
    failed: bool = False


ArgsT = BaseModel


@dataclass(frozen=True)
class Tool:
    """One typed capability."""

    name: str
    description: str
    params: type[BaseModel]
    handler: Callable[[Any], ToolResult]
    writes: bool = True

    def schema(self) -> dict[str, Any]:
        """The OpenAI-style function schema for this tool."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.params.model_json_schema(),
            },
        }

    def __call__(self, **kwargs: Any) -> ToolResult:
        return self.handler(self.params.model_validate(kwargs))


class ToolRegistry:
    """Name → tool lookup with schema export and validated calls."""

    def __init__(self, tools: Iterable[Tool] = ()) -> None:
        self._tools: dict[str, Tool] = {}
        for tool in tools:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise KeyError(f"unknown tool: {name}") from exc

    def names(self) -> tuple[str, ...]:
        return tuple(self._tools)

    def schemas(self) -> list[dict[str, Any]]:
        return [tool.schema() for tool in self._tools.values()]

    def call(self, name: str, **kwargs: Any) -> ToolResult:
        return self.get(name)(**kwargs)

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)


class _TextExtractor(HTMLParser):
    """Collect visible text, one line per block element."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth and data.strip():
            self.parts.append(" ".join(data.split()) + " ")

    def text(self) -> str:
        lines = [" ".join(line.split()) for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line)


def html_to_text(html: str) -> str:
    """Readable text from an HTML document, without a parser dependency."""
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    return parser.text()


def _web_search(args: WebSearchArgs) -> ToolResult:
    from src.l6_agents.research_agent import ResearchAgent

    try:
        agent = ResearchAgent()
        output = agent.run(args.query, alternate_sources=args.alternate, refinement=args.focus)
    except Exception as exc:  # noqa: BLE001 — a failed search is an outcome
        logger.warning("web_search failed: %s", exc)
        return ToolResult(output=f"Research unavailable: {exc}", failed=True)
    sources = list(getattr(agent, "last_sources", []))
    return ToolResult(
        output=output,
        sources=sources,
        failed=bool(getattr(agent, "failed", False)),
    )


def _fetch_page(args: FetchPageArgs) -> ToolResult:
    if not args.url.lower().startswith(("http://", "https://")):
        return ToolResult(output="Only http(s) URLs can be fetched.", failed=True)
    timeout = float(get_setting("research", "fetch_timeout_s", default=10))
    try:
        response = requests.get(args.url, timeout=timeout)
        response.raise_for_status()
    except Exception as exc:  # noqa: BLE001 — network failure is an outcome
        logger.warning("fetch_page failed (%s): %s", args.url, exc)
        return ToolResult(output=f"Could not read {args.url}: {exc}", failed=True)
    text = html_to_text(response.text)[: args.max_chars]
    if not text:
        return ToolResult(output=f"{args.url} had no readable text.", failed=True)
    return ToolResult(output=text)


def _read_note(args: ReadNoteArgs) -> ToolResult:
    from src.l7_memory.vault_memory import VaultMemory

    vault = VaultMemory()
    wanted = args.title.strip()
    if wanted.lower().endswith(".md"):
        wanted = wanted[:-3]
    lowered = wanted.lower()
    try:
        path = next(
            (note for note in vault.list_notes() if note.stem.lower() == lowered),
            None,
        )
        if path is None:
            resolved = vault.resolve_note(wanted)
            path = (
                next(
                    (note for note in vault.list_notes() if note.stem.lower() == resolved.lower()),
                    None,
                )
                if resolved
                else None
            )
    except Exception as exc:  # noqa: BLE001
        logger.debug("read_note lookup failed: %s", exc)
        path = None
    if path is None:
        return ToolResult(
            output=get_system_prompt("agents", "notes", "not_found"),
            failed=True,
        )
    try:
        return ToolResult(output=path.read_text(encoding="utf-8"))
    except OSError as exc:
        logger.warning("read_note failed (%s): %s", args.title, exc)
        return ToolResult(output=f"Could not read {args.title}: {exc}", failed=True)


def _write_fact(args: WriteFactArgs) -> ToolResult:
    from src.l7_memory.vault_memory import VaultMemory

    vault = VaultMemory()
    note = vault.resolve_note(args.note) if args.note else None
    try:
        path = vault.write_fact(args.fact, note)
    except Exception as exc:  # noqa: BLE001 — never claim a failed write
        logger.warning("write_fact failed: %s", exc)
        return ToolResult(
            output=get_system_prompt("system_messages", "memory_store_failed"), failed=True
        )
    note_name = path.stem if path is not None else (args.note or "Casper Memory")
    return ToolResult(
        output=get_system_prompt("system_messages", "memory_stored").format(note=note_name)
    )


def _forget_fact(args: ForgetFactArgs) -> ToolResult:
    from src.l5_orchestration import intent
    from src.l7_memory.vault_memory import VaultMemory

    vault = VaultMemory()
    target = intent._forget_target(vault, args.fact)
    if target is None:
        return ToolResult(
            output=get_system_prompt("system_messages", "memory_forget_not_found"),
            failed=True,
        )
    note, fact = target
    try:
        removed = vault.remove_fact(note, fact)
    except Exception as exc:  # noqa: BLE001
        logger.warning("forget_fact failed: %s", exc)
        return ToolResult(
            output=get_system_prompt("system_messages", "memory_forget_failed"), failed=True
        )
    if not removed:
        return ToolResult(
            output=get_system_prompt("system_messages", "memory_forget_not_found"),
            failed=True,
        )
    return ToolResult(
        output=get_system_prompt("system_messages", "memory_forgotten").format(note=note)
    )


def _run_script(args: RunScriptArgs) -> ToolResult:
    from src.l6_agents.coding_agent.coding_agent import CodingAgent

    try:
        agent = CodingAgent()
        output = agent.run(args.task)
        artifact = getattr(agent, "last_artifact", None)
        return ToolResult(output=output, artifact=dict(artifact) if artifact else None)
    except Exception as exc:  # noqa: BLE001 — a failed run is an outcome
        logger.warning("run_script failed: %s", exc)
        return ToolResult(output=f"The script could not be run: {exc}", failed=True)


def _control_app(args: ControlAppArgs) -> ToolResult:
    from src.l4_router.direct_executor import (
        open_application,
        quit_application,
        sanitize_app_name,
        set_volume,
        sleep_mac,
        take_screenshot,
    )

    try:
        if args.action == "screenshot":
            return ToolResult(output=take_screenshot())
        if args.action == "sleep":
            return ToolResult(output=sleep_mac())
        if args.action == "volume":
            level = int(re.sub(r"\D", "", args.target or "") or 50)
            return ToolResult(output=set_volume(level) or f"Volume set to {level}.")
        app = sanitize_app_name(args.target or "")
        if not app:
            return ToolResult(
                output=get_system_prompt("system_messages", "app_prompt").format(
                    action=args.action
                ),
                failed=True,
            )
        if args.action == "open":
            return ToolResult(output=open_application(app) or f"Opened {app}.")
        return ToolResult(output=quit_application(app) or f"Quit {app}.")
    except Exception as exc:  # noqa: BLE001 — never raise from a tool
        logger.error("control_app failed (%s): %s", args.action, exc)
        return ToolResult(output=f"Sorry, that command failed: {exc}", failed=True)


def _list_notes(args: ListNotesArgs) -> ToolResult:
    if args.source == "apple":
        from src.l6_agents.notes_agent import NotesAgent

        try:
            return ToolResult(output=NotesAgent().run("list notes"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("list_notes (apple) failed: %s", exc)
            return ToolResult(output=f"Could not list Notes: {exc}", failed=True)
    from src.l7_memory.vault_memory import VaultMemory

    try:
        titles = sorted({path.stem for path in VaultMemory().list_notes()})
    except Exception as exc:  # noqa: BLE001
        logger.warning("list_notes (vault) failed: %s", exc)
        return ToolResult(output=f"Could not list the vault: {exc}", failed=True)
    if not titles:
        return ToolResult(output="There are no notes in the vault.")
    return ToolResult(output=", ".join(titles))


def _ask_user(args: AskUserArgs) -> ToolResult:
    return ToolResult(output=args.question)


DEFAULT_TOOLS = ToolRegistry(
    [
        Tool(
            "web_search",
            "Answer a question with web search and a cited summary",
            WebSearchArgs,
            _web_search,
            writes=False,
        ),
        Tool(
            "fetch_page",
            "Read one web page as plain text",
            FetchPageArgs,
            _fetch_page,
        ),
        Tool("read_note", "Read one note from the Obsidian vault", ReadNoteArgs, _read_note),
        Tool("write_fact", "Store a fact about the user in the vault", WriteFactArgs, _write_fact),
        Tool("forget_fact", "Remove a stored fact from the vault", ForgetFactArgs, _forget_fact),
        Tool(
            "run_script",
            "Generate and run a Python script in the sandbox",
            RunScriptArgs,
            _run_script,
        ),
        Tool(
            "control_app",
            "Control macOS: open or quit an app, set volume, screenshot, sleep",
            ControlAppArgs,
            _control_app,
        ),
        Tool("list_notes", "List note titles", ListNotesArgs, _list_notes),
        Tool("ask_user", "Ask the user one short clarifying question", AskUserArgs, _ask_user),
    ]
)


def get_tool_registry() -> ToolRegistry:
    """The process-wide registry of the default tools."""
    return DEFAULT_TOOLS


__all__ = [
    "DEFAULT_TOOLS",
    "Tool",
    "ToolRegistry",
    "ToolResult",
    "get_tool_registry",
    "html_to_text",
]
