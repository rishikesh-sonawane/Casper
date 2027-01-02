"""Common helper functions: path resolution, config loading, and misc."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, cast

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def project_path(*parts: str) -> Path:
    """Resolve a path relative to the project root."""
    return PROJECT_ROOT.joinpath(*parts)


def load_yaml(path: str | Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return cast(dict[str, Any], yaml.safe_load(fh))


def load_json(path: str | Path) -> dict[str, Any]:
    import json

    with open(path, encoding="utf-8") as fh:
        return cast(dict[str, Any], json.load(fh))


def get_env(key: str, default: str = "") -> str:
    """Environment lookup with dotenv support."""
    try:
        from dotenv import load_dotenv

        load_dotenv(project_path(".env"))
    except ImportError:
        pass
    return os.environ.get(key, default)


_SYSTEM_PROMPTS: dict[str, Any] | None = None


def system_prompts() -> dict[str, Any]:
    """Load config/system_prompts.json once (cached)."""
    global _SYSTEM_PROMPTS
    if _SYSTEM_PROMPTS is None:
        _SYSTEM_PROMPTS = load_json(project_path("config", "system_prompts.json"))
    return _SYSTEM_PROMPTS


_SETTINGS: dict[str, Any] | None = None


def _merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """``over`` on top of ``base``: sections merge, values and lists replace."""
    merged = dict(base)
    for key, value in over.items():
        if value is None:
            continue  # a key left blank keeps the default
        both = isinstance(value, dict) and isinstance(merged.get(key), dict)
        merged[key] = _merge(merged[key], value) if both else value
    return merged


def local_settings_path() -> Path:
    """The user's own choices; git-ignored."""
    return project_path("config", "settings.local.yaml")


def settings() -> dict[str, Any]:
    """config/settings.yaml with the user's settings.local.yaml on top (cached)."""
    global _SETTINGS
    if _SETTINGS is None:
        _SETTINGS = load_settings()
    return _SETTINGS


def _usable(base: dict[str, Any], over: dict[str, Any], bad: dict[str, Any], at: str = "") -> Any:
    """``over`` without the values the shared file shows to be the wrong kind; those go in ``bad``."""

    def kind(value: Any) -> str:
        if isinstance(value, bool):
            return "yes/no"
        if isinstance(value, int | float):
            return "number"
        if isinstance(value, dict):
            return "section"
        return "list" if isinstance(value, list) else "text"

    good: dict[str, Any] = {}
    for key, value in over.items():
        expected = base.get(key)
        wrong = expected is not None and value is not None and kind(value) != kind(expected)
        if wrong and not (kind(expected) == "text" and kind(value) in ("number", "yes/no")):
            bad[f"{at}{key}"] = value
        elif isinstance(value, dict) and isinstance(expected, dict):
            good[key] = _usable(expected, value, bad, f"{at}{key}.")
        else:
            good[key] = value
    return good


def load_local_settings() -> tuple[dict[str, Any], str]:
    """The user's own file, and what is wrong with it ("" if nothing).

    A mistake in it never stops Casper: the unusable part is left out.
    """
    path = local_settings_path()
    if not path.exists():
        return {}, ""
    shared = load_yaml(project_path("config", "settings.yaml"))
    lost, local, problem = "", {}, ""
    try:
        lost = path.read_text(encoding="utf-8", errors="replace")
        raw = yaml.safe_load(lost)
        if raw is not None and not isinstance(raw, dict):
            raise ValueError("it is not a list of settings")
    except (yaml.YAMLError, ValueError, OSError) as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f"line {mark.line + 1}" if mark else str(exc)
        problem = f"{path.name} could not be read ({where}), so your settings are not in use."
    else:
        bad: dict[str, Any] = {}
        local = _usable(shared, raw or {}, bad)
        lost = str(bad)
        if bad:
            problem = f"{path.name} has a mistake, so this is not in use: {', '.join(bad)}."
    if problem and "ollama" in lost.lower():
        # They may have asked to keep everything on this Mac: never go online by mistake.
        jobs = {job: {"provider": "ollama", "model": ""} for job in shared["llm"]["agents"]}
        here = {"provider": "ollama", "fallback_chain": ["ollama"], "agents": jobs}
        local["llm"] = _merge(local.get("llm") or {}, here)
        problem += " Only models on this Mac are used until it is fixed."
    return local, problem


def load_settings() -> dict[str, Any]:
    """Both files read afresh: what the next start will use."""
    local, problem = load_local_settings()
    if problem:
        logging.getLogger("casper.shared.settings").warning(problem)
    return _merge(load_yaml(project_path("config", "settings.yaml")), local)


def get_setting(*keys: str, default: Any = None) -> Any:
    """Look up a nested setting by key path, e.g. ("audio", "sample_rate")."""
    node: Any = settings()
    for key in keys:
        node = node.get(key) if isinstance(node, dict) else None
        if node is None:
            return default
    return node


def get_system_prompt(*keys: str, default: str = "") -> str:
    """Look up a nested system prompt by key path, e.g. ("agents", "coding", "system_prompt")."""
    node: Any = system_prompts()
    for key in keys:
        node = node.get(key) if isinstance(node, dict) else None
        if node is None:
            return default
    # "{address}" in a fixed line becomes ", sir" (or whatever the user chose), or nothing.
    style = str(get_setting("ui", "address_style", default="") or "").strip()
    return str(node).replace("{address}", f", {style}" if style else "")


def apply_persona_address(prompt: str) -> str:
    """Append the configured address-style instruction to a persona prompt.

    The style comes from ``ui.address_style`` and the wording from
    ``persona.address_style_prompt`` in ``config/system_prompts.json``. The
    stored name fact is never replaced by this form of address.
    """
    if not prompt:
        return prompt
    style = str(get_setting("ui", "address_style", default="")).strip()
    template = get_system_prompt("persona", "address_style_prompt", default="")
    if not style or not template:
        return prompt
    instruction = template.format(address_style=style)
    if instruction in prompt:
        return prompt
    return f"{prompt}\n\n{instruction}"


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p
