"""Layer 1: Frontend & User Interfaces.

FastAPI backend for Open WebUI + WebSocket manager.
The ``/ws`` endpoint speaks the JSON message protocol (see
``src/l1_frontend/audio_stream.py`` for the audio chunk wire format).
"""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import json
import logging
import re
import sys
import threading
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketDisconnect

from src.l1_frontend.greetings import GreetingSelector
from src.l2_speech import backup_stt, voice_match
from src.l2_speech.vad_engine import FRAME_SAMPLES
from src.l2_speech.voice_pipeline import VoicePipeline
from src.l2_speech.voice_session import VoiceSession, is_backchannel
from src.l2_speech.wake_session import WakeSession
from src.l2_speech.wake_word_detector import SpokenWakeDetector
from src.l5_orchestration import briefing, chain, documents, reminders
from src.l5_orchestration.processor import make_orchestrator_processor
from src.l5_orchestration.session import (
    SessionState,
    current_session,
    new_session,
    session_scope,
)
from src.l6_agents.coding_agent.artifacts import get_artifact_store
from src.l6_agents.research import searxng_service
from src.l7_memory.user_profile import read_user_name
from src.l8_output.tts_engine import sanitize_for_speech
from src.shared import preferences, progress
from src.shared.data_structures import MessageType
from src.shared.error_codes import ErrorCodes
from src.shared.logging_config import get_logger
from src.shared.text_utils import split_first_clause
from src.shared.utils import get_env, get_setting, get_system_prompt, project_path

logger: logging.Logger = get_logger("casper.l1")

_pipeline: VoicePipeline | None = None
_greeting_selector = GreetingSelector()
_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
_sessions: dict[int, VoiceSession] = {}
_wake_sessions: dict[int, WakeSession] = {}
_other_voice: dict[int, float] = {}
_conversations: dict[int, SessionState] = {}
_turns: dict[int, asyncio.Task[None]] = {}
# Last = the page the user used last; only that one is told what to say aloud.
_clients: dict[int, tuple[WebSocket, list[dict[str, object]]]] = {}
# Frames a person causes, not ones a page sends by itself on loading.
_USED = ("user_text", "user_audio", "interrupt", "document", "reminder_dismiss")


@dataclass
class _UnheardTurn:
    """A spoken question whose reply has not become audible yet."""

    text: str
    audio: bytes
    started_at: float = field(default_factory=time.monotonic)
    speech_frames: int = 0


_unheard: dict[int, _UnheardTurn] = {}


def get_pipeline() -> VoicePipeline:
    """Return the process-wide voice pipeline (created lazily)."""
    global _pipeline
    if _pipeline is None:
        _pipeline = VoicePipeline(processor=make_orchestrator_processor())
    return _pipeline


def _origin_allowed(origin: str | None, host: str | None) -> bool:
    """Only Casper's own page may open ``/ws``; scripts send no Origin.

    Matching Origin to Host is not enough: a DNS-rebinding site controls both.
    It needs a domain name to do that, so only IPs, localhost and ``.local`` pass.
    """
    if origin is None:
        return True
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    return bool(host) and parsed.netloc.lower() == str(host).lower() and _host_allowed(host)


def _host_allowed(host: str | None) -> bool:
    try:
        name = urlsplit(f"//{host or ''}").hostname or ""
    except ValueError:
        return False
    if name == "localhost" or name.endswith(".local"):
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def _own_page_only(request: Request) -> None:
    """Guard for endpoints that show or change personal data.

    A same-origin GET carries no Origin, so a DNS-rebinding site is only
    recognisable by its Host.
    """
    host = request.headers.get("host")
    if not (_host_allowed(host) and _origin_allowed(request.headers.get("origin"), host)):
        raise HTTPException(status_code=403, detail="not allowed from this page")


_LINE = r"^[^{}\x00-\x1f]*$"  # one plain line; braces would be read as placeholders
_PROVIDER = f"^({'|'.join(preferences.PROVIDERS)})$"


class _Preferences(BaseModel):
    address: str = Field(max_length=40, pattern=_LINE)
    city: str = Field(max_length=80, pattern=_LINE)
    voice: str = Field(max_length=40, pattern=_LINE)
    chat: str = Field(pattern=_PROVIDER)
    coding: str = Field(pattern=_PROVIDER)
    research: str = Field(pattern=_PROVIDER)
    local_only: bool


class _Fact(BaseModel):
    note: str
    fact: str


class _FactEdit(_Fact):
    text: str = Field(max_length=500)


def _change_fact(target: _Fact, text: str | None) -> bool:
    """Rewrite a fact Casper stored, or remove it when ``text`` is None."""
    from src.l7_memory.memory_service import get_memory_service
    from src.l7_memory.vault_memory import VaultMemory

    vault = VaultMemory()
    if (target.note, target.fact) not in vault.fact_bullets(limit=sys.maxsize):
        return False
    if text is None:
        vault.remove_fact(target.note, target.fact)
    else:
        vault.write_fact(text, note=target.note, replace=target.fact)
    get_memory_service().refresh_canvases()
    return True


