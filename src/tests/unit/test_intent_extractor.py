"""Unit tests for the zero-shot intent extractor (L3)."""

from __future__ import annotations

from src.l3_nlu.intent_extractor import IntentExtractor


class TestIntentExtractor:
    def test_returns_chat_intent_when_model_unavailable(self):
        extractor = IntentExtractor()  # pipeline not loaded
        result = extractor.extract("hello there")
        assert result["intent"] == "chat"

    def test_supported_intents_defined(self):
        from src.l3_nlu.intent_extractor import SUPPORTED_INTENTS

        assert {"research", "coding", "browser"} <= SUPPORTED_INTENTS

    def test_extract_shape(self, fake_intent_result):
        assert set(fake_intent_result) == {"intent", "confidence", "entities", "raw_text"}
