"""Layer 6: Error recovery loop (self-correction, <=3 attempts).

Feeds execution errors back to the code generator until the script runs.
"""

from __future__ import annotations

import logging
from typing import Any

from src.l3_llm.agent_llm import AgentLLM
from src.l3_llm.provider import ProviderError
from src.l6_agents.coding_agent.code_generator import _extract_code
from src.shared.logging_config import get_logger
from src.shared.utils import get_system_prompt

logger: logging.Logger = get_logger("casper.l6.coding.corrector")


class SelfCorrector:
    """Retries code generation with error feedback up to max_attempts."""

    def __init__(
        self,
        max_attempts: int = 3,
        llm: AgentLLM | None = None,
    ) -> None:
        self.max_attempts = max_attempts
        self._llm = llm or AgentLLM("coding")
        self.last_code = ""
        self.last_success = False

    def run(self, task: str, initial_code: str, executor: Any) -> str:
        code = initial_code
        self.last_code = code
        self.last_success = False
        for attempt in range(1, self.max_attempts + 1):
            returncode, stdout, stderr = executor.execute(code)
            if returncode == 0:
                logger.info("Code succeeded on attempt %d", attempt)
                self.last_code = code
                self.last_success = True
                return stdout or get_system_prompt("agents", "coding", "no_output")
            logger.warning("Attempt %d failed: %s", attempt, stderr.strip()[:500])
            code = self._regenerate(task, code, stderr)
            self.last_code = code
        return f"FAILED after {self.max_attempts} attempts:\n{stderr}"

    def _regenerate(self, task: str, code: str, error: str) -> str:
        messages = [
            {
                "role": "system",
                "content": get_system_prompt("agents", "coding", "correction_prompt"),
            },
            {
                "role": "user",
                "content": (
                    f"Task: {task}\n\nCode:\n{code}\n\nError:\n{error}"
                    "\n\nReturn fixed code only."
                ),
            },
        ]
        try:
            return _extract_code(self._llm.complete(messages))
        except ProviderError as exc:
            logger.error("Regeneration failed: %s", exc)
            return code
