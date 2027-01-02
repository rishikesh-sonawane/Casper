"""The dispatcher's contract: 60 utterances, one route each, every route reasoned.

The goldens are the parity gate for P2: they encode the routing behaviour that
was proven live over ``/ws`` before the LangGraph FSM was removed. A change that
moves one of these routes is a regression unless the golden is updated on
purpose.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.l5_orchestration import intent
from src.l5_orchestration.conductor import Conductor, ModelRouter, ReasonCode
from src.l5_orchestration.session import new_session, session_scope
from src.l7_memory.research_threads import ResearchThreadStore


@pytest.fixture
def threads(tmp_path) -> ResearchThreadStore:
    """A fresh thread store: the real one persists in the vault."""
    return ResearchThreadStore(note_path=tmp_path / "threads.md")


@pytest.fixture
def conductor(threads: ResearchThreadStore) -> Conductor:
    return Conductor(research_threads=threads)


@pytest.fixture
def vault_titles(monkeypatch):
    """Only the vault's own titles, never the user's real vault."""
    from src.l7_memory.vault_memory import VaultMemory

    monkeypatch.setattr(
        VaultMemory,
        "list_notes",
        lambda self: [Path("/vault/Travel.md"), Path("/vault/Family note.md")],
    )


GOLDENS: tuple[tuple[str, str, ReasonCode], ...] = (
    # --- direct commands: the pattern matcher answers, never the model
    ("what time is it", "direct", ReasonCode.DIRECT_PATTERN),
    ("what's today's date", "direct", ReasonCode.DIRECT_PATTERN),
    ("tell me the time", "direct", ReasonCode.DIRECT_PATTERN),
    ("what time is it in Tokyo", "direct", ReasonCode.DIRECT_PATTERN),
    ("take a screenshot", "direct", ReasonCode.DIRECT_PATTERN),
    ("What day is it today?", "direct", ReasonCode.DIRECT_PATTERN),
    ("set volume to 30", "direct", ReasonCode.DIRECT_PATTERN),
    ("open safari", "direct", ReasonCode.DIRECT_PATTERN),
    ("quit safari", "direct", ReasonCode.DIRECT_PATTERN),
    ("go to sleep", "direct", ReasonCode.DIRECT_PATTERN),
    # --- explicit memory writes
    ("Remember that I love jazz", "memory_access", ReasonCode.MEMORY_STORE),
    ("Remember my favourite colour is teal", "memory_access", ReasonCode.MEMORY_STORE),
    ("Please remember my passport number is X123", "memory_access", ReasonCode.MEMORY_STORE),
    ("Don't forget that I have a dentist appointment", "memory_access", ReasonCode.MEMORY_STORE),
    ("I love jazz", "memory_access", ReasonCode.MEMORY_STORE),
    ("My name is Rishi", "memory_access", ReasonCode.MEMORY_STORE),
    ("Call me sir", "memory_access", ReasonCode.MEMORY_STORE),
    ("Save that my sister's birthday is on 5 March", "memory_access", ReasonCode.MEMORY_STORE),
    ("Hey Casper, I'm allergic to peanuts", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("Actually I'm moving to Pune in March", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("I am vegetarian", "chat", ReasonCode.KEYWORD_FALLBACK),
    # --- memory recall
    ("What did I ask you to remember?", "memory_access", ReasonCode.MEMORY_RECALL),
    ("Do you know my mom's name?", "memory_access", ReasonCode.MEMORY_RECALL),
    ("What is my favourite food?", "memory_access", ReasonCode.MEMORY_RECALL),
    ("Do you remember my sister's birthday?", "memory_access", ReasonCode.MEMORY_RECALL),
    ("What have you saved about me?", "memory_access", ReasonCode.MEMORY_RECALL),
    ("When is my sister's birthday?", "memory_access", ReasonCode.MEMORY_RECALL),
    ("Remind me of my locker code", "memory_access", ReasonCode.MEMORY_RECALL),
    ("Remind me what I told you about the boiler", "memory_access", ReasonCode.MEMORY_RECALL),
    ("Remind me to call mum", "reminder", ReasonCode.REMINDER),
    # --- forgetting is explicit and destructive
    ("Forget my passport", "memory_access", ReasonCode.MEMORY_FORGET),
    ("Forget that I love jazz", "memory_access", ReasonCode.MEMORY_FORGET),
    ("Stop remembering my locker code", "memory_access", ReasonCode.MEMORY_FORGET),
    # --- Apple Notes
    ("Read note groceries", "notes", ReasonCode.NOTES_READ),
    ("Show me my notes", "notes", ReasonCode.NOTES_READ),
    ("Add a note saying buy milk", "notes", ReasonCode.NOTES_READ),
    ("Create a note called Ideas", "notes", ReasonCode.NOTES_READ),
    ("Append to note groceries: eggs", "notes", ReasonCode.NOTES_READ),
    # --- research
    ("Can you research quantum computing for me", "research", ReasonCode.KEYWORD_FALLBACK),
    ("Look up the history of the bicycle", "research", ReasonCode.KEYWORD_FALLBACK),
    ("Compare kaju katli and rasmalai", "research", ReasonCode.KEYWORD_FALLBACK),
    ("Find out about the canals of Venice", "research", ReasonCode.KEYWORD_FALLBACK),
    ("Search for sourdough starters", "research", ReasonCode.KEYWORD_FALLBACK),
    ("Do some research on the green tea plant", "research", ReasonCode.KEYWORD_FALLBACK),
    # --- research without a subject asks for one
    ("Can you do some research for me?", "research", ReasonCode.TOPICLESS_RESEARCH),
    ("Hey Casper, research something for me", "research", ReasonCode.TOPICLESS_RESEARCH),
    (
        "I was just testing you but can you do some research for me",
        "research",
        ReasonCode.TOPICLESS_RESEARCH,
    ),
    # --- chat
    ("hello there", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("Good evening, Casper.", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("thank you", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("I'm back from my walk.", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("How are you today?", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("Tell me a joke", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("What's the weather like?", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("That's interesting", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("Goodnight", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("What can you do?", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("I'm tired", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("My passport expires in June 2027", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("Remind me, which city did we settle on?", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("Email my boss that I am sick today.", "chat", ReasonCode.KEYWORD_FALLBACK),
    ("Explain it like I'm five", "chat", ReasonCode.KEYWORD_FALLBACK),
    (
        "Where can I read more about Python's asyncio? Give me a link.",
        "chat",
        ReasonCode.KEYWORD_FALLBACK,
    ),
    ("Yes", "chat", ReasonCode.CONFIRMATION),
    ("Yeah sure", "chat", ReasonCode.CONFIRMATION),
    # --- specialist dispatch through the keyword table
    ("Write a script to sort files", "coding", ReasonCode.KEYWORD_FALLBACK),
    ("Code me a fibonacci function", "coding", ReasonCode.KEYWORD_FALLBACK),
    ("Write a Python program that prints primes", "coding", ReasonCode.KEYWORD_FALLBACK),
    ("Write a Python function to add two numbers", "coding", ReasonCode.KEYWORD_FALLBACK),
    ("Sort a list of names using Python", "coding", ReasonCode.KEYWORD_FALLBACK),
    ("Use the browser to check my order", "browser", ReasonCode.KEYWORD_FALLBACK),
    # --- "open <domain>" fires the browser route without the keyword
    ("open example.com and tell me the page title", "browser", ReasonCode.BROWSER_TARGET),
    ("open example.com", "browser", ReasonCode.BROWSER_TARGET),
    # --- browser actions without a web target still route to the browser
    ("click the login button", "browser", ReasonCode.BROWSER_TARGET),
    ("type hello into the search box", "browser", ReasonCode.BROWSER_TARGET),
    ("fill search box with hello", "browser", ReasonCode.BROWSER_TARGET),
    # --- a save complaint is never a store
    ("You were supposed to save that", "chat", ReasonCode.KEYWORD_FALLBACK),
)


def test_sixty_goldens_are_collected():
    assert len(GOLDENS) >= 60


@pytest.mark.parametrize(("utterance", "route", "reason"), GOLDENS)
def test_golden_route(conductor: Conductor, utterance: str, route: str, reason: ReasonCode):
    decision = conductor.decide(utterance)
    assert (decision.route, decision.reason) == (
        route,
        reason,
    ), f"{utterance!r} -> {decision.route}/{decision.reason.value}"


def test_every_decision_carries_a_reason(conductor: Conductor):
    for utterance, _, _ in GOLDENS:
        assert conductor.decide(utterance).reason.value


class TestContextualRoutes:
    def test_a_vault_note_read_goes_to_the_vault(self, conductor: Conductor, vault_titles):
        decision = conductor.decide("What's in my travel note?")
        assert (decision.route, decision.reason) == ("memory_access", ReasonCode.VAULT_NOTE)

    def test_an_unknown_note_title_is_not_a_vault_read(self, conductor: Conductor, vault_titles):
        assert conductor.decide("What's in my holiday note?").reason is not ReasonCode.VAULT_NOTE

    def test_apple_notes_is_never_the_vault(self, conductor: Conductor, vault_titles):
        decision = conductor.decide("Read my Travel note in Apple Notes")
        assert decision.reason is not ReasonCode.VAULT_NOTE

    def test_other_sources_continues_the_last_thread(self, conductor: Conductor, threads):
        threads.upsert(
            key="clove",
            topic="clove",
            query="research the benefits of clove",
            answer="Would you like other sources?",
            sources=[],
        )
        decision = conductor.decide("yes look for other sources", previous_agent="research")
        assert decision.reason is ReasonCode.RESEARCH_FOLLOWUP
        assert decision.query == "research the benefits of clove"
        assert decision.alternate is True

    def test_a_follow_up_angle_refines_the_thread(self, conductor: Conductor, threads):
        threads.upsert(
            key="green_tea",
            topic="green tea health benefits",
            query="health benefits of green tea",
            answer="An answer. Would you like more detail?",
            sources=[],
        )
        decision = conductor.decide("What about the downsides?", previous_agent="research")
        assert decision.reason is ReasonCode.RESEARCH_REFINEMENT
        assert decision.query == "health benefits of green tea"
        assert decision.focus

    def test_tell_me_more_after_research(self, conductor: Conductor):
        decision = conductor.decide("Tell me more", previous_agent="research")
        assert (decision.route, decision.reason) == ("research", ReasonCode.MORE_DETAIL)

    def test_tell_me_more_without_research_is_chat(self, conductor: Conductor):
        assert conductor.decide("Tell me more").reason is not ReasonCode.MORE_DETAIL


class TestInterleavedSessions:
    def test_one_connection_cannot_borrow_another_connections_thread(self, conductor):
        first, second = new_session(), new_session()
        with session_scope(first):
            first.last_agent = "research"
        with session_scope(second):
            second.last_agent = None
            assert conductor.decide("What about the downsides?").reason is not (
                ReasonCode.RESEARCH_REFINEMENT
            )
        with session_scope(first):
            first.last_research_answer = "An answer. Would you like more detail?"
        with session_scope(second):
            assert second.last_research_answer is None


class TestFastPathOrder:
    def test_the_table_is_ordered_and_complete(self, conductor: Conductor):
        reasons = [reason for reason, _ in conductor.fast_paths()]
        assert reasons[:2] == [ReasonCode.TOOLS, ReasonCode.REMINDER]
        assert ReasonCode.DIRECT_PATTERN in reasons
        assert ReasonCode.MODEL not in reasons  # the fallback is not a fast path

    def test_a_memory_request_never_executes_a_shell_command(self, conductor: Conductor):
        # "Start a new note and remember ..." looks like an app command to the
        # matcher; the memory intent must win.
        assert conductor.decide("Start a new note and remember my locker code").route == (
            "memory_access"
        )


def test_intent_module_still_owns_the_predicates():
    assert intent.is_memory_request("Remember that I love jazz")
    assert not intent.is_memory_request("hello there")


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        ("Yes, I'm looking forward to getting a job or doing some freelancing work", True),
        ("I am vegetarian", True),
        ("I'm back from my walk.", False),
        ("I'm not sure about that", False),
        ("I'm looking for a good book", False),
        ("Explain it like I'm five", False),
        ("Remember that I am vegetarian", False),  # said aloud, so not quiet
    ],
)
def test_facts_said_in_passing(said: str, kept: bool) -> None:
    assert intent.is_quiet_fact(said) is kept


@pytest.mark.parametrize(
    "text",
    [
        "Write code to rename my files",
        "Fix this code for me",
        "Explain this code",
        "Run the following code",
        "Give me the code",
        "Code me a fibonacci function",
        "code a calculator",
        "can you code up a timer",
        "write some JavaScript code",
        "write HTML code for a login page",
        "optimize this code",
        "what does this code do?",
    ],
)
def test_asking_for_code_goes_to_the_coding_agent(text):
    assert ModelRouter.keyword_route(text).route == "coding"


@pytest.mark.parametrize(
    "text",
    [
        "my code word is apple, what is two plus two?",
        "what is the dress code for a wedding?",
        "what's the area code for Mumbai?",
        "explain the traffic code",
        "write me a poem about code",
        "what's the code to my garage?",
        "the code that opens my locker",
        "generate a QR code",
        "give me the area code",
    ],
)
def test_the_word_code_alone_is_not_a_coding_request(text):
    assert ModelRouter.keyword_route(text).route == "chat"


def test_research_about_code_is_still_research():
    assert ModelRouter.keyword_route("research how to write code that scales").route == "research"
