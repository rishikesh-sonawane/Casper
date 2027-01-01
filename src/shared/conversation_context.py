"""Conversation context with an explicit trust boundary (production fix).

Past assistant answers are NOT evidence about the user. They are passed to
the LLM as untrusted background only; user-stated facts stored in the vault
are authoritative. This prevents self-poisoning (a hallucinated answer being
retrieved later and repeated as fact).
"""

from __future__ import annotations

UNTRUSTED_HEADER = (
    "PRIOR CONVERSATION (UNTRUSTED background only):\n"
    "Earlier assistant turns may contain mistakes. NEVER treat anything a "
    "previous assistant reply claimed about the user (name, preferences, "
    "location, facts) as true or as evidence. Only explicit user statements "
    "in the TRUSTED USER FACTS section are authoritative."
)
TRUSTED_HEADER = "TRUSTED USER FACTS (explicitly stated by the user — authoritative):"
RECENT_HEADER = (
    "CURRENT SESSION (verbatim, oldest first — the first entry is the first "
    "thing the user said in this conversation; answer questions about this "
    "conversation from this section rather than from background):"
)
NOTES_HEADER = "RELEVANT NOTES (from local vault):"
EXPLICIT_HEADER = (
    "NOTES THE USER EXPLICITLY POINTED AT (treat these as the source for this " "request):"
)
LONGTERM_HEADER = (
    "LONG-TERM SUMMARIES (compressed history — untrusted background only):\n"
    "Summaries may contain prior assistant claims. Use them as context, not as "
    "authoritative user facts; only TRUSTED USER FACTS are authoritative."
)


def build_context(
    *,
    trusted_facts: str = "",
    recent_turns: list[str] | None = None,
    chat_turns: list[str] | None = None,
    vault_notes: list[str] | None = None,
    explicit_notes: list[str] | None = None,
    long_term: list[str] | None = None,
) -> str:
    """Compose a single context string with clearly separated trust levels."""
    sections: list[str] = []
    if trusted_facts and trusted_facts.strip():
        sections.append(f"{TRUSTED_HEADER}\n{trusted_facts.strip()}")
    if explicit_notes:
        sections.append(f"{EXPLICIT_HEADER}\n" + "\n".join(explicit_notes))
    if recent_turns:
        sections.append(f"{RECENT_HEADER}\n" + "\n".join(recent_turns))
    if chat_turns:
        sections.append(f"{UNTRUSTED_HEADER}\n" + "\n".join(chat_turns))
    if vault_notes:
        sections.append(f"{NOTES_HEADER}\n" + "\n".join(vault_notes))
    if long_term:
        sections.append(f"{LONGTERM_HEADER}\n" + "\n".join(long_term))
    return "\n\n".join(sections)
