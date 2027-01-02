"""Unit tests for /ws frame handling resilience (checklist A5).

A failing pipeline must produce an ``error`` frame — not an exception that
kills the handler loop and leaves the client hanging. These tests call
``_handle_frame`` directly with a fake socket so a regression fails fast
instead of blocking on a receive.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any, cast

import pytest
from fastapi.websockets import WebSocket
from starlette.websockets import WebSocketDisconnect

from src.l1_frontend import webui_server
from src.l2_speech.voice_pipeline import VoicePipeline
from src.shared.data_structures import STTResult


class _FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_text(self, text: str) -> None:
        self.sent.append(text)


def _last_frame(ws: _FakeWebSocket) -> dict[str, Any]:
    assert ws.sent, "no frame was sent — client would hang"
    frame: dict[str, Any] = json.loads(ws.sent[-1])
    return frame


def _ws(ws: _FakeWebSocket) -> WebSocket:
    """Adapt the fake socket to the handler's WebSocket type."""
    return cast(WebSocket, ws)


class TestHandleFrameResilience:
    async def test_processor_failure_sends_error_frame(self):
        async def _boom(text: str) -> str:
            raise RuntimeError("osascript exploded")

        ws = _FakeWebSocket()
        pipe = VoicePipeline(processor=_boom)
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "set volume to 30"})
        )
        frame = _last_frame(ws)
        assert frame["type"] == "error"
        assert "exploded" in frame["text"]

    async def test_handler_recovers_after_failure(self, monkeypatch):
        async def _sometimes(text: str) -> str:
            if "volume" in text:
                raise RuntimeError("boom")
            return f"ok:{text}"

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return b"\x00" * 4

        ws = _FakeWebSocket()
        pipe = VoicePipeline(processor=_sometimes)
        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "set volume to 30"})
        )
        assert _last_frame(ws)["type"] == "error"
        # second frame on the same connection must work normally
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "hello"})
        )
        frames = [json.loads(m) for m in ws.sent]
        texts = [f for f in frames if f["type"] == "agent_text"]
        assert texts[-1]["text"] == "ok:hello"
        last = frames[-1]
        assert last["type"] == "status"
        assert last["state"] == "idle"

    async def test_malformed_json_sends_error_frame(self):
        ws = _FakeWebSocket()
        pipe = VoicePipeline(processor=None)
        await webui_server._handle_frame(_ws(ws), pipe, "not json {")
        frame = _last_frame(ws)
        assert frame["type"] == "error"

    async def test_success_path_unchanged(self, monkeypatch):
        async def _echo(text: str) -> str:
            return text

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return b"\x00" * 4

        ws = _FakeWebSocket()
        pipe = VoicePipeline(processor=_echo)
        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "hi"})
        )
        frames = [json.loads(m) for m in ws.sent]
        texts = [f for f in frames if f["type"] == "agent_text"]
        assert texts[0]["text"] == "hi"
        assert frames[-1] == {"type": "status", "state": "idle"}


class TestSessionIsolation:
    async def test_each_connection_handles_frames_in_its_own_session(self):
        from src.l5_orchestration.conversation import get_conversation_memory
        from src.l5_orchestration.session import new_session

        seen: list[object] = []

        async def processor(text: str) -> str:
            seen.append(get_conversation_memory())
            return "ok"

        pipe = VoicePipeline(processor=processor)
        first, second = new_session(), new_session()
        frame = json.dumps({"type": "user_text", "text": "hello", "speak": False})

        await webui_server._handle_frame(_ws(_FakeWebSocket()), pipe, frame, first)
        await webui_server._handle_frame(_ws(_FakeWebSocket()), pipe, frame, second)

        assert seen[0] is first.conversation
        assert seen[1] is second.conversation
        assert seen[0] is not seen[1]


