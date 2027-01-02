"""Layer 5: deterministic intent detection and the handlers it dispatches to.

Everything here is the non-model half of the dispatcher: explicit memory,
notes, vault and clock requests, plus the direct AppleScript commands. The
conductor decides *whether* one of these applies (``conductor.FAST_PATHS``);
this module answers once it has.
"""

from __future__ import annotations

import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from src.l4_router.pattern_matcher import PatternMatcher, app_name
from src.l5_orchestration import briefing, documents
from src.l5_orchestration.session import current_session
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, get_system_prompt

logger: logging.Logger = get_logger("casper.l5.intent")


# "… time in Tokyo" / "… date in New York" pulls the place out of the request.
_TIME_PLACE = re.compile(
    r"\b(?:time|date)\b.*?\bin\s+(?:the\s+)?([A-Za-z][A-Za-z .'\-]*?)"
    r"\s*(?:right\s+now|now|currently|please)?\s*[?.!]*$",
    re.IGNORECASE,
)


def _clock_parts(now: datetime) -> tuple[str, str]:
    day = str(now.day)
    hour = str(now.hour % 12 or 12)
    return now.strftime(f"%A, %B {day}, %Y"), now.strftime(f"{hour}:%M %p")


def _clock_response(text: str) -> str:
    """Answer the clock, in the requested city when we know its time zone.

    An unknown city asks instead of silently answering with local time.
    """
    match = _TIME_PLACE.search(text or "")
    if match:
        place = match.group(1).strip(" ,.").lower()
        cities = get_setting("ui", "timezone_cities", default={}) or {}
        zone = cities.get(place) if isinstance(cities, dict) else None
        if not zone:
            return get_system_prompt("system_messages", "unknown_timezone")
        date_part, time_part = _clock_parts(datetime.now(tz=ZoneInfo(str(zone))))
        template = str(get_setting("ui", "datetime_city_template", default=""))
        return template.format(date=date_part, time=time_part, city=place.title())
    date_part, time_part = _clock_parts(datetime.now(tz=UTC).astimezone())
    template = str(get_setting("ui", "datetime_template", default=""))
    return template.format(date=date_part, time=time_part)


def _retrieve_context(text: str, *, include_recent: bool = True) -> str:
    """Compose a trusted/untrusted-separated context for a chat turn.

    ``include_recent=False`` is for callers that send the session's turns to the
    model as real messages.
    """
    from src.l5_orchestration.conversation import get_conversation_memory
    from src.l7_memory.user_profile import maybe_store_user_fact, read_user_facts
    from src.shared.conversation_context import build_context

    maybe_store_user_fact(text)
    chat_turns: list[str] = []
    notes: list[str] = []
    explicit: list[str] = []
    long_term: list[str] = []
    try:
        from src.l7_memory.chroma_manager import ChromaManager

        chat_turns = ChromaManager().retrieve_chat(text)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Context retrieval unavailable: %s", exc)
    try:
        from src.l7_memory.vault_memory import VaultMemory

        vault = VaultMemory()
        explicit = vault.named_notes(text)
        notes = list(vault.search_text(text))
        # A short question about a fact just edited on the Memory page can fail
        # the meaning gate. Only saved facts are matched by word: other notes
        # must not go to a model for sharing one word with the question.
        saved = {f"{note}: {fact}" for note, fact in vault.fact_bullets(limit=sys.maxsize)}
        matched = [line for line in vault.fact_lines(text, limit=sys.maxsize) if line in saved]
        notes += matched[:4]
        daily = [p for p in vault.list_notes() if len(p.stem) == 10 and p.stem[4] == "-"]
        for note in sorted(daily, reverse=True)[:3]:
            try:
                content = note.read_text(encoding="utf-8")
            except OSError:
                content = ""
            if content:
                notes.append(f"Recent session {note.stem}: {content[:600]}")
    except Exception as exc:  # noqa: BLE001
        logger.debug("Vault retrieval unavailable: %s", exc)
    try:
        from src.l7_memory.rolling_memory import RollingMemory

        long_term = RollingMemory().retrieve(text)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Long-term retrieval unavailable: %s", exc)
    context = build_context(
        trusted_facts=read_user_facts(),
        recent_turns=get_conversation_memory().recent() if include_recent else None,
        chat_turns=chat_turns,
        vault_notes=notes,
        explicit_notes=explicit,
        long_term=long_term,
    )
    return "\n\n".join(part for part in (context, briefing.weather_note(text)) if part)


def chat_history(text: str) -> list[dict[str, str]]:
    """Earlier turns, then the attached file: someone else's words, so a user message.

    Inside a system message a line in the file was obeyed as an instruction.
    """
    session = current_session()
    history = session.conversation.messages()
    document = session.document
    if document is None:
        return history
    attached = get_system_prompt("system_messages", "document_context").format(
        name=document.name.replace('"', "'"),
        # The file must not be able to close its own tags.
        text=documents.excerpt(document, text).replace("</file", "< /file"),
    )
    return [*history, {"role": "user", "content": attached}]