def _reminder_items() -> list[dict[str, object]]:
    """Ring what is due, then everything waiting or ringing."""
    for due in reminders.due_now():  # each is returned once
        threading.Thread(
            target=reminders.notify, args=(reminders.ringing_text(due),), daemon=True
        ).start()
    items = []
    for reminder in reminders.ReminderStore().all():
        item = reminder.public()
        if reminder.state == reminders.RINGING:
            item["say"] = reminders.ringing_text(reminder)[:200]  # the /tts limit
        items.append(item)
    return items


async def _push_reminders() -> None:
    """Send each connected page the list whenever it changes."""
    ringing = await asyncio.to_thread(_reminder_items)
    speaker = next(reversed(_clients), None)
    for key, (websocket, sent) in list(_clients.items()):
        # Every open page shows a reminder; one of them says it, or they echo.
        items = (
            ringing
            if key == speaker
            else [
                {name: value for name, value in item.items() if name != "say"} for item in ringing
            ]
        )
        if items == sent:
            continue
        _clients[key] = (websocket, items)
        try:
            await _send(websocket, {"type": "reminders", "items": items})
        except Exception as exc:  # noqa: BLE001 — that page is going away
            logger.debug("Reminders not sent: %s", exc)


async def _watch_reminders() -> None:
    while True:
        try:
            await _push_reminders()
        except Exception:
            logger.exception("Reminder check failed")
        await asyncio.sleep(float(get_setting("reminders", "poll_seconds", default=1)))


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    watcher = asyncio.create_task(_watch_reminders())
    try:
        yield
    finally:
        watcher.cancel()
        await asyncio.to_thread(searxng_service.stop)


