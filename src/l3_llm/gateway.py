"""One path to every model: ordered fallback chain, timeouts, cost ledger (P3).

Every cloud call used to be one-shot: the configured provider was *the*
provider, so an expired key, a rate limit or a slow response ended the turn
with an apology. The gateway tries a configured order of providers instead,
gives each attempt its own deadline, keeps the 429 wait hint that free tiers
report, and records what each call actually cost so the trace and ``/health``
can show a number rather than a guess.

``llm.gateway: legacy`` keeps the previous single-provider client, so the
whole phase can be rolled back with one config line.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.l3_llm.provider import ProviderError, _retry_hint_seconds
from src.shared.turn_trace import current_turn_id
from src.shared.utils import get_env, get_setting, project_path

logger = logging.getLogger("casper.l3.gateway")

DEFAULT_CHAIN = ("groq", "ollama")
_DEFAULT_TIMEOUT_S = 45.0
_ERROR_DETAIL_CHARS = 300

_LEDGER_SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_usage (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    at         TEXT NOT NULL,
    day        TEXT NOT NULL,
    turn_id    TEXT NOT NULL DEFAULT '',
    role       TEXT NOT NULL DEFAULT '',
    provider   TEXT NOT NULL DEFAULT '',
    model      TEXT NOT NULL DEFAULT '',
    tokens_in  INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    cost_usd   REAL NOT NULL DEFAULT 0,
    priced     INTEGER NOT NULL DEFAULT 0
)
"""


class GatewayError(ProviderError):
    """Every provider in the chain failed. Carries the per-provider reasons."""

    def __init__(self, message: str, *, attempts: list[str] | None = None) -> None:
        super().__init__(message)
        self.attempts = list(attempts or [])


@dataclass(frozen=True)
class CallUsage:
    """What one successful call cost. Empty fields mean "not reported"."""

    provider: str = ""
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    attempts: int = 1
    priced: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "cost_usd": round(self.cost_usd, 6),
            "attempts": self.attempts,
            "priced": self.priced,
        }


@dataclass(frozen=True)
class LLMReply:
    text: str
    usage: CallUsage
    tool_calls: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class ChainEntry:
    """One provider attempt: a litellm model string plus its credentials."""

    provider: str
    model: str
    api_key: str = ""
    api_base: str = ""
    timeout_s: float = _DEFAULT_TIMEOUT_S
    chat_effort: str = ""  # reasoning_effort for spoken chat on this provider

    @property
    def ready(self) -> bool:
        """A local provider needs no key; a cloud one needs its key set."""
        return bool(self.api_key) or self.provider == "ollama"

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "ready": self.ready,
        }


def _configured_chain() -> list[str]:
    configured = get_setting("llm", "fallback_chain", default=list(DEFAULT_CHAIN)) or []
    if isinstance(configured, str):
        configured = [part.strip() for part in configured.split(",")]
    names = [str(name).strip().lower() for name in configured if str(name).strip()]
    return names or list(DEFAULT_CHAIN)


def chain_entries(
    *,
    provider: str | None = None,
    model: str | None = None,
    timeout_s: float | None = None,
) -> list[ChainEntry]:
    """Resolve the fallback chain against config, primary first.

    ``provider``/``model`` override the head of the chain (a specialist agent
    may want a different opening model) without disturbing the fallbacks.
    """
    timeout = float(
        timeout_s
        if timeout_s is not None
        else get_setting("llm", "gateway_timeout_s", default=_DEFAULT_TIMEOUT_S)
    )
    names = _configured_chain()
    # ``llm.provider`` is the provider by definition; ``fallback_chain`` orders
    # what comes after it. Health and the caller read the same function, so the
    # matrix cannot advertise a different order than the one actually tried.
    head = (provider or str(get_setting("llm", "provider", default=""))).strip().lower()
    if head:
        names = [head] + [name for name in names if name != head]

    entries: list[ChainEntry] = []
    seen: set[str] = set()
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        if name == "ollama":
            local_model = str(
                get_setting("models", "supervisor", "name", default="qwen3:8b")
            )
            base_url = str(
                get_setting(
                    "llm",
                    "ollama",
                    "base_url",
                    default=f"http://127.0.0.1:{int(get_setting('ports', 'ollama', default=11434))}",
                )
            )
            entries.append(
                ChainEntry(
                    provider="ollama",
                    model=f"ollama/{local_model}",
                    api_base=base_url,
                    timeout_s=timeout,
                )
            )
            continue

        # litellm already knows each vendor's default endpoint, so only an
        # explicit override is passed through; the legacy ``base_url`` stays
        # the value the old client uses for its own ``/chat/completions`` path.
        litellm_api_base = str(get_setting("llm", name, "litellm_api_base", default="")).strip()
        configured_model = str(get_setting("llm", name, "model", default="")).strip()
        if not configured_model:
            logger.debug("Provider %s has no model configured; skipping", name)
            continue
        api_key_env = str(get_setting("llm", name, "api_key_env", default="")).strip()
        litellm_model = str(get_setting("llm", name, "litellm_model", default="")).strip()
        entries.append(
            ChainEntry(
                provider=name,
                model=litellm_model or f"{name}/{configured_model}",
                api_key=get_env(api_key_env, "") if api_key_env else "",
                api_base=litellm_api_base,
                timeout_s=timeout,
                chat_effort=str(get_setting("llm", name, "chat_reasoning_effort", default="")),
            )
        )

    if head and model and entries and entries[0].provider == head:
        first = entries[0]
        prefix = head + "/"
        resolved = model if model.startswith(prefix) else prefix + model
        entries[0] = replace(first, model=resolved)
    return entries


