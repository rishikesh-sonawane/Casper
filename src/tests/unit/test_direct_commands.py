"""Unit tests for direct command execution (checklist A5).

The node used to call ``open_application`` for EVERY matched pattern, so
"set volume to 30" tried to open an app literally named "volume to 30",
raised, and the WebSocket client hung with no reply. These tests demand
per-pattern dispatch, graceful failures (never raise), and AppleScript
injection safety.
"""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from src.l5_orchestration import intent


def _capture_ok(captured: list[list[str]]) -> Any:
    def _run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    return _run


def _capture_fail() -> Any:
    def _run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")

    return _run


class TestDirectExecuteDispatch:
    def test_volume_dispatches_to_set_volume(self, monkeypatch):
        captured: list[list[str]] = []
        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _capture_ok(captured))
        result = intent.execute_direct("set volume to 30")
        assert captured, "osascript was never invoked"
        assert any("set volume output volume 30" in part for part in captured[0])
        assert result

    def test_screenshot_dispatches_to_screencapture(self, monkeypatch):
        captured: list[list[str]] = []
        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _capture_ok(captured))
        result = intent.execute_direct("take a screenshot")
        assert captured
        assert any("screencapture" in part for part in captured[0])
        assert "Screenshot saved" in result

    def test_open_dispatches_to_activate(self, monkeypatch):
        captured: list[list[str]] = []
        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _capture_ok(captured))
        result = intent.execute_direct("open safari")
        assert captured
        joined = " ".join(captured[0])
        assert "activate" in joined
        assert "safari" in joined
        assert result

    def test_quit_dispatches_to_quit(self, monkeypatch):
        captured: list[list[str]] = []
        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _capture_ok(captured))
        result = intent.execute_direct("quit safari")
        assert captured
        joined = " ".join(captured[0])
        assert "to quit" in joined
        assert "safari" in joined
        assert result

    def test_sleep_dispatches_to_sleep(self, monkeypatch):
        captured: list[list[str]] = []
        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _capture_ok(captured))
        result = intent.execute_direct("go to sleep")
        assert captured
        joined = " ".join(captured[0])
        assert "sleep" in joined
        assert result

    def test_date_time_returns_local_now(self, monkeypatch):
        class _FakeNow:
            day = 19
            hour = 21

            def astimezone(self) -> _FakeNow:
                return self

            @staticmethod
            def strftime(fmt: str) -> str:
                if fmt == "%A, %B 19, %Y":
                    return "Thursday, November 19, 2026"
                assert fmt == "9:%M %p"
                return "9:52 PM"

        class _FakeDateTime:
            @staticmethod
            def now(*args: object, **kwargs: object) -> _FakeNow:
                return _FakeNow()

        monkeypatch.setattr(intent, "datetime", _FakeDateTime)
        result = intent.execute_direct("what is today's date")
        assert result == "It's Thursday, November 19, 2026, 9:52 PM."

    def test_time_in_a_known_city_uses_that_timezone(self, monkeypatch):
        class _FakeNow:
            day = 30
            hour = 3

            @staticmethod
            def strftime(fmt: str) -> str:
                if fmt == "%A, %B 30, %Y":
                    return "Monday, November 30, 2026"
                assert fmt == "3:%M %p"
                return "3:46 AM"

        class _FakeDateTime:
            @staticmethod
            def now(*args: object, **kwargs: object) -> _FakeNow:
                assert kwargs.get("tz") is not None  # the city's zone, not local
                return _FakeNow()

        monkeypatch.setattr(intent, "datetime", _FakeDateTime)
        result = intent.execute_direct("What time is it in Tokyo?")
        assert result == ("It's Monday, November 30, 2026, 3:46 AM in Tokyo.")

    def test_time_in_an_unknown_city_does_not_answer_local_time(self):
        result = intent.execute_direct("what time is it in Narnia?")
        assert "time zone" in result


class TestDirectExecuteRobustness:
    def test_volume_without_number_returns_helpful_message(self, monkeypatch):
        captured: list[list[str]] = []
        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _capture_ok(captured))
        result = intent.execute_direct("set volume")
        assert not captured, "no osascript should run without a number"
        assert result

    def test_osascript_failure_returns_message_instead_of_raising(self, monkeypatch):
        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _capture_fail())
        result = intent.execute_direct("open safari")
        assert isinstance(result, str)
        assert "boom" in result or "failed" in result.lower()

    def test_unmatched_text_returns_graceful_message(self, monkeypatch):
        captured: list[list[str]] = []
        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _capture_ok(captured))
        result = intent.execute_direct("frobnicate the widgets")
        assert not captured
        assert result

    def test_app_name_quotes_are_stripped(self, monkeypatch):
        """AppleScript injection safety: no raw double-quotes from user text."""
        captured: list[list[str]] = []
        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _capture_ok(captured))
        intent.execute_direct('open the say "hi" to me app')
        assert captured
        script = captured[0][-1]
        # The AppleScript source is the last argv element passed to osascript -e
        # Counting quotes: after sanitize, user-supplied `"` must not appear
        # inside the application name (only our own delimiters may).
        assert script.count('"') % 2 == 0, f"unbalanced quotes in: {script}"
        assert "say hi to me" in script or "say  hi to me" in script


@pytest.mark.parametrize(
    ("text", "app"),
    [
        ("open visual studio code", True),
        ("open the calculator, please", True),
        ("open photoshop", True),
        ("open the blender app", True),
        ("quit smoking tips", False),
        ("quit smoking", False),
        ("close the deal, any tips?", False),
        ("launch dates of Apollo missions", False),
    ],
)
def test_only_an_app_is_opened_or_quit(monkeypatch, text, app):
    from src.l4_router import pattern_matcher

    installed = {"visual studio code", "calculator"}
    monkeypatch.setattr(pattern_matcher, "_installed", lambda name: name.lower() in installed)
    assert (pattern_matcher.PatternMatcher().match(text) is not None) == app