def create_app(pipeline: VoicePipeline | None = None) -> FastAPI:
    """Build the FastAPI application with WebSocket endpoints."""
    global _pipeline
    if pipeline is not None:
        _pipeline = pipeline
    app = FastAPI(title="Casper Backend", version="0.1.0", lifespan=_lifespan)

    @app.get("/voices")
    async def voices() -> dict[str, object]:
        """Available TTS voices (B4) for the settings UI, per active provider."""
        tts = get_pipeline().tts
        available = list(getattr(tts, "list_voices", list)())
        provider = str(getattr(tts, "active_provider", None) or getattr(tts, "provider", "kokoro"))
        shortlist = get_setting("audio", "voice_shortlist", default={}) or {}
        if isinstance(shortlist, dict):
            configured = list(shortlist.get(provider, []))
        else:  # one-release back-compat: a flat list was the Kokoro shortlist
            configured = list(shortlist) if provider == "kokoro" else []
        if available:
            # Qwen3 reports speakers lowercase ('ryan') while config may use
            # 'Ryan'; match case-insensitively and return the model's names.
            by_name = {v.lower(): v for v in available}
            curated = [by_name[v.lower()] for v in configured if v.lower() in by_name]
        else:
            curated = configured
        return {"voices": curated or available, "provider": provider}

    @app.get("/health", dependencies=[Depends(_own_page_only)])
    async def health() -> dict[str, object]:
        """Liveness + dependency readiness for the sidebar."""
        import httpx

        name = read_user_name() or str(get_setting("ui", "fallback_name", default=""))
        greeting = _greeting_selector.select(name=name)
        ollama_port = int(get_setting("ports", "ollama", default=11434))
        try:
            async with httpx.AsyncClient(timeout=1.0) as client:
                response = await client.get(f"http://127.0.0.1:{ollama_port}/api/tags")
                ollama_ok = response.status_code == 200
        except Exception:  # noqa: BLE001 — health probe must never fail the endpoint
            ollama_ok = False
        tts = get_pipeline().tts
        turn_provider = str(get_setting("turn_detector", "provider", default="heuristic"))
        turn_model = str(get_setting("turn_detector", "model_path", default="") or "")
        turn_detector = (
            "smart_turn"
            if turn_provider == "smart_turn" and turn_model and project_path(turn_model).is_file()
            else "heuristic"
        )
        # Provider matrix + today's spend: an expired key or a spent quota is
        # the most likely reason a turn stops answering (P3).
        try:
            from src.l3_llm.gateway import gateway_status

            llm = await asyncio.to_thread(gateway_status)
        except Exception:  # noqa: BLE001 — health probe must never fail the endpoint
            llm = {}
        return {
            "status": "ok",
            "user_name": name,
            "greeting": greeting,
            "llm": llm,
            "services": {
                "ollama": "ready" if ollama_ok else "offline",
                "stt": "ready" if getattr(get_pipeline().stt, "loaded", False) else "cold",
                "tts": "ready" if getattr(tts, "loaded", False) else "cold",
                "tts_provider": str(
                    getattr(tts, "active_provider", None) or getattr(tts, "provider", "kokoro")
                ),
                "tts_model": str(getattr(tts, "model_id", "")),
                "tts_voice": str(getattr(tts, "voice", "")),
                "turn_detector": turn_detector,
            },
        }

    @app.post("/tts", dependencies=[Depends(_own_page_only)])
    async def synthesize_text(payload: dict[str, object]) -> dict[str, object]:
        """Synthesize a short one-shot line (used for the startup greeting)."""
        text = str(payload.get("text", "")).strip()
        if not text or len(text) > 200:
            raise HTTPException(status_code=400, detail="text must be 1-200 characters")
        pipe = get_pipeline()
        sample_rate = int(get_setting("audio", "tts_sample_rate", default=24000))
        await asyncio.to_thread(pipe.tts.load_model)
        pcm = await asyncio.to_thread(pipe.tts.synthesize, text)
        if not pcm:
            raise HTTPException(status_code=503, detail="TTS unavailable")
        return {"pcm": base64.b64encode(pcm).decode("ascii"), "sample_rate": sample_rate}

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        """Serve the single React frontend (built with `npm run build`)."""
        index_file = _DIST / "index.html"
        if not index_file.is_file():
            return HTMLResponse(
                "<h1>Casper frontend not built</h1>"
                "<p>Run <code>npm run build</code> in <code>frontend/</code>.</p>",
                status_code=503,
            )
        return HTMLResponse(index_file.read_text(encoding="utf-8"))

    @app.get("/vrm/{asset_path:path}")
    async def vrm_asset(asset_path: str) -> FileResponse:
        """Serve a configured VRM model from the built frontend (E6)."""
        root = (_DIST / "vrm").resolve()
        target = (root / asset_path).resolve()
        if root != target and root not in target.parents or not target.is_file():
            raise HTTPException(status_code=404, detail="not found")
        return FileResponse(target)

    @app.get("/favicon.svg")
    @app.get("/icons.svg")
    async def root_static(request: Request) -> FileResponse:
        name = "favicon.svg" if request.url.path.endswith("favicon.svg") else "icons.svg"
        target = (_DIST / name).resolve()
        if not target.is_file():
            raise HTTPException(status_code=404, detail="not found")
        return FileResponse(target)

    @app.get("/assets/{asset_path:path}")
    async def assets(asset_path: str) -> FileResponse:
        """Serve hashed Vite assets; reject anything outside dist/assets."""
        root = (_DIST / "assets").resolve()
        target = (root / asset_path).resolve()
        if root != target and root not in target.parents:
            raise HTTPException(status_code=404, detail="not found")
        if not target.is_file():
            raise HTTPException(status_code=404, detail="not found")
        return FileResponse(target)

    @app.get("/briefing", dependencies=[Depends(_own_page_only)])
    async def today() -> dict[str, Any]:
        return await asyncio.to_thread(briefing.briefing)

    @app.get("/settings", dependencies=[Depends(_own_page_only)])
    async def choices() -> dict[str, Any]:
        return await asyncio.to_thread(preferences.read)

    @app.put("/settings", dependencies=[Depends(_own_page_only)])
    async def save_choices(chosen: _Preferences) -> dict[str, Any]:
        await asyncio.to_thread(preferences.save, chosen.model_dump())
        return await asyncio.to_thread(preferences.read)

    @app.get("/memory", dependencies=[Depends(_own_page_only)])
    async def memory_facts() -> dict[str, object]:
        """Every fact Casper stored about the user, newest first."""
        from src.l7_memory.vault_memory import VaultMemory

        facts = await asyncio.to_thread(lambda: VaultMemory().fact_bullets(limit=sys.maxsize))
        return {"facts": [{"note": note, "fact": fact} for note, fact in reversed(facts)]}

    @app.put("/memory", dependencies=[Depends(_own_page_only)])
    async def edit_fact(edit: _FactEdit) -> dict[str, object]:
        text = " ".join(edit.text.split())
        if not text:
            raise HTTPException(status_code=400, detail="the fact is empty")
        if not await asyncio.to_thread(_change_fact, edit, text):
            raise HTTPException(status_code=404, detail="fact not found")
        return {"note": edit.note, "fact": text}

    @app.delete("/memory", dependencies=[Depends(_own_page_only)])
    async def forget_fact(target: _Fact) -> dict[str, object]:
        if not await asyncio.to_thread(_change_fact, target, None):
            raise HTTPException(status_code=404, detail="fact not found")
        return {"forgotten": target.fact}

    @app.get("/artifacts/history", dependencies=[Depends(_own_page_only)])
    async def artifact_history() -> dict[str, object]:
        """Recent generated scripts with run outcomes."""
        return {"artifacts": get_artifact_store().history()}

    @app.get("/artifacts/{name}", dependencies=[Depends(_own_page_only)])
    async def artifact_file(name: str) -> FileResponse:
        """Download a generated script recorded in the run history."""
        path = get_artifact_store().path_for(name)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail="artifact not found")
        return FileResponse(path, media_type="text/x-python", filename=name)

    @app.websocket("/ws")
    async def ws_endpoint(websocket: WebSocket) -> None:
        if not _origin_allowed(websocket.headers.get("origin"), websocket.headers.get("host")):
            logger.warning("Rejected WebSocket from origin %s", websocket.headers.get("origin"))
            await websocket.close(code=1008)
            return
        await websocket.accept()
        # One conversation per connection: a second client, or the same client
        # after a reload, must not inherit the previous conversation.
        conversation = new_session()
        _conversations[id(websocket)] = conversation
        # An empty list is not news to a page that has just opened.
        _clients[id(websocket)] = (websocket, [])
        logger.info("WebSocket connected (session %d)", conversation.session_id)
        pipe = get_pipeline()
        # Frames are handled one at a time, but read continuously: an interrupt
        # has to reach a reply that is still being generated.
        frames: asyncio.Queue[str] = asyncio.Queue()

        async def handle_frames() -> None:
            while True:
                await _handle_frame(websocket, pipe, await frames.get(), conversation)

        worker = asyncio.create_task(handle_frames())
        checks: set[asyncio.Task[None]] = set()
        try:
            while True:
                frame = await websocket.receive_text()
                heard = _barge_clip(frame)
                if heard is not None:
                    clip, long = heard
                    # Not queued: the reply it is about may still be running.
                    check = asyncio.create_task(
                        _judge_barge_in(
                            websocket,
                            pipe,
                            clip,
                            asked=bool(conversation.pending_actions),
                            long=long,
                        )
                    )
                    checks.add(check)
                    check.add_done_callback(checks.discard)
                    continue
                _mark_used(websocket, frame)
                _rejoin_if_resumed(websocket, pipe, frame, conversation)
                if not (_is_interrupt(frame) and _cancel_turn(websocket)):
                    frames.put_nowait(frame)
        except WebSocketDisconnect:
            logger.info("WebSocket disconnected (session %d)", conversation.session_id)
        except Exception:
            logger.exception("WebSocket handler error")
        finally:
            turn = _cancel_turn(websocket)
            worker.cancel()
            _sessions.pop(id(websocket), None)
            _wake_sessions.pop(id(websocket), None)
            _other_voice.pop(id(websocket), None)
            _conversations.pop(id(websocket), None)
            _clients.pop(id(websocket), None)
            await asyncio.wait({worker, turn} if turn else {worker})

    return app


