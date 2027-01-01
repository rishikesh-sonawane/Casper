"""Layer 6: Coding Agent (configurable LLM + self-correction loop, <=3x).

Generates code in the sandbox, executes it, and self-corrects on error.
"""

from __future__ import annotations

import logging

from src.l3_llm.agent_llm import AgentLLM
from src.l6_agents.base_agent import BaseAgent
from src.l6_agents.coding_agent.artifacts import CodingArtifactStore, get_artifact_store
from src.l6_agents.coding_agent.code_generator import CodeGenerator
from src.l6_agents.coding_agent.executor import SandboxExecutor
from src.l6_agents.coding_agent.self_corrector import SelfCorrector
from src.shared.data_structures import CodingArtifact
from src.shared.logging_config import get_logger
from src.shared.utils import get_system_prompt

logger: logging.Logger = get_logger("casper.l6.coding")


class CodingAgent(BaseAgent):
    agent_name = "coding"

    def __init__(
        self,
        max_attempts: int = 3,
        artifact_store: CodingArtifactStore | None = None,
    ) -> None:
        super().__init__()
        self.artifacts = artifact_store or get_artifact_store()
        self.last_artifact: CodingArtifact | None = None
        llm = AgentLLM("coding")
        self.generator = CodeGenerator(llm=llm)
        self.executor = SandboxExecutor()
        self.corrector = SelfCorrector(max_attempts=max_attempts, llm=llm)

    def run(self, task: str) -> str:
        code = self.generator.generate(task)
        output = self.corrector.run(task, code, self.executor)
        self.last_artifact = self.artifacts.save(
            task=task,
            code=self.corrector.last_code,
            success=self.corrector.last_success,
            output=output,
        )
        return _format_result(
            self.corrector.last_code,
            output,
            success=self.corrector.last_success,
        )


def _format_result(code: str, output: str, *, success: bool) -> str:
    """Show the generated script (chat) and its execution result."""

    def prompt(key: str) -> str:
        return get_system_prompt("agents", "coding", key)

    cleaned = code.strip()
    if not cleaned or cleaned.startswith(prompt("placeholder_code")):
        return prompt("reply_unavailable")
    result = f"{prompt('reply_intro')}\n\n```python\n{cleaned}\n```"
    printed = output.strip()
    if not success:
        return f"{result}\n\n{prompt('reply_failure')}\n\n```text\n{printed}\n```"
    if printed and printed != prompt("no_output"):
        return f"{result}\n\n{prompt('reply_success')}\n\n```text\n{printed}\n```"
    return f"{result}\n\n{prompt('reply_success_no_output')}"
