"""Integration tests for the /ws JSON message protocol (L1)."""

from __future__ import annotations

import asyncio
import base64
import json
import threading
import time
from collections.abc import AsyncIterator
from typing import Any, cast

import pytest
from starlette.testclient import TestClient

from src.l1_frontend.webui_server import create_app
from src.l2_speech.voice_pipeline import VoicePipeline
from src.l5_orchestration.session import current_session
from src.shared.data_structures import STTResult
from src.shared.utils import get_setting


async def _echo_processor(text: str) -> str:
    return text


class _FakeTTS:
    def load_model(self) -> None:
        pass

    def split_sentences(self, text: str) -> list[str]:
        return [text] if text.endswith((".", "!", "?")) else []

    def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
        return b"\x00" * 3200

    def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
        return b"\x00" * 3200


def _client(pipeline: VoicePipeline | None = None) -> TestClient:
    if pipeline is None:
        pipeline = VoicePipeline(processor=_echo_processor, tts=_FakeTTS())
    return TestClient(create_app(pipeline=pipeline), base_url="http://localhost:8000")


class TestWebSocketProtocol:
    def test_health(self):
        client = _client()
        assert client.get("/health").json()["status"] == "ok"

    def test_artifact_endpoints(self, tmp_path, monkeypatch):
        from src.l1_frontend import webui_server
        from src.l6_agents.coding_agent.artifacts import CodingArtifactStore

        store = CodingArtifactStore(
            scripts_dir=tmp_path / "scripts", history_file=tmp_path / "history.json"
        )
        artifact = store.save(task="script", code="print('ok')", success=True)
        assert artifact is not None
        monkeypatch.setattr(webui_server, "get_artifact_store", lambda: store)

        client = _client()
        history = client.get("/artifacts/history").json()
        assert history["artifacts"][0]["name"] == artifact["name"]

        response = client.get(artifact["url"])
        assert response.status_code == 200
        assert "print('ok')" in response.text
        assert client.get("/artifacts/../secret.py").status_code in (403, 404)

    def test_tts_endpoint_returns_pcm(self):
        resp = _client().post("/tts", json={"text": "Hi Rishi."})
        assert resp.status_code == 200
        data = resp.json()
        assert data["sample_rate"] == 24000
        assert base64.b64decode(data["pcm"])

    def test_tts_endpoint_rejects_empty_text(self):
        assert _client().post("/tts", json={"text": ""}).status_code == 400

    def test_user_text_echoes_agent_text(self):
        with _client().websocket_connect("/ws") as ws:
            ws.send_text(json.dumps({"type": "user_text", "text": "hello casper"}))
            first = json.loads(ws.receive_text())
            assert first == {"type": "status", "state": "processing"}
            reply = json.loads(ws.receive_text())
            assert reply["type"] == "agent_text"
            assert reply["text"] == "hello casper"
            # audio is streamed for typed replies too (A4)
            speaking = json.loads(ws.receive_text())
            assert speaking["type"] == "status"
            assert speaking["state"] == "speaking"
            assert "emotion" in speaking
            audio = json.loads(ws.receive_text())
            assert audio["type"] == "agent_audio"
            idle = json.loads(ws.receive_text())
            assert idle == {"type": "status", "state": "idle"}

    def test_user_audio_returns_transcript(self):
        class FakeSTT:
            def load_model(self) -> None:
                pass

            def transcribe(self, pcm: bytes, *, final: bool = False) -> STTResult:
                return STTResult(text="transcribed", confidence=0.9, is_final=final)

        pipe = VoicePipeline(stt=FakeSTT(), tts=_FakeTTS())
        frame = json.dumps(
            {
                "type": "user_audio",
                "timestamp_ms": 0,
                "sample_rate": 16000,
                "pcm": base64.b64encode(b"\x00" * 3200).decode("ascii"),
            }
        )
        with _client(pipe).websocket_connect("/ws") as ws:
            ws.send_text(frame)
            first = json.loads(ws.receive_text())
            assert first == {"type": "status", "state": "processing"}
            reply = json.loads(ws.receive_text())
            assert reply["type"] == "agent_text"
            assert reply["text"] == "transcribed"
            assert reply["confidence"] == 0.9
            assert reply["is_final"] is True

    def test_unknown_type_returns_error(self):
        with _client().websocket_connect("/ws") as ws:
            ws.send_text(json.dumps({"type": "bogus"}))
            reply = json.loads(ws.receive_text())
            assert reply["type"] == "error"
            assert reply["code"] == "FRONTEND_BAD_FRAME_003"

    def test_root_serves_react_app(self, monkeypatch, tmp_path):
        dist = tmp_path / "dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text('<div id="root">Casper</div>')
        (dist / "assets" / "app.js").write_text("console.log('casper')")
        (dist / "favicon.svg").write_text("<svg></svg>")
        monkeypatch.setattr("src.l1_frontend.webui_server._DIST", dist)
        client = _client()
        resp = client.get("/")
        assert resp.status_code == 200
        assert '<div id="root">Casper</div>' in resp.text
        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "casper" in asset.text
        assert client.get("/favicon.svg").status_code == 200
        # path traversal must be rejected
        assert client.get("/assets/../index.html").status_code in (403, 404)

    def test_root_without_build_gives_actionable_error(self, monkeypatch, tmp_path):
        monkeypatch.setattr("src.l1_frontend.webui_server._DIST", tmp_path / "missing")
        resp = _client().get("/")
        assert resp.status_code == 503
        assert "npm run build" in resp.text

    def test_user_audio_full_loop_returns_speech(self):
        class FakeSTT:
            def load_model(self) -> None:
                pass

            def transcribe(self, pcm: bytes, *, final: bool = False) -> STTResult:
                return STTResult(text="hello", confidence=0.9, is_final=final)

        class FakeTTS:
            def load_model(self) -> None:
                pass

            def split_sentences(self, text: str) -> list[str]:
                return [text]

            def synthesize_chunk(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 3200

            def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
                return b"\x00" * 3200

        pipe = VoicePipeline(stt=FakeSTT(), tts=FakeTTS(), processor=_echo_processor)
        frame = json.dumps(
            {
                "type": "user_audio",
                "timestamp_ms": 0,
                "sample_rate": 16000,
                "pcm": base64.b64encode(b"\x00" * 3200).decode("ascii"),
            }
        )
        with _client(pipe).websocket_connect("/ws") as ws:
            ws.send_text(frame)
            first = json.loads(ws.receive_text())
            assert first == {"type": "status", "state": "processing"}
            text_reply = json.loads(ws.receive_text())
            assert text_reply["type"] == "agent_text"
            assert text_reply["text"] == "hello"
            reply_reply = json.loads(ws.receive_text())
            assert reply_reply["type"] == "agent_text"
            assert reply_reply["text"] == "hello"
            speaking = json.loads(ws.receive_text())
            assert speaking["type"] == "status"
            assert speaking["state"] == "speaking"
            assert "emotion" in speaking
            audio_reply = json.loads(ws.receive_text())
            assert audio_reply["type"] == "agent_audio"
            assert audio_reply["sample_rate"] == 24000
            assert base64.b64decode(audio_reply["pcm"]) == b"\x00" * 3200
            idle = json.loads(ws.receive_text())
            assert idle == {"type": "status", "state": "idle"}

    def test_user_audio_empty_transcript_sends_no_speech(self):
        class FakeSTT:
            def load_model(self) -> None:
                pass

            def transcribe(self, pcm: bytes, *, final: bool = False) -> STTResult:
                return STTResult(text="", confidence=0.0, is_final=final)

        pipe = VoicePipeline(stt=FakeSTT(), tts=_FakeTTS())
        frame = json.dumps(
            {
                "type": "user_audio",
                "timestamp_ms": 0,
                "sample_rate": 16000,
                "pcm": base64.b64encode(b"\x00" * 3200).decode("ascii"),
            }
        )
        with _client(pipe).websocket_connect("/ws") as ws:
            ws.send_text(frame)
            first = json.loads(ws.receive_text())
            assert first == {"type": "status", "state": "processing"}
            text_reply = json.loads(ws.receive_text())
            assert text_reply["type"] == "agent_text"
            assert text_reply["text"] == ""
            idle = json.loads(ws.receive_text())
            assert idle == {"type": "status", "state": "idle"}
            # no agent_audio should follow an empty transcript: nothing queued.
            ws.send_text(json.dumps({"type": "bogus"}))
            error = json.loads(ws.receive_text())
            assert error["type"] == "error"


def test_health_reports_service_status(monkeypatch):
    monkeypatch.setattr("src.l1_frontend.webui_server.read_user_name", lambda: "Rishi")
    resp = _client().get("/health").json()
    assert resp["status"] == "ok"
    assert "services" in resp
    assert "ollama" in resp["services"]
    pools = get_setting("ui", "greetings", default={}) or {}
    greetings = {
        str(item)
        for key, pool in pools.items()
        if key != "buckets" and isinstance(pool, list)
        for item in pool
    }
    assert resp["greeting"] in greetings
    assert resp["user_name"] == "Rishi"


def test_vrm_asset_served_from_dist(monkeypatch, tmp_path):
    dist = tmp_path / "dist"
    (dist / "vrm").mkdir(parents=True)
    (dist / "vrm" / "casper.vrm").write_bytes(b"vrm")
    monkeypatch.setattr("src.l1_frontend.webui_server._DIST", dist)
    client = _client()
    assert client.get("/vrm/casper.vrm").status_code == 200
    assert client.get("/vrm/../../secret").status_code in (403, 404)


class _SlowReply:
    """Streams numbered sentences until it is closed."""

    def __init__(self, first_delay_s: float = 0.0) -> None:
        self.first_delay_s = first_delay_s
        self.calls = 0
        self.closed = threading.Event()

    async def stream(self, text: str, *, speak: bool = True) -> AsyncIterator[str]:
        self.calls += 1
        if self.calls > 1:
            yield "Second reply. "
            return
        try:
            await asyncio.sleep(self.first_delay_s)
            for number in range(1000):
                yield f"Line {number} is here. "
                await asyncio.sleep(0.01)
        finally:
            self.closed.set()


class TestInterrupt:
    @staticmethod
    def _until_idle(ws) -> list[dict[str, Any]]:
        frames: list[dict[str, Any]] = []
        while not frames or frames[-1] != {"type": "status", "state": "idle"}:
            frames.append(json.loads(ws.receive_text()))
        return frames

    def test_interrupt_stops_the_reply_and_the_next_turn_is_clean(self):
        reply = _SlowReply()
        client = _client(VoicePipeline(processor=reply, tts=_FakeTTS()))
        with client.websocket_connect("/ws") as ws:
            ws.send_text(json.dumps({"type": "user_text", "text": "story"}))
            while json.loads(ws.receive_text())["type"] != "agent_audio":
                pass
            ws.send_text(json.dumps({"type": "interrupt"}))
            assert len(self._until_idle(ws)) < 100
            assert reply.closed.is_set()

            ws.send_text(json.dumps({"type": "user_text", "text": "next"}))
            texts = [f["text"] for f in self._until_idle(ws) if f["type"] == "agent_text"]
            assert texts == ["Second reply."]

    def test_interrupt_while_thinking(self):
        reply = _SlowReply(first_delay_s=60)
        client = _client(VoicePipeline(processor=reply, tts=_FakeTTS()))
        with client.websocket_connect("/ws") as ws:
            ws.send_text(json.dumps({"type": "user_text", "text": "story"}))
            assert json.loads(ws.receive_text())["state"] == "processing"
            while not reply.calls:
                time.sleep(0.01)
            ws.send_text(json.dumps({"type": "interrupt"}))
            assert self._until_idle(ws) == [{"type": "status", "state": "idle"}]

    def test_disconnect_stops_the_reply(self):
        reply = _SlowReply()
        client = _client(VoicePipeline(processor=reply, tts=_FakeTTS()))
        with client.websocket_connect("/ws") as ws:
            ws.send_text(json.dumps({"type": "user_text", "text": "story"}))
            while json.loads(ws.receive_text())["type"] != "agent_audio":
                pass
        assert reply.closed.wait(2)


class TestBargeCheck:
    @pytest.mark.parametrize("said, stop", [("Mm-hmm.", False), ("", False), ("Stop.", True)])
    def test_only_real_words_stop_a_reply_that_is_still_running(self, said, stop):
        class FakeSTT:
            def load_model(self) -> None:
                pass

            def transcribe(self, pcm: bytes, *, final: bool = False) -> STTResult:
                return STTResult(text=said, confidence=0.9, is_final=final)

        pipe = VoicePipeline(stt=FakeSTT(), processor=_SlowReply(), tts=_FakeTTS())
        with _client(pipe).websocket_connect("/ws") as ws:
            ws.send_text(json.dumps({"type": "user_text", "text": "story"}))
            ws.send_text(json.dumps({"type": "barge_check", "pcm": "AAAA"}))
            while (frame := json.loads(ws.receive_text()))["type"] != "barge_verdict":
                pass
            assert frame["interrupt"] is stop
            ws.send_text(json.dumps({"type": "interrupt"}))


class TestRejoin:
    """A pause splits a question; the second half arrives before the reply is heard."""

    SPEECH = b"\x01\x01" * 1600
    QUIET = b"\x00" * 3200

    class _STT:
        def __init__(self, *texts: str) -> None:
            self.texts = list(texts)
            self.heard: list[bytes] = []

        def load_model(self) -> None:
            pass

        def begin(self) -> None:
            self.heard.append(b"")

        def add_audio(self, pcm: bytes) -> str:
            self.heard[-1] += pcm
            return "three words long"

        def end(self, *, final: bool = True) -> STTResult:
            return STTResult(text=self.texts.pop(0), confidence=0.9, is_final=final)

    class _VAD:
        threshold = 0.5

        def load_model(self) -> None:
            pass

        def process_frame(self, pcm: bytes) -> float:
            return 0.9 if any(pcm) else 0.0

    class _Processor:
        def __init__(self, route: str = "chat") -> None:
            self.last_agent = route
            self.asked: list[str] = []
            self.stored_as_unheard: list[bool] = []

        async def stream(self, text: str, *, speak: bool = True) -> AsyncIterator[str]:
            self.asked.append(text)
            try:
                await asyncio.sleep(1.5 if len(self.asked) == 1 else 0)
                yield "Here is the answer. "
            except (asyncio.CancelledError, GeneratorExit):
                self.stored_as_unheard.append(bool(current_session().unfinished_text))
                raise

    def _talk(self, monkeypatch, processor, *texts: str, resumed: bytes = SPEECH, turns: int = 2):
        from functools import partial

        from src.l1_frontend import webui_server
        from src.l2_speech.voice_session import VoiceSession

        monkeypatch.setattr(
            webui_server,
            "VoiceSession",
            partial(VoiceSession, provider="heuristic", silence_frames=6),
        )
        self.stt = self._STT(*texts)
        pipe = VoicePipeline(
            stt=cast(Any, self.stt),
            tts=_FakeTTS(),
            vad=self._VAD(),
            processor=processor,
        )

        def send(ws, pcm: bytes) -> None:
            frame = {"type": "user_audio", "sample_rate": 16000, "final": False}
            ws.send_text(json.dumps({**frame, "pcm": base64.b64encode(pcm).decode()}))

        with _client(pipe).websocket_connect("/ws") as ws:
            for pcm in [self.SPEECH] * 3 + [self.QUIET] * 2:
                send(ws, pcm)
            while not processor.asked:
                time.sleep(0.01)
            for pcm in [resumed] * 3 + [self.QUIET] * 3:
                send(ws, pcm)
            return [TestInterrupt._until_idle(ws) for _ in range(turns)]

    @staticmethod
    def _transcripts(frames) -> list[dict[str, Any]]:
        return [f for f in frames if f.get("is_final")]

    def test_both_halves_are_answered_as_one_question(self, monkeypatch):
        processor = self._Processor()
        first, second = self._talk(
            monkeypatch,
            processor,
            "What is the tallest?",
            "What is the tallest building in the world?",
        )
        # The second transcript is made from both halves, pause included.
        before, whole = self.stt.heard[:2]
        assert before == self.SPEECH * 3 + self.QUIET * 2
        assert whole == before + self.SPEECH * 3 + self.QUIET * 2
        assert processor.asked == [
            "What is the tallest?",
            "What is the tallest building in the world?",
        ]
        assert not [f for f in first if f["type"] == "agent_audio"]
        assert processor.stored_as_unheard == [True]
        [transcript] = self._transcripts(second)
        assert transcript["text"] == "What is the tallest building in the world?"
        assert transcript["replaces_previous"] is True
        assert [f for f in second if f["type"] == "agent_audio"]

    def test_a_noise_still_gets_the_first_half_answered(self, monkeypatch):
        processor = self._Processor()
        self._talk(monkeypatch, processor, "What is the tallest building?", "")
        assert processor.asked == ["What is the tallest building?"] * 2

    def test_quiet_does_not_drop_the_reply(self, monkeypatch):
        processor = self._Processor()
        [frames] = self._talk(monkeypatch, processor, "Hello there", resumed=self.QUIET, turns=1)
        assert processor.asked == ["Hello there"]
        assert [f for f in frames if f["type"] == "agent_audio"]

    def test_a_route_that_writes_is_never_asked_twice(self, monkeypatch):
        processor = self._Processor("memory_access")
        _, second = self._talk(monkeypatch, processor, "Remember my code is", "four four one")
        assert processor.asked == ["Remember my code is", "four four one"]
        assert "replaces_previous" not in self._transcripts(second)[0]

    def test_speech_long_after_the_question_is_a_new_turn(self, monkeypatch):
        from src.l1_frontend import webui_server

        monkeypatch.setattr(
            webui_server,
            "get_setting",
            lambda *keys, default=None: (
                0 if keys[-1] == "rejoin_within_ms" else get_setting(*keys, default=default)
            ),
        )
        processor = self._Processor()
        self._talk(monkeypatch, processor, "Research tea", "thanks a lot")
        assert processor.asked == ["Research tea", "thanks a lot"]


class TestConversationFrame:
    def test_replaces_what_the_session_remembers(self):
        seen: list[list[dict[str, str]]] = []

        async def processor(text: str) -> str:
            seen.append(current_session().conversation.messages())
            current_session().last_agent = "research"
            return text

        pipeline = VoicePipeline(processor=processor, tts=_FakeTTS())
        with _client(pipeline).websocket_connect("/ws") as ws:

            def ask() -> None:
                ws.send_text(json.dumps({"type": "user_text", "text": "hi.", "speak": False}))
                while json.loads(ws.receive_text()).get("state") != "idle":
                    pass

            turns: list[Any] = [
                ["my cat is Miso", "Nice name."],
                ["broken"],
                "junk",
                ["x" * 9000, 1],
            ]
            ws.send_text(json.dumps({"type": "conversation", "turns": turns}))
            ask()
            ws.send_text(json.dumps({"type": "conversation", "turns": []}))
            ask()
        assert [m["content"] for m in seen[0]] == ["my cat is Miso", "Nice name."]
        assert seen[1] == []


class TestMemoryEndpoints:
    def _own_client(self) -> TestClient:
        pipeline = VoicePipeline(processor=_echo_processor, tts=_FakeTTS())
        return TestClient(create_app(pipeline=pipeline), base_url="http://localhost:8000")

    def test_settings_are_guarded_and_checked(self):
        client = self._own_client()
        assert client.get("/settings", headers={"host": "evil.example"}).status_code == 403
        chosen = client.get("/settings").json()
        del chosen["providers"]
        assert client.put("/settings", json={**chosen, "address": "{x}"}).status_code == 422
        assert client.put("/settings", json={**chosen, "chat": "nobody"}).status_code == 422
        assert (
            client.put("/settings", json={**chosen, "address": "boss"}).json()["address"] == "boss"
        )

    @pytest.mark.parametrize("path", ["/health", "/artifacts/history", "/artifacts/a.py"])
    def test_other_hosts_cannot_read(self, path):
        assert self._own_client().get(path, headers={"host": "evil.example"}).status_code == 403

    def test_the_calendar_is_not_shown_to_other_sites(self):
        client = self._own_client()
        assert client.get("/briefing", headers={"host": "evil.example"}).status_code == 403

    def test_list_edit_and_delete_only_what_casper_stored(self):
        from src.l7_memory.vault_memory import VaultMemory

        vault = VaultMemory()
        vault.write_fact("My cat is Miso.")
        family = vault.vault_path / "Family.md"
        family.write_text("# Family\n\n- the user's own line\n", encoding="utf-8")
        vault.write_fact("My sister lives in Pune.", note="Family")
        client = self._own_client()

        facts = client.get("/memory").json()["facts"]
        assert facts == [
            {"note": "Family", "fact": "My sister lives in Pune."},
            {"note": "Casper Memory", "fact": "My cat is Miso."},
        ]
        edit = {**facts[1], "text": " My cat is\nMochi. "}
        assert client.put("/memory", json=edit).json()["fact"] == "My cat is Mochi."
        assert client.request("DELETE", "/memory", json=facts[0]).status_code == 200
        assert client.get("/memory").json()["facts"] == [
            {"note": "Casper Memory", "fact": "My cat is Mochi."}
        ]
        own = {"note": "Family", "fact": "the user's own line"}
        assert client.request("DELETE", "/memory", json=own).status_code == 404
        assert client.put("/memory", json={**edit, "text": " "}).status_code == 400
        assert "the user's own line" in family.read_text(encoding="utf-8")

    def test_other_sites_are_refused(self):
        client = self._own_client()
        evil = {"origin": "http://evil.test"}
        assert client.get("/memory", headers={"host": "evil.test"}).status_code == 403
        assert client.get("/memory", headers=evil).status_code == 403
        body = {"note": "Casper Memory", "fact": "x"}
        assert client.request("DELETE", "/memory", json=body, headers=evil).status_code == 403

    def test_a_fact_deleted_in_obsidian_is_gone(self):
        from src.l7_memory.vault_memory import VaultMemory

        path = VaultMemory().write_fact("My sister lives in Pune.", note="Family")
        path.write_text("# Family\n", encoding="utf-8")
        assert self._own_client().get("/memory").json() == {"facts": []}

    def test_a_deleted_fact_leaves_past_turns_too(self):
        from src.l7_memory.chroma_manager import ChromaManager
        from src.l7_memory.vault_memory import VaultMemory

        VaultMemory().write_fact("My cat is called Miso.")
        ChromaManager().add(
            "chat_history",
            ["User: my cat's name?\nCasper: Your cat is called Miso.", "User: what do cats eat?"],
            ["told", "other"],
            [{"intent": "x"}, {"intent": "x"}],
        )
        target = {"note": "Casper Memory", "fact": "My cat is called Miso."}
        assert self._own_client().request("DELETE", "/memory", json=target).status_code == 200
        assert ChromaManager().all_ids("chat_history") == ["other"]


class TestReminderFrames:
    def test_the_page_gets_the_list_and_a_ringing_item_until_dismissed(self, tmp_path, monkeypatch):
        from src.l5_orchestration import reminders

        monkeypatch.setattr(reminders, "default_db_path", lambda: tmp_path / "r.db")
        reminders.ReminderStore().add("timer", "pasta", 0)
        shown: list[list[str]] = []

        def broken(_script, args):
            shown.append(args)
            raise RuntimeError("no notification permission")

        monkeypatch.setattr(reminders, "run_jxa", broken)
        pipeline = VoicePipeline(processor=_echo_processor, tts=_FakeTTS())
        with (
            TestClient(create_app(pipeline=pipeline)) as client,
            client.websocket_connect("/ws") as ws,
        ):
            frame = ws.receive_json()
            assert frame["type"] == "reminders"
            [item] = frame["items"]
            assert item["state"] == "ringing" and item["say"] == "Time's up on your pasta timer."
            ws.send_json({"type": "reminder_dismiss", "id": item["id"]})
            assert ws.receive_json() == {"type": "reminders", "items": []}
        assert shown == [["Time's up on your pasta timer."]]


class TestOneVoiceForAReminder:
    def test_only_the_page_used_last_is_told_to_say_it(self, monkeypatch):
        """Two open pages both reading a reminder out sounds like an echo."""
        import asyncio

        from src.l1_frontend import webui_server

        sent: dict[Any, list[dict[str, object]]] = {}

        async def send(websocket, frame):
            sent[websocket] = frame["items"]

        ringing = [{"id": 1, "state": "ringing", "say": "Reminder to drink water."}]
        monkeypatch.setattr(webui_server, "_send", send)
        monkeypatch.setattr(webui_server, "_reminder_items", lambda: ringing)
        first: Any = "first"
        second: Any = "second"
        monkeypatch.setattr(
            webui_server, "_clients", {id(first): (first, []), id(second): (second, [])}
        )

        asyncio.run(webui_server._push_reminders())
        assert "say" in sent[second][0] and "say" not in sent[first][0]

        webui_server._mark_used(first, '{"type": "always_on"}')  # sent by the page itself
        assert next(reversed(webui_server._clients)) == id(second)
        webui_server._mark_used(first, '{"type": "user_text", "text": "hi"}')
        asyncio.run(webui_server._push_reminders())
        assert "say" in sent[first][0] and "say" not in sent[second][0]


class TestProgress:
    def test_steps_are_shown_and_an_interrupt_stops_the_worker(self):
        import threading

        from src.shared import progress

        release, stopped = threading.Event(), threading.Event()

        def work() -> None:
            progress.report("searching")
            release.wait(10)
            try:
                progress.report("writing")
            except progress.TurnCancelled:
                stopped.set()
                raise

        async def slow(text: str) -> str:
            await asyncio.to_thread(work)
            return text

        pipeline = VoicePipeline(processor=slow, tts=_FakeTTS())
        with TestClient(create_app(pipeline=pipeline)).websocket_connect("/ws") as ws:
            ws.send_json({"type": "user_text", "text": "look it up", "speak": False})
            assert ws.receive_json()["state"] == "processing"
            assert ws.receive_json() == {"type": "progress", "text": "Searching the web"}
            ws.send_json({"type": "interrupt"})
            assert ws.receive_json()["state"] == "idle"
            release.set()
            assert stopped.wait(5)


class TestDocumentFrames:
    def test_attach_reports_what_was_read_or_why_not(self):
        pipeline = VoicePipeline(processor=_echo_processor, tts=_FakeTTS())
        with TestClient(create_app(pipeline=pipeline)).websocket_connect("/ws") as ws:
            ws.send_json({"type": "document", "name": "a.txt", "data": "aGVsbG8="})
            assert ws.receive_json() == {
                "type": "document",
                "name": "a.txt",
                "pages": 0,
                "whole": True,
            }
            ws.send_json({"type": "document", "name": "a.pdf", "data": "aGVsbG8="})
            assert "couldn't open" in ws.receive_json()["error"]