def _is_interrupt(frame: str) -> bool:
    try:
        payload = json.loads(frame)
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("type") == "interrupt"


def _mark_used(websocket: WebSocket, frame: str) -> None:
    """Move this page to the end of ``_clients`` when the user does something on it."""
    try:
        used = json.loads(frame).get("type") in _USED
    except (ValueError, AttributeError):
        return
    if used and (client := _clients.pop(id(websocket), None)) is not None:
        _clients[id(websocket)] = client


def _barge_clip(frame: str) -> tuple[bytes, bool] | None:
    """A ``barge_check`` frame's audio and whether the speech is still going."""
    try:
        payload = json.loads(frame)
        if payload["type"] != "barge_check":
            return None
        return base64.b64decode(payload["pcm"]), bool(payload.get("long"))
    except (ValueError, KeyError, TypeError):
        return None  # the worker reports malformed frames


async def _judge_barge_in(
    websocket: WebSocket,
    pipe: VoicePipeline,
    clip: bytes,
    *,
    asked: bool = False,
    long: bool = False,
) -> None:
    """Tell the client whether what was said over Casper should stop it."""

    def hear() -> str:
        pipe.load_models()
        return backup_stt.fix_spelling(str(pipe.stt.transcribe(clip, final=True).text))

    try:
        other = await asyncio.to_thread(voice_match.someone_else, clip)
        # A scrap too short to judge, just after another voice, is still theirs.
        key, now = id(websocket), time.monotonic()
        if other is None:
            other = not long and now - _other_voice.get(key, float("-inf")) < float(
                get_setting("voice_match", "same_speaker_s", default=3)
            )
        elif other:
            _other_voice[key] = now
        else:
            _other_voice.pop(key, None)
        # Long speech is never a "mm-hmm": only whose voice it is matters.
        text = await asyncio.to_thread(hear) if other or not long else ""
        if other:
            stop = _is_stop_word(text)
        else:
            # "Yes" is a mm-hmm over a story, and an answer over "shall I?".
            stop = long or not is_backchannel(text) or (asked and chain.answers(text))
        logger.info("Heard over the reply: %r (%s)", text[:60], "stop" if stop else "carry on")
    except Exception:
        logger.exception("Could not check a barge-in; stopping the reply")
        stop = True
    await _send(websocket, {"type": "barge_verdict", "interrupt": stop})


def _is_stop_word(text: str) -> bool:
    """Words that stop a reply whoever says them, in case the voice match is wrong."""
    words = get_setting("voice_match", "always_stop", default=[]) or []
    return bool(set(re.findall(r"[a-z]+", text.lower())) & {str(w) for w in words})