def execute_direct(text: str) -> str:
    """Execute a matched direct command via AppleScript.

    Dispatches by the pattern the matcher found (not blindly to
    ``open_application``) and never raises: failures come back as a
    speakable message so the WebSocket client always gets a reply.
    """
    from src.l4_router.direct_executor import (
        open_application,
        quit_application,
        sanitize_app_name,
        set_volume,
        sleep_mac,
        take_screenshot,
    )

    pattern = PatternMatcher().match(text)
    try:
        if pattern == "volume":
            match = re.search(r"\d+", text)
            if not match:
                output = get_system_prompt("system_messages", "volume_prompt")
            else:
                level = int(match.group(0))
                output = set_volume(level) or f"Volume set to {level}."
        elif pattern == "screenshot":
            output = take_screenshot()
        elif pattern == "sleep":
            output = sleep_mac()
        elif pattern in ("date_time", "time_in_place"):
            output = _clock_response(text)
        elif pattern in ("open_app", "quit_app"):
            parts = text.split(None, 1)
            app = sanitize_app_name(app_name(parts[1])) if len(parts) > 1 else ""
            if not app:
                output = get_system_prompt("system_messages", "app_prompt").format(
                    action="open" if pattern == "open_app" else "quit"
                )
            elif pattern == "open_app":
                output = open_application(app) or f"Opened {app}."
            else:
                output = quit_application(app) or f"Quit {app}."
        else:
            output = get_system_prompt("system_messages", "unknown_command").format(text=text)
    except Exception as exc:  # noqa: BLE001 — a failed command still speaks
        logger.error("Direct command failed (%s): %s", text, exc)
        output = f"Sorry, that command failed: {exc}"
    return output


def _classify_memory_request(text: str) -> str:
    """Ask the LLM whether the user wants to *store* or *recall* a fact.

    Returns ``"STORE"``, ``"RECALL"``, ``"OTHER"``, or ``""`` when the LLM
    call fails (callers fall back to the keyword heuristic).
    """
    from src.l3_llm.llm_processor import LLMProcessor

    prompt = (
        "Classify the user's request into exactly one category.\n"
        "STORE: the user is telling you information about themselves to remember "
        "(e.g. 'my mom's name is Rajani', 'I love jazz', 'remember that...').\n"
        "RECALL: the user is asking about something you might remember "
        "(e.g. 'what's my mom's name?', 'do you remember my favorite color?').\n"
        "OTHER: neither (e.g. small talk).\n"
        f"User: {text}\n"
        "Reply with exactly one word: STORE, RECALL, or OTHER."
    )
    try:
        reply = LLMProcessor().generate(prompt).strip().upper()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Memory classification unavailable: %s", exc)
        return ""
    for word in ("STORE", "RECALL", "OTHER"):
        if word in reply:
            return word
    return ""


def _extract_store_target(text: str) -> tuple[str | None, str | None]:
    """Extract the clean fact + optional target note from a store request.

    Returns ``(fact, note)`` where ``note`` is ``None`` (default note), a note
    name the user asked to use, or ``"__new__"`` when they want a new note.
    ``fact`` is ``None`` when the utterance holds nothing to remember, and it
    falls back to ``(raw_text, None)`` when the LLM is unavailable.
    """
    from src.l3_llm.llm_processor import LLMProcessor

    prompt = str(get_system_prompt("memory", "store_extract_prompt", default=""))
    if prompt:
        prompt = prompt.replace("{text}", text)
    else:
        prompt = f"FACT: {text} | NOTE: NONE"
    try:
        reply = LLMProcessor().generate(prompt).strip()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Store-target extraction unavailable: %s", exc)
        return text, None
    # The model sometimes talks before or after the FACT line; keep that line.
    reply = reply[max(reply.upper().find("FACT:"), 0) :].split("\n", 1)[0]
    fact: str | None = text
    note: str | None = None
    for part in reply.split("|"):
        part = part.strip()
        if part.upper().startswith("FACT:"):
            cleaned = part[len("FACT:") :].strip()
            fact = _first_person(cleaned) if cleaned and cleaned.upper() != "NONE" else None
        elif part.upper().startswith("NOTE:"):
            raw = part[len("NOTE:") :].strip().upper()
            if raw in ("NEW", "A NEW NOTE", "NEW NOTE"):
                note = "__new__"
            elif raw in ("NONE", "DEFAULT"):
                note = None
            elif raw:
                note = part[len("NOTE:") :].strip()
    # The model may propose a new note, but only the user can ask for one.
    if note == "__new__" and not _wants_new_note(text):
        note = None
    return fact, note


