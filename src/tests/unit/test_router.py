"""Unit tests for the smart router (L4)."""

from __future__ import annotations

from src.l4_router.router import SmartRouter
from src.shared.data_structures import RouterDecision


class TestSmartRouter:
    def test_direct_route_for_open_command(self):
        result = SmartRouter().route("open Finder")
        assert result["route"] == RouterDecision.DIRECT
        assert result["pattern"] == "open_app"

    def test_supervisor_route_for_freeform(self):
        result = SmartRouter().route("explain quantum computing")
        assert result["route"] == RouterDecision.SUPERVISOR
        assert result["pattern"] is None

    def test_volume_route(self):
        result = SmartRouter().route("set volume to 30")
        assert result["route"] == RouterDecision.DIRECT
        assert result["pattern"] == "volume"

    def test_date_time_route(self):
        for text in (
            "what is today's date",
            "what's the time",
            "what time is it",
            "tell me the current date",
            "current time",
        ):
            result = SmartRouter().route(text)
            assert result["route"] == RouterDecision.DIRECT, text
            assert result["pattern"] == "date_time", text

    def test_date_time_route_with_polite_prefix_and_combined_question(self):
        # Regression: voice phrasing from a real session fell through to the LLM,
        # which has no clock, and it answered that it could not see the date.
        for text in (
            "Can you tell me what is today's date and time?",
            "can you tell me what is today's date and time",
            "could you tell me the current time please",
            "do you know what the time is",
            "what is the date and time right now",
            "what's the date and time",
            "tell me the time",
            "what day is it",
            "hey casper what time is it",
            "Hey, what's today's date and time?",
            "Hey, Casper, what's the time?",
            "Hello, what is the date today?",
            "date and time",
        ):
            result = SmartRouter().route(text)
            assert result["route"] == RouterDecision.DIRECT, text
            assert result["pattern"] == "date_time", text

    def test_time_in_place_routes_to_the_clock(self):
        # Live regression: "What time is it in Tokyo?" answered with local time.
        for text in (
            "What time is it in Tokyo?",
            "what's the time in New York right now",
            "tell me the time in Tokyo",
            "time in Sydney",
            "could you tell me the time in London please",
            "And what time is it in New York?",
        ):
            result = SmartRouter().route(text)
            assert result["route"] == RouterDecision.DIRECT, text
            assert result["pattern"] == "time_in_place", text

    def test_date_time_route_after_leading_filler(self):
        # Regression: live transcripts lead with interjections or a discarded
        # clause ("Okay, ignore that part. Uh..."), which defeated the anchored
        # date pattern and sent the clock question to the LLM.
        for text in (
            "Okay, ignore that part. Uh... Can you tell me today's date and time?",
            "Ignore that part. Can you tell me today's date and time?",
            "uh, what's the date today",
            "Um, can you tell me the time?",
            "never mind. what time is it",
            "okay what's today's date and time",
            "so, what day is it",
        ):
            result = SmartRouter().route(text)
            assert result["route"] == RouterDecision.DIRECT, text
            assert result["pattern"] == "date_time", text

    def test_date_time_route_after_conversational_preamble(self):
        # Regression: "Nothing much for you tell me the date and time" reached the
        # LLM, which has no clock and answered that it could not see the time.
        for text in (
            "Nothing much for you tell me the date and time",
            "I'm fine, thanks. Can you tell me the date and time?",
            "quick question what time is it",
            "just checking, what's today's date",
        ):
            result = SmartRouter().route(text)
            assert result["route"] == RouterDecision.DIRECT, text
            assert result["pattern"] == "date_time", text

    def test_leading_filler_does_not_create_false_direct_routes(self):
        for text in (
            "uh what's the weather like",
            "okay so what's the plan for today",
            "hey, how are you",
        ):
            result = SmartRouter().route(text)
            assert result["route"] == RouterDecision.SUPERVISOR, text
            assert result["pattern"] is None, text

    def test_date_time_route_ignores_unrelated_phrases(self):
        # "what time ..." only means the clock when the question is about now.
        for text in (
            "what time does the meeting start",
            "what time are we meeting",
            "what day is the party",
            "what's the date of the release",
            "what is the timezone in Tokyo",
            "what is the time complexity of quicksort",
            "tell me the time complexity of quicksort",
            "tell me about the history of timekeeping",
            "tell me the time difference between the two options",
            "I don't have time for this",
        ):
            result = SmartRouter().route(text)
            assert result["route"] == RouterDecision.SUPERVISOR, text
            assert result["pattern"] is None, text
