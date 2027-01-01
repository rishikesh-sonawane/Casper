"""Unit tests for the direct executor (L4)."""

from __future__ import annotations

import subprocess

import pytest

from src.l4_router import direct_executor


class TestDirectExecutor:
    def test_run_apple_script_failure_raises(self, monkeypatch):
        def _fail(*args, **kwargs):
            return subprocess.CompletedProcess(args[0], 1, stdout="", stderr="boom")

        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _fail)
        with pytest.raises(RuntimeError, match="boom"):
            direct_executor.run_apple_script('tell application "x"')

    def test_volume_clamped(self, monkeypatch):
        captured = {}

        def _fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _fake_run)
        direct_executor.set_volume(250)
        assert "250" not in captured["cmd"]

    def test_quit_application_script(self, monkeypatch):
        captured = {}

        def _fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _fake_run)
        direct_executor.quit_application("safari")
        assert 'tell application "safari" to quit' in captured["cmd"][-1]

    def test_take_screenshot_uses_screencapture(self, monkeypatch):
        captured = {}

        def _fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _fake_run)
        message = direct_executor.take_screenshot()
        assert "screencapture" in captured["cmd"][-1]
        assert "Screenshot saved" in message

    def test_take_screenshot_strips_quotes_from_path(self, monkeypatch):
        captured = {}

        def _fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _fake_run)
        direct_executor.take_screenshot('~/Desktop/x" ; do shell script "evil')
        script = captured["cmd"][-1]
        assert script.count('"') % 2 == 0

    def test_sleep_mac_script(self, monkeypatch):
        captured = {}

        def _fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _fake_run)
        direct_executor.sleep_mac()
        assert "sleep" in captured["cmd"][-1]

    def test_run_jxa_passes_json_as_single_argv(self, monkeypatch):
        captured = {}

        def _fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["kwargs"] = kwargs
            return subprocess.CompletedProcess(cmd, 0, stdout='{"ok":true}', stderr="")

        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _fake_run)
        out = direct_executor.run_jxa("fixed-script", ['{"title":"a\\"b"}'], timeout_s=3)

        assert captured["cmd"][:5] == ["osascript", "-l", "JavaScript", "-e", "fixed-script"]
        assert captured["cmd"][5] == "--"
        assert captured["cmd"][6] == '{"title":"a\\"b"}'
        assert captured["kwargs"]["timeout"] == 3
        assert out == '{"ok":true}'

    def test_run_jxa_failure_raises_generic_error(self, monkeypatch):
        def _fail(*args, **kwargs):
            return subprocess.CompletedProcess(args[0], 1, stdout="", stderr="secret note text")

        monkeypatch.setattr("src.l4_router.direct_executor.subprocess.run", _fail)
        with pytest.raises(RuntimeError, match="Notes automation failed"):
            direct_executor.run_jxa("fixed-script", ["{}"])
