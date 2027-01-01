"""Unit tests for the L9 infrastructure layer.

Everything here talks to the machine (docker, ollama, psutil, signals), so each
call is faked: the tests pin the command lines, the health mapping and the
graceful-shutdown contract without touching the host.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import subprocess
from types import SimpleNamespace
from typing import Any, Self

import pytest

from src.l9_infrastructure import error_handlers, health_check, ollama_manager
from src.l9_infrastructure.docker_manager import DockerManager
from src.l9_infrastructure.health_check import check_health
from src.l9_infrastructure.memory_monitor import MemoryMonitor
from src.l9_infrastructure.ollama_manager import OllamaManager
from src.l9_infrastructure.process_lifecycle import ProcessLifecycle
from src.l9_infrastructure.types import ModelStatus, SystemHealth
from src.shared.error_base import InfrastructureError


class TestDockerManager:
    @pytest.fixture
    def runs(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        stdout = "NAME  STATUS\nbackend  Up\n"

        def fake_run(cmd: list[str], **kwargs: Any) -> SimpleNamespace:
            calls.append({"cmd": cmd, "kwargs": kwargs})
            return SimpleNamespace(stdout=stdout)

        monkeypatch.setattr(subprocess, "run", fake_run)
        return calls

    def test_up_starts_every_service_in_the_background(self, runs: list[dict[str, Any]]):
        DockerManager().up()
        assert runs[0]["cmd"] == [
            "docker",
            "compose",
            "-f",
            "docker/docker-compose.yml",
            "up",
            "-d",
        ]

    def test_up_can_target_named_services(self, runs: list[dict[str, Any]]):
        DockerManager("compose.yml").up(["backend", "chroma"])
        assert runs[0]["cmd"] == [
            "docker",
            "compose",
            "-f",
            "compose.yml",
            "up",
            "-d",
            "backend",
            "chroma",
        ]

    def test_down_and_ps_use_the_same_compose_file(self, runs: list[dict[str, Any]]):
        manager = DockerManager("compose.yml")
        manager.down()
        output = manager.ps()

        assert runs[0]["cmd"] == ["docker", "compose", "-f", "compose.yml", "down"]
        assert runs[1]["cmd"] == ["docker", "compose", "-f", "compose.yml", "ps"]
        assert runs[1]["kwargs"]["capture_output"] is True
        assert output == "NAME  STATUS\nbackend  Up\n"


@pytest.mark.parametrize(
    ("error_type", "code", "message"),
    [
        (error_handlers.InfraOllamaError, "INFRA_OLLAMA_001", "Ollama server offline"),
        (error_handlers.InfraDiskError, "INFRA_DISK_002", "Disk space insufficient"),
        (error_handlers.InfraMemoryError, "INFRA_MEMORY_003", "Insufficient RAM"),
    ],
)
def test_infra_errors_carry_their_layer_and_code(error_type: type, code: str, message: str):
    error = error_type()
    assert isinstance(error, InfrastructureError)
    assert error.code == code
    assert error.layer == "L9_INFRASTRUCTURE"
    assert error.trace_id is None
    assert message in str(error)

    tagged = error_type("custom detail", trace_id="trace-1")
    assert tagged.trace_id == "trace-1"
    assert "custom detail" in str(tagged)


def test_infra_types_describe_health_and_models():
    health = SystemHealth(
        status="healthy",
        services={"ollama": "up"},
        memory_mb=512,
        cpu_percent=1.5,
    )
    assert (health.status, health.services, health.memory_mb, health.cpu_percent) == (
        "healthy",
        {"ollama": "up"},
        512,
        1.5,
    )

    model = ModelStatus(name="qwen3:8b", loaded=True, ram_mb=5200)
    assert (model.name, model.loaded, model.ram_mb) == ("qwen3:8b", True, 5200)


class TestHealthCheck:
    def test_every_service_is_reported(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(ollama_manager.OllamaManager, "is_running", lambda self: True)
        monkeypatch.setattr(
            "src.l9_infrastructure.memory_monitor.MemoryMonitor.sample",
            lambda self: {"total_mb": 16384.0, "available_mb": 8192.5, "used_percent": 50.0},
        )
        monkeypatch.setattr(health_check, "_tcp_check", lambda host, port: True)

        health = check_health()

        assert health.status == "healthy"
        assert health.services == {"ollama": "up", "chroma": "up", "backend": "up"}
        assert health.memory_mb == 8192
        assert health.cpu_percent == 0.0

    def test_offline_services_are_reported_as_down(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(ollama_manager.OllamaManager, "is_running", lambda self: False)
        monkeypatch.setattr(
            "src.l9_infrastructure.memory_monitor.MemoryMonitor.sample",
            lambda self: {"total_mb": 1.0, "available_mb": 1024.0, "used_percent": 99.0},
        )
        monkeypatch.setattr(health_check, "_tcp_check", lambda host, port: False)

        assert check_health().services == {"ollama": "down", "chroma": "down", "backend": "down"}

    def test_tcp_check_uses_the_configured_host_and_port(self, monkeypatch: pytest.MonkeyPatch):
        seen: list[tuple[str, int]] = []

        class _Socket:
            def __enter__(self) -> Self:
                return self

            def __exit__(self, *exc: object) -> None:
                return None

            def settimeout(self, timeout: float) -> None:
                pass

            def connect_ex(self, address: tuple[str, int]) -> int:
                seen.append(address)
                return 0

        import socket

        monkeypatch.setattr(socket, "socket", lambda *a, **kw: _Socket())
        assert health_check._tcp_check("localhost", 8001) is True
        assert seen == [("localhost", 8001)]


class TestMemoryMonitor:
    def test_sample_reports_the_three_figures(self):
        sample = MemoryMonitor().sample()
        assert set(sample) == {"total_mb", "available_mb", "used_percent"}
        assert sample["total_mb"] > 0
        assert 0.0 <= sample["used_percent"] <= 100.0

    def test_loop_warns_when_memory_runs_low(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ):
        monitor = MemoryMonitor(interval_s=0)
        samples = iter([0.5 * 1024, 3 * 1024, 8 * 1024])

        def fake_sample() -> dict[str, float]:
            try:
                available = next(samples)
            except StopIteration:
                monitor._stop.set()
                return {"total_mb": 16384.0, "available_mb": 16384.0, "used_percent": 10.0}
            return {"total_mb": 16384.0, "available_mb": available, "used_percent": 90.0}

        monkeypatch.setattr(monitor, "sample", fake_sample)
        with caplog.at_level(logging.WARNING, logger="casper.l9.memory"):
            monitor._loop()

        assert "CRITICAL memory" in caplog.text
        assert "Low memory" in caplog.text

    def test_start_is_idempotent_and_stop_joins(self, monkeypatch: pytest.MonkeyPatch):
        monitor = MemoryMonitor(interval_s=1)
        monkeypatch.setattr(
            monitor,
            "sample",
            lambda: {"total_mb": 16384.0, "available_mb": 16384.0, "used_percent": 1.0},
        )

        monitor.start()
        thread = monitor._thread
        monitor.start()
        assert monitor._thread is thread
        assert thread is not None and thread.is_alive()

        monitor.stop()
        assert not thread.is_alive()

    def test_stop_without_start_is_a_noop(self):
        MemoryMonitor().stop()  # must not raise


class TestOllamaManager:
    def test_is_running_reads_the_tags_endpoint(self, monkeypatch: pytest.MonkeyPatch):
        import requests

        urls: list[str] = []

        def fake_get(url: str, timeout: float) -> Any:
            urls.append(url)
            return SimpleNamespace(ok=True)

        monkeypatch.setattr(requests, "get", fake_get)
        assert OllamaManager("http://localhost:11434").is_running() is True
        assert urls == ["http://localhost:11434/api/tags"]

    def test_connection_error_reads_as_not_running(self, monkeypatch: pytest.MonkeyPatch):
        import requests

        def fake_get(url: str, timeout: float) -> Any:
            raise requests.ConnectionError("refused")

        monkeypatch.setattr(requests, "get", fake_get)
        assert OllamaManager().is_running() is False

    def test_start_skips_a_running_server(self, monkeypatch: pytest.MonkeyPatch):
        manager = OllamaManager()
        monkeypatch.setattr(manager, "is_running", lambda: True)
        spawned: list[list[str]] = []
        monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: spawned.append(cmd))

        manager.start()
        assert spawned == []

    def test_start_spawns_serve_when_offline(self, monkeypatch: pytest.MonkeyPatch):
        manager = OllamaManager()
        monkeypatch.setattr(manager, "is_running", lambda: False)
        spawned: list[list[str]] = []
        monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: spawned.append(cmd))

        manager.start()
        assert spawned == [["ollama", "serve"]]

    def test_list_models_returns_every_entry(self, monkeypatch: pytest.MonkeyPatch):
        import requests

        class _Response:
            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict[str, Any]:
                return {"models": [{"name": "qwen3:8b"}, {"name": "gemma3:4b"}]}

        monkeypatch.setattr(requests, "get", lambda url, timeout: _Response())
        assert OllamaManager().list_models() == [{"name": "qwen3:8b"}, {"name": "gemma3:4b"}]

    def test_list_models_tolerates_an_unexpected_payload(self, monkeypatch: pytest.MonkeyPatch):
        import requests

        class _Response:
            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict[str, Any]:
                return {"models": "not-a-list"}

        monkeypatch.setattr(requests, "get", lambda url, timeout: _Response())
        assert OllamaManager().list_models() == []

    def test_list_models_surfaces_http_errors(self, monkeypatch: pytest.MonkeyPatch):
        import requests

        class _Response:
            def raise_for_status(self) -> None:
                raise requests.HTTPError("500 Server Error")

            def json(self) -> dict[str, Any]:
                return {}

        monkeypatch.setattr(requests, "get", lambda url, timeout: _Response())
        with pytest.raises(requests.HTTPError):
            OllamaManager().list_models()


class TestProcessLifecycle:
    def test_signal_handlers_are_registered_for_sigint_and_sigterm(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        lifecycle = ProcessLifecycle()
        registered: dict[int, Any] = {}

        class _Loop:
            def add_signal_handler(self, sig: int, callback: Any) -> None:
                registered[sig] = callback

        monkeypatch.setattr(asyncio, "get_event_loop", lambda: _Loop())
        lifecycle.register_signal_handlers()

        assert set(registered) == {signal.SIGINT, signal.SIGTERM}
        registered[signal.SIGTERM]()
        assert lifecycle._stop_event.is_set()

    async def test_wait_for_shutdown_returns_when_requested(self):
        lifecycle = ProcessLifecycle()
        waiter = asyncio.ensure_future(lifecycle.wait_for_shutdown())
        await asyncio.sleep(0)
        assert not waiter.done()

        lifecycle.request_shutdown()

        await asyncio.wait_for(waiter, timeout=1)

    async def test_run_forever_runs_startup_then_shutdown(self, monkeypatch: pytest.MonkeyPatch):
        lifecycle = ProcessLifecycle()
        events: list[str] = []
        monkeypatch.setattr(lifecycle, "register_signal_handlers", lambda: events.append("signals"))

        async def startup() -> None:
            events.append("startup")

        async def shutdown() -> None:
            events.append("shutdown")

        runner = asyncio.ensure_future(lifecycle.run_forever(startup, shutdown))
        await asyncio.sleep(0.01)
        assert events == ["signals", "startup"]

        lifecycle.request_shutdown()

        await asyncio.wait_for(runner, timeout=1)
        assert events == ["signals", "startup", "shutdown"]
