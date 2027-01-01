"""Local tracing: OTel spans + a JSONL trace sink (last-plan.md P1).

No exporter is configured on purpose. Spans feed a local viewer when one is
wanted (`make trace-ui` later), and every turn also lands as one JSONL line so a
slow or wrong answer can be replayed without a running collector.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.shared.turn_trace import TurnTrace
from src.shared.utils import get_setting, project_path

logger = logging.getLogger("casper.l9.tracing")

_span_lock = threading.Lock()
_configured = False


def tracing_enabled() -> bool:
    return bool(get_setting("observability", "trace", default=True))


def trace_dir() -> Path:
    configured = str(get_setting("observability", "dir", default="data/traces"))
    return Path(configured) if configured.startswith("/") else project_path(configured)


def _configure_spans() -> None:
    """Install one TracerProvider for the process; a second install is a no-op."""
    global _configured
    if _configured:
        return
    with _span_lock:
        if _configured:
            return
        try:
            from opentelemetry import trace
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import SimpleSpanProcessor
            from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

            provider = TracerProvider()
            provider.add_span_processor(SimpleSpanProcessor(InMemorySpanExporter()))
            trace.set_tracer_provider(provider)
        except Exception as exc:  # noqa: BLE001 - tracing must never break a turn
            logger.warning("Tracing spans unavailable: %s", exc)
        _configured = True


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[Any]:
    """A span when tracing is on and the SDK is importable, otherwise a no-op."""
    if not tracing_enabled():
        yield None
        return
    _configure_spans()
    try:
        from opentelemetry import trace

        tracer = trace.get_tracer("casper")
        with tracer.start_as_current_span(name) as current:
            for key, value in attributes.items():
                if value is not None:
                    current.set_attribute(key, value)
            yield current
    except Exception as exc:  # noqa: BLE001 - never let tracing fail a turn
        logger.debug("Span %s skipped: %s", name, exc)
        yield None


class _NullSpan:
    """Stands in for a span when tracing is off or the SDK cannot load."""

    def set_attribute(self, key: str, value: Any) -> None:
        return None

    def end(self) -> None:
        return None


_NULL_SPAN = _NullSpan()


def start_span(name: str, **attributes: Any) -> Any:
    """A span that is *not* attached to the current context.

    An async generator can be resumed by a different task than the one that
    created it, and a context-attached span cannot be detached there (OTel logs
    "Failed to detach context"). A plain span needs no context, so it is safe
    to open before a streamed turn and end after it.
    """
    if not tracing_enabled():
        return _NULL_SPAN
    _configure_spans()
    try:
        from opentelemetry import trace

        current = trace.get_tracer("casper").start_span(name)
        for key, value in attributes.items():
            if value is not None:
                current.set_attribute(key, value)
        return current
    except Exception as exc:  # noqa: BLE001 - tracing must never break a turn
        logger.debug("Span %s skipped: %s", name, exc)
        return _NULL_SPAN


class TraceSink:
    """Append-only JSONL sink: one line per turn, one file per day."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or trace_dir()
        self._write_lock = threading.Lock()

    def path_for(self, now: datetime | None = None) -> Path:
        stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%d")
        return self.directory / f"{stamp}.jsonl"

    def write(self, trace: TurnTrace) -> Path | None:
        """Best-effort write; a broken sink never fails a turn."""
        if not tracing_enabled():
            return None
        record = {"ts": datetime.now(UTC).isoformat(timespec="milliseconds"), **trace.to_dict()}
        target = self.path_for()
        try:
            with self._write_lock:
                self.directory.mkdir(parents=True, exist_ok=True)
                with target.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:
            logger.warning("Trace not written: %s", exc)
            return None
        return target


_sink: TraceSink | None = None


def get_trace_sink() -> TraceSink:
    global _sink
    if _sink is None:
        _sink = TraceSink()
    return _sink
