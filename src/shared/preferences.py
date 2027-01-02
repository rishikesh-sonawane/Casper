"""The choices the Settings page offers, kept in config/settings.local.yaml."""

from __future__ import annotations

import os
import shutil
import tempfile
from typing import Any

import yaml

from src.shared import utils

PROVIDERS = ("gemini", "groq", "openai", "ollama")
JOBS = ("coding", "research")


def _voice_keys(settings: dict[str, Any]) -> tuple[str, ...]:
    qwen = str(settings["audio"].get("tts_provider", "")).lower() == "qwen3"
    return ("audio", "qwen3", "voice") if qwen else ("audio", "tts_voice")


def _ready(settings: dict[str, Any], provider: str) -> bool:
    """Whether the provider can be used: its key is set, or it needs none. Never the key."""
    name = str(settings["llm"].get(provider, {}).get("api_key_env", ""))
    return provider == "ollama" or bool(utils.get_env(name))


def _answers(llm: dict[str, Any]) -> dict[str, str]:
    """Who answers chat and each job."""
    jobs = {job: llm["agents"][job].get("provider") or llm["provider"] for job in JOBS}
    return {"chat": llm["provider"], **jobs}


def _defaults() -> dict[str, Any]:
    return utils.load_yaml(utils.project_path("config", "settings.yaml"))


def read() -> dict[str, Any]:
    settings = utils.load_settings()
    llm = settings["llm"]
    voice: Any = settings
    for key in _voice_keys(settings):
        voice = voice.get(key, {})
    voices = _voices(settings)
    # The file may say "Aiden" where the list says "aiden": one voice, not two.
    voice = next((v for v in voices if v.lower() == str(voice).lower()), voice)
    return {
        "address": str(settings["ui"].get("address_style") or ""),
        "city": str(settings["briefing"].get("city") or ""),
        "voice": str(voice or ""),
        **_answers(llm),
        # What the page offers when local-only is unticked.
        "defaults": _answers(_defaults()["llm"]),
        "local_only": list(llm.get("fallback_chain", [])) == ["ollama"]
        and {llm["provider"], *(llm["agents"][job].get("provider") for job in JOBS)} == {"ollama"},
        "voices": voices,
        "problem": utils.load_local_settings()[1],
        "providers": [{"name": p, "ready": _ready(settings, p)} for p in PROVIDERS],
    }


def _voices(settings: dict[str, Any]) -> list[str]:
    """The configured shortlist for the configured voice engine."""
    engine = "qwen3" if _voice_keys(settings)[1] == "qwen3" else "kokoro"
    shortlist = settings["audio"].get("voice_shortlist") or {}
    return list(shortlist.get(engine, [])) if isinstance(shortlist, dict) else []


def save(choices: dict[str, Any]) -> None:
    """Write only what changed, so the user's other choices and the defaults stay as they are."""
    now = read()
    settings = utils.load_settings()
    path = utils.local_settings_path()
    local, problem = utils.load_local_settings()
    if problem:  # what could not be read is replaced below: keep the user's text
        shutil.copyfile(path, path.with_name(path.name + ".broken"))
    changed = {key for key, value in choices.items() if value != now[key]}

    def put(keys: tuple[str, ...], value: Any) -> None:
        node = local
        for key in keys[:-1]:
            if not isinstance(node.get(key), dict):
                node[key] = {}
            node = node[key]
        node[keys[-1]] = value

    if "address" in changed:
        put(("ui", "address_style"), choices["address"])
    if "city" in changed:
        # Coordinates belong to the old city; the new one is looked up by name.
        for key in ("latitude", "longitude"):
            (local.get("briefing") or {}).pop(key, None)
        put(("briefing", "city"), choices["city"])
    if "voice" in changed and choices["voice"]:
        put(_voice_keys(settings), choices["voice"])

    only_here = choices["local_only"]
    wanted = {job: "ollama" if only_here else choices[job] for job in ("chat", *JOBS)}
    if only_here:
        put(("llm", "fallback_chain"), ["ollama"])
    elif now["local_only"]:
        # Drop the local-only choices, then write below whatever the page shows.
        llm = local.get("llm") or {}
        llm.pop("fallback_chain", None)
        llm.pop("provider", None)
        for job in JOBS:
            for key in ("provider", "model"):
                (llm.get("agents", {}).get(job) or {}).pop(key, None)
        now.update(_answers(_defaults()["llm"]))
    if wanted["chat"] != now["chat"]:
        put(("llm", "provider"), wanted["chat"])
    for job in JOBS:
        if wanted[job] == now[job]:
            continue
        put(("llm", "agents", job, "provider"), wanted[job])
        # "" lets a local job use its model from config/models.yaml.
        model = (
            "" if wanted[job] == "ollama" else settings["llm"].get(wanted[job], {}).get("model", "")
        )
        put(("llm", "agents", job, "model"), model)

    # Written beside the file and moved over it, so a crash cannot leave half a file.
    handle, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as fh:
        yaml.safe_dump(local, fh, allow_unicode=True, sort_keys=False)
    os.replace(name, path)
