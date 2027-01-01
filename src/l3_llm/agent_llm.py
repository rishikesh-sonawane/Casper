"""Configurable LLM client for specialist agents (coding, research).

Cloud agents reuse the OpenAI-compatible provider from ``llm.provider``;
``provider: ollama`` keeps an agent on the local model registered in
``config/models.yaml``. Only the HTTP transport is hidden here, so agents
stay provider-agnostic.
"""

from __future__ import annotations

import logging
from typing import Any

import requests

from src.l3_llm.gateway import CallUsage, LLMGateway
from src.l3_llm.provider import OpenAICompatibleClient, ProviderError
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, load_yaml, project_path

logger: logging.Logger = get_logger("casper.l3.agent_llm")

_AGENT_MODEL_ROLE = {"coding": "coder", "research": "research"}
_DEFAULT_AGENT_MODELS = {
    "coding": "qwen2.5-coder:7b",
    "research": "deepseek-r1:14b",
}
_ERROR_DETAIL_CHARS = 300


class AgentLLM:
    """Synchronous text completion for a named specialist agent."""

    def __init__(
        self,
        role: str,
        *,
        model: str | None = None,
        base_url: str | None = None,
    ) -> None:
        self.role = role
        cfg = get_setting("llm", "agents", role, default={}) or {}
        if not isinstance(cfg, dict):
            cfg = {}

        self.provider = (
            str(cfg.get("provider") or get_setting("llm", "provider", default="ollama"))
            .strip()
            .lower()
        )
        self.temperature = float(
            cfg.get("temperature", get_setting("llm", "temperature", default=0.2))
        )
        self.max_tokens = int(cfg.get("max_tokens", get_setting("llm", "max_tokens", default=1200)))
        self.timeout_s = float(cfg.get("timeout_s", get_setting("llm", "timeout_s", default=120)))
        self.reasoning_effort = (
            str(
                cfg.get("reasoning_effort")
                or get_setting("llm", "reasoning_effort", default="")
                or ""
            ).strip()
            or None
        )

        self._client: OpenAICompatibleClient | None = None
        self.gateway: LLMGateway | None = None
        self.last_usage: CallUsage | None = None
        if self.provider == "ollama":
            self.model = model or str(cfg.get("model") or self._ollama_model())
            self.base_url = base_url or str(
                get_setting(
                    "llm",
                    "ollama",
                    "base_url",
                    default=f"http://localhost:{get_setting('ports', 'ollama', default=11434)}",
                )
            )
        elif str(get_setting("llm", "gateway", default="litellm")).strip().lower() != "legacy":
            # Specialists open on their own model but still inherit the chat
            # fallback chain, so a coding task does not die with one provider.
            self.gateway = LLMGateway(
                provider=self.provider,
                model=model or str(cfg.get("model") or "") or None,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                reasoning_effort=self.reasoning_effort,
                timeout_s=self.timeout_s,
                role=self.role,
            )
            self.model = (
                model
                or str(cfg.get("model") or "")
                or (self.gateway.entries[0].model if self.gateway.entries else "")
            )
            self.base_url = str(get_setting("llm", self.provider, "base_url", default=""))
        else:
            self._client = OpenAICompatibleClient.from_config(
                provider=self.provider,
                model=model or str(cfg.get("model") or "") or None,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                reasoning_effort=self.reasoning_effort,
                timeout_s=self.timeout_s,
            )
            self.model = self._client.model
            self.base_url = self._client.base_url

        logger.info("Agent LLM %s -> %s (%s)", self.role, self.model, self.provider)

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
    ) -> str:
        """Return the assistant text for ``messages``."""
        if self.gateway is not None:
            reply = self.gateway.complete(messages, max_tokens=max_tokens)
            self.last_usage = reply.usage
            return reply.text
        if self._client is not None:
            message = self._client.complete(messages, max_tokens=max_tokens)
            return str(message.get("content") or "")
        return self._complete_ollama(messages, max_tokens=max_tokens)

    def _complete_ollama(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = None,
    ) -> str:
        from src.l5_orchestration.model_manager import get_model_manager

        get_model_manager().prepare(self.model)
        try:
            response = requests.post(
                f"{self.base_url.rstrip('/')}/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "stream": False,
                    "options": {
                        "temperature": self.temperature,
                        "num_predict": max_tokens or self.max_tokens,
                    },
                },
                timeout=self.timeout_s,
            )
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            detail = ""
            error_response = getattr(exc, "response", None)
            if error_response is not None:
                detail = str(error_response.text or "")[:_ERROR_DETAIL_CHARS]
            raise ProviderError(
                f"Ollama agent '{self.role}' failed: {exc}. {detail}".strip()
            ) from exc
        except ValueError as exc:
            raise ProviderError(f"Ollama agent '{self.role}' returned invalid JSON") from exc

        content = (data.get("message") or {}).get("content", "")
        return str(content)

    def _ollama_model(self) -> str:
        try:
            models = load_yaml(project_path("config", "models.yaml")).get("models", {})
        except (OSError, ValueError):
            models = {}
        role = _AGENT_MODEL_ROLE.get(self.role, self.role)
        entry = models.get(role, {}) if isinstance(models, dict) else {}
        name = entry.get("name") if isinstance(entry, dict) else None
        return str(name or _DEFAULT_AGENT_MODELS.get(self.role, "qwen2.5-coder:7b"))
