"""Unit tests: supervisor dispatch + orchestrator processor.

The LLM and ChromaDB paths are mocked so these tests run offline.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import cast

import pytest

from src.l3_llm.provider import OpenAICompatibleClient
from src.l5_orchestration.conductor import ModelRouter, RouteChoice
from src.l5_orchestration.intent import handle_memory_request
from src.l5_orchestration.processor import OrchestratorProcessor
from src.l5_orchestration.session import new_session, session_scope
from src.shared.data_structures import RouterDecision
from src.shared.utils import get_setting


def memory_access(state: dict[str, object]) -> dict[str, str]:
    """The old graph-node shape, so the memory cases read the same."""
    messages = cast("list[str]", state.get("messages") or [])
    return {"final_output": handle_memory_request(str(messages[-1]))}


def _fake_conductor(processor: OrchestratorProcessor, run: object) -> object:
    """Keep the real routing table, fake only the execution."""
    base = processor.conductor
    fake_type = type("FakeConductor", (type(base),), {"run": run})
    fake = fake_type()
    fake.research_threads = base.research_threads
    processor.conductor = fake
    return fake


class FakeThreadStore:
    def __init__(self) -> None:
        self.threads: list[dict[str, object]] = []

    def upsert(
        self,
        *,
        key: str,
        topic: str,
        query: str,
        answer: str,
        sources: list[object],
    ) -> None:
        self.threads = [t for t in self.threads if t["key"] != key]
        self.threads.insert(
            0,
            {
                "key": key,
                "topic": topic,
                "query": query,
                "answer": answer,
                "sources": sources,
            },
        )

    def latest(self) -> dict[str, object] | None:
        return dict(self.threads[0]) if self.threads else None

    def find(self, text: str, *, explicit: bool = False) -> dict[str, object] | None:
        return self.latest() if explicit else None


@pytest.fixture
def stub_memory_service(monkeypatch):
    """Route ``get_memory_service`` to a harmless stub (no vault writes)."""
    from src.l7_memory import memory_service

    class _StubMemoryService:
        def log_turn(self, *args, **kwargs):
            return None

        def refresh_canvases(self):
            return None

    monkeypatch.setattr(memory_service, "get_memory_service", lambda: _StubMemoryService())
    # Keep store tests hermetic: the real vault must not leak into them.
    from src.l7_memory.vault_memory import VaultMemory

    monkeypatch.setattr(VaultMemory, "has_fact", lambda self, fact, note=None: False)
    monkeypatch.setattr(VaultMemory, "resolve_note", lambda self, name: None)


class TestMemoryRequestDetection:
    def test_store_request(self):
        from src.l5_orchestration.intent import _is_store_request

        assert _is_store_request("My favorite color is blood, remember that")
        assert _is_store_request("Remember that I love jazz")
        assert _is_store_request("My mom's name is Rajani. So can you fit that in")

    def test_recall_request(self):
        from src.l5_orchestration.intent import _is_store_request

        assert not _is_store_request("Do you know my favorite color?")
        assert not _is_store_request("What's my favorite music?")

    def test_first_person_small_talk_is_not_memory(self):
        # Live: "I'm back from my walk." was badged memory_access because of the
        # broad "i'm" store marker.
        from src.l5_orchestration.intent import is_memory_request

        assert not is_memory_request("I'm back from my walk.")
        assert not is_memory_request("I'm just testing you.")
        # An explicit request still routes, even with the same phrasing.
        assert is_memory_request("Remember that I'm back on Friday.")

    def test_memory_request_prefilter(self):
        from src.l5_orchestration.intent import is_memory_request

        assert is_memory_request("Remember that I love jazz")
        assert is_memory_request("What is my mom's name?")
        assert is_memory_request("Do you remember my favorite color?")
        assert not is_memory_request("What's the weather like today?")

    @pytest.mark.parametrize(
        "text",
        [
            "What are my travel plans?",
            "When is my sister's birthday?",
            "When does my passport expire?",
            "Where is my passport?",
            "Which of my notes mention the passport?",
            "Which airline did I say I was flying?",
        ],
    )
    def test_recall_phrasings_route_to_memory(self, text):
        from src.l5_orchestration.intent import (
            _is_store_request,
            is_memory_request,
        )

        assert is_memory_request(text)
        assert not _is_store_request(text)

    @pytest.mark.parametrize(
        "text",
        [
            "What's the weather like today?",
            "Which film won the Oscar this year?",
            "Turn up the volume.",
        ],
    )
    def test_non_memory_phrasings_stay_out_of_memory(self, text):
        from src.l5_orchestration.intent import is_memory_request

        assert not is_memory_request(text)


class TestMemoryAccessNode:
    def test_store_path_writes_fact_to_vault(self, monkeypatch, tmp_path, stub_memory_service):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        written: list[str] = []

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            written.append(fact)
            return Path(tmp_path) / "out.md"

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(VaultMemory, "related_notes", lambda self, q, top_k=4: [])
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "STORE"
                if "Classify the user's request" in text
                else (
                    "FACT: The user's mom's name is Rajani. | NOTE: NONE"
                    if "Extract exactly two things" in text
                    else "Got it."
                )
            ),
        )

        out = memory_access({"messages": ["My mom's name is Rajani. So can you fit that in"]})
        assert written == ["My mom's name is Rajani."]
        # The confirmation is deterministic: it cannot deny a write that happened.
        assert "saved that to 'out'" in out["final_output"]

    def test_store_path_rewrites_second_person_facts(
        self, monkeypatch, tmp_path, stub_memory_service
    ):
        # Live: extraction wrote "Your passport expires in June 2027." instead
        # of the first-person fact the user said.
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        written: list[str] = []

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            written.append(fact)
            return Path(tmp_path) / "out.md"

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(VaultMemory, "related_notes", lambda self, q, top_k=4: [])
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "STORE"
                if "Classify the user's request" in text
                else (
                    "FACT: Your passport expires in June 2027. | NOTE: NONE"
                    if "Extract exactly two things" in text
                    else "Got it."
                )
            ),
        )

        memory_access({"messages": ["Also remember that my passport expires in June 2027"]})

        assert written == ["My passport expires in June 2027."]

    def test_store_path_respects_named_note(self, monkeypatch, tmp_path, stub_memory_service):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        written: list[tuple[str, str | None]] = []

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            written.append((fact, note))
            return Path(tmp_path) / "out.md"

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(VaultMemory, "related_notes", lambda self, q, top_k=4: [])
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "STORE"
                if "Classify the user's request" in text
                else (
                    "FACT: My favorite color is blue. | NOTE: Family"
                    if "Extract exactly two things" in text
                    else "Got it."
                )
            ),
        )

        out = memory_access(
            {"messages": ["Remember my favorite color is blue, put it in the Family note"]}
        )
        assert written == [("My favorite color is blue.", "Family")]
        assert "saved that to" in out["final_output"]

    def test_store_path_keyword_fallback_when_llm_offline(
        self, monkeypatch, tmp_path, stub_memory_service
    ):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        written: list[tuple[str, str | None]] = []

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            written.append((fact, note))
            return Path(tmp_path) / "out.md"

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(VaultMemory, "related_notes", lambda self, q, top_k=4: [])
        monkeypatch.setattr(LLMProcessor, "generate", lambda self, text, context=None: "Got it.")

        out = memory_access({"messages": ["Remember that I love jazz"]})
        assert written == [("Remember that I love jazz", None)]
        assert "saved that to" in out["final_output"]

    def test_store_confirmation_does_not_link_the_own_note(
        self, monkeypatch, tmp_path, stub_memory_service
    ):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            return Path(tmp_path) / "Casper Memory.md"

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(
            VaultMemory,
            "related_notes",
            lambda self, q, top_k=4: ["Casper Memory.md", "Family note.md"],
        )
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "STORE"
                if "Classify the user's request" in text
                else "FACT: My favourite colour is teal. | NOTE: NONE"
            ),
        )

        out = memory_access({"messages": ["Remember my favourite colour is teal"]})
        assert "Family note" in out["final_output"]
        assert "connected to Casper Memory" not in out["final_output"]

    def test_store_path_reports_a_failed_write(self, monkeypatch, stub_memory_service):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            raise OSError("vault unavailable")

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "STORE"
                if "Classify the user's request" in text
                else "FACT: The user's mom's name is Rajani. | NOTE: NONE"
            ),
        )

        out = memory_access({"messages": ["Remember that my mom's name is Rajani"]})
        assert "couldn't save" in out["final_output"]

    def test_recall_path_answers_from_context(self, monkeypatch):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.chroma_manager import ChromaManager
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(ChromaManager, "retrieve_chat", lambda self, q, top_k=3: [])
        monkeypatch.setattr(
            VaultMemory,
            "search_text",
            lambda self, q, top_k=3: ["The user's mom's name is Rajani."],
        )
        monkeypatch.setattr(VaultMemory, "fact_lines", lambda self, q, limit=4: [])
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "RECALL" if "Classify the user's request" in text else "Your mom's name is Rajani."
            ),
        )

        out = memory_access({"messages": ["Do you know my mom's name?"]})
        assert "Your mom's name is Rajani." in out["final_output"]

    def test_recall_refuses_when_context_has_no_evidence(self, monkeypatch):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.chroma_manager import ChromaManager
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(ChromaManager, "retrieve_chat", lambda self, q, top_k=3: [])
        monkeypatch.setattr(
            VaultMemory,
            "search_text",
            lambda self, q, top_k=3: ["The user's mom's name is Rajani."],
        )
        monkeypatch.setattr(VaultMemory, "fact_lines", lambda self, q, limit=4: [])
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "RECALL" if "Classify the user's request" in text else "should not be called"
            ),
        )

        out = memory_access({"messages": ["Do you know my favorite color?"]})
        assert "don't have anything stored" in out["final_output"]

    def test_recall_finds_a_literally_stored_fact(self, monkeypatch):
        # Live bug: "remember my favourite tea is darjeeling" then "what tea do
        # I like?" refused, because the semantic gate scored the short query as
        # unrelated. The literal line must be enough.
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.chroma_manager import ChromaManager
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(ChromaManager, "retrieve_chat", lambda self, q, top_k=3: [])
        monkeypatch.setattr(VaultMemory, "search_text", lambda self, q, top_k=3: [])
        monkeypatch.setattr(
            VaultMemory,
            "fact_lines",
            lambda self, q, limit=4: ["Casper Memory: My favourite tea is darjeeling."],
        )
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "RECALL"
                if "Classify the user's request" in text
                else "Your favourite tea is darjeeling."
            ),
        )

        out = memory_access({"messages": ["What tea do I like?"]})
        assert "darjeeling" in out["final_output"]

    @pytest.mark.parametrize(
        ("reply", "spoken"),
        [
            ("My favourite tea is darjeeling.", "Your favourite tea is darjeeling."),
            ("[calm] My favourite tea is darjeeling.", "[calm] Your favourite tea is darjeeling."),
            ("It is darjeeling, sir: my pick too.", "It is darjeeling, sir: my pick too."),
        ],
    )
    def test_recall_speaks_to_the_user_not_as_the_user(self, monkeypatch, reply, spoken):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(VaultMemory, "search_text", lambda self, q, top_k=3: [])
        monkeypatch.setattr(
            VaultMemory,
            "fact_lines",
            lambda self, q, limit=4: ["Casper Memory: My favourite tea is darjeeling."],
        )
        monkeypatch.setattr(LLMProcessor, "generate", lambda self, text, context=None: reply)

        out = memory_access({"messages": ["What is my favourite tea?"]})

        assert out["final_output"] == spoken

    def test_recall_of_what_was_remembered_uses_recent_facts(self, monkeypatch):
        # Live: "what did I ask you to remember?" found no evidence because the
        # question shares no words with the stored facts.
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.chroma_manager import ChromaManager
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(ChromaManager, "retrieve_chat", lambda self, q, top_k=3: [])
        monkeypatch.setattr(VaultMemory, "search_text", lambda self, q, top_k=3: [])
        monkeypatch.setattr(VaultMemory, "fact_lines", lambda self, q, limit=4: [])
        monkeypatch.setattr(
            VaultMemory,
            "recent_facts",
            lambda self, limit=5: ["Casper Memory: My sister's birthday is on 5 March."],
        )
        prompts: list[str] = []

        def fake_generate(self, text, context=None):
            prompts.append(text)
            if "Classify the user's request" in text:
                return "RECALL"
            return "You asked me to remember your sister's birthday."

        monkeypatch.setattr(LLMProcessor, "generate", fake_generate)

        out = memory_access({"messages": ["What did I ask you to remember?"]})

        assert "sister's birthday" in out["final_output"]
        # The reply is the deterministic fact list: joined on "; ", one
        # terminal full stop.
        assert "Your sister's birthday is on 5 March" in out["final_output"]
        # No recall prompt was built: the list is deterministic.
        assert prompts == []

    def test_fact_list_names_every_stored_fact(self, monkeypatch):
        # Live run 5: "what did I ask you to remember?" named two of five facts
        # and "what have you saved about me?" named one of four.
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.chroma_manager import ChromaManager
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(ChromaManager, "retrieve_chat", lambda self, q, top_k=3: [])
        monkeypatch.setattr(VaultMemory, "search_text", lambda self, q, top_k=3: [])
        monkeypatch.setattr(VaultMemory, "fact_lines", lambda self, q, limit=4: [])
        monkeypatch.setattr(
            VaultMemory,
            "recent_facts",
            lambda self, limit=10: [
                "Casper Memory: My mom's name is Rajani",
                "Casper Memory: My favorite genre of music is jazz",
                "Casper Memory: My name is Rishi",
            ],
        )

        def fake_generate(self, text, context=None):
            if "Classify the user's request" in text:
                return "RECALL"
            return "You asked me to remember that your name is Rishi."

        monkeypatch.setattr(LLMProcessor, "generate", fake_generate)

        out = memory_access({"messages": ["What did I ask you to remember?"]})
        reply = out["final_output"]

        assert "Rajani" in reply and "jazz" in reply and "Rishi" in reply
        assert "3 things" in reply
        # The list must read as the user's details, not Casper's own.
        assert "your mom's name is rajani" in reply.lower()

    def test_general_memory_question_without_facts_still_refuses(self, monkeypatch):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.chroma_manager import ChromaManager
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(ChromaManager, "retrieve_chat", lambda self, q, top_k=3: [])
        monkeypatch.setattr(VaultMemory, "search_text", lambda self, q, top_k=3: [])
        monkeypatch.setattr(VaultMemory, "fact_lines", lambda self, q, limit=4: [])
        monkeypatch.setattr(VaultMemory, "recent_facts", lambda self, limit=5: [])
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "RECALL" if "Classify the user's request" in text else "should not run"
            ),
        )

        out = memory_access({"messages": ["What did I ask you to remember?"]})
        assert "don't have anything stored" in out["final_output"]

    def test_recall_evidence_gate_unit(self):
        from src.l5_orchestration.intent import _recall_has_evidence

        assert _recall_has_evidence("what's my mom's name?", ["My mom's name is Rajani."])
        assert not _recall_has_evidence("what's my favorite color?", ["My mom's name is Rajani."])

    def test_recall_answer_must_carry_a_stored_fact(self):
        # Live: the vault said jazz, the model answered "classical music ... and
        # Japan next year". The answer must reuse a fact word from the note.
        from src.l5_orchestration.intent import _answer_is_grounded

        docs = ["Casper Memory: My favorite genre of music is jazz"]
        assert _answer_is_grounded("what music do I like?", "You like jazz, sir.", docs)
        # An honest refusal asserts nothing, so it is not a fabrication.
        assert _answer_is_grounded(
            "what music do I like?",
            "[neutral] I don't have anything stored about that yet.",
            docs,
        )
        assert not _answer_is_grounded(
            "what music do I like?", "I've stored your passport number.", docs
        )
        assert not _answer_is_grounded(
            "what music do I like?",
            "You like classical music, and a trip to Japan next year.",
            docs,
        )

    def test_recall_refuses_an_answer_the_vault_does_not_support(self, monkeypatch):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.chroma_manager import ChromaManager
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(ChromaManager, "retrieve_chat", lambda self, q, top_k=3: [])
        monkeypatch.setattr(
            VaultMemory,
            "search_text",
            lambda self, q, top_k=3: ["# Casper Memory\n\n- My favorite genre of music is jazz"],
        )
        monkeypatch.setattr(VaultMemory, "fact_lines", lambda self, q, limit=4: [])
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "RECALL"
                if "Classify the user's request" in text
                else "You like classical music, and a trip to Japan next year."
            ),
        )

        out = memory_access({"messages": ["Do you know my favorite music?"]})
        assert "classical" not in out["final_output"]
        assert "don't have anything stored" in out["final_output"]

    def test_recall_ignores_poisoned_chat_history(self, monkeypatch):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.chroma_manager import ChromaManager
        from src.l7_memory.vault_memory import VaultMemory

        retrieval_calls = {"chat": 0, "vault": 0}

        def fake_retrieve_chat(self, q, top_k=3):
            retrieval_calls["chat"] += 1
            return [
                "User: what's my favorite music?\nCasper: Your favorite music is Indian songs with a lo-fi vibe."
            ]

        def fake_search_text(self, q, top_k=3):
            retrieval_calls["vault"] += 1
            return ["# Casper Memory\n\n- My favorite genre of music is jazz"]

        monkeypatch.setattr(ChromaManager, "retrieve_chat", fake_retrieve_chat)
        monkeypatch.setattr(VaultMemory, "search_text", fake_search_text)
        monkeypatch.setattr(VaultMemory, "fact_lines", lambda self, q, limit=4: [])
        prompt_calls = {}

        def fake_generate(self, text, context=None):
            prompt_calls["text"] = text
            return "Your favorite music is jazz."

        monkeypatch.setattr(LLMProcessor, "generate", fake_generate)

        out = memory_access({"messages": ["Do you know my favorite music?"]})
        assert "jazz" in out["final_output"]
        assert "lo-fi" not in out["final_output"]
        assert "source of truth" in prompt_calls["text"]
        assert "never quote the stored bullet" in prompt_calls["text"].lower()
        assert "last one is the newest" in prompt_calls["text"]
        assert "Indian songs" not in prompt_calls["text"]


class TestMemoryWritePolicy:
    """Extract → reconcile with what is stored → add / update / no-op."""

    def test_unrequested_new_note_is_ignored(self, monkeypatch, tmp_path, stub_memory_service):
        # Live: "Also remember ..." was stored in a new dated note the user
        # never asked for, just because the extraction model proposed NEW.
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        written: list[str | None] = []

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            written.append(note)
            return Path(tmp_path) / "Casper Memory.md"

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(VaultMemory, "related_notes", lambda self, q, top_k=4: [])
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "STORE"
                if "Classify the user's request" in text
                else "FACT: My passport expires in June 2027. | NOTE: NEW"
            ),
        )

        memory_access({"messages": ["Also remember that my passport expires in June 2027"]})

        assert written == [None]

    def test_new_note_is_honoured_when_the_user_asks(
        self, monkeypatch, tmp_path, stub_memory_service
    ):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        written: list[str | None] = []

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            written.append(note)
            return Path(tmp_path) / "Casper Memory - 2026-11-30.md"

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(VaultMemory, "related_notes", lambda self, q, top_k=4: [])
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "STORE"
                if "Classify the user's request" in text
                else "FACT: My passport expires in June 2027. | NOTE: NEW"
            ),
        )

        memory_access(
            {"messages": ["Start a new note and remember that my passport expires in June 2027"]}
        )

        assert written == ["__new__"]

    def test_a_named_note_resolves_to_the_existing_note(
        self, monkeypatch, tmp_path, stub_memory_service
    ):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        written: list[str | None] = []

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            written.append(note)
            return Path(tmp_path) / f"{note}.md"

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(VaultMemory, "related_notes", lambda self, q, top_k=4: [])
        monkeypatch.setattr(VaultMemory, "resolve_note", lambda self, name: "Family note")
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "STORE"
                if "Classify the user's request" in text
                else "FACT: My sister's birthday is on 5 March. | NOTE: the Family note"
            ),
        )

        out = memory_access(
            {"messages": ["Put this in the Family note: my sister's birthday is 5 March"]}
        )

        assert written == ["Family note"]
        assert "Family note" in out["final_output"]

    def test_correction_updates_the_superseded_fact(
        self, monkeypatch, tmp_path, stub_memory_service
    ):
        # Live: "Actually, correct that: my sister's birthday is on 5 March"
        # answered "now 5 March" while the vault still said 3 March.
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l5_orchestration import intent as fsm_nodes
        from src.l7_memory.vault_memory import VaultMemory

        written: list[tuple[str, str | None, str | None]] = []

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            written.append((fact, note, replace))
            return Path(tmp_path) / "Casper Memory.md"

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(VaultMemory, "related_notes", lambda self, q, top_k=4: [])
        monkeypatch.setattr(
            fsm_nodes,
            "_reconcile_fact",
            lambda vault, fact: ("Casper Memory", "My sister's birthday is on 3 March."),
        )
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "OTHER"
                if "Classify the user's request" in text
                else "FACT: My sister's birthday is on 5 March."
            ),
        )

        out = memory_access(
            {"messages": ["Actually, correct that: my sister's birthday is on 5 March"]}
        )

        assert written == [
            (
                "My sister's birthday is on 5 March.",
                "Casper Memory",
                "My sister's birthday is on 3 March.",
            )
        ]
        assert out["final_output"] == "Updated that in 'Casper Memory'."

    def test_correction_without_a_matching_fact_still_stores_it(
        self, monkeypatch, tmp_path, stub_memory_service
    ):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l5_orchestration import intent as fsm_nodes
        from src.l7_memory.vault_memory import VaultMemory

        written: list[tuple[str, str | None]] = []

        def _write(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
            written.append((fact, note))
            return Path(tmp_path) / "Casper Memory.md"

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(VaultMemory, "related_notes", lambda self, q, top_k=4: [])
        monkeypatch.setattr(fsm_nodes, "_reconcile_fact", lambda vault, fact: None)
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "OTHER"
                if "Classify the user's request" in text
                else "FACT: My sister's birthday is on 5 March."
            ),
        )

        out = memory_access({"messages": ["I meant my sister's birthday, it's on 5 March"]})

        assert written == [("My sister's birthday is on 5 March.", None)]
        assert "saved that to" in out["final_output"]

    def test_an_exact_repeat_is_reported_not_stored(
        self, monkeypatch, tmp_path, stub_memory_service
    ):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        def _write(self, *args, **kwargs) -> Path:
            raise AssertionError("a duplicate must not be written")

        monkeypatch.setattr(VaultMemory, "write_fact", _write)
        monkeypatch.setattr(VaultMemory, "has_fact", lambda self, fact, note=None: True)
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                "STORE" if "Classify the user's request" in text else "FACT: My name is Rishi."
            ),
        )

        out = memory_access({"messages": ["Remember that my name is Rishi"]})

        assert out["final_output"] == "That's already saved in 'Casper Memory'."

    def test_a_memory_question_is_never_stored(self, monkeypatch, stub_memory_service):
        # Live: "What did I ask you to remember?" was classified STORE and wrote
        # the question itself into the vault.
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(
            VaultMemory,
            "write_fact",
            lambda *args, **kwargs: pytest.fail("a question must not be stored"),
        )
        monkeypatch.setattr(VaultMemory, "named_notes", lambda self, text, limit=2: [])
        monkeypatch.setattr(VaultMemory, "search_text", lambda self, q, top_k=None: [])
        monkeypatch.setattr(VaultMemory, "fact_lines", lambda self, q, limit=4: [])
        monkeypatch.setattr(
            VaultMemory,
            "recent_facts",
            lambda self, limit=5: ["Casper Memory: My name is Rishi"],
        )
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: "You asked me to remember that your name is Rishi.",
        )

        out = memory_access({"messages": ["What did I ask you to remember?"]})

        assert "Rishi" in out["final_output"]

    def test_an_explicit_store_skips_the_classification_call(
        self, monkeypatch, tmp_path, stub_memory_service
    ):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(
            VaultMemory,
            "write_fact",
            lambda self, fact, note=None, replace=None: Path(tmp_path) / "out.md",
        )
        monkeypatch.setattr(VaultMemory, "related_notes", lambda self, q, top_k=4: [])
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: (
                pytest.fail("an unambiguous store should not need a classification call")
                if "Classify the user's request" in text
                else "FACT: My name is Rishi. | NOTE: NONE"
            ),
        )

        out = memory_access({"messages": ["Remember that my name is Rishi"]})

        assert "saved that to" in out["final_output"]

    def test_not_phrasing_is_only_a_correction_for_a_stored_fact(self, monkeypatch):
        from src.l5_orchestration import intent as fsm_nodes
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(VaultMemory, "fact_bullets", lambda self, limit=15: [])
        assert not fsm_nodes._is_correction_request("No, I don't want that, not the blue one")

        monkeypatch.setattr(
            VaultMemory,
            "fact_bullets",
            lambda self, limit=15: [("Casper Memory", "My sister's birthday is on 3 March.")],
        )
        assert fsm_nodes._is_correction_request("My sister's birthday is on 5 March, not 3 March.")

    def test_correction_phrasing_routes_to_memory(self):
        from src.l5_orchestration.intent import is_memory_request

        assert is_memory_request("Actually, correct that: my sister's birthday is on 5 March")
        assert is_memory_request("Change that to 5 March")
        # A recall question still routes to memory, but as a recall.
        assert is_memory_request("What is my sister's birthday?")
        from src.l5_orchestration.intent import _is_correction_request

        assert not _is_correction_request("What is my sister's birthday?")

    def test_a_clarification_is_answered_not_stored(self, monkeypatch, stub_memory_service):
        # Live: "I meant Deloitte" matched the correction cue and the sentence
        # itself was written to the vault as a remembered fact.
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(
            VaultMemory,
            "write_fact",
            lambda *args, **kwargs: pytest.fail("a clarification must not be stored"),
        )

        histories: list[object] = []

        def _generate(self, text, context=None, history=None):
            if "Extract exactly two things" in text:
                return "FACT: NONE | NOTE: NONE"
            histories.append(history)
            return "Deloitte is a professional services firm."

        monkeypatch.setattr(LLMProcessor, "generate", _generate)

        session = new_session()
        session.conversation.append("Tell me about KPMG", "KPMG is an audit firm.")
        with session_scope(session):
            out = memory_access({"messages": ["I meant Deloitte"]})

        assert out["final_output"] == "Deloitte is a professional services firm."
        # Without the earlier turns the model cannot know what was corrected.
        assert histories == [
            [
                {"role": "user", "content": "Tell me about KPMG"},
                {"role": "assistant", "content": "KPMG is an audit firm."},
            ]
        ]

    def test_an_extraction_that_repeats_the_utterance_is_refused(
        self, monkeypatch, stub_memory_service
    ):
        # The model may hand the utterance back instead of a fact; the guard
        # has to reject it rather than store a clarification.
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(
            VaultMemory,
            "write_fact",
            lambda *args, **kwargs: pytest.fail("no fact, no write"),
        )

        def _generate(self, text, context=None, history=None):
            if "Extract exactly two things" in text:
                return "FACT: I meant Deloitte. | NOTE: NONE"
            return "Deloitte is a professional services firm."

        monkeypatch.setattr(LLMProcessor, "generate", _generate)

        out = memory_access({"messages": ["I meant Deloitte"]})

        assert out["final_output"] == "Deloitte is a professional services firm."

    def test_talking_about_caspers_saving_is_not_a_store(self):
        from src.l5_orchestration.intent import _is_store_request, is_memory_request

        for text in (
            "Uh you were supposed to save that to Casper memory",
            "You are not supposed to save anything I told you for memory",
        ):
            assert not is_memory_request(text)
            assert not _is_store_request(text)
        assert is_memory_request("Remember that I like jazz")

    def test_fact_validation_rejects_remarks(self):
        from src.l5_orchestration.intent import _looks_like_fact

        assert _looks_like_fact("My locker code is 4417.")
        assert _looks_like_fact("My name is Rishi")
        assert not _looks_like_fact("I meant Deloitte.")
        assert not _looks_like_fact("What I meant was,")
        assert not _looks_like_fact("You were supposed to save that")
        assert not _looks_like_fact("What is my name?")


class TestForgetAndVaultNotes:
    """Forgetting a fact, and reading a note that lives in the vault."""

    def test_forget_detection_needs_an_explicit_cue(self):
        from src.l5_orchestration.intent import _is_forget_request

        assert _is_forget_request("Forget my passport expiry.")
        assert _is_forget_request("Stop remembering my passport")
        assert _is_forget_request("Delete that from your memory")
        assert _is_forget_request("Can you forget my passport expiry?")
        # A shrug is not a deletion, and a shell command is not memory.
        assert not _is_forget_request("Never mind, forget it.")
        assert not _is_forget_request("Forget about it")
        assert not _is_forget_request("Delete that file")

    def test_forget_routes_to_memory(self):
        from src.l5_orchestration.intent import is_memory_request

        assert is_memory_request("Forget my passport expiry")
        assert not is_memory_request("Delete that file")

    def test_forget_removes_the_matching_fact(self, monkeypatch):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        removed: list[tuple[str, str]] = []
        monkeypatch.setattr(
            VaultMemory,
            "fact_bullets",
            lambda self, limit=15: [
                ("Casper Memory", "My name is Rishi."),
                ("Casper Memory", "My passport expires in June 2027."),
            ],
        )

        def _remove(self, note, fact):
            removed.append((note, fact))
            return True

        monkeypatch.setattr(VaultMemory, "remove_fact", _remove)
        monkeypatch.setattr(
            LLMProcessor,
            "generate",
            lambda self, text, context=None: pytest.fail(
                "a unique lexical match should not need the model"
            ),
        )

        out = memory_access({"messages": ["Forget my passport expiry"]})

        assert removed == [("Casper Memory", "My passport expires in June 2027.")]
        assert "removed that from 'Casper Memory'" in out["final_output"]

    def test_ambiguous_forget_asks_the_model_and_can_decline(self, monkeypatch):
        from src.l3_llm.llm_processor import LLMProcessor
        from src.l7_memory.vault_memory import VaultMemory

        removed: list[tuple[str, str]] = []
        monkeypatch.setattr(
            VaultMemory,
            "fact_bullets",
            lambda self, limit=15: [
                ("Casper Memory", "My passport expires in June 2027."),
                ("Casper Memory", "My passport number is in the safe."),
            ],
        )

        def _remove(self, note, fact):
            removed.append((note, fact))
            return True

        monkeypatch.setattr(VaultMemory, "remove_fact", _remove)
        replies = {"value": "NONE"}
        monkeypatch.setattr(
            LLMProcessor, "generate", lambda self, text, context=None: replies["value"]
        )

        out = memory_access({"messages": ["Forget the passport thing"]})
        assert removed == []
        assert "nothing was removed" in out["final_output"]

        replies["value"] = "FORGET: 2"
        out = memory_access({"messages": ["Forget the passport thing"]})
        assert removed == [("Casper Memory", "My passport number is in the safe.")]

    def test_forget_everything_is_not_guessed(self, monkeypatch):
        from src.l7_memory.vault_memory import VaultMemory

        removed: list[tuple[str, str]] = []
        monkeypatch.setattr(
            VaultMemory,
            "fact_bullets",
            lambda self, limit=15: [("Casper Memory", "My name is Rishi.")],
        )

        def _remove(self, note, fact):
            removed.append((note, fact))
            return True

        monkeypatch.setattr(VaultMemory, "remove_fact", _remove)

        out = memory_access({"messages": ["Forget everything"]})

        assert removed == []
        assert "one stored fact at a time" in out["final_output"]

    def test_vault_note_question_is_not_an_apple_notes_request(self, monkeypatch):
        from pathlib import Path

        from src.l5_orchestration.intent import is_vault_note_request
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(VaultMemory, "list_notes", lambda self: [Path("/vault/Travel.md")])
        assert is_vault_note_request("What's in my travel note?")
        assert not is_vault_note_request("What's in my groceries note?")
        # Explicitly asking for Apple Notes keeps the Notes agent.
        assert not is_vault_note_request("What's in my travel note in Apple Notes?")


class TestKeywordFallback:
    def test_research_typo_maps_to_research(self):
        assert (
            ModelRouter.keyword_route(
                "can you do some reseach on benefits of brushing twice a day"
            ).route
            == "research"
        )

    def test_write_script_maps_to_coding(self):
        assert ModelRouter.keyword_route("write a script to sort files").route == "coding"

    def test_research_phrase_maps_to_research(self):
        assert ModelRouter.keyword_route("research latest AI papers").route == "research"

    def test_look_up_phrase_maps_to_research(self):
        # Live: "Can you look up the history of the bicycle?" went to chat
        # because the keyword fallback only knew the word "research".
        assert (
            ModelRouter.keyword_route("Can you look up the history of the bicycle?").route
            == "research"
        )
        assert ModelRouter.keyword_route("find out about Venice").route == "research"

    def test_greeting_falls_back_to_chat(self):
        assert ModelRouter.keyword_route("hello there").route == "chat"

    @pytest.mark.parametrize(
        ("text", "route"),
        [
            ("write me a poem about rain", "chat"),
            ("my codeword today is tangerine", "chat"),
            ("write a python script that prints primes", "coding"),
            ("write some code to sort files", "coding"),
            ("start researching solar panels", "research"),
        ],
    )
    def test_keywords_match_whole_words(self, text, route):
        assert ModelRouter.keyword_route(text).route == route

    def test_unknown_text_maps_to_chat(self):
        assert ModelRouter.keyword_route("").route == "chat"


def _force_dispatch(monkeypatch, enabled: bool) -> None:
    from src.l5_orchestration import conductor as module
    from src.shared import utils

    real = utils.get_setting

    def fake(section: str, key: str | None = None, default: object = None) -> object:
        if key == "llm_dispatch":
            return enabled
        if key is None:
            return real(section, default=default)
        return real(section, key, default=default)

    monkeypatch.setattr(module, "get_setting", fake)


class FakeRouteAgent:
    """A pydantic-ai stand-in: ``run_sync`` returns a typed route choice."""

    def __init__(self, choice: RouteChoice | Exception) -> None:
        self.choice = choice
        self.prompts: list[str] = []

    def run_sync(self, prompt: str) -> object:
        self.prompts.append(prompt)
        if isinstance(self.choice, Exception):
            raise self.choice
        return type("Result", (), {"output": self.choice})()


class TestModelDispatch:
    def test_model_choice_is_honoured(self, monkeypatch):
        _force_dispatch(monkeypatch, True)
        agent = FakeRouteAgent(RouteChoice(agent="coding", reason="asks for a script"))
        decision = ModelRouter(agent=agent).route("write a script to sort files")
        assert decision.route == "coding"
        assert decision.reason.value == "model"
        assert agent.prompts == ["write a script to sort files"]

    def test_model_failure_falls_back_to_keywords(self, monkeypatch):
        _force_dispatch(monkeypatch, True)
        decision = ModelRouter(agent=FakeRouteAgent(ConnectionError("provider down"))).route(
            "research AI trends"
        )
        assert decision.route == "research"
        assert decision.reason.value == "keyword_fallback"

    def test_dispatch_is_off_by_default(self, monkeypatch):
        # The keyword map is the default: routing must not cost an extra call.
        assert get_setting("routing", "llm_dispatch", default=False) is False
        decision = ModelRouter(agent=FakeRouteAgent(RouteChoice(agent="coding"))).route("hello")
        assert decision.reason.value == "keyword_fallback"


@pytest.fixture
def no_llm_supervisor(monkeypatch):
    """Supervisor that routes by keywords and never touches Ollama."""

    def fake_chat(*args, **kwargs):
        raise AssertionError("supervisor LLM should not be called")

    def fake_complete(*args, **kwargs):
        raise AssertionError("supervisor LLM should not be called")

    monkeypatch.setattr("ollama.chat", fake_chat)
    monkeypatch.setattr(OpenAICompatibleClient, "complete", fake_complete)


class TestOrchestratorProcessorRouting:
    @pytest.fixture(autouse=True)
    def _mock_memory(self, monkeypatch):
        """Never touch the real ChromaDB or SQLite from unit tests."""
        from src.l7_memory import chroma_manager, memory_service, sqlite_manager

        class _StubMemoryService:
            def log_turn(self, *args, **kwargs):
                return None

            def refresh_canvases(self):
                return None

        monkeypatch.setattr(memory_service, "get_memory_service", lambda: _StubMemoryService())
        monkeypatch.setattr(chroma_manager.ChromaManager, "store_chat", lambda *a, **k: None)
        monkeypatch.setattr(chroma_manager.ChromaManager, "store_fact", lambda *a, **k: None)
        monkeypatch.setattr(chroma_manager.ChromaManager, "retrieve_chat", lambda *a, **k: [])
        monkeypatch.setattr(sqlite_manager.SQLiteManager, "record_task", lambda *a, **k: 0)
        monkeypatch.setattr(sqlite_manager.SQLiteManager, "set_preference", lambda *a, **k: None)
        monkeypatch.setattr(sqlite_manager.SQLiteManager, "recent_tasks", lambda *a, **k: [])
        monkeypatch.setattr(sqlite_manager.SQLiteManager, "all_preferences", lambda *a, **k: [])

    async def _stream(self, text: str, *, speak: bool = True) -> str:
        return "".join(
            [token async for token in self.processor.stream(text, speak=speak)]
        )

    def _processor(self, monkeypatch, answer: str):
        from collections.abc import AsyncIterator

        class FakeChat:
            async def stream(
                self,
                text: str,
                context: str | None = None,
                turn_id: str | None = None,
                history: list[dict[str, str]] | None = None,
            ) -> AsyncIterator[str]:
                seen_history.append(history or [])
                yield answer

        seen_history: list[list[dict[str, str]]] = []
        self.seen_history = seen_history

        processor = OrchestratorProcessor(chat=FakeChat())  # type: ignore[arg-type]
        processor.research_threads = FakeThreadStore()  # type: ignore[assignment]
        _fake_conductor(
            processor,
            lambda self, text, selected_agent=None, research_alternate=False, research_refinement=None: {
                "final_output": f"ran:{selected_agent or text}"
            },
        )
        return processor

    def test_streamed_chat_keeps_the_space_between_sentences(self, monkeypatch, no_llm_supervisor):
        monkeypatch.setattr("src.l5_orchestration.processor._store_turn", lambda *a: None)
        self.processor = self._processor(monkeypatch, "Noted, sir. See example.com today. Bye.")
        assert asyncio.run(self._stream("Tell me something")) == (
            "Noted, sir. See example.com today. Bye."
        )

    def test_past_turns_reach_the_model_as_messages(self, monkeypatch, no_llm_supervisor):
        self.processor = self._processor(monkeypatch, "Noted.")
        with session_scope(new_session()):
            asyncio.run(self._stream("Tell me a joke"))
            asyncio.run(self._stream("Tell me another one"))
        assert self.seen_history == [
            [],
            [
                {"role": "user", "content": "Tell me a joke"},
                {"role": "assistant", "content": "Noted."},
            ],
        ]

    def test_interrupted_chat_stores_what_was_said_once(self, monkeypatch, no_llm_supervisor):
        stored: list[tuple[str, str]] = []
        monkeypatch.setattr(
            "src.l5_orchestration.processor._store_turn",
            lambda text, reply: stored.append((text, reply)),
        )
        processor = self._processor(monkeypatch, "One. Two. Three.")

        async def interrupt_after_two() -> None:
            stream = processor.stream("Tell me something")
            await stream.__anext__()
            await stream.__anext__()
            await stream.aclose()

        asyncio.run(interrupt_after_two())
        assert stored == [("Tell me something", "One. Two.")]

    def test_specialist_turns_are_stored_in_session_memory(self, monkeypatch, no_llm_supervisor):
        # Live regression: "what was the very first thing I asked?" skipped the
        # research/direct/memory turns because only chat replies were stored.
        stored: list[tuple[str, str]] = []
        monkeypatch.setattr(
            "src.l5_orchestration.processor._store_turn",
            lambda text, reply: stored.append((text, reply)),
        )
        self.processor = self._processor(monkeypatch, "chat reply")

        asyncio.run(self._stream("What time is it?"))
        asyncio.run(self._stream("When is my sister's birthday?"))
        asyncio.run(self._stream("Tell me something"))

        assert [text for text, _ in stored] == [
            "What time is it?",
            "When is my sister's birthday?",
            "Tell me something",
        ]
        assert all(reply for _, reply in stored)

    def test_chat_reply_claiming_a_save_is_replaced(self, monkeypatch, no_llm_supervisor):
        # Live: "You were supposed to save that." was answered with "I've saved
        # your favorite tea as oolong again" although nothing was written.
        from src.shared.utils import get_system_prompt

        stored: list[tuple[str, str]] = []
        monkeypatch.setattr(
            "src.l5_orchestration.processor._store_turn",
            lambda text, reply: stored.append((text, reply)),
        )
        self.processor = self._processor(
            monkeypatch, "[joy] I've saved your favorite tea as oolong again."
        )

        reply = asyncio.run(self._stream("You were supposed to save that."))

        assert get_system_prompt("system_messages", "chat_no_save_claim") in reply
        assert "I've saved" not in reply
        assert stored == [("You were supposed to save that.", reply)]

    def test_chat_guard_leaves_an_honest_reply_alone(self):
        from src.l5_orchestration.intent import guard_save_claims

        reply = "[calm] I don't have that saved, sir. Would you like me to remember it?"
        assert guard_save_claims(reply) == reply

    def test_long_research_answer_is_trimmed_for_voice(self, monkeypatch, no_llm_supervisor):
        # L4: a 700-950 char answer runs ~50 s of speech, too long to sit through.
        from src.l5_orchestration.session import current_session
        from src.shared.utils import get_setting, get_system_prompt

        answer = " ".join(
            f"Point {index} explains one more thing about strawberries." for index in range(20)
        )
        calls: list[str] = []

        def fake_run(
            self, text, selected_agent=None, research_alternate=False, research_refinement=None
        ):
            calls.append(text)
            return {"final_output": answer, "sources": []}

        self.processor = self._processor(monkeypatch, "chat reply")
        _fake_conductor(self.processor, fake_run)

        spoken = asyncio.run(self._stream("Research the health benefits of strawberries"))

        limit = int(get_setting("research", "max_spoken_chars"))
        cue = get_system_prompt("agents", "research", "more_detail_cue")
        assert spoken.endswith(cue)
        assert len(spoken) - len(cue) <= limit + 1
        assert current_session().research_full_answer == answer
        assert len(calls) == 1

        more = asyncio.run(self._stream("Tell me more"))

        assert more.startswith("Point")
        assert len(calls) == 1  # the remainder is already in hand
        assert cue in more  # still more after this chunk
        assert current_session().research_full_answer == answer

    def test_more_detail_after_the_whole_answer_does_not_improvise(
        self, monkeypatch, no_llm_supervisor
    ):
        # Live: a second "tell me more" with nothing left fell through to chat,
        # which invented further claims instead of saying the answer was done.
        from src.shared.utils import get_system_prompt

        answer = " ".join(
            f"Point {index} explains one more thing about strawberries." for index in range(20)
        )
        self.processor = self._processor(monkeypatch, "invented detail")
        _fake_conductor(
            self.processor,
            lambda self, text, selected_agent=None, research_alternate=False, research_refinement=None: {
                "final_output": answer,
                "sources": [],
            },
        )

        from src.l5_orchestration.session import current_session

        asyncio.run(self._stream("Research the health benefits of strawberries"))
        for _ in range(5):
            if current_session().research_full_answer is None:
                break
            asyncio.run(self._stream("Tell me more"))
        assert current_session().research_full_answer is None

        reply = asyncio.run(self._stream("Tell me more"))

        assert reply == get_system_prompt("agents", "research", "no_more_detail")
        assert "invented" not in reply

    def test_a_short_research_answer_is_said_in_full(self, monkeypatch, no_llm_supervisor):
        from src.l5_orchestration.session import current_session
        from src.shared.utils import get_system_prompt

        answer = "Strawberries are rich in vitamin C."
        self.processor = self._processor(monkeypatch, "chat reply")
        _fake_conductor(
            self.processor,
            lambda self, text, selected_agent=None, research_alternate=False, research_refinement=None: {
                "final_output": answer,
                "sources": [],
            },
        )

        spoken = asyncio.run(self._stream("Research the health benefits of strawberries"))

        assert spoken == answer
        assert get_system_prompt("agents", "research", "more_detail_cue") not in spoken
        assert current_session().research_full_answer is None

    def test_typed_research_turn_shows_the_whole_answer(self, monkeypatch, no_llm_supervisor):
        # Live audit 2026-12-11: a typed turn got the 320-char spoken slice, so
        # the deep report's display ended at its first heading.
        from src.l5_orchestration.session import current_session
        from src.shared.utils import get_setting, get_system_prompt

        answer = "# Green tea\n\n" + " ".join(
            f"Point {index} explains one more thing about tea." for index in range(20)
        )
        stored: list[tuple[str, str]] = []
        monkeypatch.setattr(
            "src.l5_orchestration.processor._store_turn",
            lambda text, reply: stored.append((text, reply)),
        )
        self.processor = self._processor(monkeypatch, "chat reply")
        _fake_conductor(
            self.processor,
            lambda self, text, selected_agent=None, research_alternate=False, research_refinement=None: {
                "final_output": answer,
                "sources": [],
            },
        )

        question = "Research the health benefits of tea"
        reply = asyncio.run(self._stream(question, speak=False))

        assert reply == answer
        assert get_system_prompt("agents", "research", "more_detail_cue") not in reply
        assert stored == [(question, answer)]
        assert current_session().research_full_answer is None
        assert len(reply) > int(get_setting("research", "max_spoken_chars"))

    def test_typed_tell_me_more_shows_the_whole_remainder(
        self, monkeypatch, no_llm_supervisor
    ):
        from src.l5_orchestration.session import current_session
        from src.shared.utils import get_setting, get_system_prompt

        answer = " ".join(
            f"Point {index} explains one more thing about tea." for index in range(20)
        )
        self.processor = self._processor(monkeypatch, "chat reply")
        _fake_conductor(
            self.processor,
            lambda self, text, selected_agent=None, research_alternate=False, research_refinement=None: {
                "final_output": answer,
                "sources": [],
            },
        )
        cue = get_system_prompt("agents", "research", "more_detail_cue")
        spoken = asyncio.run(self._stream("Research the health benefits of tea"))

        rest = asyncio.run(self._stream("Tell me more", speak=False))

        assert spoken.endswith(cue)
        assert answer.startswith(spoken.removesuffix(cue).strip())
        assert answer.endswith(rest)
        assert cue not in rest
        assert len(rest) > int(get_setting("research", "max_spoken_chars"))
        assert current_session().research_full_answer is None

    def test_interrupted_research_does_not_leave_a_running_job(self, monkeypatch):
        processor = self._processor(monkeypatch, "chat")
        closed: list[str | None] = []
        monkeypatch.setattr(processor, "_open_job", lambda *a, **k: None)
        monkeypatch.setattr(
            processor, "_close_job", lambda job, result, error=None: closed.append(error)
        )

        async def cancelled(*args, **kwargs):
            raise asyncio.CancelledError

        monkeypatch.setattr(processor, "_run_route", cancelled)
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(processor._run_research("tides"))
        assert closed == ["CancelledError: "]

    def test_failed_research_is_not_saved_as_a_thread(self, monkeypatch, no_llm_supervisor):
        # P0 from live run 5: a provider failure replaced the stored thread
        # answer with a wall of scraped snippets.
        self.processor = self._processor(monkeypatch, "chat reply")
        _fake_conductor(
            self.processor,
            lambda self, text, selected_agent=None, research_alternate=False, research_refinement=None: {
                "final_output": "research model unavailable",
                "sources": [],
                "research_failed": True,
            },
        )

        asyncio.run(self._stream("Can you research the health benefits of strawberries?"))

        assert self.processor.last_research_failed is True
        assert self.processor.research_threads.threads == []
        assert self.processor.last_sources == []

    def test_coding_artifact_survives_the_route_payload(self, monkeypatch):
        from src.l5_orchestration.conductor import Conductor
        from src.l6_agents.coding_agent.coding_agent import CodingAgent

        artifact = {
            "name": "script.py",
            "url": "/artifacts/script.py",
            "task": "write a script",
            "created_at": "2026-11-20T00:00:00+00:00",
            "success": True,
            "output_preview": "ok",
        }

        def fake_run(self, task):
            self.last_artifact = artifact
            return "Here's the script."

        monkeypatch.setattr(CodingAgent, "run", fake_run)
        result = Conductor().run("write a script", "coding")
        assert result["artifact"] == artifact

    def test_direct_command_runs_graph(self, monkeypatch):
        monkeypatch.setattr("ollama.chat", lambda *a, **k: {"message": {"tool_calls": []}})
        self.processor = self._processor(monkeypatch, "reply")
        result = asyncio.run(self._stream("open safari"))
        assert result == "ran:direct"
        assert self.processor.last_agent == "direct"

    def test_chat_request_streams_chat_llm(self, monkeypatch, no_llm_supervisor):
        self.processor = self._processor(monkeypatch, "hello there friend")
        result = asyncio.run(self._stream("hello there"))
        assert result == "hello there friend"
        assert self.processor.last_agent == "chat"

    def test_research_followup_reuses_query_with_alternate_sources(
        self, monkeypatch, no_llm_supervisor
    ):
        calls: list[dict[str, object]] = []
        self.processor = self._processor(monkeypatch, "brief")

        def fake_run(
            self, text, selected_agent=None, research_alternate=False, research_refinement=None
        ):
            calls.append(
                {
                    "text": text,
                    "selected_agent": selected_agent,
                    "research_alternate": research_alternate,
                }
            )
            return {"final_output": "brief"}

        _fake_conductor(self.processor, fake_run)
        self.processor.research_threads.upsert(
            key="clove",
            topic="clove",
            query="research the benefits of clove",
            answer="Would you like other sources?",
            sources=[],
        )
        asyncio.run(self._stream("research the benefits of clove"))
        assert self.processor.last_research_query == "research the benefits of clove"

        asyncio.run(self._stream("yes look for other sources"))
        assert calls[-1] == {
            "text": "research the benefits of clove",
            "selected_agent": "research",
            "research_alternate": True,
        }

    def test_research_threads_survive_non_research_turn(self, monkeypatch, no_llm_supervisor):
        calls: list[object] = []
        self.processor = self._processor(monkeypatch, "chat reply")

        def fake_run(self, text, selected_agent=None, **kwargs):
            calls.append(selected_agent)
            return {"final_output": "chat reply"}

        _fake_conductor(self.processor, fake_run)
        self.processor.last_agent = "chat"
        self.processor.research_threads.upsert(
            key="kaju_rasmalai",
            topic="kaju katli rasmalai",
            query="compare kaju katli and rasmalai",
            answer="Would you like more detail?",
            sources=[],
        )
        self.processor.last_research_query = "compare kaju katli and rasmalai"
        self.processor.last_research_answer = "Would you like more detail?"

        asyncio.run(self._stream("regional variations"))
        assert self.processor.last_agent != "research"
        assert self.processor.research_threads.latest() is not None

    def test_bare_confirmation_after_chat_does_not_resume_stale_research(
        self, monkeypatch, no_llm_supervisor
    ):
        # Regression from a live session: the STT had captured a garbled research
        # query containing "yeah", so a later bare "Yeah sure" matched that thread
        # by token overlap and re-ran it, producing unrelated beetle sources.
        calls: list[object] = []
        self.processor = self._processor(monkeypatch, "chat reply")

        def fake_run(self, text, selected_agent=None, **kwargs):
            calls.append(selected_agent)
            return {"final_output": "chat reply"}

        _fake_conductor(self.processor, fake_run)
        self.processor.last_agent = "chat"
        self.processor.research_threads.upsert(
            key="beetle",
            topic="Yeah uh beetle beetle deficiency Uh",
            query="Yeah can you research about uh beetle beetle deficiency Uh,",
            answer="Would you like other sources?",
            sources=[],
        )

        asyncio.run(self._stream("Yeah sure"))
        assert self.processor.last_agent != "research"

    def test_topicless_research_request_asks_for_a_topic(self, monkeypatch, no_llm_supervisor):
        # Regression from a live session: "I was just testing you But can you
        # research for me?" was handed to the research agent intact, which
        # searched its own filler words and answered about the album "Just
        # Testing".
        calls: list[object] = []
        self.processor = self._processor(monkeypatch, "chat reply")

        def fake_run(self, text, selected_agent=None, **kwargs):
            calls.append(text)
            return {"final_output": f"ran:{selected_agent or text}"}

        _fake_conductor(self.processor, fake_run)
        result = asyncio.run(
            self._stream(
                "I was just testing you But can you research for me? "
                "Can you do some research for me?"
            )
        )
        assert calls == []
        assert "research" in result.lower()
        assert self.processor.last_agent != "research"

    def test_research_request_with_a_topic_still_dispatches(self, monkeypatch, no_llm_supervisor):
        self.processor = self._processor(monkeypatch, "chat reply")
        result = asyncio.run(self._stream("can you research quantum computing for me"))
        assert result == "ran:research"
        assert self.processor.last_agent == "research"

    def test_generic_request_is_not_research_refinement(self, monkeypatch, no_llm_supervisor):
        calls: list[object] = []
        self.processor = self._processor(monkeypatch, "chat reply")

        def fake_run(self, text, selected_agent=None, **kwargs):
            calls.append(selected_agent)
            return {"final_output": "chat reply"}

        _fake_conductor(self.processor, fake_run)
        self.processor.last_agent = "research"
        self.processor.research_threads.upsert(
            key="kaju_rasmalai",
            topic="kaju katli rasmalai",
            query="compare kaju katli and rasmalai",
            answer="Would you like more detail?",
            sources=[],
        )
        self.processor.last_research_query = "compare kaju katli and rasmalai"
        self.processor.last_research_answer = "Would you like more detail?"

        asyncio.run(self._stream("can you share a beautiful thought"))
        assert self.processor.last_agent != "research"

    def test_greeting_after_research_is_not_a_refinement(self, monkeypatch, no_llm_supervisor):
        # Live regression: a greeting right after a research answer that ended
        # with a question (<= 8 words) re-ran the previous research instead of
        # answering the greeting.
        self.processor = self._processor(monkeypatch, "chat reply")

        def fake_run(self, text, selected_agent=None, **kwargs):
            return {"final_output": f"ran:{selected_agent}"}

        _fake_conductor(self.processor, fake_run)
        self.processor.last_agent = "research"
        self.processor.research_threads.upsert(
            key="green_tea",
            topic="green tea",
            query="health benefits of green tea",
            answer="Would you like more detail?",
            sources=[],
        )
        self.processor.last_research_query = "health benefits of green tea"
        self.processor.last_research_answer = (
            "Green tea has weak evidence. Would you like more detail?"
        )

        result = asyncio.run(self._stream("Good evening, Casper."))

        assert self.processor.last_agent != "research"
        assert result == "chat reply"

    @pytest.mark.parametrize("utterance", ["ok", "yes", "sure", "yeah sure", "thank you", "thanks"])
    def test_acknowledgement_after_research_question_is_not_a_refinement(
        self, monkeypatch, no_llm_supervisor, utterance
    ):
        # Live regression: a bare acknowledgment right after a research answer
        # that ended with a question re-ran the previous research instead of
        # being answered as chat.
        self.processor = self._processor(monkeypatch, "chat reply")

        def fake_run(self, text, selected_agent=None, **kwargs):
            return {"final_output": f"ran:{selected_agent}"}

        _fake_conductor(self.processor, fake_run)
        self.processor.last_agent = "research"
        self.processor.research_threads.upsert(
            key="green_tea",
            topic="green tea",
            query="health benefits of green tea",
            answer="Would you like more detail?",
            sources=[],
        )
        self.processor.last_research_query = "health benefits of green tea"
        self.processor.last_research_answer = (
            "Green tea has weak evidence. Would you like more detail?"
        )

        result = asyncio.run(self._stream(utterance))

        assert self.processor.last_agent != "research"
        assert result == "chat reply"

    def test_vault_note_read_runs_the_memory_route(self, monkeypatch, no_llm_supervisor):
        # Live: "what's in my travel note" reached the Apple Notes agent and came
        # back as help text, because no Apple Note carries that title.
        from pathlib import Path

        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(VaultMemory, "list_notes", lambda self: [Path("/vault/Travel.md")])
        self.processor = self._processor(monkeypatch, "chat reply")

        result = asyncio.run(self._stream("What's in my travel note?"))

        assert self.processor.last_agent == "memory_access"
        assert result == "ran:memory_access"

    def test_apple_notes_read_still_routes_to_notes(self, monkeypatch, no_llm_supervisor):
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(VaultMemory, "list_notes", lambda self: [])
        self.processor = self._processor(monkeypatch, "chat reply")

        result = asyncio.run(self._stream("Read note groceries"))

        assert self.processor.last_agent == "notes"
        assert result == "ran:notes"

    def test_call_me_is_memory_request(self):
        from src.l5_orchestration.intent import is_memory_request

        assert is_memory_request("call me sir")

    def test_short_followup_refines_previous_research(self, monkeypatch, no_llm_supervisor):
        calls: list[dict[str, object]] = []
        self.processor = self._processor(monkeypatch, "brief")

        def fake_run(
            self,
            text,
            selected_agent=None,
            research_alternate=False,
            research_refinement=None,
        ):
            calls.append(
                {
                    "text": text,
                    "selected_agent": selected_agent,
                    "research_refinement": research_refinement,
                }
            )
            return {"final_output": "An answer. Would you like more detail?"}

        _fake_conductor(self.processor, fake_run)
        self.processor.last_agent = "research"
        self.processor.research_threads.upsert(
            key="kaju_rasmalai",
            topic="kaju katli rasmalai",
            query="compare kaju katli and rasmalai",
            answer="Would you like more detail?",
            sources=[],
        )
        self.processor.last_research_query = "compare kaju katli and rasmalai"
        self.processor.last_research_answer = (
            "Kaju katli is dry. Ras malai is milky. "
            "Would you like more detail on their regional variations?"
        )

        asyncio.run(self._stream("regional variations"))
        assert calls[-1] == {
            "text": "compare kaju katli and rasmalai",
            "selected_agent": "research",
            "research_refinement": "regional variations",
        }

    def test_what_about_follows_the_research_thread(self, monkeypatch, no_llm_supervisor):
        # Live regression: after a green-tea research turn, "What about the
        # downsides?" was answered from the previous clothing chat because
        # every "what"-prefixed sentence was rejected as a refinement.
        calls: list[dict[str, object]] = []
        self.processor = self._processor(monkeypatch, "brief")

        def fake_run(
            self,
            text,
            selected_agent=None,
            research_alternate=False,
            research_refinement=None,
        ):
            calls.append(
                {
                    "text": text,
                    "selected_agent": selected_agent,
                    "research_refinement": research_refinement,
                }
            )
            return {"final_output": "An answer."}

        _fake_conductor(self.processor, fake_run)
        self.processor.last_agent = "research"
        self.processor.research_threads.upsert(
            key="green_tea",
            topic="green tea health benefits",
            query="health benefits of green tea",
            answer="An answer. Would you like more detail?",
            sources=[],
        )
        self.processor.last_research_query = "health benefits of green tea"
        self.processor.last_research_answer = "An answer. Would you like more detail?"

        asyncio.run(self._stream("What about the downsides?"))
        assert calls[-1] == {
            "text": "health benefits of green tea",
            "selected_agent": "research",
            "research_refinement": "the downsides",
        }

    def test_what_about_without_research_context_is_not_refinement(
        self, monkeypatch, no_llm_supervisor
    ):
        self.processor = self._processor(monkeypatch, "chat reply")
        self.processor.last_agent = "chat"
        self.processor.research_threads.upsert(
            key="green_tea",
            topic="green tea health benefits",
            query="health benefits of green tea",
            answer="An answer.",
            sources=[],
        )

        asyncio.run(self._stream("What about the downsides?"))
        assert self.processor.last_agent != "research"

    def test_sources_from_graph_are_exposed(self, monkeypatch, no_llm_supervisor):
        self.processor = self._processor(monkeypatch, "brief")
        sources = [
            {"title": "Clove", "url": "https://en.wikipedia.org/wiki/Clove", "confidence": 0.9}
        ]
        _fake_conductor(
            self.processor,
            lambda self, text, selected_agent=None, research_alternate=False, research_refinement=None: {
                "final_output": "brief",
                "sources": sources,
            },
        )
        asyncio.run(self._stream("research the benefits of clove"))
        assert self.processor.last_sources == sources

    def test_specialist_request_runs_graph_with_preseed(self, monkeypatch, no_llm_supervisor):
        self.processor = self._processor(monkeypatch, "reply")
        result = asyncio.run(self._stream("write a script to sort files"))
        assert result == "ran:coding"
        assert self.processor.last_agent == "coding"


class TestSplitSpoken:
    def test_chunk_ends_at_a_sentence_boundary(self):
        from src.l5_orchestration.processor import _split_spoken

        text = " ".join(f"Sentence {index} has words here." for index in range(20))
        spoken, consumed = _split_spoken(text, 320)
        assert len(text) > 320
        assert text.startswith(spoken)
        assert text[consumed - 1] in ".!?"
        assert text[consumed:].lstrip().startswith("Sentence")

    def test_short_text_is_returned_in_full(self):
        from src.l5_orchestration.processor import _split_spoken

        text = "One. Two."
        spoken, consumed = _split_spoken(text, 320)
        assert spoken == text
        assert consumed == len(text)

    def test_chunk_never_cuts_mid_sentence_when_a_boundary_is_in_window(self):
        from src.l5_orchestration.processor import _split_spoken

        text = "Short one. " + "word " * 100
        spoken, consumed = _split_spoken(text, 320)
        assert text.startswith(spoken)
        assert text[consumed - 1] in ".!?"

    def test_no_sentence_end_falls_back_to_word_boundary(self):
        from src.l5_orchestration.processor import _split_spoken

        text = "word " * 200
        spoken, consumed = _split_spoken(text, 320)
        assert 0 < consumed <= 320
        assert text.startswith(spoken)
        assert text[consumed - 1] not in ".!?"


class TestRouterDecisionShape:
    def test_direct_route_value(self):
        assert RouterDecision.DIRECT.value == "direct"


class TestContextMemoryGating:
    def _stub_retrieval(self, monkeypatch, *, notes: list[str], named: list[str]) -> None:
        from src.l7_memory.chroma_manager import ChromaManager
        from src.l7_memory.rolling_memory import RollingMemory
        from src.l7_memory.vault_memory import VaultMemory

        monkeypatch.setattr(ChromaManager, "retrieve_chat", lambda self, q, top_k=None: [])
        monkeypatch.setattr(VaultMemory, "search_text", lambda self, q, top_k=None: list(notes))
        monkeypatch.setattr(VaultMemory, "named_notes", lambda self, q, limit=2: list(named))
        monkeypatch.setattr(VaultMemory, "list_notes", lambda self: [])
        monkeypatch.setattr(RollingMemory, "retrieve", lambda self, q: [])

    def test_unrelated_question_injects_no_memory(self, monkeypatch):
        from src.l5_orchestration import processor as processor_module

        self._stub_retrieval(monkeypatch, notes=[], named=[])
        context = processor_module._retrieve_context("how do I install docker")
        assert "RELEVANT NOTES" not in context
        assert "PRIOR CONVERSATION" not in context

    def test_named_note_is_injected_as_an_explicit_source(self, monkeypatch):
        from src.l5_orchestration import processor as processor_module

        self._stub_retrieval(
            monkeypatch, notes=[], named=["Family note: - My favorite country is Japan"]
        )
        context = processor_module._retrieve_context("what did I save in my Family note")
        assert "NOTES THE USER EXPLICITLY POINTED AT" in context
        assert "Japan" in context
        assert "RELEVANT NOTES" not in context


def test_chroma_manager_reuses_one_client_per_path(monkeypatch):
    from src.l7_memory.chroma_manager import ChromaManager

    # two instances must not open two PersistentClients
    a = ChromaManager()
    b = ChromaManager()
    assert a.persist_dir == b.persist_dir
    assert a.shared_client() is b.shared_client()


class TestTurnAttribution:
    def test_worker_calls_see_the_turn_id_during_a_stream(self, monkeypatch, no_llm_supervisor):
        """A streamed turn opens no turn_scope, so the id must travel with the work.

        Live regression: a research turn's model calls were billed to no turn, so
        its trace recorded $0 cost.
        """
        from src.shared.turn_trace import current_turn_id

        seen: dict[str, str] = {}

        def fake_run(
            self,
            text: str,
            selected_agent: str | None = None,
            research_alternate: bool = False,
            research_refinement: str | None = None,
        ) -> dict[str, str]:
            seen["turn_id"] = current_turn_id()
            return {"final_output": "ran:research"}

        class _StubMemoryService:
            def log_turn(self, *args, **kwargs):
                return None

            def refresh_canvases(self):
                return None

        from src.l7_memory import chroma_manager, memory_service, sqlite_manager

        monkeypatch.setattr(memory_service, "get_memory_service", lambda: _StubMemoryService())
        monkeypatch.setattr(chroma_manager.ChromaManager, "store_chat", lambda *a, **k: None)
        monkeypatch.setattr(chroma_manager.ChromaManager, "retrieve_chat", lambda *a, **k: [])
        monkeypatch.setattr(sqlite_manager.SQLiteManager, "record_task", lambda *a, **k: 0)
        monkeypatch.setattr(sqlite_manager.SQLiteManager, "recent_tasks", lambda *a, **k: [])

        processor = OrchestratorProcessor()
        _fake_conductor(processor, fake_run)
        asyncio.run(_collect(processor.stream("research the history of the bicycle")))
        assert len(seen.get("turn_id", "")) == 12
        assert all(character in "0123456789abcdef" for character in seen["turn_id"])

    def test_run_in_turn_sets_and_restores_the_id(self):
        from src.shared.turn_trace import current_turn_id, run_in_turn

        assert run_in_turn("abc123", current_turn_id) == "abc123"
        assert current_turn_id() == ""


async def _collect(source: object) -> list[str]:
    return [chunk async for chunk in source]  # type: ignore[attr-defined]