def _is_farewell(text: str) -> bool:
    said = " ".join(re.findall(r"[a-z']+", text.lower()))
    pattern = str(get_setting("wake_word", "farewell_pattern", default=""))
    return bool(pattern) and re.search(pattern, said) is not None


def _wake_session(pipe: VoicePipeline) -> WakeSession:
    if get_setting("wake_word", "engine", default="model") != "words":
        return WakeSession()

    def hear(clip: bytes) -> str:
        pipe.load_models()
        return str(pipe.stt.transcribe(clip, final=True).text)

    return WakeSession(SpokenWakeDetector(hear))


def _cancel_turn(websocket: WebSocket) -> asyncio.Task[None] | None:
    """Stop this connection's reply, if one is running."""
    turn = _turns.pop(id(websocket), None)
    if turn is not None:
        turn.cancel()
    return turn


def _rejoin_if_resumed(
    websocket: WebSocket, pipe: VoicePipeline, frame: str, conversation: SessionState
) -> None:
    """Drop an unheard reply when the user carries on with the question.

    The frame is still queued afterwards and the first half's audio is kept, so
    the next turn transcribes the whole question without a gap.
    """
    key = id(websocket)
    unheard = _unheard.get(key)
    if unheard is None:
        return
    within_s = float(get_setting("turn_detector", "rejoin_within_ms", default=0)) / 1000
    if time.monotonic() - unheard.started_at > within_s:
        return
    try:
        payload = json.loads(frame)
        if payload["type"] != MessageType.USER_AUDIO.value or payload.get("final", True):
            return
        if payload.get("mode") == "wake":
            return
        pcm = base64.b64decode(payload["pcm"])
    except (ValueError, KeyError, TypeError):
        return  # the worker reports malformed frames
    needed = int(get_setting("vad", "min_speech_frames", default=5))
    vad: Any = pipe.vad
    size = FRAME_SAMPLES * 2
    for start in range(0, len(pcm) - size + 1, size):
        speech = vad.process_frame(pcm[start : start + size]) > vad.threshold
        unheard.speech_frames = unheard.speech_frames + 1 if speech else 0
        if unheard.speech_frames >= needed:
            break
    else:
        return
    with session_scope(conversation):
        route = getattr(getattr(pipe, "processor", None), "last_agent", None)
    if route and route not in (get_setting("turn_detector", "rejoin_routes", default=[]) or []):
        return
    if _cancel_turn(websocket) is not None:
        del _unheard[key]
        conversation.unfinished_text = unheard.text
        conversation.unfinished_audio = unheard.audio
        logger.info("Speech resumed before the reply: rejoining %r", unheard.text[:60])


def _forget_unfinished(conversation: SessionState) -> None:
    conversation.unfinished_text = ""
    conversation.unfinished_audio = b""


async def _start_speaking(websocket: WebSocket, emotion: str) -> None:
    """Announce audible speech; from here on only an interrupt stops it."""
    unheard = _unheard.get(id(websocket))
    if unheard is not None and unheard.speech_frames:
        # The mic is hearing something right now: wait for the verdict, which
        # cancels this reply if the user is still asking.
        frame_s = FRAME_SAMPLES / int(get_setting("audio", "sample_rate", default=16000))
        await asyncio.sleep(frame_s * int(get_setting("vad", "min_speech_frames", default=5)))
    _unheard.pop(id(websocket), None)
    await _send(
        websocket,
        {"type": MessageType.STATUS.value, "state": "speaking", "emotion": emotion},
    )


async def _run_turn(
    websocket: WebSocket,
    pipe: VoicePipeline,
    text: str,
    started_at: float,
    *,
    speak: bool = True,
    heard: bytes = b"",
) -> None:
    """Stream one reply as a task that ``_cancel_turn`` can stop.

    Returns only once the reply has fully stopped, so the ``idle`` that follows
    is always the last frame of the turn.
    """
    key = id(websocket)
    turn = asyncio.create_task(_stream_reply(websocket, pipe, text, started_at, speak=speak))
    _turns[key] = turn
    if heard:
        _unheard[key] = _UnheardTurn(text, heard)
    try:
        await asyncio.wait({turn})
    finally:
        _unheard.pop(key, None)
        if _turns.get(key) is turn:
            del _turns[key]
    if turn.cancelled():
        logger.info("Reply interrupted by the client")
        return
    turn.result()


async def _handle_frame(
    websocket: WebSocket,
    pipe: VoicePipeline,
    frame: str,
    conversation: SessionState | None = None,
) -> None:
    """Handle one inbound frame; never raise — always answer the client."""
    session = conversation if conversation is not None else current_session()
    try:
        with session_scope(session):
            await _process_frame(websocket, pipe, frame)
    except WebSocketDisconnect:
        raise
    except Exception as exc:
        logger.exception("Frame handling failed")
        detail = (str(exc) or exc.__class__.__name__)[:300]
        try:
            await websocket.send_text(
                json.dumps(
                    {
                        "type": MessageType.ERROR.value,
                        "text": detail,
                        "code": ErrorCodes.FRONTEND_FRAME_FAILED_004,
                    }
                )
            )
        except Exception:
            logger.debug("Could not deliver error frame", exc_info=True)