class TestDisplayVsSpeech:
    async def test_agent_text_is_raw_and_tts_is_sanitized(self, monkeypatch):
        pipe = VoicePipeline(processor=None)

        async def fake_stream(text: str, *, speak: bool = True):
            yield "**Hi** 😊"

        monkeypatch.setattr(pipe, "stream_reply", fake_stream)
        spoken: list[str] = []

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            spoken.append(text)
            return b"\x00" * 4

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "hi"})
        )
        frames = [json.loads(m) for m in ws.sent]
        texts = [f["text"] for f in frames if f["type"] == "agent_text"]
        assert texts == ["**Hi** 😊"]
        assert spoken == ["Hi"]

    async def test_raw_code_text_reaches_client_with_newlines(self, monkeypatch):
        code = "```python\ndef f():\n    x = ''.join([])\n    return x\n```"
        reply = f"Here's the script:\n\n{code}\n\nIt ran successfully."

        async def processor(text: str) -> str:
            return reply

        pipe = VoicePipeline(processor=processor)

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return b"\x00" * 4

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "write code"})
        )
        frames = [json.loads(m) for m in ws.sent]
        texts = [f["text"] for f in frames if f["type"] == "agent_text"]
        assert code in texts

    async def test_route_is_attached_to_first_agent_text_frame(self, monkeypatch):
        pipe = VoicePipeline(processor=None)
        source = {"title": "Clove", "url": "https://en.wikipedia.org/wiki/Clove", "confidence": 0.9}
        processor = type(
            "FakeProcessor",
            (),
            {"last_agent": "coding", "last_sources": [source]},
        )()
        pipe.processor = processor

        async def fake_stream(text: str, *, speak: bool = True):
            processor.last_agent = "research"
            yield "A brief answer."
            yield "Another sentence."

        monkeypatch.setattr(pipe, "stream_reply", fake_stream)

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return b"\x00" * 4

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "research this"})
        )
        texts = [json.loads(m) for m in ws.sent if json.loads(m)["type"] == "agent_text"]
        assert texts[0]["agent"] == "research"
        assert texts[0]["sources"] == [source]
        assert "agent" not in texts[1]

    async def test_coding_artifact_attached_to_reply(self, monkeypatch):
        pipe = VoicePipeline(processor=None)
        artifact = {
            "name": "script.py",
            "url": "/artifacts/script.py",
            "task": "write a script",
            "created_at": "2026-11-20T00:00:00+00:00",
            "success": True,
            "output_preview": "ok",
        }
        processor = type(
            "FakeProcessor",
            (),
            {"last_agent": "coding", "last_artifact": artifact},
        )()
        pipe.processor = processor

        async def fake_stream(text: str, *, speak: bool = True):
            yield "Here's the script."

        monkeypatch.setattr(pipe, "stream_reply", fake_stream)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "write a script"})
        )
        frame = next(json.loads(m) for m in ws.sent if json.loads(m).get("agent") == "coding")
        assert frame["artifact"] == artifact

    async def test_coding_voice_speaks_summary_not_code(self, monkeypatch):
        from src.shared.utils import get_system_prompt

        pipe = VoicePipeline(processor=None)
        processor = type("FakeProcessor", (), {"last_agent": "coding"})()
        pipe.processor = processor
        code = "```python\ndef f():\n    return ''.join([])\n```"

        async def fake_stream(text: str, *, speak: bool = True):
            yield "Here's the script:"
            yield code
            yield "It ran successfully."

        monkeypatch.setattr(pipe, "stream_reply", fake_stream)
        spoken: list[str] = []

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            spoken.append(text)
            return b"\x00" * 4

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "write a script"})
        )
        frames = [json.loads(m) for m in ws.sent]
        agent_frames = [f for f in frames if f["type"] == "agent_text"]
        texts = [f["text"] for f in agent_frames]
        assert agent_frames[0]["agent"] == "coding"
        assert code in texts
        assert spoken == [get_system_prompt("agents", "coding", "spoken_summary")]


