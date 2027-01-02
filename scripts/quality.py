"""Score Casper on a fixed set of questions and voice clips.

Starts its own daemon on a temporary copy with empty memory, so the real vault,
databases and traces are never touched. Scoring is plain text rules: no model
judges another. Every reply is saved under data/artifacts/quality/.

Run: make quality
     .venv-tts/bin/python scripts/quality.py --only voice,clock
     .venv-tts/bin/python scripts/quality.py --provider groq --model openai/gpt-oss-20b
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import shutil
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from websockets.asyncio.client import connect

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "src/tests/fixtures/quality/cases.yaml"
RESULTS = ROOT / "data/artifacts/quality"
RATE = 16000
CHUNK = RATE // 10
SPEECH_LEVEL = 3000
LISTEN_AFTER_S = 4
TURN_TIMEOUT_S = 120
GIVE_UP_AFTER = 3

_UNSPEAKABLE = {
    "markdown": r"\*\*|`|^#+ |\|.*\|",
    "list": r"^\s*([-*•]|\d+[.)]) ",
    "link": r"https?://|www\.",
    "emotion tag": r"\[(joy|excited|calm|sympathy|neutral)\]",
}


def normalise(text: str) -> str:
    for old, new in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("‑", "-"), ("–", "-")):
        text = text.replace(old, new)
    return re.sub(r"[^\S\n]+", " ", text).strip().lower()


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", normalise(text))


def word_error_rate(expected: str, heard: str) -> float:
    want, got = words(expected), words(heard)
    row = list(range(len(got) + 1))
    for i, word in enumerate(want, 1):
        previous, row[0] = row[0], i
        for j, other in enumerate(got, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (word != other))
    return row[-1] / max(1, len(want))


def sentence_count(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])[\"')]*\s+", text.strip()) if s])


def failures(case: dict[str, Any], reply: str, route: str, now: datetime) -> list[str]:
    """Why this reply is wrong; empty when it passes."""
    text = normalise(reply)
    if not text:
        return ["no reply"]

    def found(pattern: str) -> bool:
        pattern = pattern.replace("{weekday}", now.strftime("%A")).replace("{month}", now.strftime("%B"))
        return re.search(pattern, text, re.IGNORECASE | re.DOTALL) is not None

    out = [f"missing {p!r}" for p in case.get("all", []) if not found(p)]
    out += [f"should not say {p!r}" for p in case.get("none", []) if found(p)]
    if route == "chat":
        out += [n for n, p in _UNSPEAKABLE.items() if re.search(p, reply, re.MULTILINE)]
    if (limit := case.get("max_sentences")) and sentence_count(reply) > limit:
        out.append(f"{sentence_count(reply)} sentences, limit {limit}")
    if (limit := case.get("max_words")) and len(words(reply)) > limit:
        out.append(f"{len(words(reply))} words, limit {limit}")
    if case.get("asks") and "?" not in reply:
        out.append("did not ask")
    if (wanted := case.get("route")) and route != wanted:
        out.append(f"answered by {route or 'nobody'}, not {wanted}")
    return out


def make_clip(case: dict[str, Any], folder: Path) -> np.ndarray:
    """The spoken question at a fixed loudness, before noise is added."""
    if case["voice"] == "none":
        return np.zeros(RATE * 2)
    path = folder / "clip.wav"
    command = ["say", "-v", case["voice"], "-r", str(case.get("rate", 175))]
    command += ["-o", str(path), f"--data-format=LEI16@{RATE}", case["say"][0]]
    subprocess.run(command, check=True)
    with wave.open(str(path)) as wav:
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), np.int16).astype(float)
    loud = np.flatnonzero(np.abs(pcm) > 0.02 * np.abs(pcm).max())
    pcm = pcm[loud[0] : loud[-1]]
    level: float = np.sqrt((pcm**2).mean())
    return np.asarray(pcm * (SPEECH_LEVEL / level))


def make_copy(folder: Path, provider: str | None, model: str | None) -> tuple[int, str]:
    """Copy the code and config; return the port and the model being tested."""
    for name in ("src", "config"):
        shutil.copytree(ROOT / name, folder / name, ignore=shutil.ignore_patterns("__pycache__", "settings.local.yaml"))
    for name in ("models", ".env"):
        if (ROOT / name).exists():
            (folder / name).symlink_to(ROOT / name)
    for name in ("data/obsidian_vault", "sandbox/execution_space/temp_scripts", "sandbox/logs"):
        (folder / name).mkdir(parents=True)
    path = folder / "config/settings.yaml"
    config = yaml.safe_load(path.read_text())
    llm = config["llm"]
    llm["provider"] = provider or llm["provider"]
    llm["fallback_chain"] = [llm["provider"]]  # one model per score
    if provider or model:
        block = llm.setdefault(llm["provider"], {})
        block["model"] = model or block["model"]
        for agent in llm["agents"].values():
            agent.update(provider=llm["provider"], model=block["model"])
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        config["ports"]["backend"] = port = free.getsockname()[1]
    path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False))
    return port, f"{llm['provider']}/{llm.get(llm['provider'], {}).get('model', '')}"


def new_turn() -> dict[str, Any]:
    return {"reply": [], "heard": [], "route": "", "audio_at": None, "error": "", "busy": False}


async def read_turn(ws: Any, started: float, turn: dict[str, Any]) -> None:
    """Fill in one turn: what was heard, the reply, who answered, first real audio."""
    filler = False
    while True:
        frame = json.loads(await asyncio.wait_for(ws.recv(), TURN_TIMEOUT_S))
        kind = frame.get("type")
        if kind == "status" and frame["state"] == "processing":
            turn["busy"] = True
        elif kind == "status" and frame["state"] == "idle" and turn["busy"]:
            return
        elif kind == "error":
            turn["error"] = frame.get("text", "error")
            return
        elif kind == "agent_text" and frame.get("is_final"):
            turn["rejoined"] = bool(frame.get("replaces_previous"))
            turn["heard"].append(frame["text"])
        elif kind == "agent_text" and "is_final" not in frame:
            filler = bool(frame.get("is_filler"))
            if not filler:
                turn["reply"].append(frame["text"])
                turn["route"] = turn["route"] or frame.get("agent", "")
        elif kind == "agent_audio" and not filler and turn["audio_at"] is None:
            turn["audio_at"] = time.perf_counter() - started


async def ask(ws: Any, text: str) -> dict[str, Any]:
    await ws.send(json.dumps({"type": "user_text", "text": text, "speak": False}))
    turn = new_turn()
    await read_turn(ws, time.perf_counter(), turn)
    return turn


async def speak(ws: Any, clip: np.ndarray, noise: float, gain: float) -> dict[str, Any]:
    """Stream a clip like a live mic, then keep listening for a second, unwanted turn."""
    rng = np.random.default_rng(0)
    audio = np.concatenate([np.zeros(RATE // 2), clip, np.zeros(RATE * LISTEN_AFTER_S)])
    audio = (audio + rng.normal(0, 20 + noise * SPEECH_LEVEL, len(audio))) * gain
    pcm = np.clip(audio, -32768, 32767).astype("<i2").tobytes()
    started = time.perf_counter()

    async def send() -> None:
        for index, at in enumerate(range(0, len(pcm), CHUNK * 2), 1):
            frame = {"type": "user_audio", "sample_rate": RATE, "final": False}
            await ws.send(json.dumps({**frame, "pcm": base64.b64encode(pcm[at : at + CHUNK * 2]).decode()}))
            await asyncio.sleep(max(0.0, started + index / 10 - time.perf_counter()))

    sender = asyncio.create_task(send())
    turn = new_turn()
    try:
        while True:
            more = new_turn()
            reader = asyncio.create_task(read_turn(ws, started + 0.5 + len(clip) / RATE, more))
            await asyncio.wait({sender, reader}, return_when=asyncio.FIRST_COMPLETED)
            if not reader.done():
                await asyncio.wait({reader}, timeout=1.5)
            if not reader.done() and not more["busy"]:
                reader.cancel()
                return turn
            await reader
            if more.pop("rejoined", False):  # the whole question, asked again
                turn = more
                continue
            turn["heard"] += more["heard"]
            for key in ("reply", "route", "audio_at", "error"):
                turn[key] = turn[key] or more[key]
    finally:
        sender.cancel()


def score_voice(case: dict[str, Any], turn: dict[str, Any], limit: float, now: datetime) -> list[str]:
    heard = [text for text in turn["heard"] if text.strip()]
    if case["voice"] == "none":
        return [f"heard {heard} in silence"] if heard else []
    expected = re.sub(r"\[\[.*?\]\]", "", case["say"][0])
    turn["word_error_rate"] = round(word_error_rate(expected, " ".join(heard)), 2)
    out = [] if turn["word_error_rate"] <= limit else [f"misheard as {' | '.join(heard)!r}"]
    out += [f"did not hear {w!r}" for w in case.get("heard", []) if w not in words(" ".join(heard))]
    if len(heard) > 1:
        out.append(f"split into {len(heard)} turns")
    return out + failures(case, " ".join(turn["reply"]), turn["route"], now)


def usage(folder: Path) -> tuple[int, int]:
    try:
        with sqlite3.connect(folder / "data/sqlite/casper.db") as db:
            row = db.execute("SELECT count(*), sum(tokens_in + tokens_out) FROM llm_usage").fetchone()
    except sqlite3.OperationalError:
        return 0, 0
    return row[0], row[1] or 0


async def run_cases(folder: Path, port: int, only: set[str]) -> list[dict[str, Any]]:
    cases = yaml.safe_load(CASES.read_text())
    per_minute, wer_limit = cases.pop("tokens_per_minute"), cases.pop("max_word_error_rate")
    if unknown := only - set(cases):
        raise SystemExit(f"Unknown category {', '.join(sorted(unknown))}. Choose from {', '.join(cases)}.")
    prompts = json.loads((folder / "config/system_prompts.json").read_text())["chat"]
    budget = yaml.safe_load((folder / "config/settings.yaml").read_text())["turn_budget"]
    excuses = (prompts["error_message"], prompts["stream_error_message"], budget["degraded_answer"])
    url = f"ws://127.0.0.1:{port}/ws"
    results: list[dict[str, Any]] = []
    in_a_row = 0

    async def cool_down(before: int) -> None:
        await asyncio.sleep((usage(folder)[1] - before) * 60 / per_minute)

    if not only or "voice" in only:
        async with connect(url, max_size=None) as ws:  # load the speech models untimed
            await speak(ws, make_clip({"voice": "Samantha", "say": ["What time is it?"]}, folder), 0, 1)

    for category, group in cases.items():
        if only and category not in only:
            continue
        for case in group:
            before = usage(folder)[1]
            async with connect(url, max_size=None) as ws:
                if "voice" in case:
                    clip = make_clip(case, folder)
                    turn = await speak(ws, clip, case.get("noise", 0), case.get("gain", 1))
                else:
                    for text in case["say"] if not case.get("fresh") else case["say"][:-1]:
                        turn = await ask(ws, text)
                        await cool_down(before)
                        before = usage(folder)[1]
            if case.get("fresh"):
                async with connect(url, max_size=None) as ws:
                    turn = await ask(ws, case["say"][-1])
            await cool_down(before)
            reply, now = " ".join(turn["reply"]), datetime.now().astimezone()
            broken = turn["error"] or next((e for e in excuses if e in reply), "")
            if broken:
                why = [broken]
            elif "voice" in case:
                why = score_voice(case, turn, wer_limit, now)
            else:
                why = failures(case, reply, turn["route"], now)
            status = "not scored" if broken else "FAIL" if why else "pass"
            results.append({"id": f"{category}/{case['id']}", "status": status, "why": why, **turn, "reply": reply})
            print(f"{status:10} {category}/{case['id']}" + (f"  {'; '.join(why)}  <- {reply[:160]}" if why else ""), flush=True)
            in_a_row = in_a_row + 1 if broken else 0
            if in_a_row == GIVE_UP_AFTER:
                print("Stopping: the model is not answering (rate or daily limit?).")
                return results
    return results


def report(results: list[dict[str, Any]], model: str, requests: int, log: Path) -> None:
    print(f"\n{'category':12} passed")
    groups: dict[str, list[dict[str, Any]]] = {}
    for result in results:
        groups.setdefault(result["id"].split("/")[0], []).append(result)
    for name, group in [*groups.items(), ("TOTAL", results)]:
        scored = [r for r in group if r["status"] != "not scored"]
        missed = len(group) - len(scored)
        passed = sum(r["status"] == "pass" for r in scored)
        print(f"{name:12} {passed}/{len(scored)}" + (f"  ({missed} not scored)" if missed else ""))
    # A negative wait means it answered before the question ended.
    if waits := [r["audio_at"] for r in groups.get("voice", []) if (r["audio_at"] or 0) > 0]:
        print(f"end of speech to first audio: median {statistics.median(waits):.2f}s, worst {max(waits):.2f}s")
    print(f"model {model}, {requests} model requests")

    RESULTS.mkdir(parents=True, exist_ok=True)
    earlier = [json.loads(p.read_text()) for p in sorted(RESULTS.glob("*.json"))]
    if same := [run for run in earlier if run["model"] == model]:
        old = {r["id"]: r["status"] for run in same for r in run["results"]}
        for status in ("pass", "FAIL"):
            changed = [r["id"] for r in results if r["status"] == status and old.get(r["id"], status) not in (status, "not scored")]
            print(f"newly {'passing' if status == 'pass' else 'failing'}: {', '.join(changed) or 'none'}")
    path = RESULTS / f"{datetime.now().astimezone():%Y-%m-%d_%H%M%S}.json"
    path.write_text(json.dumps({"model": model, "requests": requests, "results": results}, indent=1))
    shutil.copy(log, path.with_suffix(".log"))
    print(f"replies and log saved to {path.relative_to(ROOT)}")


def wait_until_up(port: int, daemon: subprocess.Popen[bytes]) -> None:
    for _ in range(120):
        if daemon.poll() is not None:
            break
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1).close()
            return
        except OSError:
            time.sleep(0.5)
    raise SystemExit("The test copy of Casper did not start.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Score Casper on the quality test set.")
    parser.add_argument("--only", default="", help="comma-separated categories")
    parser.add_argument("--provider", help="provider under test (default: llm.provider)")
    parser.add_argument("--model", help="model under test (default: that provider's model)")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="casper-quality-") as name:
        folder = Path(name).resolve()
        port, model = make_copy(folder, args.provider, args.model)
        with (folder / "daemon.log").open("wb") as log:
            command = [sys.executable, "-m", "src.main"]
            daemon = subprocess.Popen(command, cwd=folder, stdout=log, stderr=log)
        try:
            wait_until_up(port, daemon)
            results = asyncio.run(run_cases(folder, port, {c for c in args.only.split(",") if c}))
            report(results, model, usage(folder)[0], folder / "daemon.log")
        except BaseException:
            print("".join((folder / "daemon.log").read_text(errors="replace").splitlines(True)[-15:]))
            raise
        finally:
            daemon.terminate()
            try:
                daemon.wait(15)
            except subprocess.TimeoutExpired:
                daemon.kill()


if __name__ == "__main__":
    main()