async def _send(websocket: WebSocket, payload: dict[str, object]) -> None:
    await websocket.send_text(json.dumps(payload))


async def _send_audio(websocket: WebSocket, pcm: bytes, sample_rate: int) -> None:
    """Send PCM in bounded frames.

    One long sentence could carry >1 MiB of audio in a single WebSocket frame,
    which clients reject as "message too big" (measured: a 48 s reply).
    """
    size = max(2, int(get_setting("audio", "pcm_chunk_bytes", default=48000)))
    for start in range(0, len(pcm), size):
        chunk = pcm[start : start + size]
        if not chunk:
            continue
        await _send(
            websocket,
            {
                "type": MessageType.AGENT_AUDIO.value,
                "sample_rate": sample_rate,
                "pcm": base64.b64encode(chunk).decode("ascii"),
            },
        )


async def _stream_reply(
    websocket: WebSocket,
    pipe: VoicePipeline,
    text: str,
    started_at: float,
    *,
    speak: bool = True,
) -> None:
    """Stream one reply: per-sentence ``agent_text`` + ``agent_audio``.

    Sends ``status: speaking`` before the first audio frame so the client
    can distinguish "processing" from "audible". Emits one structured
    ``first_audio_ms`` metric with both timestamps (D5 latency budget).
    """
    sample_rate = int(get_setting("audio", "tts_sample_rate", default=24000))
    streamed: list[str] = []
    speaking = False
    route_sent = False
    speech_override: str | None = None
    spoken_done = False
    first_clause_chars = int(get_setting("audio", "first_clause_min_chars", default=0))

    # A provider 429 (or a slow research pass) can leave the user in silence for
    # 15-20 s. One short spoken line after ``delay_s`` covers it; it never enters
    # the reply text, the stored turn, or the latency metric.
    filler_cfg = get_setting("audio", "reply_filler", default={}) or {}
    if not isinstance(filler_cfg, dict):
        filler_cfg = {}
    filler_text = str(filler_cfg.get("text") or "").strip()
    filler_enabled = speak and bool(filler_cfg.get("enabled", True))
    filler_enabled = filler_enabled and bool(filler_text)
    filler_delay_s = float(filler_cfg.get("delay_s", 4.0))
    filler_sent = False

    async def speak_filler() -> None:
        audio = await pipe.synthesize_async(filler_text, speed=pipe.emotion_speed())
        await _send(
            websocket,
            {
                "type": MessageType.AGENT_TEXT.value,
                "text": filler_text,
                "is_filler": True,
            },
        )
        if not audio:
            return
        await _start_speaking(websocket, pipe.current_emotion)
        logger.info(
            "spoken filler after %.1f ms",
            (time.perf_counter() - started_at) * 1000,
            extra={
                "metric": "filler_audio_ms",
                "value_ms": (time.perf_counter() - started_at) * 1000,
            },
        )
        await _send_audio(websocket, audio, sample_rate)

    turn_progress = progress.track()

    async def show_progress() -> None:
        shown = ""
        while True:
            await asyncio.sleep(0.25)
            if turn_progress.text != shown:
                shown = turn_progress.text
                await _send(websocket, {"type": "progress", "text": shown})

    watcher = asyncio.create_task(show_progress())

    # Iterated by hand so the wait for the first sentence is interruptible by
    # the filler timer; frames are only ever sent from this coroutine, so the
    # filler can never interleave with real audio.
    segments = pipe.stream_reply(text, speak=speak)
    pending: asyncio.Future[str] = asyncio.ensure_future(segments.__anext__())
    try:
        while True:
            timeout = filler_delay_s if filler_enabled and not filler_sent else None
            done, _ = await asyncio.wait({pending}, timeout=timeout)
            if not done:
                filler_sent = True
                await speak_filler()
                continue
            try:
                sentence = pending.result()
            except StopAsyncIteration:
                break
            streamed.append(sentence)
            frame: dict[str, object] = {
                "type": MessageType.AGENT_TEXT.value,
                "text": sentence,
            }
            if not route_sent:
                route_sent = True
                processor = getattr(pipe, "processor", None)
                route = getattr(processor, "last_agent", None) if processor is not None else None
                if route:
                    frame["agent"] = route
                    sources = getattr(processor, "last_sources", None) if processor else None
                    if route == "research" and sources:
                        frame["sources"] = sources
                    artifact = getattr(processor, "last_artifact", None) if processor else None
                    if route == "coding" and artifact:
                        frame["artifact"] = artifact
                    if route == "coding" and speak:
                        speech_override = get_system_prompt("agents", "coding", "spoken_summary")
            await _send(websocket, frame)
            if not speak or spoken_done:
                pending = asyncio.ensure_future(segments.__anext__())
                continue
            spoken = (speech_override or sanitize_for_speech(sentence)).strip()
            if not spoken:
                pending = asyncio.ensure_future(segments.__anext__())
                continue
            if speech_override:
                spoken_done = True
            speed = pipe.emotion_speed()
            parts = [spoken] if speaking else split_first_clause(spoken, first_clause_chars)
            for part in parts:
                async with aclosing(
                    cast(
                        AsyncGenerator[bytes, None],
                        pipe.synthesize_stream_async(part, speed=speed),
                    )
                ) as chunks:
                    async for speech in chunks:
                        if not speech:
                            continue
                        if not speaking:
                            await _start_speaking(websocket, pipe.current_emotion)
                            speaking = True
                            first_audio_at = time.perf_counter()
                            logger.info(
                                "first audio after %.1f ms",
                                (first_audio_at - started_at) * 1000,
                                extra={
                                    "metric": "first_audio_ms",
                                    "value_ms": (first_audio_at - started_at) * 1000,
                                    "started_at": started_at,
                                    "first_audio_at": first_audio_at,
                                },
                            )
                        await _send_audio(websocket, speech, sample_rate)
            pending = asyncio.ensure_future(segments.__anext__())
    finally:
        # Also covers a turn past its deadline, whose thread is still working.
        turn_progress.cancelled.set()
        watcher.cancel()
        if not pending.done():
            pending.cancel()
            try:
                await pending
            except (asyncio.CancelledError, StopAsyncIteration):
                pass
        close = getattr(segments, "aclose", None)
        if callable(close):
            await close()
    if streamed:
        logger.info(
            "LLM reply (%d chars, emotion=%s): %s",
            sum(len(s) for s in streamed),
            pipe.current_emotion,
            " ".join(streamed),
        )