class TestReplySpeedConsistency:
    async def test_one_speed_for_all_sentences_in_reply(self, monkeypatch):
        """All sentences of one reply share a single jitter roll (C2)."""
        pipe = VoicePipeline(processor=None)
        monkeypatch.setattr(
            pipe,
            "transcribe_audio",
            lambda pcm, *, final=False: STTResult(
                text="Hi. Ok. Bye.", confidence=0.9, is_final=True
            ),
        )

        async def fake_stream(text: str, *, speak: bool = True):
            for sentence in ["Hi.", "Ok.", " Bye."]:
                yield sentence

        monkeypatch.setattr(pipe, "stream_reply", fake_stream)
        speeds: list[float] = []

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            speeds.append(speed)
            return b"\x00" * 10

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        rolls = iter([0.03, -0.03, 0.0])
        monkeypatch.setattr(
            "src.l2_speech.voice_pipeline.random.uniform",
            lambda a, b: next(rolls),
        )

        ws = _FakeWebSocket()
        frame = json.dumps(
            {
                "type": "user_audio",
                "pcm": base64.b64encode(b"\x00" * 10).decode("ascii"),
            }
        )
        await webui_server._handle_frame(_ws(ws), pipe, frame)

        assert len(speeds) == 3
        # neutral base 1.0 + FIRST roll 0.03 — later rolls must not be used
        assert speeds == [pytest.approx(1.03)] * 3
        types = [json.loads(m)["type"] for m in ws.sent]
        # processing → transcript → (sentence text → speaking → audio)
        # per sentence (speaking only once) → idle
        assert types == (
            ["status", "agent_text"]
            + ["agent_text", "status", "agent_audio"]
            + ["agent_text", "agent_audio"] * 2
            + ["status"]
        )


class TestTypedReplyStreams:
    async def test_user_text_streams_text_and_audio(self, monkeypatch):
        """A4: typed messages stream agent_audio like the mic path."""
        pipe = VoicePipeline(processor=None)
        speeds: list[float] = []

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            speeds.append(speed)
            return b"\x00" * 8

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        monkeypatch.setattr("src.l2_speech.voice_pipeline.random.uniform", lambda a, b: 0.0)

        ws = _FakeWebSocket()
        frame = json.dumps({"type": "user_text", "text": "Hi there. Bye now."})
        await webui_server._handle_frame(_ws(ws), pipe, frame)

        frames = [json.loads(m) for m in ws.sent]
        types = [f["type"] for f in frames]
        assert types == [
            "status",
            "agent_text",
            "status",
            "agent_audio",
            "agent_text",
            "agent_audio",
            "status",
        ]
        states = [f["state"] for f in frames if f["type"] == "status"]
        assert states == ["processing", "speaking", "idle"]
        texts = [f["text"] for f in frames if f["type"] == "agent_text"]
        assert texts == ["Hi there.", "Bye now."]
        audio = [f for f in frames if f["type"] == "agent_audio"]
        assert len(audio) == 2
        assert all(f["sample_rate"] == 24000 for f in audio)
        assert len(speeds) == 2  # every sentence synthesized

    async def test_user_text_speak_false_skips_audio(self, monkeypatch):
        """Typed chat can request text only: no TTS, no speaking status."""
        pipe = VoicePipeline(processor=None)
        synthesized: list[str] = []

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            synthesized.append(text)
            return b"\x00" * 8

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        ws = _FakeWebSocket()
        frame = json.dumps({"type": "user_text", "text": "Hi there. Bye now.", "speak": False})
        await webui_server._handle_frame(_ws(ws), pipe, frame)

        frames = [json.loads(m) for m in ws.sent]
        assert [f["type"] for f in frames] == [
            "status",
            "agent_text",
            "agent_text",
            "status",
        ]
        assert [f["state"] for f in frames if f["type"] == "status"] == [
            "processing",
            "idle",
        ]
        assert synthesized == []

    async def test_speak_false_asks_the_processor_for_the_whole_report(self):
        """A typed turn has no listening budget, so the report arrives whole."""
        report = "# Green tea\n\n" + " ".join(
            f"Point {index} explains one more effect of green tea." for index in range(20)
        )
        seen: list[bool] = []

        class ReportProcessor:
            last_agent = "research"

            async def stream(self, text: str, *, speak: bool = True):
                seen.append(speak)
                yield report

        pipe = VoicePipeline(processor=ReportProcessor())
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws),
            pipe,
            json.dumps({"type": "user_text", "text": "research green tea", "speak": False}),
        )

        frames = [json.loads(m) for m in ws.sent]
        texts = [f["text"] for f in frames if f["type"] == "agent_text"]
        assert seen == [False]
        # Nothing of the report is dropped; only sentence splitting differs.
        assert " ".join(report.split()) in " ".join(" ".join(texts).split())
        assert not [f for f in frames if f["type"] == "agent_audio"]

    async def test_user_text_accepts_legacy_content_field(self, monkeypatch):
        """A7: doc-compatible `content` alias still works."""
        pipe = VoicePipeline(processor=None)

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return b"\x00" * 8

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        ws = _FakeWebSocket()
        frame = json.dumps({"type": "user_text", "content": "Hello."})
        await webui_server._handle_frame(_ws(ws), pipe, frame)
        frames = [json.loads(m) for m in ws.sent]
        texts = [f["text"] for f in frames if f["type"] == "agent_text"]
        assert texts == ["Hello."]
        assert any(f["type"] == "agent_audio" for f in frames)


