"""Authoritative user facts from explicit corrections (production fix).

"My name is Rishi" is stored in the vault — a trusted source — and injected
into every context as TRUSTED USER FACTS. Similarity-retrieved chat turns
cannot override it.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, project_path

logger = get_logger("casper.l7.profile")

PROFILE_NOTE = "User Profile"
# Only the cue phrase is case-insensitive: the name itself must be capitalised
# in the user's own text, otherwise "i am tired" would be read as a name.
_EXPLICIT_NAME_RE = re.compile(r"(?i:\b(?:my name is|call me))\s+([A-Z][a-z]{1,19})\b")
_INTRO_NAME_RE = re.compile(r"(?i:\bi(?:'m| am))\s+([A-Z][a-z]{1,19})\b")
_NOT_RE = re.compile(r"\bnot\s+[A-Z][a-z]+\b", re.IGNORECASE)
# "I am So glad to meet you" once stored "The user's name is So."
_NOT_NAMES = frozenset(
    {
        "able",
        "afraid",
        "almost",
        "also",
        "angry",
        "back",
        "busy",
        "done",
        "fine",
        "glad",
        "going",
        "good",
        "happy",
        "here",
        "hungry",
        "just",
        "late",
        "not",
        "okay",
        "ready",
        "really",
        "right",
        "sad",
        "so",
        "sorry",
        "still",
        "sure",
        "tired",
        "today",
        "very",
        "well",
    }
)
# After "I am <name>", only these words may follow; anything else means the
# captured word was an adjective ("I am So glad"), not a name.
_AFTER_NAME_OK = frozenset({"and", "but", "from", "here", "who"})
_SAVED_NAME_RE = re.compile(r"\bname is ([A-Z][a-z]+)\b")
_RESERVED_ADDRESSES = {
    "sir",
    "ma'am",
    "madam",
    "mister",
    "mr",
    "mrs",
    "ms",
    "miss",
    "boss",
    "chief",
}


def _is_reserved_address(name: str) -> bool:
    """True when a token is a form of address, not a personal name."""
    lowered = name.lower()
    configured = str(get_setting("ui", "address_style", default="")).strip().lower()
    return lowered in _RESERVED_ADDRESSES or (bool(configured) and lowered == configured)


def _clause_ends_after(text: str, end: int) -> bool:
    """True when nothing name-like (an adjective) follows the captured word."""
    tail = text[end:].strip()
    if not tail:
        return True
    if tail[0] in ",.!?;:" or tail.startswith(("'", "’")):
        return True
    word = re.match(r"([A-Za-z']+)", tail)
    if word is None:
        return False
    return word.group(1).lower() in _AFTER_NAME_OK


def extract_name_fact(text: str) -> str | None:
    """Return a canonical fact only for an explicit name statement."""
    if _NOT_RE.search(text):
        return None  # "my name is not X" — never store the contradicted name
    explicit = _EXPLICIT_NAME_RE.search(text)
    match = explicit or _INTRO_NAME_RE.search(text)
    if not match:
        return None
    name = match.group(1)
    if _is_reserved_address(name) or name.lower() in _NOT_NAMES:
        return None
    # The name must be capitalised in the user's own text: this rejects
    # "my name is rishi" (dictation noise) while keeping "My name is Rishi".
    if name[0].isupper() is False:
        return None
    end = match.end(1)
    if end < len(text) and (text[end].isalnum() or text[end] in "'’"):
        return None  # "I am Rishi's friend" / "I am Rishi2" — not a name statement
    if explicit is None and not _clause_ends_after(text, end):
        return None  # "I am So glad" — an adjective, not a name
    return f"The user's name is {name}."


def profile_path() -> Path:
    configured = str(get_setting("storage", "obsidian_vault_path", default="data/obsidian_vault"))
    path = Path(configured)
    if not path.is_absolute():
        path = project_path(configured)
    return path / f"{PROFILE_NOTE}.md"


def read_user_facts() -> str:
    """Read the trusted profile note (best effort)."""
    try:
        return profile_path().read_text(encoding="utf-8")
    except OSError:
        return ""


def read_user_name() -> str | None:
    """Return the trusted first name from the vault profile, if present."""
    match = _SAVED_NAME_RE.search(read_user_facts())
    return match.group(1) if match else None


def store_user_fact(fact: str) -> bool:
    """Append a fact to the vault profile note; never raises.

    A fact already present is not written again — repeating "my name is Rishi"
    used to append a duplicate line to the profile on every mention.
    """
    existing = {line.strip().lstrip("-* ").strip() for line in read_user_facts().splitlines()}
    if fact.strip() in existing:
        logger.info("User fact already stored: %s", fact)
        return False
    try:
        from src.l7_memory.vault_memory import VaultMemory

        VaultMemory().write_fact(fact, note=PROFILE_NOTE)
        logger.info("Stored user fact: %s", fact)
        return True
    except Exception as exc:  # noqa: BLE001 — memory is best-effort
        logger.warning("Could not store user fact: %s", exc)
        return False


def maybe_store_user_fact(text: str) -> bool:
    fact = extract_name_fact(text)
    if fact is None:
        return False
    return store_user_fact(fact)
