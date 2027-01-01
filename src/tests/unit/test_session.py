"""Per-connection session state (L1) and the persisted last-note target (L5)."""

from __future__ import annotations

from src.l5_orchestration import session
from src.l5_orchestration.conversation import get_conversation_memory
from src.l5_orchestration.session import (
    SessionState,
    current_session,
    new_session,
    session_scope,
)


def test_a_new_connection_does_not_inherit_the_previous_conversation():
    first, second = new_session(), new_session()
    with session_scope(first):
        get_conversation_memory().append("my locker code is 4417", "Noted.")
        assert len(first.conversation.recent()) == 1
    with session_scope(second):
        # A second client (or the same one after a reload) starts empty.
        assert get_conversation_memory().recent() == []
    assert len(first.conversation.recent()) == 1


def test_the_turns_are_scoped_to_the_task_not_the_process():
    first, second = new_session(), new_session()
    with session_scope(first):
        get_conversation_memory().append("first", "reply one")
        with session_scope(second):
            assert get_conversation_memory().recent() == []
        assert len(get_conversation_memory().recent()) == 1
    # Back outside both scopes: the fallback session never saw those turns.
    fallback = get_conversation_memory()
    assert fallback is not first.conversation
    assert fallback is not second.conversation
    assert not [turn for turn in fallback.recent() if "first" in turn]


def test_turn_state_is_per_session(monkeypatch):
    from src.l5_orchestration.processor import OrchestratorProcessor

    class _StubOrchestrator:
        def run(self, *args, **kwargs):  # pragma: no cover - never called
            raise AssertionError("not used")

    processor = OrchestratorProcessor.__new__(OrchestratorProcessor)
    first, second = new_session(), new_session()
    with session_scope(first):
        processor.last_agent = "research"
        processor.last_sources = [{"title": "Clove", "url": "u", "confidence": 0.9}]
    with session_scope(second):
        # Another connection must not see this one's agent or citations.
        assert processor.last_agent is None
        assert processor.last_sources == []
    with session_scope(first):
        assert processor.last_agent == "research"
        assert processor.last_sources[0]["title"] == "Clove"


def test_the_session_id_is_unique_per_connection():
    assert new_session().session_id != new_session().session_id


def test_last_note_target_survives_a_restart(tmp_path, monkeypatch):
    # L5: "add milk to it" asked which note after a restart because the target
    # lived in a module global. It is now persisted with the session state.
    monkeypatch.setattr(session, "_notes_state_path", lambda: tmp_path / "notes.json")
    session.set_last_note_title("Groceries")

    restarted = SessionState()  # a fresh process/connection reads the file
    assert restarted.notes_last_note == "Groceries"
    assert current_session().notes_last_note is not None


def test_clearing_the_last_note_target_is_persisted(tmp_path, monkeypatch):
    monkeypatch.setattr(session, "_notes_state_path", lambda: tmp_path / "notes.json")
    session.set_last_note_title("Groceries")
    session.set_last_note_title(None)
    assert SessionState().notes_last_note is None


def test_an_unreadable_state_file_is_not_fatal(tmp_path, monkeypatch):
    broken = tmp_path / "notes.json"
    broken.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(session, "_notes_state_path", lambda: broken)
    assert session.read_last_note_title() is None