class TestErrorFrameShape:
    async def test_unknown_type_includes_code_and_text(self):
        pipe = VoicePipeline(processor=None)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(_ws(ws), pipe, json.dumps({"type": "bogus"}))
        frames = [json.loads(m) for m in ws.sent]
        assert len(frames) == 1
        assert frames[0]["type"] == "error"
        assert "bogus" in frames[0]["text"]
        assert frames[0]["code"] == "FRONTEND_BAD_FRAME_003"


class TestLatencyMetric:
    async def test_first_audio_emits_metric_with_both_timestamps(self, monkeypatch, caplog):
        """D5: first-audio latency must be observable (both timestamps)."""
        pipe = VoicePipeline(processor=None)

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return b"\x00" * 8

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        with caplog.at_level(logging.INFO, logger="casper.l1"):
            await webui_server._handle_frame(
                _ws(_FakeWebSocket()),
                pipe,
                json.dumps({"type": "user_text", "text": "Hi. Bye."}),
            )
        records = [r for r in caplog.records if getattr(r, "metric", None) == "first_audio_ms"]
        assert len(records) == 1  # one metric per reply, not per sentence
        record = records[0]
        assert record.started_at <= record.first_audio_at
        assert record.value_ms == pytest.approx((record.first_audio_at - record.started_at) * 1000)


class TestStreamingAudioFrames:
    async def test_partial_then_final_transcript_and_reply(self, monkeypatch):
        import struct

        from src.l2_speech.voice_session import VoiceSession
        from src.tests.unit.test_voice_session import FakeSTT, FakeVAD

        def settings(section, key, default=None):
            if section == "vad":
                return {
                    "min_speech_frames": 1,
                    "silence_frames_end": 1,
                    "short_utterance_words": 0,
                }.get(key, default)
            return default

        monkeypatch.setattr("src.l2_speech.voice_session.get_setting", settings)
        monkeypatch.setattr("src.l1_frontend.webui_server.VoiceSession", VoiceSession)

        pipe = VoicePipeline(processor=None)
        monkeypatch.setattr(pipe, "stt", FakeSTT())
        monkeypatch.setattr(pipe, "vad", FakeVAD())

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return b"\x00" * 8

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)

        speech = struct.pack("<512h", *([100] * 512))
        silence = struct.pack("<512h", *([0] * 512))
        ws = _FakeWebSocket()
        base = base64.b64encode(speech).decode()
        quiet = base64.b64encode(silence).decode()

        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_audio", "pcm": base, "final": False})
        )
        partials = [json.loads(m) for m in ws.sent if json.loads(m).get("is_final") is False]
        assert partials and partials[-1]["text"] == "hel"

        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_audio", "pcm": quiet, "final": False})
        )
        frames = [json.loads(m) for m in ws.sent]
        final_transcript = [f for f in frames if f.get("is_final") is True]
        assert len(final_transcript) == 1
        assert final_transcript[0]["text"] == "hello casper"
        assert any(f["type"] == "agent_audio" for f in frames)


