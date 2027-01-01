"""Unit tests for the Apple Notes agent (no real Notes access)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from src.l5_orchestration.intent import is_notes_request
from src.l5_orchestration.tools import DEFAULT_TOOLS
from src.l6_agents import notes_agent
from src.l6_agents.notes_agent import (
    NotesAgent,
    NotesError,
    NotesService,
    NotesWriteDisabled,
    _parse_intent,
    strip_html,
    text_to_html,
)
from src.shared.utils import get_setting


@pytest.fixture(autouse=True)
def _reset_last_note():
    notes_agent._set_last_note_title(None)
    yield
    notes_agent._set_last_note_title(None)


class FakeRunner:
    def __init__(self, response: object | None = None, *, fail: bool = False) -> None:
        self.response = response
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    def __call__(self, script: str, args: list[str], timeout_s: float) -> str:
        self.calls.append({"script": script, "args": args, "timeout_s": timeout_s})
        if self.fail:
            raise RuntimeError("osascript failed")
        if isinstance(self.response, str):
            return self.response
        return json.dumps(self.response)


class FakeService(NotesService):
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.max_body_chars = 4000
        self.raise_on_create = False

    def list_accounts(self) -> dict[str, Any]:
        self.calls.append(("list_accounts", {}))
        return {"ok": True, "accounts": ["iCloud", "Google"]}

    def list_folders(self) -> dict[str, Any]:
        self.calls.append(("list_folders", {}))
        return {"ok": True, "account": "iCloud", "folders": [{"name": "Notes", "count": 2}]}

    def search(self, query: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("search", {"query": query, **kwargs}))
        return {"ok": True, "notes": [{"title": "Casper", "folder": "Notes", "snippet": "hello"}]}

    def read(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("read", kwargs))
        return {"ok": True, "title": "Casper", "id": "id-1", "body": "<div>Hello &amp; bye</div>"}

    def create(self, title: str, body: str) -> dict[str, Any]:
        self.calls.append(("create", {"title": title, "body": body}))
        if self.raise_on_create:
            raise NotesWriteDisabled()
        return {"ok": True, "title": title, "id": "id-new", "folder": "Notes"}

    def append(self, text: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("append", {"text": text, **kwargs}))
        return {"ok": True, "title": "Casper", "id": "id-1", "folder": "Notes"}


class TestNotesService:
    def test_list_accounts(self):
        runner = FakeRunner({"ok": True, "accounts": ["iCloud", "Google"]})
        service = NotesService(runner=runner, account="iCloud", folder="Notes")
        assert service.list_accounts()["accounts"] == ["iCloud", "Google"]
        assert len(runner.calls) == 1

    def test_request_is_single_json_argv(self):
        runner = FakeRunner({"ok": True, "accounts": []})
        NotesService(runner=runner).list_accounts()
        call = runner.calls[0]
        assert call["script"].startswith("function run(argv)")
        args = call["args"]
        assert isinstance(args, list) and len(args) == 1
        request = json.loads(args[0])
        assert request["op"] == "list_accounts"
        assert request["account"] == "iCloud"
        assert request["folder"] == "Notes"

    def test_jxa_title_lookup_is_case_insensitive(self):
        assert "findNotesByTitle" in notes_agent._JXA_SCRIPT
        assert "toLowerCase()" in notes_agent._JXA_SCRIPT

    def test_create_escapes_html(self):
        runner = FakeRunner({"ok": True, "title": "T", "id": "1", "folder": "Notes"})
        service = NotesService(runner=runner, allow_write=True)
        service.create("T", "<script>alert('x')</script>")
        request = json.loads(runner.calls[0]["args"][0])
        assert request["op"] == "create"
        assert "<script>" not in request["body_html"]
        assert "&lt;script&gt;" in request["body_html"]
        assert "alert('x')" in request["body_html"]

    def test_append_uses_append_html(self):
        runner = FakeRunner({"ok": True, "title": "T", "id": "1", "folder": "Notes"})
        service = NotesService(runner=runner, allow_write=True)
        service.append("line one\n\nline two", title="T")
        request = json.loads(runner.calls[0]["args"][0])
        assert request["op"] == "append"
        assert "<div>line one</div>" in request["append_html"]
        assert "<div>line two</div>" in request["append_html"]

    def test_write_disabled_blocks_create_and_append(self):
        service = NotesService(runner=FakeRunner({"ok": True}), allow_write=False)
        with pytest.raises(NotesWriteDisabled):
            service.create("T", "body")
        with pytest.raises(NotesWriteDisabled):
            service.append("body", title="T")

    def test_read_requires_target(self):
        service = NotesService(runner=FakeRunner({"ok": True}))
        with pytest.raises(NotesError, match="missing note"):
            service.read()

    def test_control_characters_rejected(self):
        service = NotesService(runner=FakeRunner({"ok": True}), allow_write=True)
        with pytest.raises(NotesError, match="control characters"):
            service.create("T", "bad\x00title")

    def test_body_too_long_rejected(self):
        service = NotesService(runner=FakeRunner({"ok": True}), allow_write=True, max_body_chars=10)
        with pytest.raises(NotesError, match="too long"):
            service.create("T", "x" * 11)

    def test_error_response_maps_code(self):
        runner = FakeRunner(
            {"ok": False, "error": "account_missing", "message": "available: iCloud"}
        )
        service = NotesService(runner=runner)
        with pytest.raises(NotesError) as exc:
            service.list_folders()
        assert exc.value.code == "account_missing"

    def test_malformed_json_maps_invalid_response(self):
        service = NotesService(runner=FakeRunner("not json"))
        with pytest.raises(NotesError) as exc:
            service.list_accounts()
        assert exc.value.code == "invalid_response"

    def test_runner_failure_is_generic(self):
        service = NotesService(runner=FakeRunner(fail=True))
        with pytest.raises(NotesError) as exc:
            service.list_accounts()
        assert exc.value.code == "notes_unavailable"


class TestHtmlHandling:
    def test_strip_html(self):
        assert strip_html("<div>Hello &amp; bye</div><div>Second</div>") == "Hello & bye\nSecond"

    def test_text_to_html_preserves_paragraphs(self):
        assert text_to_html("one\n\ntwo") == "<div>one</div><div>two</div>"

    def test_text_to_html_escapes_markup(self):
        assert "<script>" not in text_to_html("<script>x</script>")


class TestIntentParsing:
    def test_note_that_creates(self):
        intent = _parse_intent("note that I parked on level 3")
        assert intent.op == "create"
        assert intent.params["title"] == "I parked on level 3"
        assert intent.params["body"] == ""

    def test_note_that_multiline_uses_first_line_title(self):
        intent = _parse_intent("note that Groceries\nmilk\neggs")
        assert intent.op == "create"
        assert intent.params["title"] == "Groceries"
        assert intent.params["body"] == "milk\neggs"

    def test_create_variants(self):
        cases = {
            "create a note titled Shopping with body milk, eggs": ("Shopping", "milk, eggs"),
            "create a note called Shopping": ("Shopping", ""),
            "make a note called Shopping": ("Shopping", ""),
            "add a note titled Shopping": ("Shopping", ""),
            "save a note titled Shopping": ("Shopping", ""),
            "new note Shopping": ("Shopping", ""),
            "note: buy milk": ("buy milk", ""),
            "take a note: meeting at 5": ("meeting at 5", ""),
            "write a note about my day": ("my day", ""),
            "make a note that I need to call mom": ("I need to call mom", ""),
            "create a note named Ideas with content brainstorm": ("Ideas", "brainstorm"),
        }
        for phrase, (title, body) in cases.items():
            intent = _parse_intent(phrase)
            assert intent.op == "create", phrase
            assert intent.params["title"] == title, phrase
            assert intent.params["body"] == body, phrase

    def test_search_intents(self):
        assert _parse_intent("search notes for casper").op == "search"
        assert _parse_intent("search my notes for casper").op == "search"
        assert _parse_intent("what did I note about flights").op == "search"
        assert _parse_intent("notes about recipes").op == "search"
        assert _parse_intent("do I have any notes about shopping").op == "search"

    def test_read_intent(self):
        assert _parse_intent("read note titled Groceries").op == "read"
        assert _parse_intent("read my note titled Groceries").op == "read"
        assert _parse_intent("show note Groceries").op == "read"
        assert _parse_intent("open my note called Shopping").params["title"] == "Shopping"
        assert _parse_intent("what's in my note Shopping").params["title"] == "Shopping"
        assert _parse_intent("read note Groceries.").params["title"] == "Groceries"

    def test_search_strips_trailing_punctuation(self):
        assert _parse_intent("search notes for wifi?").params["query"] == "wifi"

    def test_append_intent(self):
        intent = _parse_intent("append call dentist to note Groceries")
        assert intent.op == "append"
        assert intent.params["title"] == "Groceries"
        assert intent.params["text"] == "call dentist"
        intent = _parse_intent("add call dentist to my note Groceries")
        assert intent.op == "append"
        assert intent.params["title"] == "Groceries"

    def test_append_to_title_note(self):
        intent = _parse_intent("add milk to the shopping note")
        assert intent.op == "append"
        assert intent.params == {"text": "milk", "title": "shopping"}

    def test_append_as_well(self):
        intent = _parse_intent("add eggs as well in the Shopping note")
        assert intent.op == "append"
        assert intent.params == {"text": "eggs", "title": "Shopping"}

    def test_append_colon_form(self):
        intent = _parse_intent("add to note Groceries: call dentist")
        assert intent.op == "append"
        assert intent.params == {"text": "call dentist", "title": "Groceries"}

    def test_append_without_note_word(self):
        intent = _parse_intent("append call dentist to Groceries")
        assert intent.op == "append"
        assert intent.params == {"text": "call dentist", "title": "Groceries"}

    def test_append_same_note(self):
        intent = _parse_intent("append eggs to the same note")
        assert intent.op == "append"
        assert intent.params == {"text": "eggs", "same_note": True}
        intent = _parse_intent("add that as well in the same note")
        assert intent.op == "append"
        assert intent.params == {"text": "that", "same_note": True}

    def test_chat_is_not_a_note(self):
        assert _parse_intent("I will note that down").op == "help"
        assert _parse_intent("what's the note on my account").op == "help"
        assert _parse_intent("hello there").op == "help"

    def test_delete_intent(self):
        assert _parse_intent("delete note Groceries").op == "delete"

    def test_list_intents(self):
        assert _parse_intent("list my note folders").op == "list_folders"
        assert _parse_intent("list my notes").op == "list_folders"
        assert _parse_intent("show my notes accounts").op == "list_accounts"


class TestNotesAgent:
    def test_create(self):
        service = FakeService()
        agent = NotesAgent(service=service)
        result = agent.run("note that I parked on level 3")
        assert "Created note" in result
        assert service.calls[0][0] == "create"

    def test_search(self):
        service = FakeService()
        agent = NotesAgent(service=service)
        result = agent.run("search notes for casper")
        assert "Casper" in result
        assert service.calls[0][0] == "search"

    def test_read_full_mode(self):
        service = FakeService()
        agent = NotesAgent(service=service)
        agent.tts_read_mode = "full"
        assert agent.run("read note titled Casper") == "Hello & bye"
        assert service.calls[0][0] == "read"

    def test_append(self):
        service = FakeService()
        agent = NotesAgent(service=service)
        result = agent.run("append call dentist to note Casper")
        assert "Appended" in result
        assert service.calls[0][0] == "append"

    def test_append_same_note_after_create(self):
        service = FakeService()
        agent = NotesAgent(service=service)
        agent.run("note that buy milk")
        assert notes_agent._get_last_note_title() == "buy milk"
        result = agent.run("append eggs to the same note")
        assert "Appended" in result
        assert service.calls[-1] == (
            "append",
            {"text": "eggs", "title": "buy milk", "note_id": None},
        )

    def test_append_same_note_without_target(self):
        agent = NotesAgent(service=FakeService())
        assert "Tell me which note" in agent.run("append eggs to the same note")

    def test_append_pronoun_asks_for_text(self):
        agent = NotesAgent(service=FakeService())
        assert "What should I add" in agent.run("append this to the same note")

    def test_read_truncates_to_max_body_chars(self):
        service = FakeService()
        service.max_body_chars = 5
        agent = NotesAgent(service=service)
        agent.tts_read_mode = "full"
        assert agent.run("read note titled Casper") == "Hello"

    def test_read_strips_duplicate_title(self, monkeypatch):
        service = FakeService()
        monkeypatch.setattr(
            service,
            "read",
            lambda **kwargs: {
                "ok": True,
                "title": "Casper",
                "id": "id-1",
                "body": "<div>Casper</div><div>Hello &amp; bye</div>",
            },
        )
        agent = NotesAgent(service=service)
        agent.tts_read_mode = "full"
        assert agent.run("read note Casper") == "Hello & bye"

    def test_read_masks_api_keys(self, monkeypatch):
        # Live regression: a note containing a pasted Groq key was read aloud.
        service = FakeService()
        monkeypatch.setattr(
            service,
            "read",
            lambda **kwargs: {
                "ok": True,
                "title": "Casper",
                "id": "id-1",
                "body": ("<div>Casper</div><div>Main key: " "gsk_aaaaaaaaaaaaaaaaaaaa" "</div>"),
            },
        )
        agent = NotesAgent(service=service)
        agent.tts_read_mode = "full"
        result = agent.run("read note Casper")
        assert "gsk_" not in result
        assert "[redacted]" in result

    def test_search_masks_api_keys(self, monkeypatch):
        from src.l6_agents import notes_agent as module

        result = module._format_search(
            {
                "notes": [
                    {
                        "title": "Casper things",
                        "folder": "Notes",
                        "snippet": "key gsk_aaaaaaaaaaaaaaaaaaaa",
                    }
                ]
            }
        )
        assert "gsk_" not in result
        assert "[redacted]" in result

    def test_summary_prompt_substitutes_text(self, monkeypatch):
        captured = {}

        class FakeLLM:
            def generate(self, prompt):
                captured["prompt"] = prompt
                return "[calm] summary"

        monkeypatch.setattr("src.l3_llm.llm_processor.LLMProcessor", FakeLLM)
        agent = NotesAgent(service=FakeService())
        agent.tts_read_mode = "summary"
        assert agent.run("read note titled Casper") == "summary"
        assert "{text}" not in captured["prompt"]
        assert "Hello & bye" in captured["prompt"]

    def test_delete_refused(self):
        service = FakeService()
        agent = NotesAgent(service=service)
        assert "Deleting notes is not supported." in agent.run("delete note Casper")
        assert service.calls == []

    def test_write_disabled(self):
        service = FakeService()
        service.raise_on_create = True
        agent = NotesAgent(service=service)
        assert "Notes writes are disabled" in agent.run("note that test")

    def test_help(self):
        agent = NotesAgent(service=FakeService())
        assert "Try:" in agent.run("hello there")


class TestRouting:
    def test_notes_route_returns_agent_output(self, monkeypatch):
        from src.l5_orchestration.conductor import Conductor

        monkeypatch.setattr(
            "src.l6_agents.notes_agent.NotesAgent.run",
            lambda self, task: "notes-ok",
        )
        assert Conductor().run("note that x", "notes")["final_output"] == "notes-ok"

    def test_notes_route_catches_errors(self, monkeypatch):
        from src.l5_orchestration.conductor import Conductor

        def boom(self, task):
            raise RuntimeError("boom")

        monkeypatch.setattr("src.l6_agents.notes_agent.NotesAgent.run", boom)
        result = Conductor().run("note that x", "notes")
        assert "couldn't access Notes" in result["final_output"]

    def test_notes_keyword_map(self):
        assert get_setting("routing", "keyword_map", default={})["note"] == "notes"

    def test_note_tools_are_registered(self):
        assert "read_note" in DEFAULT_TOOLS
        assert "list_notes" in DEFAULT_TOOLS

    def test_is_notes_request(self):
        assert is_notes_request("note that I parked")
        assert is_notes_request("search notes for casper")
        assert is_notes_request("what did I note about flights")
        assert is_notes_request("read note titled Groceries")
        assert is_notes_request("delete note Groceries")
        assert is_notes_request("note: buy milk")
        assert is_notes_request("take a note: meeting at 5")
        assert is_notes_request("write a note about my day")
        assert is_notes_request("what's in my note Shopping")
        assert not is_notes_request("remember that I love jazz")
        assert not is_notes_request("what's the weather like today?")
        assert not is_notes_request("I will note that down")

    def test_notes_config(self):
        assert get_setting("notes", "default_account") == "iCloud"
        assert get_setting("notes", "default_folder") == "Notes"
        assert get_setting("notes", "allow_write") is True
        assert get_setting("notes", "allow_delete") is False
        assert get_setting("notes", "search_snippets") is True


@pytest.mark.parametrize("joiner", ["that says", "saying", "saying:", "with the text"])
def test_the_words_of_a_titled_note_go_in_its_body(joiner):
    from src.l6_agents.notes_agent import _parse_intent

    intent = _parse_intent(f"create a note titled Casper Test {joiner} buy milk")
    assert (intent.params["title"], intent.params["body"]) == ("Casper Test", "buy milk")
