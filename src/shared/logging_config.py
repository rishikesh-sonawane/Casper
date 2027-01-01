"""Structured JSON logger configured from ``config/logging.yaml``.

Uses ``python-json-logger`` so every record carries ``ts``, ``level``,
``logger``, ``trace_id``, and ``layer`` fields for correlation.
"""

from __future__ import annotations

import logging
import logging.config
import threading
from typing import Any

import yaml

try:
    from pythonjsonlogger.json import JsonFormatter
except ImportError:  # pragma: no cover - older pythonjsonlogger
    from pythonjsonlogger.jsonlogger import JsonFormatter  # type: ignore[attr-defined]

_config_loaded = False
_trace_local = threading.local()


def set_trace_id(trace_id: str) -> None:
    """Bind a correlation ID for the current thread/context."""
    _trace_local.trace_id = trace_id


def get_trace_id() -> str:
    return getattr(_trace_local, "trace_id", "unknown")


class CasperJsonFormatter(JsonFormatter):
    """Adds trace_id and layer to every emitted record."""

    def add_fields(
        self, log_record: dict[str, Any], record: logging.LogRecord, message_dict: dict[str, Any]
    ) -> None:
        super().add_fields(log_record, record, message_dict)
        log_record["trace_id"] = get_trace_id()
        layer = getattr(record, "layer", None)
        if layer:
            log_record["layer"] = layer


def load_config(path: str = "config/logging.yaml") -> None:
    """Idempotently apply the logging YAML config."""
    global _config_loaded
    if _config_loaded:
        return
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    for handler_cfg in (raw.get("handlers") or {}).values():
        if handler_cfg.get("class") == "logging.StreamHandler":
            handler_cfg["formatter"] = (
                CasperJsonFormatter()
                if handler_cfg.get("formatter") == "json"
                else handler_cfg.get("formatter")
            )
    logging.config.dictConfig(raw)
    _config_loaded = True


def get_logger(name: str) -> logging.Logger:
    """Return a Casper logger with trace correlation support."""
    load_config()
    return logging.getLogger(name)