class TestBargeInFrame:
    async def test_interrupt_acknowledges_with_idle(self):
        pipe = VoicePipeline(processor=None)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(_ws(ws), pipe, json.dumps({"type": "interrupt"}))
        frames = [json.loads(m) for m in ws.sent]
        assert frames[-1] == {"type": "status", "state": "idle"}


class TestAlwaysOnFrames:
    async def test_wake_mode_audio_sends_wake_frame(self, monkeypatch):
        import struct

        from src.l2_speech.wake_session import WakeSession
        from src.tests.unit.test_wake_session import FakeWakeWordDetector

        created: list[WakeSession] = []

        def make_session() -> WakeSession:
            session = WakeSession(detector=FakeWakeWordDetector(trigger_after=1))
            created.append(session)
            return session

        monkeypatch.setattr(webui_server, "_wake_session", lambda pipe: make_session())
        pipe = VoicePipeline(processor=None)
        ws = _FakeWebSocket()
        pcm = base64.b64encode(struct.pack("<1280h", *([100] * 1280))).decode()

        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "always_on", "enabled": True})
        )
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_audio", "pcm": pcm, "mode": "wake"})
        )
        frames = [json.loads(m) for m in ws.sent]
        assert any(f.get("type") == "wake" for f in frames)
        assert len(created) == 1

    async def test_re_arming_drops_old_audio_and_wakes_again(self, monkeypatch):
        from src.l2_speech.wake_session import WakeSession
        from src.tests.unit.test_wake_session import FakeWakeWordDetector

        cancelled: list[bool] = []

        class Stale:
            def cancel(self) -> None:
                cancelled.append(True)

        monkeypatch.setattr(
            webui_server,
            "_wake_session",
            lambda pipe: WakeSession(detector=FakeWakeWordDetector(trigger_after=1)),
        )
        pipe = VoicePipeline(processor=None)
        ws = _FakeWebSocket()
        socket = _ws(ws)
        pcm = base64.b64encode(bytes(2560)).decode()
        arm = json.dumps({"type": "always_on", "enabled": True})
        hear = json.dumps({"type": "user_audio", "pcm": pcm, "mode": "wake"})

        await webui_server._handle_frame(socket, pipe, arm)
        await webui_server._handle_frame(socket, pipe, hear)
        monkeypatch.setitem(webui_server._sessions, id(socket), Stale())  # the quiet window
        await webui_server._handle_frame(socket, pipe, arm)
        await webui_server._handle_frame(socket, pipe, hear)

        wakes = [f for f in map(json.loads, ws.sent) if f["type"] == "wake"]
        assert len(wakes) == 2
        assert wakes[0]["follow_up_s"] > 4  # longer than a short question takes to finish
        assert cancelled == [True]
        assert id(socket) not in webui_server._sessions

    async def test_missing_model_reports_an_error_instead_of_listening(self, monkeypatch):
        monkeypatch.setattr(webui_server, "_wake_sessions", {})
        monkeypatch.setattr(
            "src.l2_speech.wake_word_detector.SpokenWakeDetector.load_model", lambda self: None
        )
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws),
            VoicePipeline(processor=None),
            json.dumps({"type": "always_on", "enabled": True}),
        )
        frames = [json.loads(m) for m in ws.sent]
        assert [f.get("code") or f.get("state") for f in frames] == [
            "WAKE_MODEL_MISSING_005",
            "idle",
        ]
        assert frames[0]["text"]
        assert webui_server._wake_sessions == {}

    async def test_disable_releases_wake_session(self, monkeypatch):
        monkeypatch.setattr(webui_server, "_wake_sessions", {})
        pipe = VoicePipeline(processor=None)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "always_on", "enabled": True})
        )
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "always_on", "enabled": False})
        )
        assert webui_server._wake_sessions == {}


@pytest.mark.parametrize(
    ("said", "ends"),
    [
        ("No that would be all thank you you can do", True),
        ("That's all.", True),
        ("Okay, bye.", True),
        ("Is that all you know?", False),
        ("Okay.", False),
        ("That is all wrong, try again", False),
    ],
)
def test_farewell(said, ends):
    assert webui_server._is_farewell(said) is ends


