"""Unit tests for the unified sentence splitter (src/shared/text_utils.py).

One splitter core, two adapters:
- ``split_complete_sentences`` — streaming contract (last chunk is always remainder)
- ``split_speech_sentences``   — full-reply contract (trailing partial excluded)

Must NOT split at abbreviations (Dr., etc.), decimals (3.14), or list
numbers (1.). Must NOT treat ``;`` / ``:`` as sentence boundaries.
"""

from __future__ import annotations

from src.shared.text_utils import (
    split_chunks,
    split_complete_sentences,
    split_first_clause,
    split_speech_sentences,
)


class TestSplitChunks:
    def test_prefix_preserving(self):
        text = "Hello world. How are you? Fine!"
        chunks = split_chunks(text)
        assert "".join(chunks) == text

    def test_boundary_chars_end_chunks(self):
        assert split_chunks("Hello. Bye!") == ["Hello.", " Bye!"]

    def test_newline_kept_in_chunk(self):
        assert split_chunks("Line one\nLine two") == ["Line one\n", "Line two"]

    def test_abbreviation_not_split(self):
        chunks = split_chunks("Dr. Smith arrived.")
        assert chunks == ["Dr. Smith arrived."]

    def test_decimal_not_split(self):
        assert split_chunks("Pi is 3.14 roughly.") == ["Pi is 3.14 roughly."]

    def test_list_number_not_split(self):
        chunks = split_chunks("1. First item\n2. Second")
        assert chunks == ["1. First item\n", "2. Second"]

    def test_url_and_filename_not_split(self):
        text = "Open https://example.com/watch?v=a now. Edit pyproject.toml. Done"
        assert split_chunks(text) == [
            "Open https://example.com/watch?v=a now.",
            " Edit pyproject.toml.",
            " Done",
        ]

    def test_ellipsis_kept(self):
        assert split_chunks("Wait... now") == ["Wait...", " now"]


class TestSplitCompleteSentences:
    """Streaming contract: done never contains the trailing partial."""

    def test_single_incomplete_stays_in_rest(self):
        done, rest = split_complete_sentences("Hello")
        assert done == []
        assert rest == "Hello"

    def test_complete_split(self):
        done, rest = split_complete_sentences("Hello. How are you?")
        assert done == ["Hello."]
        assert rest == "How are you?"

    def test_multiple_complete_sentences(self):
        done, rest = split_complete_sentences("One. Two! Three? still going")
        assert done == ["One.", "Two!", "Three?"]
        assert rest == "still going"

    def test_newline_boundary_kept(self):
        done, rest = split_complete_sentences("Line one\nLine two")
        assert done == ["Line one\n"]
        assert rest == "Line two"

    def test_no_boundary_returns_empty(self):
        done, rest = split_complete_sentences("no punctuation here")
        assert done == []
        assert rest == "no punctuation here"

    def test_abbreviation_not_split(self):
        done, rest = split_complete_sentences("Dr. Smith arrived. We waited.")
        assert done == ["Dr. Smith arrived."]
        assert rest == "We waited."

    def test_decimal_not_split(self):
        done, rest = split_complete_sentences("Pi is 3.14 roughly. Yes.")
        assert done == ["Pi is 3.14 roughly."]
        assert rest == "Yes."

    def test_semicolon_not_boundary(self):
        done, rest = split_complete_sentences("Pick apples; pears. Done.")
        assert done == ["Pick apples; pears."]
        assert rest == "Done."


class TestSplitSpeechSentences:
    """Full-reply contract: complete sentences, trailing partial excluded."""

    def test_all_complete_included(self):
        assert split_speech_sentences("Hello world. How are you? Fine!") == [
            "Hello world.",
            " How are you?",
            " Fine!",
        ]

    def test_trailing_partial_excluded(self):
        assert split_speech_sentences("Hello world. Still writing") == ["Hello world."]

    def test_no_boundary_returns_empty(self):
        assert split_speech_sentences("no punctuation here") == []

    def test_semicolon_not_boundary(self):
        assert split_speech_sentences("Hello; there. Bye.") == [
            "Hello; there.",
            " Bye.",
        ]

    def test_abbreviation_kept_whole(self):
        assert split_speech_sentences("Call Dr. Smith now.") == ["Call Dr. Smith now."]


def test_closing_quote_stays_with_its_sentence():
    assert split_chunks("It is called “chhaang.” Anything else?") == [
        "It is called “chhaang.”",
        " Anything else?",
    ]
    assert split_chunks("(See page two.) Then stop.") == ["(See page two.)", " Then stop."]


def test_sentence_ending_in_a_number_splits_but_numbers_do_not():
    assert split_chunks("It opened in 1999. Then it closed.") == [
        "It opened in 1999.",
        " Then it closed.",
    ]
    assert split_chunks("Pi is 3.14 or so.") == ["Pi is 3.14 or so."]


def test_first_clause_is_cut_once_and_only_when_both_parts_are_long_enough():
    text = "Shimla is famous for its hearty fare, think momos, corn, and sweet milk."
    assert split_first_clause(text, 15) == [
        "Shimla is famous for its hearty fare,",
        "think momos, corn, and sweet milk.",
    ]
    assert split_first_clause("Well, that is a good question to ask.", 15) == [
        "Well, that is a good question to ask."
    ]
    assert split_first_clause("That costs about 1,000 rupees, sir.", 15) == [
        "That costs about 1,000 rupees, sir."
    ]
    assert split_first_clause(text, 0) == [text]
