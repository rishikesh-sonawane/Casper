"""Two jobs in one request; nothing changes until the user says yes."""

import json

import pytest

from src.l3_llm.gateway import CallUsage, GatewayError, LLMReply
from src.l5_orchestration import chain
from src.l5_orchestration.session import current_session
from src.l5_orchestration.tools import Tool, ToolRegistry, ToolResult


def call(name: str, **args: object) -> dict[str, object]:
    return {
        "id": name,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


@pytest.fixture
def world(monkeypatch):
    """A model that plays a script, and tools that only record."""
    ran: list[tuple[str, dict[str, object]]] = []
    script: list[LLMReply] = []
    seen: list[list[dict[str, str]]] = []

    class Model:
        def __init__(self, **_: object) -> None: ...

        def complete(self, messages, *, tools):
            seen.append(list(messages))
            return script.pop(0) if script else LLMReply("done", CallUsage())

    def record(name: str, writes: bool, params: type) -> Tool:
        def handler(args):
            ran.append((name, args.model_dump()))
            return ToolResult(output=f"{name} ran")

        return Tool(name, name, params, handler, writes=writes)

    monkeypatch.setattr(chain, "LLMGateway", Model)
    monkeypatch.setattr(
        chain,
        "_registry",
        lambda: ToolRegistry(
            [
                record("get_weather", False, chain.WeatherArgs),
                record("create_note", True, chain.NoteArgs),
            ]
        ),
    )
    current_session().restart()
    return ran, script, seen


def ask(script: list[LLMReply], *calls: dict[str, object]) -> None:
    script.append(LLMReply("", CallUsage(), tuple(calls)))


def test_a_read_runs_and_a_write_waits_for_yes(world):
    ran, script, _ = world
    ask(script, call("get_weather", place="Pune"))
    ask(script, call("create_note", title="Pune", body="clear, 31"))
    reply = chain.handle("look up the weather in Pune and save it in a note")
    assert [name for name, _ in ran] == ["get_weather"]
    assert '"Pune"' in reply and '"clear, 31"' in reply and reply.endswith("Shall I?")

    assert chain.wants("yes please")
    assert chain.handle("yes please") == "create_note ran"
    assert ran[-1] == ("create_note", {"title": "Pune", "body": "clear, 31"})
    assert current_session().pending_actions == []


@pytest.mark.parametrize(
    "said", ["no", "no thanks", "what's the capital of France?", "yes but call it Trip"]
)
def test_anything_but_a_plain_yes_runs_nothing(world, said):
    ran, script, _ = world
    ask(script, call("create_note", title="t", body="b"))
    chain.handle("find it and save it")
    if chain.wants(said):
        chain.handle(said)
    assert ran == [] and current_session().pending_actions == []
    assert not chain.wants("yes")


def test_the_step_limit_holds(world):
    _, script, seen = world
    for _ in range(20):
        ask(script, call("get_weather"))
    chain.handle("check the weather and set something")
    assert len(seen) == 5


def test_a_bad_or_unknown_call_goes_back_to_the_model(world):
    ran, script, seen = world
    ask(script, call("delete_everything"), call("create_note", title="t"))
    assert chain.handle("check it and write it") == "done"
    assert ran == [] and "failed" in seen[-1][-1]["content"]


@pytest.mark.parametrize(
    "said",
    [
        "look up the weather in Pune and save it in a note",
        "research the benefits of walking and save it to a note called Walking",
        "what's the weather tomorrow and remind me at 8 am to take an umbrella",
        "remind me at 5 pm to call mum and also note that she likes mangoes",
        "open calculator and set volume to 30",
        "search for the best phone then make a note of it",
    ],
)
def test_two_jobs_are_spotted(said):
    assert chain.wants(said)


@pytest.mark.parametrize(
    "said",
    [
        "add milk and eggs to my shopping note",
        "create a note titled Trip that says book tickets and set alarms",
        "remind me to wash and set the table at 5 pm",
        "what is the difference between TCP and UDP?",
        "I went out and took a note",
        "remember that I like tea and coffee",
    ],
)
def test_one_job_stays_on_its_usual_path(said):
    assert not chain.wants(said)


def test_a_model_failure_changes_nothing(world, monkeypatch):
    ran, _, _ = world

    class Down:
        def __init__(self, **_: object) -> None: ...

        def complete(self, messages, *, tools):
            raise GatewayError("quota")

    monkeypatch.setattr(chain, "LLMGateway", Down)
    assert "haven't done anything" in chain.handle("find it and save it")
    assert ran == [] and current_session().pending_actions == []


@pytest.mark.parametrize(
    "said, answer", [("Yes.", True), ("no", True), ("yeah okay", True), ("mm hmm", False)]
)
def test_a_yes_or_no_is_recognised(said, answer):
    assert chain.answers(said) is answer