class TestOrigin:
    @pytest.mark.parametrize(
        ("origin", "host", "allowed"),
        [
            (None, "localhost:8000", True),
            ("http://localhost:8000", "localhost:8000", True),
            ("http://127.0.0.1:5174", "127.0.0.1:5174", True),
            ("http://my-mac.local:8000", "my-mac.local:8000", True),
            ("https://evil.example", "localhost:8000", False),
            ("http://localhost:3000", "localhost:8000", False),
            ("http://rebind.evil.example:8000", "rebind.evil.example:8000", False),
            ("null", "localhost:8000", False),
            ("http://[bad", "localhost:8000", False),
        ],
    )
    def test_only_the_own_page_may_connect(self, origin, host, allowed):
        assert webui_server._origin_allowed(origin, host) is allowed

    def test_foreign_site_is_refused_at_the_handshake(self):
        from fastapi.testclient import TestClient

        client = TestClient(webui_server.create_app(VoicePipeline(processor=None)))
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect("/ws", headers={"origin": "https://evil.example"}),
        ):
            pass


class TestVoicesEndpoint:
    def test_get_voices_returns_configured_shortlist(self, monkeypatch):
        from fastapi.testclient import TestClient

        from src.l1_frontend.webui_server import create_app

        pipe = VoicePipeline(processor=None)

        class FakeTTS:
            def list_voices(self) -> list[str]:
                return ["af_sky", "am_michael", "other"]

        monkeypatch.setattr(pipe, "tts", FakeTTS())
        # curated shortlist from config when available
        client = TestClient(create_app(pipeline=pipe))
        resp = client.get("/voices")
        assert resp.status_code == 200
        assert "af_sky" in resp.json()["voices"]

    def test_voices_are_provider_aware_and_case_insensitive(self, monkeypatch):
        from fastapi.testclient import TestClient

        from src.l1_frontend import webui_server

        pipe = VoicePipeline(processor=None)

        class FakeTTS:
            provider = "qwen3"

            def list_voices(self) -> list[str]:
                return ["ryan", "aiden", "dylan"]

        monkeypatch.setattr(pipe, "tts", FakeTTS())
        monkeypatch.setattr(
            webui_server,
            "get_setting",
            lambda *a, **kw: {"qwen3": ["Ryan", "Aiden", "Nobody"]},
        )
        client = TestClient(webui_server.create_app(pipeline=pipe))
        body = client.get("/voices").json()
        assert body["provider"] == "qwen3"
        assert body["voices"] == ["ryan", "aiden"]

    def test_voices_report_the_active_provider_after_a_fallback(self, monkeypatch):
        from fastapi.testclient import TestClient

        from src.l1_frontend import webui_server

        pipe = VoicePipeline(processor=None)

        class FakeTTS:
            provider = "qwen3"
            active_provider = "kokoro"

            def list_voices(self) -> list[str]:
                return ["af_sky", "bm_lewis"]

        monkeypatch.setattr(pipe, "tts", FakeTTS())
        monkeypatch.setattr(
            webui_server,
            "get_setting",
            lambda *a, **kw: {"kokoro": ["af_sky", "bm_lewis"], "qwen3": ["ryan"]},
        )
        client = TestClient(webui_server.create_app(pipeline=pipe))
        body = client.get("/voices").json()
        assert body["provider"] == "kokoro"
        assert body["voices"] == ["af_sky", "bm_lewis"]


class TestEmotionFrame:
    async def test_speaking_status_carries_emotion(self, monkeypatch):
        pipe = VoicePipeline(processor=None)

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return b"\x00" * 8

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "[joy] Hi."})
        )
        frames = [json.loads(m) for m in ws.sent]
        speaking = [f for f in frames if f.get("state") == "speaking"]
        assert len(speaking) == 1
        assert speaking[0]["emotion"] == "joy"


