"""Unit tests for the L1 frontend surface.

Covers the audio-chunk wire format, waveform data for the UI, the broadcast
fan-out and the HTTP endpoints (``/health``, ``/tts``, static assets,
artifacts) that the React client depends on.
"""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any, Self

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.l1_frontend import types as frontend_types
from src.l1_frontend import webui_server
from src.l1_frontend.audio_stream import decode_audio_chunk, encode_audio_chunk
from src.l1_frontend.waveform_visualizer import compute_waveform, normalize_amplitude
from src.l1_frontend.websocket_manager import WebSocketManager, manager
from src.l2_speech.voice_pipeline import VoicePipeline
from src.shared.data_structures import AudioChunk, MessageType


class TestAudioFrameProtocol:
    def test_round_trips_through_the_wire_format(self):
        chunk = AudioChunk(timestamp_ms=120, sample_rate=16000, pcm_bytes=b"\x01\x02")
        frame = encode_audio_chunk(chunk)
        payload = json.loads(frame)
        assert payload["type"] == MessageType.USER_AUDIO.value
        assert payload["timestamp_ms"] == 120
        assert payload["sample_rate"] == 16000
        assert base64.b64decode(payload["pcm"]) == b"\x01\x02"
        assert decode_audio_chunk(frame) == chunk

    def test_pcm_is_base64_ascii_not_raw_bytes(self):
        payload = json.loads(
            encode_audio_chunk(AudioChunk(timestamp_ms=0, sample_rate=16000, pcm_bytes=b"\xff\xfe"))
        )
        payload["pcm"].encode("ascii")
        assert base64.b64decode(payload["pcm"]) == b"\xff\xfe"

    def test_decode_rejects_a_frame_missing_fields(self):
        with pytest.raises(KeyError):
            decode_audio_chunk(json.dumps({"type": "user_audio"}))


def test_layer_types_reexport_the_shared_structures():
    assert set(frontend_types.__all__) == {"AudioChunk", "MessageType"}
    assert frontend_types.AudioChunk is AudioChunk
    assert frontend_types.MessageType.USER_AUDIO.value == "user_audio"


class TestWaveformVisualizer:
    def test_envelope_has_one_point_per_window(self):
        pcm = np.full(16000, 100, dtype=np.int16)
        data = compute_waveform(pcm, window_ms=50, sample_rate=16000)
        assert data["sample_rate"] == 16000
        assert len(data["envelope"]) == 20
        assert data["envelope"][0] == pytest.approx(100.0)

    def test_short_buffer_still_yields_one_point(self):
        data = compute_waveform(np.array([100, -100, 100, -100], dtype=np.int16), window_ms=50)
        assert len(data["envelope"]) == 1
        assert data["envelope"][0] == pytest.approx(100.0)

    def test_silence_is_flat(self):
        data = compute_waveform(np.zeros(800, dtype=np.int16), window_ms=50)
        assert data["envelope"] == [0.0]

    def test_amplitude_is_clamped_between_zero_and_one(self):
        assert normalize_amplitude(0.0) == 0.0
        assert normalize_amplitude(32768.0) == pytest.approx(1.0)
        assert normalize_amplitude(10**9) == 1.0
        assert 0.0 < normalize_amplitude(1000.0) < 1.0