def _wants_new_note(text: str) -> bool:
    """Did the user actually ask for a new note (not just "remember ...")?"""
    lower = (text or "").lower()
    cues = get_setting("memory", "new_note_cues", default=[]) or []
    return any(str(cue).lower() in lower for cue in cues)


def _reconcile_fact(vault: Any, fact: str) -> tuple[str, str] | None:
    """The stored bullet this fact replaces, if any.

    A correction has to land on the fact it corrects, not next to it: two
    contradictory bullets leave the vault ambiguous. The model only chooses
    from facts that are really stored, so it cannot invent a target.
    """
    from src.l3_llm.llm_processor import LLMProcessor

    try:
        limit = int(get_setting("memory", "correction_candidates", default=15))
        bullets = vault.fact_bullets(limit=limit)
    except Exception as exc:  # noqa: BLE001 — a correction still stores
        logger.debug("Fact reconciliation unavailable: %s", exc)
        return None
    if not bullets:
        return None
    listing = "\n".join(
        f"{index}. {line} [{note}]" for index, (note, line) in enumerate(bullets, 1)
    )
    prompt = str(get_system_prompt("memory", "reconcile_prompt", default=""))
    if not prompt:
        return None
    prompt = prompt.replace("{fact}", fact).replace("{existing}", listing)
    try:
        reply = LLMProcessor().generate(prompt).strip().upper()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Fact reconciliation failed: %s", exc)
        return None
    match = re.search(r"REPLACE\s*:\s*(\d+)", reply)
    if not match:
        return None
    index = int(match.group(1)) - 1
    return bullets[index] if 0 <= index < len(bullets) else None


_FIRST_PERSON = (
    (r"^(?:the user's|the user\u2019s)\s+", "My "),
    (r"^your\s+", "My "),
    (r"^you are\b", "I am"),
    (r"^you're\b", "I'm"),
)


def _first_person(fact: str) -> str:
    """Store facts the way the user would say them ("My passport ...")."""
    text = fact.strip()
    for pattern, replacement in _FIRST_PERSON:
        rewritten = re.sub(pattern, replacement, text, count=1, flags=re.IGNORECASE)
        if rewritten != text:
            text = rewritten
            break
    return text


def _recall_has_evidence(text: str, docs: list[str]) -> bool:
    """Cheap token-overlap gate so recall never answers without evidence.

    The recall LLM has hallucinated facts that were never stored (e.g. saying
    the user likes classical music when only jazz was saved). This returns
    True only when a retrieved doc shares a meaningful token with the user's
    question, so we refuse to answer from thin air. Tokenisation and the
    stopword list are ``retrieval.content_tokens`` — one policy, not two.
    """
    if not docs:
        return False
    from src.l7_memory import retrieval

    question = retrieval.content_tokens(text)
    if not question:
        return True  # nothing to check against — let the LLM decide
    return any(question & retrieval.content_tokens(str(doc)) for doc in docs)


_REFUSAL_WORD_COVERAGE = 0.8


def _is_no_fact_refusal(reply: str) -> bool:
    """Did the model refuse instead of asserting a fact?

    A refusal claims nothing, so it needs no grounding; only a claimed fact
    does. The reply must reproduce most of the configured ``no_stored_fact``
    line word for word, so "I've stored your passport" is still a claim.
    """
    configured = str(get_system_prompt("system_messages", "no_stored_fact", default=""))
    wanted = set(re.findall(r"[a-z']+", configured.lower()))
    if not wanted:
        return False
    spoken = set(re.findall(r"[a-z']+", (reply or "").lower()))
    return len(wanted & spoken) / len(wanted) >= _REFUSAL_WORD_COVERAGE


def _answer_is_grounded(question: str, reply: str, docs: list[str]) -> bool:
    """Does the spoken answer actually carry a fact from the retrieved text?

    The evidence gate above only proves the *question* resembles a stored note;
    the model then extrapolated a similar note into a fact that was never
    stored (vault says jazz, it said "classical music and Japan next year").
    A grounded answer must contain a distinctive word from the note that the
    question itself did not contain — that word is the fact (jazz, Rajani,
    darjeeling). Paraphrase around the fact still passes.
    """
    from src.l7_memory import retrieval

    if not reply.strip() or not docs:
        return False
    if _is_no_fact_refusal(reply):
        return True
    asked = retrieval.content_tokens(question)
    answer = retrieval.content_tokens(reply)
    distinctive: set[str] = set()
    for doc in docs:
        distinctive |= retrieval.content_tokens(str(doc)) - asked
    if not distinctive:
        # The note only repeats the question's own words; fall back to overlap.
        for doc in docs:
            if answer & retrieval.content_tokens(str(doc)):
                return True
        return False
    return bool(answer & distinctive)


