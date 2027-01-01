"""Unit tests for obsidian-backed research thread memory."""

from __future__ import annotations

from src.l7_memory.research_threads import ResearchThreadStore


def test_threads_persist_and_resume_by_topic(tmp_path):
    note = tmp_path / "Research Threads.md"
    store = ResearchThreadStore(note_path=note)
    store.upsert(
        key="netflix_prime",
        topic="netflix prime video",
        query="compare netflix and prime video",
        answer="Which aspect would you like to explore?",
        sources=[],
    )
    assert note.exists()

    reloaded = ResearchThreadStore(note_path=note)
    assert reloaded.latest() is not None
    assert reloaded.find("back to the netflix comparison", explicit=True) is not None
    assert reloaded.find("regional variations", explicit=True) is None


def test_acknowledgements_do_not_match_a_thread(tmp_path):
    # "Yeah sure" once scored 1.0 against a garbled thread and re-ran its query.
    store = ResearchThreadStore(note_path=tmp_path / "Research Threads.md")
    store.upsert(
        key="beetle",
        topic="Yeah uh beetle beetle deficiency Uh",
        query="Yeah can you research about uh beetle beetle deficiency Uh,",
        answer="Would you like other sources?",
        sources=[],
    )
    assert store.find("yeah sure") is None
    assert store.find("really? okay then") is None


def test_unrelated_chat_does_not_match_a_thread(tmp_path):
    store = ResearchThreadStore(note_path=tmp_path / "Research Threads.md")
    store.upsert(
        key="kaju_rasmalai",
        topic="kaju katli rasmalai",
        query="compare kaju katli and rasmalai",
        answer="Would you like more detail?",
        sources=[],
    )
    assert store.find("can you share a beautiful thought") is None
    assert store.find("kaju katli comparison") is not None


def test_weak_overlap_no_longer_resumes_a_thread(tmp_path):
    store = ResearchThreadStore(note_path=tmp_path / "Research Threads.md")
    store.upsert(
        key="netflix_prime",
        topic="netflix prime video",
        query="compare netflix and prime video",
        answer="Which aspect would you like to explore?",
        sources=[],
    )
    # 2 shared tokens out of 5 scored 0.4: enough at the old 0.3 threshold,
    # below the new 0.5 one — a passing mention is not a thread reference.
    assert store.find("netflix video quality settings review") is None
    assert store.find("back to the netflix comparison", explicit=True) is not None
