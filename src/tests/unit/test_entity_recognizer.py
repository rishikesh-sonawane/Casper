"""Unit tests for the entity recognizer (L3)."""

from __future__ import annotations

from src.l3_nlu.entity_recognizer import EntityRecognizer


class TestEntityRecognizer:
    def test_empty_when_model_unavailable(self):
        recognizer = EntityRecognizer()
        assert recognizer.recognize("no model loaded") == []

    def test_load_model_handles_missing_spacy(self, monkeypatch):
        monkeypatch.setattr("src.l3_nlu.entity_recognizer.spacy", None)
        recognizer = EntityRecognizer()
        recognizer.load_model()  # should not raise