def _is_recent_facts_question(text: str) -> bool:
    """Is this "what did I ask you to remember?"-style question?"""
    lower = (text or "").lower()
    markers = get_setting("memory", "recent_facts_markers", default=[]) or []
    return any(str(m).lower() in lower for m in markers)


def _recent_fact_lines(text: str) -> list[str]:
    """Stored facts for a general "what have I told you" question."""
    if not _is_recent_facts_question(text):
        return []
    from src.l7_memory.vault_memory import VaultMemory

    try:
        limit = int(get_setting("memory", "recent_facts_limit", default=5))
        return VaultMemory().recent_facts(limit=limit)
    except Exception as exc:  # noqa: BLE001 — recall must never crash
        logger.debug("Recent-fact lookup unavailable: %s", exc)
        return []


def _fact_line(fact: str) -> str:
    """Strip the ``Note:`` prefix ``recent_facts`` puts in front of a fact."""
    return fact.split(": ", 1)[-1].strip()


def _second_person(fact: str) -> str:
    """Render a first-person stored fact as the user's own detail."""
    text = _fact_line(fact)
    text = re.sub(r"^My\b", "Your", text)
    text = re.sub(r"^Mine\b", "Yours", text)
    text = re.sub(r"^I am\b", "You are", text)
    text = re.sub(r"^I'm\b", "You're", text)
    text = re.sub(r"^I\b", "You", text)
    return text


def _facts_list_reply(facts: list[str]) -> str:
    """Deterministic list of every stored fact, for when the model drops one."""
    items = [(_second_person(fact).rstrip(".") or fact) for fact in facts]
    template = (
        str(get_system_prompt("system_messages", "memory_fact_list", default=""))
        or "You've asked me to remember {count} {things}: {items}"
    )
    return (
        template.replace("{count}", str(len(items)))
        .replace("{things}", "thing" if len(items) == 1 else "things")
        .replace("{items}", "; ".join(items) + ".")
    )


def _recent_facts_reply(text: str, facts: list[str]) -> str:
    """List every stored fact, joined on "; " with a terminal full stop.

    The LLM used to merge the facts into one run-on sentence, so the reply
    is built deterministically from the facts instead.
    """
    return _facts_list_reply(facts)


def _memory_markers() -> tuple[tuple[str, ...], tuple[str, ...]]:
    store = tuple(str(item) for item in get_setting("memory", "store_markers", default=[]) or [])
    recall = tuple(str(item) for item in get_setting("memory", "recall_markers", default=[]) or [])
    return store, recall


def _memory_patterns(key: str) -> tuple[re.Pattern[str], ...]:
    raw = get_setting("memory", key, default=[]) or []
    compiled: list[re.Pattern[str]] = []
    for item in raw:
        try:
            compiled.append(re.compile(str(item), re.IGNORECASE))
        except re.error as exc:
            logger.warning("Ignoring invalid %s entry %r: %s", key, item, exc)
    return tuple(compiled)


def _has_store_marker(text: str) -> bool:
    lower = text.lower()
    store_markers, _ = _memory_markers()
    return any(m in lower for m in store_markers) or any(
        p.search(text) for p in _memory_patterns("store_patterns")
    )


def _says_to_store(text: str) -> bool:
    lower = text.lower()
    return any(m in lower for m in _memory_markers()[0])


def is_quiet_fact(text: str) -> bool:
    """A fact about the user said in passing: answered as chat, then saved."""
    lower = text.strip().lower()
    if not any(p.search(lower) for p in _memory_patterns("store_patterns")):
        return False
    if _says_to_store(lower) or _is_small_talk(lower) or _is_memory_complaint(lower):
        return False
    skip = get_setting("memory", "quiet_fact_skip", default=[]) or []
    if any(str(phrase) in lower for phrase in skip):
        return False
    return not (_is_question(text) or _is_recall_request(text)) and _looks_like_fact(text)


def save_quiet_fact(text: str) -> None:
    """Remember a passing fact without saying so; failures only cost the note."""
    if not is_quiet_fact(text):
        return
    try:
        from src.l7_memory.vault_memory import VaultMemory

        vault = VaultMemory()
        if not vault.has_fact(text, None):
            vault.write_fact(text, None)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Quiet fact write failed: %s", exc)


def _is_recall_request(text: str) -> bool:
    """Keyword/pattern check: is the user asking about something stored?"""
    lower = text.lower()
    _, recall_markers = _memory_markers()
    if any(m in lower for m in recall_markers):
        return True
    return any(p.search(text) for p in _memory_patterns("recall_patterns"))