class CostLedger:
    """Per-call usage rows in the existing SQLite database.

    A retry that fails produces no row: only the response that actually
    answered is billed, which is what keeps a 429 retry from double-charging.
    """

    def __init__(self, path: Path | None = None) -> None:
        configured = str(get_setting("storage", "sqlite_db_path", default="data/sqlite/casper.db"))
        self.path = path or Path(configured)
        if not self.path.is_absolute():
            self.path = project_path(str(self.path))

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        connection.execute(_LEDGER_SCHEMA)
        return connection

    def record(self, usage: CallUsage, *, role: str = "", turn_id: str | None = None) -> None:
        if not usage.model:
            return
        now = datetime.now(UTC)
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO llm_usage"
                " (at, day, turn_id, role, provider, model, tokens_in, tokens_out, cost_usd, priced)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    now.isoformat(timespec="seconds"),
                    now.date().isoformat(),
                    current_turn_id() if turn_id is None else turn_id,
                    role,
                    usage.provider,
                    usage.model,
                    int(usage.tokens_in),
                    int(usage.tokens_out),
                    float(usage.cost_usd),
                    1 if usage.priced else 0,
                ),
            )

    def summary(self, day: str | None = None) -> dict[str, Any]:
        """Calls, tokens and spend for one UTF day (today unless given)."""
        target = day or datetime.now(UTC).date().isoformat()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(tokens_in), 0), COALESCE(SUM(tokens_out), 0),"
                " COALESCE(SUM(cost_usd), 0), COALESCE(SUM(priced), 0)"
                " FROM llm_usage WHERE day = ?",
                (target,),
            ).fetchone()
        calls, tokens_in, tokens_out, cost, priced = (row or (0, 0, 0, 0, 0))
        return {
            "day": target,
            "calls": int(calls),
            "tokens_in": int(tokens_in),
            "tokens_out": int(tokens_out),
            "cost_usd": round(float(cost), 6),
            # Rows without a known price make the total a lower bound.
            "priced_calls": int(priced),
        }

    def turn_total(self, turn_id: str) -> dict[str, Any]:
        """Everything one turn spent, across every role that called a model."""
        if not turn_id:
            return {"calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(tokens_in), 0), COALESCE(SUM(tokens_out), 0),"
                " COALESCE(SUM(cost_usd), 0) FROM llm_usage WHERE turn_id = ?",
                (turn_id,),
            ).fetchone()
        calls, tokens_in, tokens_out, cost = (row or (0, 0, 0, 0))
        return {
            "calls": int(calls),
            "tokens_in": int(tokens_in),
            "tokens_out": int(tokens_out),
            "cost_usd": round(float(cost), 6),
        }

    def recent(self, days: int = 7) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT day, COUNT(*), COALESCE(SUM(cost_usd), 0) FROM llm_usage"
                " GROUP BY day ORDER BY day DESC LIMIT ?",
                (max(1, int(days)),),
            ).fetchall()
        return [
            {"day": str(day), "calls": int(calls), "cost_usd": round(float(cost), 6)}
            for day, calls, cost in rows
        ]


