from __future__ import annotations

from datetime import datetime

import pytest

from src.l5_orchestration import reminders
from src.l5_orchestration.session import SessionState, session_scope

NOW = datetime(2027, 1, 1, 13, 30)  # a Friday


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(reminders, "default_db_path", lambda: tmp_path / "r.db")
    with session_scope(SessionState()):
        yield


def _say_to(text: str, now: datetime) -> str:
    return reminders.handle(text, now) or ""


def _made(text: str) -> tuple[str, str, str] | None:
    _say_to(text, NOW)
    rows = reminders.ReminderStore().all()
    if not rows:
        return None
    row = rows[0]
    return row.kind, row.label, datetime.fromtimestamp(row.due_at).strftime("%d %H:%M:%S")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Remind me in 20 minutes to call my mum.", ("reminder", "call my mum", "01 13:50:00")),
        ("in 20 minutes remind me to stretch", ("reminder", "stretch", "01 13:50:00")),
        ("remind me to call mum at five", ("reminder", "call mum", "01 17:00:00")),
        (
            "remind me tomorrow at 9 to book a 30 minute massage",
            ("reminder", "book a 30 minute massage", "02 09:00:00"),
        ),
        (
            "remind me to take a second look tomorrow",
            ("reminder", "take a second look", "02 09:00:00"),
        ),
        ("remind me in two days at 9 to pay rent", ("reminder", "pay rent", "03 09:00:00")),
        (
            "remind me to renew my library card at 6 pm",
            ("reminder", "renew my library card", "01 18:00:00"),
        ),
        ("set a timer for 10 minutes", ("timer", "", "01 13:40:00")),
        ("set a pasta timer for ten minutes", ("timer", "pasta", "01 13:40:00")),
        ("Set a 10-minute timer.", ("timer", "", "01 13:40:00")),
        ("timer for ninety seconds", ("timer", "", "01 13:31:30")),
        ("can you set a timer for an hour and a half", ("timer", "", "01 15:00:00")),
        ("set an alarm for 7", ("alarm", "", "02 07:00:00")),
        ("wake me up at 6 tomorrow", ("alarm", "", "02 06:00:00")),
        ("set an alarm for half past six pm", ("alarm", "", "01 18:30:00")),
        ("remind me to open example.com at 5", ("reminder", "open example.com", "01 17:00:00")),
    ],
)
def test_sets_the_right_thing_at_the_right_time(text, expected):
    assert reminders.is_request(text)
    assert _made(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "How do I set a timer on my iPhone?",
        "The alarm clock was invented by whom?",
        "Give me a reminder of what we discussed",
        "write a timer app in python",
        "add a countdown timer to my website",
        "set a timer in javascript",
        "remind me what I asked you to remember",
        "remind me about my sister",
        "what is a reminder",
        "stop talking",
        "what's the weather tomorrow",
    ],
)
def test_leaves_other_requests_alone(text):
    assert not reminders.is_request(text)


def test_asks_for_a_missing_time_and_forgets_the_question_otherwise():
    assert "When" in _say_to("remind me to call mum", NOW)
    assert not reminders.is_request("what's the weather tomorrow")
    assert not reminders.is_request("in 5 minutes")
    _say_to("remind me to call mum", NOW)
    assert reminders.is_request("in 5 minutes please")
    assert _made("in 5 minutes please") == ("reminder", "call mum", "01 13:35:00")


def test_a_timer_needs_a_unit_and_repeats_are_refused():
    assert "how long" in _say_to("set a timer for 10", NOW).lower()
    assert "repeat" in _say_to("remind me every day at 9 to stretch", NOW)
    assert "repeat" in _say_to("set a daily alarm at 7", NOW)
    assert reminders.ReminderStore().all() == []


def test_list_and_cancel():
    for text in (
        "set an alarm for 7",
        "set a timer for 10 minutes",
        "remind me to call my mum at 5",
    ):
        _say_to(text, NOW)
    listed = _say_to("what reminders do I have", NOW)
    assert (
        "call your mum, at 5:00 PM" in listed
        and "10 minutes left" in listed
        and "an alarm" in listed
    )
    left = _say_to("how much time is left on my timer", NOW)
    assert "10 minutes left" in left and "mum" not in left
    assert _say_to("set a pasta timer for 2 minutes", NOW) == "Pasta timer set for 2 minutes."
    _say_to("cancel the pasta timer", NOW)
    assert _say_to("cancel my alarm for 8", NOW).startswith("I couldn't find")
    assert _say_to("cancel my alarm for 7", NOW) == "Cancelled that alarm."
    assert _say_to("cancel the 10 minute timer", NOW) == "Cancelled that timer."
    assert _say_to("cancel my reminder to call mum", NOW) == "Cancelled that reminder."
    assert reminders.ReminderStore().all() == []


def test_each_due_item_rings_once_and_survives_a_restart():
    _say_to("set a timer for 1 minute", NOW)
    due = NOW.timestamp() + 61
    assert [r.state for r in reminders.ReminderStore().ring_due(due)] == ["ringing"]
    assert reminders.ReminderStore().ring_due(due) == []
    assert reminders.ringing_text(reminders.ReminderStore().all()[0]) == "Time's up on your timer."


def test_chat_cannot_claim_it_set_one():
    from src.l5_orchestration.intent import _guard_save_claim

    assert "haven't set" in _guard_save_claim("Sure, I'll remind you at five.")
    assert "haven't set" in _guard_save_claim("I've set a pasta timer for you.")


def test_the_menu_bar_app_notifies_and_osascript_is_the_fallback(tmp_path, monkeypatch):
    app, shown = tmp_path / "Casper", tmp_path / "shown"
    app.write_text(f'#!/bin/sh\necho "$2" > "{shown}"\n')
    app.chmod(0o755)
    monkeypatch.setattr(reminders, "_APP", app)
    fallback: list[list[str]] = []
    monkeypatch.setattr(reminders, "run_jxa", lambda _script, args: fallback.append(args))

    reminders.notify('call "mum"; rm -rf /')
    assert shown.read_text().strip() == 'call "mum"; rm -rf /'
    assert fallback == []

    app.write_text("#!/bin/sh\nexit 1\n")
    reminders.notify("tea")
    assert fallback == [["tea"]]