def _is_small_talk(text: str) -> bool:
    """First-person small talk ("I'm back from my walk") is not a fact.

    The broad first-person store markers ("i'm", "i am") would otherwise send
    every "I'm ..." sentence to ``memory_access`` and badge it as memory.
    """
    lower = text.strip().lower()
    markers = get_setting("memory", "small_talk_starts", default=[]) or []
    return any(lower.startswith(str(m).lower()) for m in markers)


_QUESTION_START_RE = re.compile(
    r"^(?:what|which|who|whose|when|where|why|how|do|does|did|can|could|would|will|"
    r"is|are|was|were|have|has|should|am)\b",
    re.IGNORECASE,
)


def _is_question(text: str) -> bool:
    stripped = (text or "").strip()
    return stripped.endswith("?") or bool(_QUESTION_START_RE.match(stripped))


def _is_memory_complaint(text: str) -> bool:
    """Is the user talking about Casper's own saving behaviour?

    "You were supposed to save that" and "you are not supposed to save that"
    carry a store marker but state no fact; the complaint itself once ended up
    in the vault as a remembered bullet.
    """
    lower = (text or "").lower()
    markers = get_setting("memory", "complaint_markers", default=[]) or []
    return any(str(marker).lower() in lower for marker in markers)


def _is_store_request(text: str) -> bool:
    """Keyword fallback: does the user want Casper to *remember* something?"""
    lower = text.lower()
    if _is_recall_request(text) or _is_small_talk(text) or _is_memory_complaint(text):
        return False
    if not _has_store_marker(text):
        return False
    # "What tea do I like?" carries the broad "i like" marker but asks, so it
    # is a recall. Only an explicit ask to remember makes a question a store.
    if _is_question(text):
        explicit = get_setting("memory", "explicit_store_markers", default=[]) or []
        return any(str(m).lower() in lower for m in explicit)
    return True


def _is_correction_request(text: str) -> bool:
    """Is the user correcting a fact rather than asking or chatting?"""
    lower = (text or "").strip().lower()
    if not lower or _is_recall_request(text) or _is_small_talk(text) or _is_memory_complaint(text):
        return False
    markers = get_setting("memory", "correction_markers", default=[]) or []
    if any(str(marker).lower() in lower for marker in markers):
        return True
    # "My sister's birthday is on 5 March, not 3 March" — only a correction
    # when it is about a fact that is really stored.
    if not re.search(r"\bnot\b", lower) or lower.endswith("?"):
        return False
    return _matches_stored_fact(lower)


def _matches_stored_fact(text: str) -> bool:
    """Does this text share enough words with a fact that is really stored?"""
    from src.l7_memory import retrieval
    from src.l7_memory.vault_memory import VaultMemory

    asked = retrieval.content_tokens(text)
    if len(asked) < 2:
        return False
    try:
        limit = int(get_setting("memory", "correction_candidates", default=15))
        bullets = VaultMemory().fact_bullets(limit=limit)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Correction check unavailable: %s", exc)
        return False
    return any(len(asked & retrieval.content_tokens(line)) >= 2 for _, line in bullets)


# "Forget it." is a shrug, not a request to delete a fact.
_FORGET_SHRUGS = frozenset({"it", "that", "this", "about it", "that part", "it for now"})


_FORGET_PREFIX = re.compile(
    r"^(?:please|casper|hey casper|hey|okay|ok|so|uh+|-?um+|just|"
    r"can you|could you|would you|will you)\b[ ,]*",
    re.IGNORECASE,
)


def _forget_remainder(text: str) -> str | None:
    """What the user wants forgotten after an explicit forget cue, if any."""
    lower = (text or "").strip().lower()
    while _FORGET_PREFIX.match(lower):
        lower = _FORGET_PREFIX.sub("", lower, count=1).strip()
    for cue in get_setting("memory", "forget_starts", default=[]) or []:
        cue = str(cue).lower()
        if lower.startswith(cue):
            return lower[len(cue) :].strip(" ,.:;-")
    return None


def _is_forget_request(text: str) -> bool:
    """Is the user asking to remove something from memory?

    Deleting a stored fact is destructive, so it needs an explicit cue: a bare
    "forget it" or a shell command like "delete that file" must never edit
    the vault. Only "forget <fact>" and "delete/remove ... from memory" count.
    """
    lower = (text or "").strip().lower()
    if not lower:
        return False
    rest = _forget_remainder(text)
    if rest is not None:
        return bool(rest) and rest not in _FORGET_SHRUGS
    while _FORGET_PREFIX.match(lower):
        lower = _FORGET_PREFIX.sub("", lower, count=1).strip()
    verbs = get_setting("memory", "forget_verbs", default=[]) or []
    nouns = get_setting("memory", "forget_nouns", default=[]) or []
    has_verb = any(re.search(rf"\b{re.escape(str(v).lower())}\b", lower) for v in verbs)
    has_noun = any(str(n).lower() in lower for n in nouns)
    return has_verb and has_noun


