"""Integration test: the conductor hands a request to the right specialist."""

from __future__ import annotations

import pytest

from src.l4_router.router import SmartRouter
from src.l5_orchestration.conductor import Conductor, ModelRouter
from src.shared.data_structures import RouterDecision


@pytest.mark.integration
class TestMultiAgentHandoff:
    def test_coding_request_reaches_the_coding_route(self):
        decision = ModelRouter.keyword_route("write a script to sort files")
        assert decision.route == "coding"

    def test_research_request_reaches_the_research_route(self):
        decision = ModelRouter.keyword_route("research latest AI papers")
        assert decision.route == "research"

    def test_direct_commands_short_circuit_the_model(self):
        # A clock request is answered by the pattern matcher, not the model.
        conductor = Conductor()
        assert SmartRouter().route("what time is it")["route"] == RouterDecision.DIRECT
        assert conductor.decide("what time is it").route == "direct"

    def test_every_decision_names_its_reason(self):
        conductor = Conductor()
        for text in ("what time is it", "hello there", "remember my passport number"):
            assert conductor.decide(text).reason.value
