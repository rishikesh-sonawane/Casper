"""Layer 6: Code generation via the configured coding-agent LLM."""

from __future__ import annotations

import logging
from typing import Any

from src.l3_llm.agent_llm import AgentLLM
from src.l3_llm.provider import ProviderError
from src.shared.logging_config import get_logger
from src.shared.utils import get_system_prompt

logger: logging.Logger = get_logger("casper.l6.coding.generator")

DEFAULT_SYSTEM = get_system_prompt("agents", "coding", "system_prompt")


class CodeGenerator:
    """Generates Python source from a natural-language task."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        llm: AgentLLM | None = None,
    ) -> None:
        self._llm = llm or AgentLLM("coding", model=model, base_url=base_url)

    def generate(self, task: str) -> str:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": DEFAULT_SYSTEM},
            {"role": "user", "content": f"Write Python code to: {task}\nReturn only the code."},
        ]
        try:
            return _extract_code(self._llm.complete(messages))
        except ProviderError as exc:
            logger.error("Code generation failed: %s", exc)
            return "# Casper placeholder: model unavailable\n"


def _extract_code(content: str) -> str:
    """Strip markdown fences if present."""
    if "```" in content:
        content = content.split("```")[1]
        content = content.removeprefix("python")
    return content.strip()
