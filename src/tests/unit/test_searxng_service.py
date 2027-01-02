"""SearXNG is started only when needed, and only what Casper started is stopped."""

from __future__ import annotations

from typing import Any

import pytest

from src.l6_agents.research import searxng_service as service


@pytest.fixture
def docker(monkeypatch):
    state: dict[str, Any] = {"healthy": False, "docker": True, "starts": True, "ran": []}

    def script(command: str) -> bool:
        state["ran"].append(command)
        if command == "start":
            state["healthy"] = state["starts"]
            return bool(state["starts"])
        state["healthy"] = False
        return True

    monkeypatch.setattr(service, "_healthy", lambda: state["healthy"])
    monkeypatch.setattr(service, "_docker_running", lambda: state["docker"])
    monkeypatch.setattr(service, "_script", script)
    yield state
    service.stop()


def test_starts_once_and_stops_what_it_started(docker):
    service.ensure_running()
    service.ensure_running()
    service.stop()
    service.stop()
    assert docker["ran"] == ["start", "stop"]


def test_leaves_one_that_was_already_running(docker):
    docker["healthy"] = True
    service.ensure_running()
    service.stop()
    assert docker["ran"] == []


def test_does_not_start_without_docker(docker):
    docker["docker"] = False
    service.ensure_running()
    assert docker["ran"] == []


def test_a_failed_start_is_cleaned_up_and_not_repeated_at_once(docker):
    docker["starts"] = False
    service.ensure_running()
    service.ensure_running()
    service.stop()
    assert docker["ran"] == ["start", "stop"]


def test_stops_after_being_idle(docker, monkeypatch):
    monkeypatch.setattr(
        service, "_setting", lambda key, default: 0.05 if key == "idle_stop_s" else default
    )
    service.ensure_running()
    assert service._idle is not None
    service._idle.join(2)
    assert docker["ran"] == ["start", "stop"]