def _forget_words() -> set[str]:
    """Tokens contributed by the forget cues, so they cannot pick a fact."""
    words: set[str] = set()
    for key in ("forget_starts", "forget_verbs", "forget_nouns"):
        for cue in get_setting("memory", key, default=[]) or []:
            words.update(re.findall(r"[a-z']+", str(cue).lower()))
    return words


def _forget_target(vault: Any, text: str) -> tuple[str, str] | None:
    """The stored fact the user wants removed, or None when it is unclear.

    A unique lexical match is enough ("forget my passport" vs "My passport
    expires in June 2027"); when several stored facts could match, the model
    chooses among the facts that are really stored, and may decline.
    """
    from src.l7_memory import retrieval

    try:
        limit = int(get_setting("memory", "correction_candidates", default=15))
        bullets = vault.fact_bullets(limit=limit)
    except Exception as exc:  # noqa: BLE001 — a failed lookup is a refusal
        logger.debug("Forget lookup unavailable: %s", exc)
        return None
    if not bullets:
        return None
    asked = retrieval.content_tokens(text) - _forget_words()
    scored = [(len(asked & retrieval.content_tokens(line)), note, line) for note, line in bullets]
    best = max(score for score, _, _ in scored)
    strongest = [item for item in scored if item[0] == best]
    if best >= 1 and len(strongest) == 1:
        return strongest[0][1], strongest[0][2]

    from src.l3_llm.llm_processor import LLMProcessor

    prompt = str(get_system_prompt("memory", "forget_prompt", default=""))
    if not prompt:
        return None
    listing = "\n".join(
        f"{index}. {line} [{note}]" for index, (note, line) in enumerate(bullets, 1)
    )
    prompt = prompt.replace("{text}", text).replace("{existing}", listing)
    try:
        reply = LLMProcessor().generate(prompt).strip().upper()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Forget selection failed: %s", exc)
        return None
    match = re.search(r"FORGET\s*:\s*(\d+)", reply)
    if not match:
        return None
    index = int(match.group(1)) - 1
    return bullets[index] if 0 <= index < len(bullets) else None


def _forget_stored_fact(text: str) -> str:
    """Remove one stored fact and report what actually happened."""
    from src.l7_memory.vault_memory import VaultMemory

    rest = _forget_remainder(text) or ""
    all_cues = get_setting("memory", "forget_all_cues", default=[]) or []
    if rest and any(rest == str(cue).lower() for cue in all_cues):
        return get_system_prompt("system_messages", "memory_forget_all")
    not_found = get_system_prompt("system_messages", "memory_forget_not_found")
    vault = VaultMemory()
    target = _forget_target(vault, text)
    if target is None:
        return not_found
    note, fact = target
    try:
        removed = vault.remove_fact(note, fact)
    except Exception as exc:  # noqa: BLE001 — never claim a failed removal
        logger.warning("Vault fact removal failed: %s", exc)
        return get_system_prompt("system_messages", "memory_forget_failed")
    if not removed:
        return not_found
    try:
        from src.l7_memory.memory_service import get_memory_service

        get_memory_service().refresh_canvases()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Canvas refresh skipped: %s", exc)
    return get_system_prompt("system_messages", "memory_forgotten").format(note=note)


# A stored fact is a statement, not a remark about the conversation. Lines
# that begin this way report what was just said or done, not something to
# remember ("I meant Deloitte" was once stored as a fact about the user).
_FACT_META_STARTS = re.compile(
    r"^(?:i meant|what i meant|i said|i was saying|that's not|no,|you\b|the user\b)",
    re.IGNORECASE,
)


def _looks_like_fact(fact: str) -> bool:
    """Is the extracted line a statement worth remembering?

    Extraction falls back to the utterance itself when it finds no fact, so a
    clarification or a complaint would otherwise become a permanent memory.
    Only a self-contained, non-meta statement is allowed through.
    """
    text = (fact or "").strip()
    if text.endswith("?"):
        return False
    if _FACT_META_STARTS.match(text) or _is_memory_complaint(text):
        return False
    words = re.findall(r"[A-Za-z0-9']+", text)
    return len(words) >= 3 and any(len(word) > 2 for word in words)


def is_memory_request(text: str) -> bool:
    """Deterministic pre-filter: should this request go to ``memory_access``?"""
    if _is_memory_complaint(text):
        return False
    return (
        _is_recall_request(text)
        or _is_correction_request(text)
        or _is_forget_request(text)
        # "I am ..." alone is chat; see is_quiet_fact.
        or (_says_to_store(text) and not _is_small_talk(text))
    )


