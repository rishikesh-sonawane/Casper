"""Unit tests for the Mac control toolkit (E10)."""

from __future__ import annotations

from src.l6_agents.mac_control_agent import MacControlAgent


def _record(calls: list[str], value: str) -> str:
    calls.append(value)
    return value


class TestMacToolkit:
    def test_clipboard_read_write(self, monkeypatch):
        calls: list[str] = []
        monkeypatch.setattr(
            "src.l6_agents.mac_control_agent.run_apple_script",
            lambda script: _record(calls, script),
        )
        agent = MacControlAgent()
        agent.run("set clipboard to hello")
        agent.run("read clipboard")
        assert len(calls) == 2
        assert "set the clipboard" in calls[0]
        assert "pbpaste" in calls[1]

    def test_window_list_and_activate(self, monkeypatch):
        calls: list[str] = []

        def fake_script(script: str) -> str:
            calls.append(script)
            return "Safari\nFinder"

        monkeypatch.setattr("src.l6_agents.mac_control_agent.run_apple_script", fake_script)
        agent = MacControlAgent()
        out = agent.run("list windows")
        assert "Safari" in out
        agent.run("activate Finder window")
        assert any("activate" in c for c in calls)

    def test_screenshot_to_file_uses_sandbox_path(self, monkeypatch):
        calls: list[str] = []
        monkeypatch.setattr(
            "src.l6_agents.mac_control_agent.take_screenshot",
            lambda dest="": _record(calls, dest),
        )
        result = MacControlAgent().run("screenshot to file")
        assert "sandbox/" in calls[-1]
        assert "sandbox/" in result
