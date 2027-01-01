from __future__ import annotations

import io

import pytest

from src.l5_orchestration import documents
from src.l5_orchestration.session import SessionState, session_scope


def test_reads_text_and_says_why_it_cannot():
    assert documents.read("a.md", b"# Rent\nDue Friday.").text == "# Rent\nDue Friday."
    for name, data, why in (
        ("a.bin", b"\0\1", "unknown_type"),
        ("a.pdf", b"not a pdf", "damaged"),
        ("a.txt", b"  ", "no_text"),
    ):
        with pytest.raises(documents.UnreadableDocument, match=why):
            documents.read(name, data)


def test_a_scanned_pdf_has_no_text():
    from pypdf import PdfWriter

    writer, out = PdfWriter(), io.BytesIO()
    writer.add_blank_page(width=100, height=100)
    writer.write(out)
    with pytest.raises(documents.UnreadableDocument, match="no_text"):
        documents.read("scan.pdf", out.getvalue())


def test_a_long_file_is_cut_to_the_parts_that_match():
    text = "Lease agreement. " + "filler words here. " * 3000 + "The deposit is ninety pounds."
    picked = documents.excerpt(documents.Document("l.txt", text), "how much is the deposit?")
    assert picked.startswith("Lease agreement") and "ninety pounds" in picked
    assert len(picked) < 13000


def test_the_file_is_never_in_a_system_message_and_goes_with_the_chat():
    from src.l3_llm.llm_processor import LLMProcessor
    from src.l5_orchestration.intent import _retrieve_context, chat_history

    with session_scope(SessionState()) as session:
        session.document = documents.Document("lease.txt", "The deposit is ninety pounds.")
        question = "what is the deposit?"
        messages = LLMProcessor()._messages(
            question, context=_retrieve_context(question), history=chat_history(question)
        )
        holding = [m["role"] for m in messages if "ninety pounds" in m["content"]]
        assert holding == ["user"] and messages[-1]["content"] == question
        session.restart()
        assert chat_history(question) == []


@pytest.mark.parametrize(
    ("text", "about_the_file"),
    [
        ("Summarise this", True),
        ("What does my contract say about pets?", True),
        ("Remember my contract ends in June", False),
        ("Open the page example.com", False),
        ("Can you write a Python script to read the file", False),
    ],
)
def test_only_questions_about_the_file_are_routed_to_it(text, about_the_file):
    from src.l5_orchestration.conductor import Conductor, ReasonCode

    with session_scope(SessionState()) as session:
        session.document = documents.Document("lease.txt", "x")
        decision = Conductor().decide(text)
        assert (decision.reason is ReasonCode.DOCUMENT) is about_the_file