def is_vault_note_request(text: str) -> bool:
    """Is this a request to read a note that really lives in the vault?

    "What's in my travel note?" used to reach the Apple Notes agent, which
    answered with help text because no Apple Note carried that title. A title
    that exists in the Obsidian vault belongs to the vault; asking for "Apple
    Notes" explicitly, or naming a title only Apple Notes has, still goes to
    the Notes agent.
    """
    lower = (text or "").lower()
    if not lower.strip() or "apple notes" in lower:
        return False
    cues = get_setting("memory", "vault_note_read_cues", default=[]) or []
    if not any(str(cue).lower() in lower for cue in cues):
        return False
    from src.l7_memory.vault_memory import VaultMemory

    try:
        # Match the titles the user really has, the same way ``named_notes``
        # finds the note it will read, so routing and retrieval cannot disagree.
        return any(
            len(path.stem) >= 3 and path.stem.lower() in lower
            for path in VaultMemory().list_notes()
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Vault note lookup unavailable: %s", exc)
        return False


def is_notes_request(text: str) -> bool:
    """Deterministic pre-filter for explicit Apple Notes requests.

    Delegates to the Notes intent parser so routing and parsing agree. A note
    word (or "apple notes") must be present; chat such as "I will note that
    down" parses to ``help`` and is not routed here.
    """
    lower = (text or "").lower()
    if "apple notes" in lower:
        return True
    if not re.search(r"\bnotes?\b", lower):
        return False
    from src.l6_agents.notes_agent import _parse_intent

    try:
        return _parse_intent(text).op != "help"
    except Exception:  # noqa: BLE001 — never block chat on a parser error
        return False


def _chat_reply(text: str, context: str = "") -> str:
    """Answer conversationally a turn that turned out not to be about memory."""
    from src.l3_llm.llm_processor import LLMProcessor

    return guard_save_claims(
        LLMProcessor().generate(text, context=context or None, history=chat_history(text))
    )


# "My apologies, sir" is Casper's own.
_LEADING_MY = re.compile(r"^((?:\s*\[[a-z_]+\]\s*)?)my\b(?! apolog)", re.IGNORECASE)


def handle_memory_request(text: str, context: str = "") -> str:
    """Handle memory requests: store a fact in the vault or answer from it.

    Stores facts by appending them to the user's Obsidian vault (default note
    ``Casper Memory.md``, or the note the user names live) — the vault is the
    single source of truth. A corrected fact overwrites the bullet it
    supersedes, and an exact repeat is reported instead of stored twice.
    Recall searches chat history + vault notes.
    """
    from src.l3_llm.llm_processor import LLMProcessor
    from src.l7_memory.vault_memory import VaultMemory

    if _is_forget_request(text):
        return _forget_stored_fact(text)

    is_correction = _is_correction_request(text)
    # Route first, ask the model only when it is genuinely ambiguous. A recall
    # question must never be classified as a store ("what did I ask you to
    # remember?" was once stored as a fact), and skipping the call on the
    # deterministic paths saves a round trip on every memory turn.
    if (_is_recall_request(text) or _is_recent_facts_question(text)) and not is_correction:
        classification = "RECALL"
    elif is_correction or _is_store_request(text):
        classification = "STORE"
    else:
        classification = _classify_memory_request(text)
    llm_online = classification != ""
    is_store = classification == "STORE"

    if is_store:
        if llm_online:
            fact, note = _extract_store_target(text)
        else:
            fact, note = text, None
        if fact is None or not _looks_like_fact(fact):
            # "I meant Deloitte" is a clarification, not a fact. Answer it
            # instead of remembering the sentence.
            logger.info("Memory store refused, no fact in %r", text)
            try:
                return _chat_reply(text, context)
            except Exception as exc:  # noqa: BLE001 — never fail a turn
                logger.warning("Clarification reply failed: %s", exc)
                return get_system_prompt("system_messages", "memory_no_fact")
        vault = VaultMemory()
        if note and note != "__new__":
            note = vault.resolve_note(note) or note
        replaced: tuple[str, str] | None = None
        if is_correction:
            replaced = _reconcile_fact(vault, fact)
            if replaced is not None:
                note = replaced[0]
        if replaced is None:
            try:
                already = vault.has_fact(fact, note)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Duplicate check unavailable: %s", exc)
                already = False
            if already:
                note_name = (note or "Casper Memory").removesuffix(".md").strip()
                return get_system_prompt("system_messages", "memory_already_stored").format(
                    note=note_name
                )
        try:
            path = vault.write_fact(
                fact, note, replace=replaced[1] if replaced is not None else None
            )
        except Exception as exc:  # noqa: BLE001 — never claim a failed write
            logger.warning("Vault fact write failed: %s", exc)
            return get_system_prompt("system_messages", "memory_store_failed")
        related: list[str] = []
        try:
            from src.l7_memory.memory_service import get_memory_service

            service = get_memory_service()
            # The note we just wrote is not a "connection" to itself.
            own_note = f"{path.stem}.md" if path is not None else ""
            related = [
                name for name in VaultMemory().related_notes(fact, top_k=4) if name != own_note
            ]
            service.refresh_canvases()
        except Exception as exc:  # noqa: BLE001
            logger.debug("Canvas refresh skipped: %s", exc)
        note_name = path.stem if path is not None else (note or "Casper Memory")
        key = "memory_corrected" if replaced is not None else "memory_stored"
        confirmation = get_system_prompt("system_messages", key).format(note=note_name)
        if related:
            links = ", ".join(r.removesuffix(".md") for r in related[:3])
            confirmation += get_system_prompt("system_messages", "memory_stored_links").format(
                links=links
            )
        return confirmation

    if classification == "OTHER":
        return _chat_reply(text, context)

    docs: list[str] = []
    try:
        vault = VaultMemory()
        docs.extend(vault.named_notes(text))
        docs.extend(vault.search_text(text))
        # A fact that is literally stored must be findable even when the
        # semantic gate scores the short query as "unrelated".
        docs.extend(vault.fact_lines(text))
    except Exception as exc:  # noqa: BLE001
        logger.debug("Vault retrieval unavailable: %s", exc)
    docs = list(dict.fromkeys(docs))

    if not docs or not _recall_has_evidence(text, docs):
        # "What did I ask you to remember?" shares no words with the facts it
        # refers to, so the evidence gate would deny a non-empty memory.
        recent = _recent_fact_lines(text)
        if recent:
            return _recent_facts_reply(text, recent)
        if docs:
            logger.debug("Recall refused: no evidence in retrieved context")
        return get_system_prompt("system_messages", "no_stored_fact")
    notes = "\n".join(str(d) for d in docs)
    prompt = str(get_system_prompt("memory", "recall_prompt", default=""))
    if prompt:
        prompt = prompt.replace("{notes}", notes)
        prompt = (
            prompt.replace("{question}", text)
            if "{question}" in prompt
            else f"{prompt}\n\nUser: {text}"
        )
    else:
        prompt = (
            "Answer the user's question using ONLY the vault notes below. Answer "
            "in one short natural sentence and never quote the stored bullet.\n\n"
            f"Notes:\n{notes}\n\nUser: {text}"
        )
    answer = LLMProcessor().generate(prompt)
    if not _answer_is_grounded(text, answer, docs):
        logger.info(
            "Recall refused: answer %r carries no fact from the retrieved notes",
            answer[:120],
        )
        return get_system_prompt("system_messages", "no_stored_fact")
    return _LEADING_MY.sub(r"\1Your", answer)


_EMOTION_PREFIX = re.compile(r"^\s*\[[a-z_]+\]\s*", re.IGNORECASE)


def _save_claim_patterns(key: str = "save_claim_patterns") -> tuple[re.Pattern[str], ...]:
    raw = get_setting("chat", key, default=[]) or []
    compiled: list[re.Pattern[str]] = []
    for item in raw:
        try:
            compiled.append(re.compile(str(item), re.IGNORECASE))
        except re.error as exc:
            logger.warning("Ignoring invalid save-claim pattern %r: %s", item, exc)
    return tuple(compiled)


def _guard_save_claim(text: str) -> str:
    """Replace a chat sentence that claims a memory write that did not happen.

    Chat never writes to memory — ``memory_access`` does, and states the write
    itself — so any claim is false. Live: "You were supposed to save that."
    was answered with "I've saved your favorite tea as oolong again" after the
    fact had just been forgotten. The prompt rule forbidding the claim did not
    hold, so the sentence is replaced with the configured honest line.
    """
    plain = text.replace("\u2019", "'")
    for patterns, message in (
        ("watch_claim_patterns", "chat_no_watch_claim"),
        ("reminder_claim_patterns", "chat_no_reminder_claim"),
        ("save_claim_patterns", "chat_no_save_claim"),
    ):
        if plain and any(p.search(plain) for p in _save_claim_patterns(patterns)):
            break
    else:
        return text
    replacement = str(get_system_prompt("system_messages", message, default="")).strip()
    if not replacement:
        return text
    emotion = _EMOTION_PREFIX.match(text)
    return f"{emotion.group(0).strip()} {replacement}" if emotion else replacement


def guard_save_claims(text: str) -> str:
    """Apply :func:`_guard_save_claim` sentence by sentence to a chat reply."""
    from src.l3_llm.llm_processor import take_complete_sentences

    if not (text or "").strip():
        return text
    sentences, remainder = take_complete_sentences(text)
    if remainder.strip():
        sentences.append(remainder.strip())
    return " ".join(_guard_save_claim(sentence.strip()) for sentence in sentences)