class TestWebSocketManager:
    def test_register_and_unregister_track_clients(self):
        ws_manager = WebSocketManager()
        queue = ws_manager.register()
        assert queue.maxsize == 100
        assert ws_manager._clients == {queue}
        ws_manager.unregister(queue)
        assert ws_manager._clients == set()

    def test_unregister_unknown_queue_is_a_noop(self):
        ws_manager = WebSocketManager()
        ws_manager.unregister(asyncio.Queue())
        assert ws_manager._clients == set()

    async def test_broadcast_reaches_every_registered_client(self):
        ws_manager = WebSocketManager()
        first, second = ws_manager.register(), ws_manager.register()
        await ws_manager.broadcast({"type": "status", "state": "idle"})
        for queue in (first, second):
            assert json.loads(queue.get_nowait()) == {"type": "status", "state": "idle"}

    async def test_broadcast_waits_for_a_full_client_queue(self):
        ws_manager = WebSocketManager()
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=1)
        ws_manager._clients.add(queue)
        queue.put_nowait("stale")

        task = asyncio.ensure_future(ws_manager.broadcast({"type": "wake"}))
        await asyncio.sleep(0)
        assert not task.done()  # backpressure, not a dropped message

        assert queue.get_nowait() == "stale"
        await asyncio.wait_for(task, timeout=1)
        assert json.loads(queue.get_nowait()) == {"type": "wake"}

    def test_module_level_manager_exists(self):
        assert isinstance(manager, WebSocketManager)


class _FakeTTS:
    provider = "kokoro"
    loaded = True
    model_id = "kokoro-82m"
    voice = "bm_lewis"

    def __init__(self, audio: bytes = b"\x01\x02") -> None:
        self.audio = audio
        self.synthesized: list[str] = []

    def list_voices(self) -> list[str]:
        return ["af_sky"]

    def load_model(self) -> None:
        self.loaded = True

    def synthesize(self, text: str) -> bytes:
        self.synthesized.append(text)
        return self.audio


class _ReadyOllama:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def get(self, url: str) -> Any:
        return type("_Response", (), {"status_code": 200})()


class _OfflineOllama(_ReadyOllama):
    async def get(self, url: str) -> Any:
        raise RuntimeError("connection refused")


class _FakeArtifactStore:
    def __init__(self, path: Any) -> None:
        self.path = path

    def history(self) -> list[dict[str, Any]]:
        return [{"name": "script.py", "success": True}]

    def path_for(self, name: str) -> Any:
        return self.path if name == "script.py" else None


@pytest.fixture
def tts() -> _FakeTTS:
    return _FakeTTS()


