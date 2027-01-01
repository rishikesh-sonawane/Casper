"""Startup greeting selection: random, time-aware, never repeated back-to-back."""

from __future__ import annotations

import random
from datetime import UTC, datetime

from src.shared.utils import get_setting


class GreetingSelector:
    """Pick a config-driven startup greeting.

    Greeting pools live under ``ui.greetings``: a ``default`` list plus optional
    local-hour buckets (``ui.greetings.buckets``). A bucket's lines are combined
    with the default pool so there is always enough variety to avoid repeating
    the previous greeting.
    """

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self._last: str | None = None

    @staticmethod
    def _config() -> dict[str, object]:
        value = get_setting("ui", "greetings", default={})
        return dict(value) if isinstance(value, dict) else {}

    def _bucket(self, now: datetime) -> str | None:
        buckets = self._config().get("buckets", {})
        if not isinstance(buckets, dict):
            return None
        for name, span in buckets.items():
            if not isinstance(span, (list, tuple)) or len(span) != 2:
                continue
            try:
                start, end = int(span[0]), int(span[1])
            except (TypeError, ValueError):
                continue
            in_bucket = (
                (start <= now.hour < end) if start < end else (now.hour >= start or now.hour < end)
            )
            if in_bucket:
                return str(name)
        return None

    @staticmethod
    def _as_list(value: object) -> list[str]:
        if not isinstance(value, (list, tuple)):
            return []
        return [str(item) for item in value if str(item).strip()]

    def _pool(self, now: datetime) -> list[str]:
        config = self._config()
        default = self._as_list(config.get("default"))
        bucket = self._bucket(now)
        specific = self._as_list(config.get(bucket)) if bucket else []
        pool: list[str] = []
        for line in default + specific:
            if line not in pool:
                pool.append(line)
        return pool

    def select(self, now: datetime | None = None, *, name: str | None = None) -> str:
        """Return the next greeting, avoiding an immediate repeat."""
        moment = now or datetime.now(tz=UTC).astimezone()
        pool = self._pool(moment)
        if not pool:
            template = str(get_setting("ui", "greeting_template", default=""))
            fallback = name or str(get_setting("ui", "fallback_name", default="there"))
            return template.format(name=fallback) if template else ""
        candidates = [line for line in pool if line != self._last] or pool
        choice = self._rng.choice(candidates)
        self._last = choice
        return self._render(choice, name)

    @staticmethod
    def _render(text: str, name: str | None) -> str:
        if "{" not in text:
            return text
        address_style = str(get_setting("ui", "address_style", default=""))
        try:
            return text.format(name=name or "", address_style=address_style)
        except (KeyError, IndexError, ValueError):
            return text
