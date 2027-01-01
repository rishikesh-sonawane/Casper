"""Unit tests: retrieval relevance policy (L7)."""

from __future__ import annotations

from src.l7_memory import retrieval


class TestRelevanceGate:
    def test_strong_distance_passes_without_shared_words(self):
        assert retrieval.is_relevant("what's the weather", "completely unrelated text", 0.8)

    def test_weak_distance_without_shared_words_is_dropped(self):
        assert not retrieval.is_relevant(
            "how do I install docker", "# Session log\n- Greetings and testing", 1.7
        )

    def test_weak_distance_with_shared_word_is_kept(self):
        assert retrieval.is_relevant("do you know my mom's name?", "My mom's name is Rajani.", 1.28)

    def test_beyond_max_distance_is_dropped_even_with_shared_words(self):
        assert not retrieval.is_relevant("what's the capital of France", "France is in Europe", 2.0)

    def test_query_without_content_words_needs_a_strong_distance(self):
        assert not retrieval.is_relevant("ok then", "anything at all", 1.2)


class TestExcludedNotes:
    def test_research_thread_note_is_excluded(self):
        assert retrieval.excluded_note("Research Threads.md")

    def test_daily_session_logs_are_excluded(self):
        assert retrieval.excluded_note("2026-11-20.md")

    def test_rolling_summaries_are_excluded(self):
        assert retrieval.excluded_note("Memory - Week 2026-W47.md")
        assert retrieval.excluded_note("Memory - Month 2026-11.md")

    def test_user_fact_notes_stay_retrievable(self):
        assert not retrieval.excluded_note("Casper Memory.md")
        assert not retrieval.excluded_note("Family note.md")


class TestTrimmed:
    def test_collapses_whitespace_and_caps_length(self):
        result = retrieval.trimmed("line one\n\nline two " + "x" * 200, 40)
        assert "\n" not in result
        assert len(result) <= 40
        assert result.endswith("…")

    def test_short_text_is_returned_unchanged(self):
        assert retrieval.trimmed("short note") == "short note"
