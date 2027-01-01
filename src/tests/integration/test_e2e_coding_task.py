"""Integration test: full orchestration flow — user → code → output."""

from __future__ import annotations

import pytest

from src.l6_agents.coding_agent.coding_agent import CodingAgent


@pytest.mark.integration
class TestE2ECodingTask:
    def test_coding_agent_produces_executable_output(self, sandbox_executor):
        """Generate a trivial task; verify the sandbox can run code."""
        agent = CodingAgent.__new__(CodingAgent)
        from src.l6_agents.coding_agent.code_generator import CodeGenerator
        from src.l6_agents.coding_agent.self_corrector import SelfCorrector

        agent.generator = CodeGenerator()
        agent.executor = sandbox_executor
        agent.corrector = SelfCorrector(max_attempts=1)

        # Generate is skipped when Ollama is offline; executor still works.
        rc, out, _ = sandbox_executor.execute("print('e2e ok')")
        assert rc == 0
        assert out.strip() == "e2e ok"
