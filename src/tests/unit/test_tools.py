"""The typed tool registry: schemas, validation, and every failure path."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

import pytest

from src.l5_orchestration import tools
from src.l5_orchestration.tools import Tool, ToolRegistry, ToolResult, html_to_text


class TestRegistry:
    def test_the_nine_tools_are_registered(self):
        assert set(tools.DEFAULT_TOOLS.names()) == {
            "web_search",
            "fetch_page",
            "read_note",
            "write_fact",
            "forget_fact",
            "run_script",
            "control_app",
            "list_notes",
            "ask_user",
        }

    def test_every_tool_exports_a_function_schema(self):
        for schema in tools.DEFAULT_TOOLS.schemas():
            assert schema["type"] == "function"
            function = schema["function"]
            assert function["description"]
            assert function["parameters"]["type"] == "object"
            assert function["parameters"]["properties"]

    def test_an_unknown_tool_raises(self):
        with pytest.raises(KeyError, match="unknown tool"):
            tools.DEFAULT_TOOLS.get("teleport")

    def test_a_duplicate_tool_is_refused(self):
        registry = ToolRegistry()
        tool = Tool("ask_user", "ask", tools.AskUserArgs, lambda args: ToolResult(output="x"))
        registry.register(tool)
        with pytest.raises(ValueError, match="already registered"):
            registry.register(tool)

    def test_membership_and_length(self):
        assert "ask_user" in tools.DEFAULT_TOOLS
        assert "teleport" not in tools.DEFAULT_TOOLS
        assert len(tools.DEFAULT_TOOLS) == 9

    def test_arguments_are_validated_before_the_handler_runs(self):
        calls: list[object] = []

        def handler(args: Any) -> ToolResult:
            calls.append(args)
            return ToolResult(output="ran")

        tool = Tool("fetch_page", "read", tools.FetchPageArgs, handler)
        with pytest.raises(ValueError):
            tool(url="https://example.com", max_chars=1)
        assert calls == []
        assert tool(url="https://example.com", max_chars=500).output == "ran"


class TestHtmlToText:
    def test_scripts_and_styles_are_dropped(self):
        html = "<html><style>b{}</style><script>x()</script><p>Hello</p></html>"
        assert html_to_text(html) == "Hello"

    def test_blocks_are_separated_by_lines(self):
        text = html_to_text("<div>One</div><div>Two</div>")
        assert text.splitlines() == ["One", "Two"]

    def test_whitespace_is_collapsed(self):
        assert html_to_text("<p>  many   spaces\n here </p>") == "many spaces here"


class TestFetchPage:
    def test_a_non_http_url_is_refused(self):
        result = tools.DEFAULT_TOOLS.call("fetch_page", url="file:///etc/passwd")
        assert result.failed is True
        assert "http" in result.output.lower()

    def test_a_request_failure_is_an_outcome(self, monkeypatch):
        def boom(*args: Any, **kwargs: Any) -> None:
            raise ConnectionError("no network")

        monkeypatch.setattr("requests.get", boom)
        result = tools.DEFAULT_TOOLS.call("fetch_page", url="https://example.com")
        assert result.failed is True
        assert "no network" in result.output

    def test_a_page_is_read_as_text(self, monkeypatch):
        class FakeResponse:
            text = "<html><body><h1>Title</h1><p>Body</p></body></html>"

            @staticmethod
            def raise_for_status() -> None:
                return None

        monkeypatch.setattr("requests.get", lambda *a, **k: FakeResponse())
        result = tools.DEFAULT_TOOLS.call("fetch_page", url="https://example.com")
        assert result.failed is False
        assert result.output.splitlines() == ["Title", "Body"]

    def test_an_empty_page_is_a_failure(self, monkeypatch):
        class FakeResponse:
            text = "<html><script>x()</script></html>"

            @staticmethod
            def raise_for_status() -> None:
                return None

        monkeypatch.setattr("requests.get", lambda *a, **k: FakeResponse())
        result = tools.DEFAULT_TOOLS.call("fetch_page", url="https://example.com")
        assert result.failed is True


class TestVaultTools:
    def test_read_note_returns_the_file(self, monkeypatch, tmp_path):
        from src.l7_memory.vault_memory import VaultMemory

        path = tmp_path / "Travel.md"
        path.write_text("Japan.", encoding="utf-8")
        monkeypatch.setattr(VaultMemory, "list_notes", lambda self: [path])
        monkeypatch.setattr(VaultMemory, "resolve_note", lambda self, name: "Travel")
        result = tools.DEFAULT_TOOLS.call("read_note", title="Travel")
        assert (result.output, result.failed) == ("Japan.", False)

    def test_read_note_reports_a_missing_note(self, monkeypatch):
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(VaultMemory, "list_notes", lambda self: [])
        monkeypatch.setattr(VaultMemory, "resolve_note", lambda self, name: None)
        result = tools.DEFAULT_TOOLS.call("read_note", title="Nothing")
        assert result.failed is True
        assert result.output

    def test_write_fact_confirms_the_note(self, monkeypatch, tmp_path):
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(
            VaultMemory, "write_fact", lambda self, fact, note=None: tmp_path / "Casper Memory.md"
        )
        result = tools.DEFAULT_TOOLS.call("write_fact", fact="My passport expires in June 2027.")
        assert result.failed is False
        assert "Casper Memory" in result.output

    def test_a_failed_write_is_never_claimed(self, monkeypatch):
        from src.l7_memory.vault_memory import VaultMemory

        def boom(self, fact, note=None):
            raise OSError("read-only vault")

        monkeypatch.setattr(VaultMemory, "write_fact", boom)
        result = tools.DEFAULT_TOOLS.call("write_fact", fact="My locker code is 1234.")
        assert result.failed is True
        assert "saved" not in result.output.lower()

    def test_forget_fact_removes_the_matched_fact(self, monkeypatch):
        from src.l7_memory.vault_memory import VaultMemory

        removed: list[tuple[str, str]] = []
        monkeypatch.setattr(
            VaultMemory,
            "fact_bullets",
            lambda self, limit=15: [("Casper Memory", "My passport expires in June 2027.")],
        )

        def _remove(self, note, fact):
            removed.append((note, fact))
            return True

        monkeypatch.setattr(VaultMemory, "remove_fact", _remove)
        result = tools.DEFAULT_TOOLS.call("forget_fact", fact="forget my passport")
        assert result.failed is False
        assert removed == [("Casper Memory", "My passport expires in June 2027.")]

    def test_forget_fact_with_no_match_refuses(self, monkeypatch):
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(VaultMemory, "fact_bullets", lambda self, limit=15: [])
        result = tools.DEFAULT_TOOLS.call("forget_fact", fact="forget my passport")
        assert result.failed is True

    def test_list_notes_returns_titles(self, monkeypatch):
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(
            VaultMemory, "list_notes", lambda self: [Path("/v/B.md"), Path("/v/A.md")]
        )
        result = tools.DEFAULT_TOOLS.call("list_notes")
        assert result.output == "A, B"

    def test_list_notes_can_be_empty(self, monkeypatch):
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(VaultMemory, "list_notes", lambda self: [])
        assert "no notes" in tools.DEFAULT_TOOLS.call("list_notes").output.lower()


class TestAgentTools:
    def test_web_search_carries_sources(self, monkeypatch):
        class FakeAgent:
            last_sources: ClassVar[list[dict[str, object]]] = [
                {"title": "Clove", "url": "https://x", "confidence": 0.9}
            ]
            failed = False

            def run(self, text, alternate_sources=False, refinement=None):
                return f"answer for {text}"

        monkeypatch.setattr("src.l6_agents.research_agent.ResearchAgent", lambda: FakeAgent())
        result = tools.DEFAULT_TOOLS.call("web_search", query="clove")
        assert result.output == "answer for clove"
        assert result.sources and result.failed is False

    def test_web_search_failure_is_reported(self, monkeypatch):
        from src.l6_agents.research_agent import ResearchAgent

        def boom(self, *args, **kwargs):
            raise RuntimeError("provider down")

        monkeypatch.setattr(ResearchAgent, "run", boom)
        result = tools.DEFAULT_TOOLS.call("web_search", query="clove")
        assert result.failed is True

    def test_run_script_returns_the_artifact(self, monkeypatch):
        class FakeAgent:
            last_artifact: ClassVar[dict[str, str]] = {"name": "script.py"}

            def run(self, task):
                return "here it is"

        monkeypatch.setattr(
            "src.l6_agents.coding_agent.coding_agent.CodingAgent", lambda: FakeAgent()
        )
        result = tools.DEFAULT_TOOLS.call("run_script", task="sort files")
        assert result.output == "here it is"
        assert result.artifact == {"name": "script.py"}

    def test_ask_user_returns_the_question(self):
        result = tools.DEFAULT_TOOLS.call("ask_user", question="Which note?")
        assert result.output == "Which note?"


class TestControlApp:
    def test_volume_is_set_from_the_target(self, monkeypatch):
        from src.l4_router import direct_executor

        seen: list[int] = []

        def _set_volume(level):
            seen.append(level)
            return "ok"

        monkeypatch.setattr(direct_executor, "set_volume", _set_volume)
        result = tools.DEFAULT_TOOLS.call("control_app", action="volume", target="30")
        assert seen == [30]
        assert result.output == "ok"

    def test_open_requires_a_target(self, monkeypatch):
        from src.l4_router import direct_executor

        called: list[str] = []
        monkeypatch.setattr(direct_executor, "open_application", lambda app: called.append(app))
        result = tools.DEFAULT_TOOLS.call("control_app", action="open", target="")
        assert called == []
        assert result.failed is True

    def test_a_failing_command_never_raises(self, monkeypatch):
        from src.l4_router import direct_executor

        def boom(app):
            raise RuntimeError("osascript exploded")

        monkeypatch.setattr(direct_executor, "open_application", boom)
        result = tools.DEFAULT_TOOLS.call("control_app", action="open", target="Safari")
        assert result.failed is True
        assert "exploded" in result.output