async def _attach_document(websocket: WebSocket, payload: dict[str, Any]) -> None:
    """Keep the file's text for this conversation; no ``data`` removes it."""
    session = current_session()
    session.document = None
    if not payload.get("data"):
        return
    name = str(payload.get("name") or "file")
    reply: dict[str, object] = {"type": "document", "name": name}
    try:
        data = base64.b64decode(payload["data"])
        session.document = await asyncio.to_thread(documents.read, name, data)
    except documents.UnreadableDocument as exc:
        reply["error"] = get_system_prompt("system_messages", str(exc))
    except ValueError:
        reply["error"] = get_system_prompt("system_messages", "document_damaged")
    else:
        reply.update(pages=session.document.pages, whole=documents.fits(session.document))
    await _send(websocket, reply)


async def _process_frame(websocket: WebSocket, pipe: VoicePipeline, frame: str) -> None:
    payload = json.loads(frame)
    msg_type = payload.get("type", "")
    started_at = time.perf_counter()
    if msg_type == MessageType.USER_TEXT.value:
        raw = payload.get("text")
        if raw is None:
            raw = payload.get("content", "")  # legacy doc field name
        text = str(raw)
        speak = bool(payload.get("speak", True))
        _forget_unfinished(current_session())
        await _send(websocket, {"type": MessageType.STATUS.value, "state": "processing"})
        await _run_turn(websocket, pipe, text, started_at, speak=speak)
        await _send(websocket, {"type": MessageType.STATUS.value, "state": "idle"})
    elif msg_type == "reminder_dismiss":
        reminder_id = payload.get("id")
        if isinstance(reminder_id, int):
            await asyncio.to_thread(reminders.ReminderStore().remove, reminder_id)
    elif msg_type == "document":
        await _attach_document(websocket, payload)
    elif msg_type == "conversation":
        # A new chat, or a saved one the user reopened.
        current_session().restart(
            payload.get("turns"), keep_document=bool(payload.get("keep_document"))
        )
    elif msg_type == "always_on":
        key = id(websocket)
        # Nothing heard before this belongs to the next question.
        stale = _sessions.pop(key, None)
        if stale is not None:
            stale.cancel()
        _forget_unfinished(current_session())
        if payload.get("enabled"):
            wake = _wake_session(pipe)
            if not await asyncio.to_thread(wake.prepare):
                await _send(
                    websocket,
                    {
                        "type": MessageType.ERROR.value,
                        "code": ErrorCodes.WAKE_MODEL_MISSING_005,
                        "text": get_system_prompt("system_messages", "wake_model_missing"),
                    },
                )
                await _send(websocket, {"type": MessageType.STATUS.value, "state": "idle"})
                return
            _wake_sessions[key] = wake
            await _send(websocket, {"type": MessageType.STATUS.value, "state": "listening"})
        else:
            _wake_sessions.pop(key, None)
            await _send(websocket, {"type": MessageType.STATUS.value, "state": "idle"})
    elif msg_type == MessageType.USER_AUDIO.value:
        pcm = base64.b64decode(payload.get("pcm", ""))
        if payload.get("mode") == "wake":
            listener = _wake_sessions.get(id(websocket))
            if listener is None:
                return
            # Once woken, audio the page sent before it heard so is part of the question.
            if not listener.triggered:
                if not await asyncio.to_thread(listener.add_pcm, pcm):
                    return
                follow_up_s = float(get_setting("wake_word", "follow_up_s", default=8))
                await _send(websocket, {"type": "wake", "follow_up_s": follow_up_s})
                await _send(websocket, {"type": MessageType.STATUS.value, "state": "listening"})
                pcm = listener.question
                if not pcm:
                    return
        if payload.get("final", True) is False:
            # Streaming chunks: partial transcripts + VAD endpointing.
            key = id(websocket)
            session = _sessions.get(key)
            if session is None:
                conversation = current_session()
                session = _sessions[key] = VoiceSession(pipe, earlier=conversation.unfinished_audio)
                conversation.unfinished_audio = b""
                if conversation.unfinished_text:
                    # The VAD hears this audio a second time and may score it a
                    # frame or two lower; the question must still end.
                    session.min_speech_frames = max(1, session.min_speech_frames - 2)
            partial, result = await session.add_pcm_async(pcm)
            if partial and partial != session.last_sent_partial:
                session.last_sent_partial = partial
                await _send(
                    websocket,
                    {
                        "type": MessageType.AGENT_TEXT.value,
                        "text": partial,
                        "is_final": False,
                    },
                )
            if result is None:
                return  # still speaking — wait for more chunks or the endpoint
            _sessions.pop(key, None)
        else:
            # If this connection has a live streaming turn, finalize it with
            # the client's stop signal; otherwise treat as a one-shot clip.
            session = _sessions.pop(id(websocket), None)
            if session is not None:
                result = session.finish()
            elif pcm:
                result = pipe.transcribe_audio(pcm, final=True)
            else:
                await _send(websocket, {"type": MessageType.STATUS.value, "state": "idle"})
                return
        await _send(websocket, {"type": MessageType.STATUS.value, "state": "processing"})
        transcript: dict[str, object] = {
            "type": MessageType.AGENT_TEXT.value,
            "text": result.text,
            "confidence": result.confidence,
            "is_final": True,
        }
        text = result.text
        conversation = current_session()
        if conversation.unfinished_text:
            text = result.text if result.text.strip() else conversation.unfinished_text
            transcript.update(text=text, replaces_previous=True)
            conversation.unfinished_text = ""
        await _send(websocket, transcript)
        if text.strip():
            heard = bytes(session.audio) if session is not None else b""
            await _run_turn(websocket, pipe, text, started_at, heard=heard)
        if _is_farewell(text):
            await _send(websocket, {"type": "farewell"})
        await _send(websocket, {"type": MessageType.STATUS.value, "state": "idle"})
    elif msg_type == "interrupt":
        # No reply is running (``_cancel_turn`` handles that case): the user cut
        # off audio that was already sent. Drop what the mic heard before it.
        session = _sessions.pop(id(websocket), None)
        if session is not None:
            session.cancel()
        _forget_unfinished(current_session())
        logger.info("Barge-in interrupt from client")
        await _send(websocket, {"type": MessageType.STATUS.value, "state": "idle"})
    else:
        await _send(
            websocket,
            {
                "type": MessageType.ERROR.value,
                "text": f"unknown type: {msg_type}",
                "code": ErrorCodes.FRONTEND_BAD_FRAME_003,
            },
        )


