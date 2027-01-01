"""Layer 5: Ollama model loading/unloading strategy.

Enforces the 16GB RAM budget: only one heavyweight model active at a time.
The rule is not a comment any more — every Ollama call site calls
:func:`get_model_manager` -> ``prepare(model)`` first, and the numbers come
from the ``models`` / ``concurrency`` blocks in ``config/models.yaml``.
"""

from __future__ import annotations

import logging
from typing import Any

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, load_yaml, project_path

logger: logging.Logger = get_logger("casper.l5.models")

_DEFAULT_MAX_ACTIVE = 1
_DEFAULT_RAM_BUDGET_GB = 16.0
_DEFAULT_KEEP_ALIVE: int = 300


def _concurrency_block() -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(models, concurrency)`` from ``config/models.yaml``."""
    try:
        raw = load_yaml(project_path("config", "models.yaml"))
    except (OSError, ValueError) as exc:
        logger.warning("models.yaml unreadable — RAM rule not enforced: %s", exc)
        return {}, {}
    models = raw.get("models")
    concurrency = raw.get("concurrency")
    return (
        models if isinstance(models, dict) else {},
        concurrency if isinstance(concurrency, dict) else {},
    )


class ModelManager:
    """Manages Ollama model lifecycle and swap strategy."""

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = base_url or (
            f"http://127.0.0.1:{int(get_setting('ports', 'ollama', default=11434))}"
        )
        self.active_model: str | None = None
        models, concurrency = _concurrency_block()
        self._by_name: dict[str, dict[str, Any]] = {}
        for entry in models.values():
            if isinstance(entry, dict) and entry.get("name"):
                self._by_name[str(entry["name"])] = entry
        self.max_active_models = int(concurrency.get("max_active_models", _DEFAULT_MAX_ACTIVE))
        self.ram_budget_gb = float(concurrency.get("ram_budget_gb", _DEFAULT_RAM_BUDGET_GB))
        self.unload_strategy = str(concurrency.get("unload_strategy") or "keep_alive_zero")

    def _entry(self, model: str) -> dict[str, Any]:
        return self._by_name.get(model, {})

    def ram_gb(self, model: str) -> float:
        """Declared RAM footprint of ``model`` (0.0 when unknown)."""
        try:
            return float(self._entry(model).get("ram_gb") or 0.0)
        except (TypeError, ValueError):
            return 0.0

    def keep_alive(self, model: str) -> int | str:
        """Configured keep-alive for ``model`` (``0`` = unload when idle)."""
        configured = self._entry(model).get("keep_alive")
        if configured is None:
            return _DEFAULT_KEEP_ALIVE
        return configured if isinstance(configured, (int, str)) else _DEFAULT_KEEP_ALIVE

    def prepare(self, model: str) -> bool:
        """Make ``model`` the resident heavyweight model before a call.

        When ``concurrency.max_active_models`` is 1 (the 16GB rule), the
        previously active model is unloaded first, so research and coder can
        never both be resident. Returns True when a swap happened.
        """
        if not model or self.max_active_models <= 0:
            return False
        declared = self.ram_gb(model)
        if declared and declared > self.ram_budget_gb:
            logger.warning(
                "Model %s declares %.1f GB, above the %.1f GB budget",
                model,
                declared,
                self.ram_budget_gb,
            )
        if self.active_model == model:
            return False
        previous = self.active_model
        if previous is not None and self.max_active_models <= 1:
            logger.info(
                "RAM rule: unloading %s before loading %s (%.1f GB budget)",
                previous,
                model,
                self.ram_budget_gb,
            )
            self.unload(previous)
        self.active_model = model
        return previous is not None

    def load(self, model: str, keep_alive: int | str | None = None) -> None:
        """Load a model via Ollama's /api/chat with a keep-alive window."""
        import requests

        if self.active_model and self.active_model != model:
            self.unload(self.active_model)
        window = self.keep_alive(model) if keep_alive is None else keep_alive
        try:
            requests.post(
                f"{self.base_url}/api/chat",
                json={"model": model, "messages": [], "keep_alive": window},
                timeout=10,
            )
            self.active_model = model
            logger.info("Loaded model %s", model)
        except requests.RequestException as exc:
            logger.error("Failed to load model %s: %s", model, exc)

    def unload(self, model: str | None = None) -> None:
        """Unload a model immediately using keep_alive=0."""
        import requests

        target = model or self.active_model
        if target is None:
            return
        try:
            requests.post(
                f"{self.base_url}/api/chat",
                json={"model": target, "messages": [], "keep_alive": 0},
                timeout=10,
            )
        except requests.RequestException as exc:
            logger.error("Failed to unload model %s: %s", target, exc)
        if model is None or model == self.active_model:
            self.active_model = None


_manager: ModelManager | None = None


def get_model_manager() -> ModelManager:
    """Return the process-wide manager (created lazily, config-driven)."""
    global _manager
    if _manager is None:
        _manager = ModelManager()
    return _manager