_LEDGER: CostLedger | None = None


def get_ledger() -> CostLedger:
    global _LEDGER
    if _LEDGER is None:
        _LEDGER = CostLedger()
    return _LEDGER


# (provider, model) -> monotonic time before which it is not tried again.
_COOLING: dict[tuple[str, str], float] = {}


def _usable(entries: list[ChainEntry]) -> list[ChainEntry]:
    """Skip providers still cooling down, unless that would leave none."""
    now = time.monotonic()
    ready = [e for e in entries if _COOLING.get((e.provider, e.model), 0.0) <= now]
    return ready or entries


def _cool_down(entry: ChainEntry, exc: ProviderError) -> None:
    status, hint = exc.status_code, exc.retry_after_s
    default = float(get_setting("llm", "retry", "cooldown_s", default=300))
    if status in (401, 403):
        seconds = default
    elif status == 429:
        seconds = default if hint is None else hint
    else:
        return
    _COOLING[(entry.provider, entry.model)] = time.monotonic() + seconds


@dataclass
class LLMGateway:
    """Tries each provider in order and settles the call in the ledger."""

    provider: str | None = None
    model: str | None = None
    temperature: float = 0.55
    max_tokens: int = 800
    reasoning_effort: str | None = None
    timeout_s: float | None = None
    role: str = "chat"
    max_attempts: int = 2
    retry_max_wait_s: float = 20.0
    retry_hint_buffer_s: float = 2.0
    pricing: dict[str, Any] = field(default_factory=dict)
    ledger: CostLedger | None = None
    completion_fn: Any = None
    entries: list[ChainEntry] = field(default_factory=list)
    last_usage: CallUsage | None = None

    def __post_init__(self) -> None:
        if not self.entries:
            self.entries = chain_entries(
                provider=self.provider, model=self.model, timeout_s=self.timeout_s
            )
        if self.ledger is None:
            self.ledger = get_ledger()
        if not self.pricing:
            configured = get_setting("llm", "pricing", default={}) or {}
            self.pricing = dict(configured) if isinstance(configured, dict) else {}
        if self.completion_fn is None:
            self.completion_fn = _litellm_completion

    @property
    def mode(self) -> str:
        return "litellm"

    def chain(self) -> list[dict[str, Any]]:
        return [entry.to_dict() for entry in self.entries]

    # --- public API -------------------------------------------------------

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
        turn_id: str | None = None,
    ) -> LLMReply:
        """Return the first choice of the first provider that answers."""
        outcome = self._run(messages, stream=False, tools=tools, max_tokens=max_tokens)
        text = _message_text(outcome["message"])
        usage = self._settle(outcome, turn_id=turn_id)
        calls = outcome["message"].get("tool_calls") or ()
        return LLMReply(
            text=text,
            usage=usage,
            tool_calls=tuple(c if isinstance(c, dict) else c.model_dump() for c in calls),
        )

    def stream(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
        turn_id: str | None = None,
    ) -> Iterator[str]:
        """Yield content deltas, falling back only before the first token."""
        reasons: list[str] = []
        for entry in _usable(self.entries):
            attempt = 0
            while True:
                attempt += 1
                emitted = False
                final_usage = None
                try:
                    chunks = self._invoke(
                        entry,
                        messages,
                        stream=True,
                        max_tokens=max_tokens,
                    )
                    for chunk in chunks:
                        final_usage = _chunk_usage(chunk) or final_usage
                        delta = _chunk_text(chunk)
                        if not delta:
                            continue
                        emitted = True
                        yield delta
                    self._settle(
                        {"entry": entry, "usage": final_usage, "attempts": attempt},
                        turn_id=turn_id,
                    )
                    return
                except Exception as raw:
                    exc = raw if isinstance(raw, ProviderError) else _as_provider_error(raw)
                    wait = self._retry_wait(exc, attempt)
                    if emitted:
                        # The caller already has half an answer; restarting on
                        # another provider would repeat it.
                        logger.warning(
                            "LLM stream failed after the first token (%s); stopping", entry.provider
                        )
                        raise exc from raw
                    if wait is not None:
                        logger.warning(
                            "%s asked for %.1fs before retrying; waiting",
                            entry.provider,
                            wait,
                        )
                        time.sleep(wait)
                        continue
                    _cool_down(entry, exc)
                    logger.warning("Provider %s unavailable: %s", entry.provider, exc)
                    reasons.append(f"{entry.provider}: {_short(exc)}")
                    break
        raise GatewayError(
            "No LLM provider in the fallback chain answered: "
            + ("; ".join(reasons) or "empty chain"),
            attempts=reasons,
        )

    # --- internals --------------------------------------------------------

    def _run(
        self,
        messages: list[dict[str, Any]],
        *,
        stream: bool,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        reasons: list[str] = []
        for entry in _usable(self.entries):
            attempt = 0
            while True:
                attempt += 1
                try:
                    response = self._invoke(
                        entry,
                        messages,
                        stream=stream,
                        tools=tools,
                        max_tokens=max_tokens,
                    )
                    return {
                        "entry": entry,
                        "usage": getattr(response, "usage", None),
                        "message": _first_message(response),
                        "attempts": attempt,
                        "response": response,
                    }
                except ProviderError as exc:
                    wait = self._retry_wait(exc, attempt)
                    if wait is not None:
                        logger.warning(
                            "%s asked for %.1fs before retrying; waiting", entry.provider, wait
                        )
                        time.sleep(wait)
                        continue
                    _cool_down(entry, exc)
                    logger.warning("Provider %s unavailable: %s", entry.provider, exc)
                    reasons.append(f"{entry.provider}: {_short(exc)}")
                    break
        raise GatewayError(
            "No LLM provider in the fallback chain answered: "
            + ("; ".join(reasons) or "empty chain"),
            attempts=reasons,
        )

    def _invoke(
        self,
        entry: ChainEntry,
        messages: list[dict[str, Any]],
        *,
        stream: bool,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
    ) -> Any:
        kwargs: dict[str, Any] = {
            "model": entry.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": max_tokens or self.max_tokens,
            # Per-call deadline: one stalled provider must not eat the turn's
            # whole budget before the next one is tried.
            "timeout": entry.timeout_s,
        }
        if entry.api_key:
            kwargs["api_key"] = entry.api_key
        if entry.api_base:
            kwargs["api_base"] = entry.api_base
        effort = (self.role == "chat" and entry.chat_effort) or self.reasoning_effort
        if effort:
            kwargs["reasoning_effort"] = effort
        if tools:
            kwargs["tools"] = tools
        if stream:
            kwargs["stream"] = True
            kwargs["stream_options"] = {"include_usage": True}
        try:
            return self.completion_fn(**kwargs)
        except ProviderError:
            raise
        except Exception as exc:  # vendor SDKs raise their own exception types
            raise _as_provider_error(exc) from exc

    def _retry_wait(self, exc: ProviderError, attempt: int) -> float | None:
        if attempt >= self.max_attempts or not exc.retryable:
            return None
        hint = exc.retry_after_s
        if hint is None:
            return None
        if hint > self.retry_max_wait_s:
            logger.warning(
                "%s asked for %.1fs, above the %.1fs ceiling; failing over",
                exc.status_code,
                hint,
                self.retry_max_wait_s,
            )
            return None
        return hint + self.retry_hint_buffer_s

    def _settle(self, outcome: dict[str, Any], *, turn_id: str | None = None) -> CallUsage:
        entry: ChainEntry = outcome["entry"]
        usage = _usage_counts(outcome.get("usage"))
        cost, priced = self._cost(entry.model, usage[0], usage[1])
        call = CallUsage(
            provider=entry.provider,
            model=entry.model,
            tokens_in=usage[0],
            tokens_out=usage[1],
            cost_usd=cost,
            attempts=int(outcome.get("attempts") or 1),
            priced=priced,
        )
        self.last_usage = call
        if self.ledger is not None:
            try:
                self.ledger.record(call, role=self.role, turn_id=turn_id)
            except Exception as exc:  # noqa: BLE001 - bookkeeping never fails a reply
                logger.debug("Cost ledger write skipped: %s", exc)
        return call

    def _cost(self, model: str, tokens_in: int, tokens_out: int) -> tuple[float, bool]:
        """USD for one call, and whether a price was actually known.

        ``llm.pricing`` in config wins (it is the one place a price can be
        corrected without a dependency bump); otherwise litellm's own model
        table answers; otherwise the call is recorded as unpriced rather than
        pretending it was free.
        """
        price = None
        override = self.pricing.get(model)
        if isinstance(override, dict):
            try:
                price = (
                    float(override.get("input_per_1m", 0.0)),
                    float(override.get("output_per_1m", 0.0)),
                )
            except (TypeError, ValueError):
                price = None
        if price is None:
            price = _registry_price(model)
        if price is None:
            return 0.0, False
        cost = (tokens_in / 1_000_000) * price[0] + (tokens_out / 1_000_000) * price[1]
        return cost, True


def _registry_price(model: str) -> tuple[float, float] | None:
    try:
        import litellm

        info = litellm.model_cost.get(model)
        if not info and "/" in model:
            info = litellm.model_cost.get(model.split("/", 1)[1])
        if not info:
            return None
        return (
            float(info["input_cost_per_token"]) * 1_000_000,
            float(info["output_cost_per_token"]) * 1_000_000,
        )
    except Exception:  # noqa: BLE001 - an unknown price is not an error
        return None


def _litellm_completion(**kwargs: Any) -> Any:
    import litellm

    # Unsupported parameters (reasoning_effort on a provider that has none)
    # are dropped instead of turning into a 400 that fails the whole turn.
    litellm.drop_params = True
    return litellm.completion(**kwargs)


def _as_provider_error(exc: Exception) -> ProviderError:
    status = getattr(exc, "status_code", None)
    response = getattr(exc, "response", None)
    if status is None and response is not None:
        status = getattr(response, "status_code", None)
    text = str(exc) or type(exc).__name__
    hint = _retry_hint_seconds(text)
    if hint is None:
        retry_after = getattr(exc, "retry_after", None)
        if isinstance(retry_after, (int, float)):
            hint = float(retry_after)
    return ProviderError(
        text[:_ERROR_DETAIL_CHARS],
        status_code=int(status) if isinstance(status, int) else None,
        retry_after_s=hint,
    )


def _short(exc: BaseException) -> str:
    text = str(exc) or type(exc).__name__
    return text.splitlines()[0][:120]


def _first_message(response: Any) -> dict[str, Any]:
    choices = getattr(response, "choices", None)
    if choices is None and isinstance(response, dict):
        choices = response.get("choices")
    if not choices:
        return {}
    choice = choices[0]
    message = getattr(choice, "message", None)
    if message is None and isinstance(choice, dict):
        message = choice.get("message")
    if message is None:
        return {}
    if isinstance(message, dict):
        return dict(message)
    content = getattr(message, "content", "")
    return {"content": content, "tool_calls": getattr(message, "tool_calls", None)}


def _message_text(message: dict[str, Any]) -> str:
    return str(message.get("content") or "").strip()


def _chunk_text(chunk: Any) -> str:
    choices = getattr(chunk, "choices", None)
    if choices is None and isinstance(chunk, dict):
        choices = chunk.get("choices")
    if not choices:
        return ""
    delta = getattr(choices[0], "delta", None)
    if delta is None and isinstance(choices[0], dict):
        delta = choices[0].get("delta")
    if delta is None:
        return ""
    content = delta.get("content") if isinstance(delta, dict) else getattr(delta, "content", None)
    return str(content) if content else ""


def _usage_counts(usage: Any) -> tuple[int, int]:
    if usage is None:
        return 0, 0
    if isinstance(usage, dict):
        prompt = usage.get("prompt_tokens", 0)
        completion = usage.get("completion_tokens", 0)
    else:
        prompt = getattr(usage, "prompt_tokens", 0)
        completion = getattr(usage, "completion_tokens", 0)
    try:
        return int(prompt or 0), int(completion or 0)
    except (TypeError, ValueError):
        return 0, 0


def _chunk_usage(chunk: Any) -> Any:
    """The usage block rides on the final chunk of an OpenAI-style stream."""
    usage = getattr(chunk, "usage", None)
    if usage is None and isinstance(chunk, dict):
        usage = chunk.get("usage")
    return usage or None


def gateway_status() -> dict[str, Any]:
    """Provider matrix + today's spend, for ``/health``."""
    status: dict[str, Any] = {
        "mode": str(get_setting("llm", "gateway", default="litellm")),
        "chain": [],
        "spend": {},
    }
    try:
        status["chain"] = [entry.to_dict() for entry in chain_entries()]
    except Exception as exc:  # noqa: BLE001 - health never fails the endpoint
        logger.debug("Fallback chain unavailable: %s", exc)
    try:
        status["spend"] = get_ledger().summary()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Cost ledger unavailable: %s", exc)
    return status