@pytest.fixture
def dist(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(webui_server, "_DIST", tmp_path)
    return tmp_path


@pytest.fixture
def client(dist: Any, tts: _FakeTTS, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    pipe = VoicePipeline(processor=None)
    monkeypatch.setattr(pipe, "tts", tts)
    monkeypatch.setattr(pipe, "stt", type("_STT", (), {"loaded": False})())
    monkeypatch.setattr(webui_server, "_pipeline", pipe)
    monkeypatch.setattr(webui_server, "read_user_name", lambda: "Rishi")
    return TestClient(webui_server.create_app(pipeline=pipe), base_url="http://localhost:8000")


class TestHealthEndpoint:
    def test_reports_every_dependency(self, client: TestClient, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(httpx, "AsyncClient", _ReadyOllama)
        body = client.get("/health").json()

        assert body["status"] == "ok"
        assert body["user_name"] == "Rishi"
        assert isinstance(body["greeting"], str) and body["greeting"]
        services = body["services"]
        assert services["ollama"] == "ready"
        assert services["stt"] == "cold"
        assert services["tts"] == "ready"
        assert services["tts_provider"] == "kokoro"
        assert services["tts_model"] == "kokoro-82m"
        assert services["tts_voice"] == "bm_lewis"
        assert services["turn_detector"] in {"smart_turn", "heuristic"}
        # P3: the provider matrix and today's spend ride on /health, because an
        # expired key or a spent quota is the likeliest reason a turn goes quiet.
        llm = body["llm"]
        assert llm["mode"] in {"litellm", "legacy"}
        assert next(entry["provider"] for entry in llm["chain"]) == "gemini"
        assert "cost_usd" in llm["spend"]

    def test_health_survives_an_unavailable_gateway(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        def explode() -> dict[str, object]:
            raise RuntimeError("ledger missing")

        monkeypatch.setattr("src.l3_llm.gateway.gateway_status", explode)
        body = client.get("/health").json()

        assert body["status"] == "ok"
        assert body["llm"] == {}

    def test_unreachable_ollama_is_offline_not_an_error(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(httpx, "AsyncClient", _OfflineOllama)
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["services"]["ollama"] == "offline"


class TestTtsEndpoint:
    def test_returns_pcm_and_sample_rate(self, client: TestClient, tts: _FakeTTS):
        response = client.post("/tts", json={"text": "Good evening."})
        assert response.status_code == 200
        body = response.json()
        assert base64.b64decode(body["pcm"]) == tts.audio
        assert body["sample_rate"] == 24000
        assert tts.synthesized == ["Good evening."]

    @pytest.mark.parametrize("text", ["", "   ", "x" * 201])
    def test_rejects_empty_or_overlong_text(self, client: TestClient, text: str):
        assert client.post("/tts", json={"text": text}).status_code == 400

    def test_unavailable_tts_is_a_503(self, dist: Any, monkeypatch: pytest.MonkeyPatch):
        pipe = VoicePipeline(processor=None)
        monkeypatch.setattr(pipe, "tts", _FakeTTS(audio=b""))
        monkeypatch.setattr(webui_server, "_pipeline", pipe)
        client = TestClient(
            webui_server.create_app(pipeline=pipe), base_url="http://localhost:8000"
        )
        assert client.post("/tts", json={"text": "hi"}).status_code == 503


class TestStaticEndpoints:
    def test_index_is_served_when_the_frontend_is_built(self, client: TestClient, dist: Any):
        (dist / "index.html").write_text("<html>casper</html>", encoding="utf-8")
        response = client.get("/")
        assert response.status_code == 200
        assert "casper" in response.text

    def test_missing_build_explains_how_to_build(self, client: TestClient):
        response = client.get("/")
        assert response.status_code == 503
        assert "npm run build" in response.text

    def test_vrm_asset_is_served_from_dist(self, client: TestClient, dist: Any):
        vrm = dist / "vrm" / "avatar.vrm"
        vrm.parent.mkdir()
        vrm.write_bytes(b"vrm")
        assert client.get("/vrm/avatar.vrm").content == b"vrm"
        assert client.get("/vrm/missing.vrm").status_code == 404
        assert client.get("/vrm/../../etc/passwd").status_code == 404

    def test_assets_are_served_and_traversal_is_refused(self, client: TestClient, dist: Any):
        asset = dist / "assets" / "app.js"
        asset.parent.mkdir()
        asset.write_text("console.log(1)", encoding="utf-8")
        assert client.get("/assets/app.js").content == b"console.log(1)"
        assert client.get("/assets/nope.js").status_code == 404
        assert client.get("/assets/../../etc/passwd").status_code == 404

    @pytest.mark.parametrize("name", ["favicon.svg", "icons.svg"])
    def test_svg_assets_answer_404_when_absent(self, client: TestClient, name: str):
        assert client.get(f"/{name}").status_code == 404

    def test_svg_assets_are_served(self, client: TestClient, dist: Any):
        (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
        (dist / "icons.svg").write_text("<svg>icons</svg>", encoding="utf-8")
        assert client.get("/favicon.svg").content == b"<svg/>"
        assert client.get("/icons.svg").content == b"<svg>icons</svg>"


class TestArtifactEndpoints:
    def test_history_lists_recorded_runs(
        self, client: TestClient, dist: Any, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(webui_server, "get_artifact_store", lambda: _FakeArtifactStore(None))
        body = client.get("/artifacts/history").json()
        assert body["artifacts"] == [{"name": "script.py", "success": True}]

    def test_known_artifact_downloads(
        self, client: TestClient, dist: Any, monkeypatch: pytest.MonkeyPatch
    ):
        path = dist / "script.py"
        path.write_text("print('hi')", encoding="utf-8")
        monkeypatch.setattr(webui_server, "get_artifact_store", lambda: _FakeArtifactStore(path))
        response = client.get("/artifacts/script.py")
        assert response.status_code == 200
        assert response.content == b"print('hi')"

    def test_unknown_artifact_is_404(
        self, client: TestClient, dist: Any, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(webui_server, "get_artifact_store", lambda: _FakeArtifactStore(None))
        assert client.get("/artifacts/other.py").status_code == 404


def test_pipeline_is_created_lazily_once(monkeypatch: pytest.MonkeyPatch):
    created: list[object] = []

    class _FakePipeline:
        def __init__(self, processor: object = None) -> None:
            created.append(self)

    monkeypatch.setattr(webui_server, "_pipeline", None)
    monkeypatch.setattr(webui_server, "VoicePipeline", _FakePipeline)
    monkeypatch.setattr(webui_server, "make_orchestrator_processor", lambda: None)

    first = webui_server.get_pipeline()
    assert webui_server.get_pipeline() is first
    assert len(created) == 1


class TestStartServer:
    """`start_server` schedules uvicorn and honours an optional stop event."""

    def _install_uvicorn(self, monkeypatch: pytest.MonkeyPatch, server_cls: type) -> list[Any]:
        import uvicorn

        instances: list[Any] = []

        class _Config:
            def __init__(self, app: Any, host: str, port: int, ws: str) -> None:
                self.app = app

        def server_factory(config: _Config) -> Any:
            instance = server_cls(config)
            instances.append(instance)
            return instance

        monkeypatch.setattr(uvicorn, "Config", _Config)
        monkeypatch.setattr(uvicorn, "Server", server_factory)
        monkeypatch.setattr(webui_server, "get_setting", lambda *args, **kwargs: 8000)
        return instances

    def test_returns_when_serve_completes_without_a_stop_event(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        class _Immediate:
            def __init__(self, config: Any) -> None:
                self.should_exit = False
                self.force_exit = False
                self.served = False

            async def serve(self) -> None:
                self.served = True

        instances = self._install_uvicorn(monkeypatch, _Immediate)
        asyncio.run(webui_server.start_server())
        assert len(instances) == 1
        assert instances[0].served is True

    def test_stop_event_releases_a_hanging_serve(self, monkeypatch: pytest.MonkeyPatch):
        class _Hanging:
            def __init__(self, config: Any) -> None:
                self.should_exit = False
                self.force_exit = False

            async def serve(self) -> None:
                while not self.should_exit:
                    await asyncio.sleep(0.01)

        instances = self._install_uvicorn(monkeypatch, _Hanging)
        stop_event = asyncio.Event()
        stop_event.set()

        async def run() -> None:
            await webui_server.start_server(stop_event=stop_event)

        asyncio.run(run())

        assert len(instances) == 1
        assert instances[0].should_exit is True
        assert instances[0].force_exit is False

    def test_stop_event_with_an_immediate_serve_returns_cleanly(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        class _Immediate:
            def __init__(self, config: Any) -> None:
                self.should_exit = False
                self.force_exit = False
                self.served = False

            async def serve(self) -> None:
                self.served = True

        instances = self._install_uvicorn(monkeypatch, _Immediate)
        stop_event = asyncio.Event()
        stop_event.set()

        async def run() -> None:
            await webui_server.start_server(stop_event=stop_event)

        asyncio.run(run())

        assert len(instances) == 1
        assert instances[0].served is True

    def test_stop_event_is_cancelled_when_serve_finishes_first(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        class _Immediate:
            def __init__(self, config: Any) -> None:
                self.should_exit = False
                self.force_exit = False
                self.served = False

            async def serve(self) -> None:
                self.served = True

        instances = self._install_uvicorn(monkeypatch, _Immediate)
        stop_event = asyncio.Event()  # never set

        async def run() -> None:
            await webui_server.start_server(stop_event=stop_event)

        asyncio.run(run())

        assert len(instances) == 1
        assert instances[0].served is True
        # start_server returned even though the stop event was never set:
        # the pending stop_wait is cancelled in the finally block.
        assert not stop_event.is_set()