async def start_server(stop_event: asyncio.Event | None = None) -> None:
    """Run the Uvicorn server (importable by src/main.py).

    ``stop_event`` (optional) lets the caller trigger a graceful shutdown in
    addition to Uvicorn's own SIGINT/SIGTERM handling: setting it signals the
    server to stop serving and return, so ``main.py`` can flush memory.
    """
    import uvicorn

    port = int(get_setting("ports", "backend", default=8000))
    # `or`: uvicorn binds every interface when the host is an empty string.
    host = get_env("BACKEND_HOST").strip() or "127.0.0.1"
    app = create_app()
    config = uvicorn.Config(app, host=host, port=port, ws="auto")
    server = uvicorn.Server(config)
    serve_task = asyncio.ensure_future(server.serve())
    if stop_event is not None:
        stop_wait = asyncio.ensure_future(stop_event.wait())
        try:
            await asyncio.wait({serve_task, stop_wait}, return_when=asyncio.FIRST_COMPLETED)
            if not serve_task.done():
                server.should_exit = True
                try:
                    await asyncio.wait_for(asyncio.shield(serve_task), timeout=5.0)
                except TimeoutError:
                    logger.warning("Graceful shutdown timed out — forcing server exit")
                    server.force_exit = True
                    await serve_task
        finally:
            if not stop_wait.done():
                stop_wait.cancel()