class TestMicFinalization:
    async def test_final_chunk_finalizes_active_streaming_session(self, monkeypatch):
        import struct

        from src.tests.unit.test_voice_session import FakeSTT, FakeVAD

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return b"\x00" * 8

        monkeypatch.setattr(webui_server, "_sessions", {})
        pipe = VoicePipeline(processor=None)
        monkeypatch.setattr(pipe, "stt", FakeSTT())
        monkeypatch.setattr(pipe, "vad", FakeVAD())
        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        speech = base64.b64encode(struct.pack("<512h", *([100] * 512))).decode()
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_audio", "pcm": speech, "final": False})
        )
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_audio", "pcm": "", "final": True})
        )
        frames = [json.loads(m) for m in ws.sent]
        finals = [f for f in frames if f.get("is_final") is True]
        assert len(finals) == 1
        assert finals[0]["text"] == "hello casper"


class TestSpokenFiller:
    async def test_slow_turn_speaks_one_filler_before_the_reply(self, monkeypatch):
        pipe = VoicePipeline(processor=None)

        async def slow_stream(text: str, *, speak: bool = True):
            await asyncio.sleep(0.2)
            yield "The answer."

        monkeypatch.setattr(pipe, "stream_reply", slow_stream)
        spoken: list[str] = []

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            spoken.append(text)
            return b"\x00" * 4

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        from src.shared.utils import get_setting as real_get_setting

        def fake_get_setting(*keys, default=None):
            if keys[:2] == ("audio", "reply_filler"):
                return {"enabled": True, "delay_s": 0.02, "text": "One moment."}
            return real_get_setting(*keys, default=default)

        monkeypatch.setattr("src.l1_frontend.webui_server.get_setting", fake_get_setting)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "research this"})
        )
        frames = [json.loads(m) for m in ws.sent]
        texts = [f for f in frames if f["type"] == "agent_text"]
        assert texts[0] == {"type": "agent_text", "text": "One moment.", "is_filler": True}
        assert texts[1]["text"] == "The answer."
        assert spoken == ["One moment.", "The answer."]

    async def test_fast_turn_never_speaks_a_filler(self, monkeypatch):
        pipe = VoicePipeline(processor=None)

        async def quick_stream(text: str, *, speak: bool = True):
            yield "The answer."

        monkeypatch.setattr(pipe, "stream_reply", quick_stream)
        spoken: list[str] = []

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            spoken.append(text)
            return b"\x00" * 4

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        from src.shared.utils import get_setting as real_get_setting

        def fake_get_setting(*keys, default=None):
            if keys[:2] == ("audio", "reply_filler"):
                return {"enabled": True, "delay_s": 5.0, "text": "One moment."}
            return real_get_setting(*keys, default=default)

        monkeypatch.setattr("src.l1_frontend.webui_server.get_setting", fake_get_setting)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "hi"})
        )
        frames = [json.loads(m) for m in ws.sent]
        assert not [f for f in frames if f.get("is_filler")]
        assert spoken == ["The answer."]

    async def test_long_audio_is_split_into_bounded_frames(self, monkeypatch):
        pipe = VoicePipeline(processor=None)

        async def quick_stream(text: str, *, speak: bool = True):
            yield "A very long answer."

        monkeypatch.setattr(pipe, "stream_reply", quick_stream)
        pcm = bytes(range(256)) * 469  # 120,064 bytes: 2.5 frames at 48,000

        async def fake_synth(text: str, *, speed: float = 1.0) -> bytes:
            return pcm

        monkeypatch.setattr(pipe, "synthesize_async", fake_synth)
        from src.shared.utils import get_setting as real_get_setting

        def fake_get_setting(*keys, default=None):
            if keys[:2] == ("audio", "pcm_chunk_bytes"):
                return 48000
            return real_get_setting(*keys, default=default)

        monkeypatch.setattr("src.l1_frontend.webui_server.get_setting", fake_get_setting)
        ws = _FakeWebSocket()
        await webui_server._handle_frame(
            _ws(ws), pipe, json.dumps({"type": "user_text", "text": "hi"})
        )
        frames = [json.loads(m) for m in ws.sent]
        audio = [base64.b64decode(f["pcm"]) for f in frames if f["type"] == "agent_audio"]
        assert len(audio) == 3
        assert all(len(chunk) <= 48000 for chunk in audio)
        assert b"".join(audio) == pcm
