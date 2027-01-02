"""Common helper functions: path resolution, config loading, and misc."""

from __future__ import annotations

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


def load_settings() -> dict[str, Any]:
    """Both files read afresh: what the next start will use."""
    merged = load_yaml(project_path("config", "settings.yaml"))
    local = local_settings_path()
    return _merge(merged, load_yaml(local) or {}) if local.exists() else merged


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
