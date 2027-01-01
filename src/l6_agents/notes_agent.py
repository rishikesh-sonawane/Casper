"""Layer 6: Apple Notes agent.

All Notes access goes through fixed JXA scripts. User data is passed to
``osascript`` as one JSON argv element, never interpolated into script source.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any

from src.l4_router.direct_executor import run_jxa
from src.l6_agents.base_agent import BaseAgent
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, get_system_prompt

logger = get_logger("casper.l6.notes")

# Track the most-recently written note title so "append ... to the same note"
# keeps working across turns and restarts. Updated only after a successful
# create/append; the value lives in the connection's session (session.py).


def _get_last_note_title() -> str | None:
    from src.l5_orchestration.session import current_session

    return current_session().notes_last_note


def _set_last_note_title(title: str | None) -> None:
    from src.l5_orchestration.session import set_last_note_title

    set_last_note_title(title)


_JXA_SCRIPT = r"""function run(argv) {
  var notesApp = Application("Notes");
  notesApp.includeStandardAdditions = true;

  function send(obj) { return JSON.stringify(obj); }
  function fail(code, message) { return send({ok: false, error: code, message: message}); }
  function decodeEntities(value) {
    return String(value || "")
      .replace(/&nbsp;/g, " ")
      .replace(/&amp;/g, "&")
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">")
      .replace(/&quot;/g, "\"")
      .replace(/&#39;/g, "'");
  }
  function plain(html) {
    return decodeEntities(String(html || "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ")).trim();
  }
  function isoDate(note) {
    try { return note.modificationDate().toISOString(); } catch (e) { return ""; }
  }
  function findAccount(name) {
    var accounts = notesApp.accounts();
    for (var i = 0; i < accounts.length; i++) {
      if (accounts[i].name() === name) return accounts[i];
    }
    return null;
  }
  function findFolder(account, name) {
    var folders = account.folders();
    for (var i = 0; i < folders.length; i++) {
      if (folders[i].name() === name) return folders[i];
    }
    return null;
  }
  function accountNames() {
    return notesApp.accounts().map(function (a) { return a.name(); });
  }
  function folderNames(account) {
    return account.folders().map(function (f) { return f.name(); });
  }
  // Exact (case-insensitive) title matches win; otherwise a unique
  // case-insensitive substring match is accepted.
  function findNotesByTitle(folder, title) {
    var target = String(title || "").trim().toLowerCase();
    if (!target) return [];
    var all = folder.notes();
    var exact = [];
    var partial = [];
    for (var i = 0; i < all.length; i++) {
      var name = String(all[i].name() || "").trim();
      var lower = name.toLowerCase();
      if (lower === target) exact.push(all[i]);
      else if (lower.indexOf(target) >= 0) partial.push(all[i]);
    }
    return exact.length ? exact : partial;
  }
  function noteRecord(note, folderName, includeSnippet) {
    return {
      title: note.name(),
      id: note.id(),
      folder: folderName,
      modified: isoDate(note),
      snippet: includeSnippet ? plain(note.body()).slice(0, 160) : ""
    };
  }

  try {
    if (!argv || argv.length === 0) return fail("bad_request", "missing request");
    var req;
    try { req = JSON.parse(argv[0]); } catch (e) { return fail("bad_request", "invalid json"); }
    if (!req || typeof req !== "object" || !req.op) return fail("bad_request", "missing op");

    var accountName = req.account || "iCloud";
    var folderName = req.folder || "Notes";
    var op = req.op;

    if (op === "list_accounts") {
      return send({ok: true, accounts: accountNames()});
    }

    var account = findAccount(accountName);
    if (!account) {
      return fail("account_missing", "available: " + accountNames().join(", "));
    }

    if (op === "list_folders") {
      var folders = account.folders().map(function (f) {
        return {name: f.name(), count: f.notes().length};
      });
      return send({ok: true, account: account.name(), folders: folders});
    }

    var folder = findFolder(account, folderName);
    if (!folder) {
      return fail("folder_missing", "available: " + folderNames(account).join(", "));
    }

    if (op === "search") {
      var query = String(req.query || "").toLowerCase();
      var limit = Math.max(1, Math.min(50, parseInt(req.limit || "10", 10) || 10));
      var scan = Math.max(1, Math.min(1000, parseInt(req.max_scan || "200", 10) || 200));
      var searchBody = req.search_body === true;
      var includeSnippet = req.snippets === true;
      var notes = folder.notes();
      var out = [];
      var seen = {};
      var i, name, body, text;
      for (i = 0; i < notes.length && out.length < limit; i++) {
        name = notes[i].name();
        if (name.toLowerCase().indexOf(query) >= 0) {
          out.push(noteRecord(notes[i], folder.name(), includeSnippet));
          seen[notes[i].id()] = true;
        }
      }
      if (searchBody && out.length < limit) {
        for (i = 0; i < notes.length && i < scan && out.length < limit; i++) {
          if (seen[notes[i].id()]) continue;
          text = plain(notes[i].body());
          if (text.toLowerCase().indexOf(query) >= 0) {
            out.push(noteRecord(notes[i], folder.name(), includeSnippet));
            seen[notes[i].id()] = true;
          }
        }
      }
      return send({ok: true, notes: out});
    }

    if (op === "read") {
      var matches = [];
      if (req.note_id) {
        var byId = folder.notes.whose({id: req.note_id});
        if (byId.length > 0) matches = [byId[0]];
      } else if (req.title) {
        matches = findNotesByTitle(folder, req.title);
      }
      if (matches.length === 0) return fail("not_found", "no matching note");
      if (matches.length > 1) {
        return fail("ambiguous_title", matches.map(function (n) { return n.name(); }).join(", "));
      }
      return send({ok: true, title: matches[0].name(), id: matches[0].id(), body: matches[0].body() || ""});
    }

    if (op === "create") {
      var note = notesApp.make({
        new: "note",
        at: folder,
        withProperties: {name: String(req.title || ""), body: String(req.body_html || "")}
      });
      return send({ok: true, title: note.name(), id: note.id(), folder: folder.name()});
    }

    if (op === "append") {
      var target = null;
      if (req.note_id) {
        var targetById = folder.notes.whose({id: req.note_id});
        if (targetById.length > 0) target = targetById[0];
      } else if (req.title) {
        var candidates = findNotesByTitle(folder, req.title);
        if (candidates.length > 1) {
          return fail("ambiguous_title", candidates.map(function (n) { return n.name(); }).join(", "));
        }
        if (candidates.length === 1) target = candidates[0];
      }
      if (!target) return fail("not_found", "no matching note");
      var existing = target.body() || "";
      target.body = existing + String(req.append_html || "");
      return send({ok: true, title: target.name(), id: target.id(), folder: folder.name()});
    }

    return fail("unsupported_op", String(op));
  } catch (e) {
    return fail("notes_error", String(e && e.message ? e.message : e));
  }
}
"""

_OPS = {"list_accounts", "list_folders", "search", "read", "create", "append"}
_BREAK_TAGS = {"br", "div", "p", "li", "h1", "h2", "h3", "h4", "tr", "table", "ul", "ol"}


class NotesError(RuntimeError):
    """A Notes operation failed with a user-presentable code."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message


class NotesWriteDisabled(NotesError):
    """Notes writes are disabled by config."""

    def __init__(self) -> None:
        super().__init__("write_disabled", "notes writes are disabled")


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in _BREAK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        return

    def handle_data(self, data: str) -> None:
        self._parts.append(data)

    def text(self) -> str:
        raw = "".join(self._parts)
        raw = re.sub(r"[ \t\r\f\v]+", " ", raw)
        raw = re.sub(r" *\n *", "\n", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def strip_html(value: str) -> str:
    """Convert Notes HTML to readable plain text."""
    parser = _TextExtractor()
    parser.feed(value)
    return parser.text()


def _escape_html(value: str) -> str:
    return (
        value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def text_to_html(value: str) -> str:
    """Convert plain text to Notes-safe HTML paragraphs."""
    escaped = _escape_html(value)
    blocks = re.split(r"\n\s*\n", escaped)
    parts: list[str] = []
    for block in blocks:
        block = block.strip("\n")
        if not block.strip():
            continue
        parts.append("<div>" + block.replace("\n", "<br>") + "</div>")
    return "".join(parts) or "<div></div>"


def _validate_text(value: str, max_chars: int, field: str, *, truncate: bool = False) -> str:
    if not isinstance(value, str):
        raise NotesError("bad_request", f"{field} must be text")
    if "\x00" in value or any(ord(char) < 32 and char not in "\n\r\t" for char in value):
        raise NotesError("bad_request", f"{field} contains control characters")
    cleaned = value.strip()
    if len(cleaned) > max_chars:
        if truncate:
            cleaned = cleaned[:max_chars].rstrip()
        else:
            raise NotesError("too_long", f"{field} is too long")
    return cleaned


class NotesService:
    """Notes operations via a fixed JXA bridge."""

    def __init__(
        self,
        runner: Callable[..., str] | None = None,
        *,
        account: str | None = None,
        folder: str | None = None,
        timeout_s: float | None = None,
        max_results: int | None = None,
        max_scan: int | None = None,
        max_body_chars: int | None = None,
        title_max_chars: int | None = None,
        allow_write: bool | None = None,
        search_body: bool | None = None,
        search_snippets: bool | None = None,
    ) -> None:
        self._runner = runner or run_jxa
        self.account = str(
            account
            if account is not None
            else get_setting("notes", "default_account", default="iCloud")
        )
        self.folder = str(
            folder
            if folder is not None
            else get_setting("notes", "default_folder", default="Notes")
        )
        self.timeout_s = float(
            timeout_s if timeout_s is not None else get_setting("notes", "timeout_s", default=10)
        )
        self.max_results = int(
            max_results
            if max_results is not None
            else get_setting("notes", "max_results", default=10)
        )
        self.max_scan = int(
            max_scan if max_scan is not None else get_setting("notes", "max_scan", default=200)
        )
        self.max_body_chars = int(
            max_body_chars
            if max_body_chars is not None
            else get_setting("notes", "max_body_chars", default=4000)
        )
        self.title_max_chars = int(
            title_max_chars
            if title_max_chars is not None
            else get_setting("notes", "title_max_chars", default=200)
        )
        self.allow_write = bool(
            allow_write
            if allow_write is not None
            else get_setting("notes", "allow_write", default=False)
        )
        self.search_body = bool(
            search_body
            if search_body is not None
            else get_setting("notes", "search_body", default=False)
        )
        self.search_snippets = bool(
            search_snippets
            if search_snippets is not None
            else get_setting("notes", "search_snippets", default=True)
        )

    def _call(self, op: str, **payload: Any) -> dict[str, Any]:
        if op not in _OPS:
            raise NotesError("unsupported_op", op)
        request = {"op": op, "account": self.account, "folder": self.folder, **payload}
        request_json = json.dumps(request, ensure_ascii=False, separators=(",", ":"))
        if len(request_json.encode("utf-8")) > 65536:
            raise NotesError("request_too_large", "request is too large")
        try:
            raw = self._runner(_JXA_SCRIPT, [request_json], timeout_s=self.timeout_s)
        except Exception:  # noqa: BLE001 — never leak osascript stderr
            logger.warning("Notes JXA bridge failed for op=%s", op)
            raise NotesError("notes_unavailable") from None
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            raise NotesError("invalid_response") from None
        if not isinstance(data, dict) or data.get("ok") is not True:
            code = str(data.get("error") if isinstance(data, dict) else "invalid_response")
            message = str(data.get("message") if isinstance(data, dict) else "")
            raise NotesError(code or "notes_error", message)
        return data

    def list_accounts(self) -> dict[str, Any]:
        return self._call("list_accounts")

    def list_folders(self) -> dict[str, Any]:
        return self._call("list_folders")

    def search(
        self, query: str, *, limit: int | None = None, search_body: bool | None = None
    ) -> dict[str, Any]:
        cleaned = _validate_text(query, 200, "query", truncate=True)
        if not cleaned:
            raise NotesError("bad_request", "empty query")
        return self._call(
            "search",
            query=cleaned,
            limit=int(limit or self.max_results),
            max_scan=self.max_scan,
            search_body=bool(search_body if search_body is not None else self.search_body),
            snippets=self.search_snippets,
        )

    def read(self, *, title: str | None = None, note_id: str | None = None) -> dict[str, Any]:
        if not title and not note_id:
            raise NotesError("bad_request", "missing note title or id")
        cleaned_title = (
            _validate_text(title, self.title_max_chars, "title", truncate=True) if title else None
        )
        return self._call("read", title=cleaned_title, note_id=note_id)

    def create(self, title: str, body: str) -> dict[str, Any]:
        if not self.allow_write:
            raise NotesWriteDisabled()
        cleaned_title = _validate_text(title, self.title_max_chars, "title", truncate=True)
        cleaned_body = _validate_text(body, self.max_body_chars, "body")
        if not cleaned_title:
            raise NotesError("bad_request", "empty title")
        return self._call("create", title=cleaned_title, body_html=text_to_html(cleaned_body))

    def append(
        self, text: str, *, title: str | None = None, note_id: str | None = None
    ) -> dict[str, Any]:
        if not self.allow_write:
            raise NotesWriteDisabled()
        if not title and not note_id:
            raise NotesError("bad_request", "missing note title or id")
        cleaned_text = _validate_text(text, self.max_body_chars, "text")
        if not cleaned_text:
            raise NotesError("bad_request", "empty text")
        cleaned_title = (
            _validate_text(title, self.title_max_chars, "title", truncate=True) if title else None
        )
        return self._call(
            "append", title=cleaned_title, note_id=note_id, append_html=text_to_html(cleaned_text)
        )


@dataclass(frozen=True)
class _Intent:
    op: str
    params: dict[str, Any]


def _clean(value: str) -> str:
    return value.strip().strip("\"'").strip()


def _clean_title(value: str) -> str:
    return _clean(value).rstrip(".,;:!?").strip()


def _split_title_body(text: str) -> tuple[str, str]:
    """Use the first line (up to 80 chars) as the title; keep the rest as body."""
    cleaned = text.strip()
    if not cleaned:
        return "Note", ""
    lines = cleaned.splitlines()
    first = lines[0].strip()
    rest = "\n".join(lines[1:]).strip()
    if len(first) <= 80:
        return _clean_title(first) or "Note", rest
    overflow = first[80:].strip()
    body = "\n".join(part for part in (overflow, rest) if part)
    return _clean_title(first[:80]), body


_CREATE_VERBS = r"(?:create|add|make|new|save|write|take)"


def _parse_create(text: str) -> _Intent | None:
    match = re.match(
        rf"^\s*(?:please\s+)?{_CREATE_VERBS}\b\s*(.*)$", text, re.IGNORECASE | re.DOTALL
    )
    if not match:
        return None
    rest = re.sub(
        r"^(?:a|an|the|my|new|quick)\s+", "", match.group(1).strip(), flags=re.IGNORECASE
    ).strip()
    if not re.match(r"^notes?\b", rest, re.IGNORECASE):
        return None
    after = re.sub(r"^notes?\b", "", rest, count=1, flags=re.IGNORECASE).strip()
    # "add a note to my Ideas notebook" -> a note in the configured folder.
    after = re.sub(r"^to\s+(?:my|the)\s+.+?\s+notebook\s*$", "", after, flags=re.IGNORECASE).strip()

    titled = re.match(
        r"^(?:titled|called|named)\s+[\"']?(.+?)[\"']?"
        r"(?:\s+(?:with\s+(?:the\s+)?(?:body|content|text)|that\s+says|saying)\s*:?\s+[\"']?(.+?)[\"']?)?\s*$",
        after,
        re.IGNORECASE | re.DOTALL,
    )
    if titled:
        title = _clean_title(titled.group(1)) or "Note"
        body = _clean(titled.group(2)) if titled.group(2) else ""
        return _Intent("create", {"title": title, "body": body})

    with_body = re.match(
        r"^with\s+(?:body|content|text)\s+[\"']?(.+?)[\"']?\s*$",
        after,
        re.IGNORECASE | re.DOTALL,
    )
    if with_body:
        title, body = _split_title_body(_clean(with_body.group(1)))
        return _Intent("create", {"title": title, "body": body})

    about = re.match(r"^(?:about|that)\s+(.+)$", after, re.IGNORECASE | re.DOTALL)
    if about:
        title, body = _split_title_body(_clean(about.group(1)))
        return _Intent("create", {"title": title, "body": body})

    if not after:
        return _Intent("create", {"title": "Note", "body": ""})
    return _Intent("create", {"title": _clean_title(after) or "Note", "body": ""})


def _parse_intent(task: str) -> _Intent:
    text = (task or "").strip()
    lower = text.lower()
    if not text:
        return _Intent("help", {})

    if re.search(r"\b(delete|remove|erase)\b.*\bnotes?\b", lower):
        return _Intent("delete", {})

    if re.search(r"\b(?:list|show)\b.*\baccounts?\b", lower) or re.search(
        r"\bnotes?\s+accounts?\b", lower
    ):
        return _Intent("list_accounts", {})
    if re.search(r"\b(?:list|show)\b.*\bfolders?\b", lower) or re.search(
        r"\bnotes?\s+folders?\b", lower
    ):
        return _Intent("list_folders", {})

    # Append / add-to-existing must run before create: "add milk to the
    # shopping note" is an append, not a new note titled "milk to the shopping".
    same_note = re.search(
        r"\b(?:append|add)\s+(.+?)\s+(?:as\s+well\s+)?(?:in|to)\s+the\s+same\s+note\s*$",
        text,
        re.IGNORECASE,
    )
    if same_note:
        return _Intent("append", {"text": _clean(same_note.group(1)), "same_note": True})

    as_well = re.search(
        r"\b(?:append|add)\s+(.+?)\s+as\s+well\s+(?:in|to)\s+(?:my\s+|the\s+)?(.+?)\s+note\s*$",
        text,
        re.IGNORECASE,
    )
    if as_well:
        return _Intent(
            "append", {"text": _clean(as_well.group(1)), "title": _clean_title(as_well.group(2))}
        )

    to_note = re.search(
        r"\b(?:append|add)\s+(.+?)\s+to\s+(?:my\s+|the\s+)?notes?\s+"
        r"(?:titled\s+|called\s+|named\s+)?[\"']?(.+?)[\"']?\s*$",
        text,
        re.IGNORECASE,
    )
    if to_note:
        return _Intent(
            "append", {"text": _clean(to_note.group(1)), "title": _clean_title(to_note.group(2))}
        )

    note_colon = re.search(
        r"\b(?:append|add)\s+to\s+(?:my\s+|the\s+)?notes?\s+"
        r"(?:titled\s+|called\s+|named\s+)?(.+?)\s*[:\-]\s*(.+)$",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if note_colon:
        return _Intent(
            "append",
            {"text": _clean(note_colon.group(2)), "title": _clean_title(note_colon.group(1))},
        )

    to_title_note = re.search(
        r"\b(?:append|add)\s+(.+?)\s+to\s+(?:my\s+|the\s+)?(.+?)\s+note\s*$",
        text,
        re.IGNORECASE,
    )
    if to_title_note:
        return _Intent(
            "append",
            {"text": _clean(to_title_note.group(1)), "title": _clean_title(to_title_note.group(2))},
        )

    append_to_title = re.match(
        r"^\s*(?:please\s+)?append\s+(.+?)\s+to\s+(?:my\s+|the\s+)?(.+?)\s*$",
        text,
        re.IGNORECASE,
    )
    if append_to_title:
        return _Intent(
            "append",
            {
                "text": _clean(append_to_title.group(1)),
                "title": _clean_title(append_to_title.group(2)),
            },
        )

    if re.match(r"^\s*(?:please\s+)?append\b", text, re.IGNORECASE):
        rest = re.sub(r"^\s*(?:please\s+)?append\s*", "", text, flags=re.IGNORECASE).strip()
        return _Intent("append", {"text": _clean(rest), "same_note": True})

    # Create. Anchored so chat like "I will note that down" is not a note.
    note_that = re.match(
        r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?notes?\s+that\s+(.+)$",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if note_that:
        title, body = _split_title_body(_clean(note_that.group(1)))
        return _Intent("create", {"title": title, "body": body})

    note_colon_create = re.match(
        r"^\s*(?:please\s+)?(?:take\s+(?:a\s+)?|make\s+(?:a\s+)?|write\s+(?:a\s+)?|add\s+(?:a\s+)?)?"
        r"notes?\s*[:\-]\s*(.+)$",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if note_colon_create:
        title, body = _split_title_body(_clean(note_colon_create.group(1)))
        return _Intent("create", {"title": title, "body": body})

    created = _parse_create(text)
    if created is not None:
        return created

    # Search runs before read so "notes about X" is a search, not a title.
    search_match = re.search(
        r"\b(?:search|find|look\s+for)\s+(?:my\s+|the\s+)?notes?\s+(?:for|about|containing|with)\s+(.+)$",
        text,
        re.IGNORECASE,
    )
    if search_match:
        return _Intent("search", {"query": _clean_title(search_match.group(1))})
    what_did_i_note = re.search(
        r"\bwhat\s+did\s+i\s+note\s+(?:about|on|regarding)\s+(.+)$",
        text,
        re.IGNORECASE,
    )
    if what_did_i_note:
        return _Intent("search", {"query": _clean_title(what_did_i_note.group(1))})
    any_notes = re.search(
        r"\b(?:do\s+i\s+have\s+)?(?:any\s+)?notes?\s+(?:for|about|containing)\s+(.+)$",
        text,
        re.IGNORECASE,
    )
    if any_notes:
        return _Intent("search", {"query": _clean_title(any_notes.group(1))})

    what_in = re.search(
        r"\bwhat(?:'s| is| are)?\s+(?:in|inside)\s+(?:my\s+|the\s+)?notes?\s+"
        r"(?:titled\s+|called\s+|named\s+)?[\"']?(.+?)[\"']?\s*$",
        text,
        re.IGNORECASE,
    )
    if what_in:
        return _Intent("read", {"title": _clean_title(what_in.group(1))})
    read_match = re.search(
        r"\b(?:read|show|open|display)\s+(?:me\s+)?(?:my\s+|the\s+)?notes?\s+"
        r"(?:titled\s+|called\s+|named\s+)?[\"']?(.+?)[\"']?\s*$",
        text,
        re.IGNORECASE,
    )
    if read_match:
        return _Intent("read", {"title": _clean_title(read_match.group(1))})
    what_note = re.search(
        r"\bwhat\s+is\s+(?:my\s+|the\s+)?note\s+(?:titled\s+|called\s+|named\s+)?[\"']?(.+?)[\"']?\s*$",
        text,
        re.IGNORECASE,
    )
    if what_note:
        return _Intent("read", {"title": _clean_title(what_note.group(1))})

    if re.search(r"\b(list|show)\b.*\bnotes?\b", lower):
        return _Intent("list_folders", {})
    return _Intent("help", {})


# Notes can contain anything the user pasted, including API keys. A live
# read-back once spoke a stored Groq key aloud, so key-shaped strings are
# masked before any note text is summarised, spoken or printed.
_SECRET_RE = re.compile(
    r"\b(?:"
    r"gsk_[A-Za-z0-9]{20,}"
    r"|sk-[A-Za-z0-9_-]{20,}"
    r"|ghp_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|AIza[0-9A-Za-z_-]{30,}"
    r")\b"
)


def _redact_secrets(text: str) -> str:
    """Mask key-shaped strings in note content."""
    return _SECRET_RE.sub("[redacted]", text)


def _prompt(key: str) -> str:
    return str(get_system_prompt("agents", "notes", key, default=""))


def _format_accounts(data: dict[str, Any]) -> str:
    accounts = [str(item) for item in data.get("accounts", [])]
    if not accounts:
        return _prompt("no_accounts") or "No Notes accounts found."
    return (_prompt("accounts_intro") or "Notes accounts: ") + ", ".join(accounts)


def _format_folders(data: dict[str, Any]) -> str:
    account = str(data.get("account") or "")
    folders = data.get("folders") or []
    if not folders:
        return _prompt("no_folders") or f"No folders found in {account}."
    parts = []
    for folder in folders:
        name = str(folder.get("name", ""))
        count = folder.get("count", 0)
        parts.append(f"{name} ({count} notes)")
    return f"Folders in {account}: " + ", ".join(parts)


def _format_search(data: dict[str, Any]) -> str:
    notes = data.get("notes") or []
    if not notes:
        return _prompt("no_results") or "No matching notes found."
    lines = []
    for note in notes:
        title = str(note.get("title", ""))
        folder = str(note.get("folder", ""))
        snippet = str(note.get("snippet", "")).strip()
        if snippet.startswith(title):
            snippet = snippet[len(title) :].lstrip(" \n-—:,")
        line = f"- {title} ({folder})"
        if snippet:
            line += f" — {snippet}"
        lines.append(_redact_secrets(line))
    return "\n".join(lines)


def _format_error(exc: NotesError) -> str:
    code = exc.code
    if code == "account_missing":
        base = _prompt("account_missing") or "I couldn't find that Notes account."
        return f"{base} {exc.message}" if exc.message else base
    if code == "folder_missing":
        base = _prompt("folder_missing") or "I couldn't find that Notes folder."
        return f"{base} {exc.message}" if exc.message else base
    if code == "not_found":
        return _prompt("not_found") or "I couldn't find that note."
    if code == "ambiguous_title":
        return (
            _prompt("ambiguous_title")
            or "There are multiple notes with that title; please be more specific."
        )
    if code == "too_long":
        return _prompt("too_long") or "That note text is too long."
    if code == "bad_request":
        return _prompt("bad_request") or "I couldn't understand that Notes request."
    if code == "notes_unavailable":
        return (
            _prompt("unavailable")
            or "I couldn't reach Notes. Make sure Notes is installed and allowed to be controlled."
        )
    return _prompt("error") or "Notes operation failed."


class NotesAgent(BaseAgent):
    """Specialist agent for Apple Notes."""

    agent_name = "notes"

    def __init__(self, service: NotesService | None = None) -> None:
        super().__init__()
        self.service = service or NotesService()
        self.enabled = bool(get_setting("notes", "enabled", default=True))
        self.tts_read_mode = str(get_setting("notes", "tts_read_mode", default="summary"))

    def _summarize(self, text: str) -> str:
        prompt = _prompt("summary_prompt")
        if not prompt:
            return text[: self.service.max_body_chars]
        if "{text}" in prompt:
            prompt = prompt.replace("{text}", text)
        else:
            prompt = f"{prompt}\n\nNote:\n{text}"
        try:
            from src.l3_llm.llm_processor import LLMProcessor

            summary = LLMProcessor().generate(prompt)
            summary = re.sub(r"^\[[a-z]+\]\s*", "", summary.strip(), flags=re.IGNORECASE)
            return summary or text[: self.service.max_body_chars]
        except Exception:  # noqa: BLE001 — summary is best-effort
            logger.warning("Notes summary failed; returning truncated text")
            return text[: self.service.max_body_chars]

    def run(self, task: str) -> str:
        if not self.enabled:
            return _prompt("disabled") or "Notes integration is disabled."
        try:
            intent = _parse_intent(task)
            op = intent.op
            params = intent.params
            if op == "delete":
                return _prompt("delete_disabled") or "Deleting notes is not supported."
            if op == "list_accounts":
                logger.info("Notes op=list_accounts")
                return _format_accounts(self.service.list_accounts())
            if op == "list_folders":
                logger.info("Notes op=list_folders")
                return _format_folders(self.service.list_folders())
            if op == "search":
                data = self.service.search(str(params["query"]))
                logger.info("Notes op=search results=%s", len(data.get("notes", [])))
                return _format_search(data)
            if op == "read":
                data = self.service.read(title=params.get("title"), note_id=params.get("note_id"))
                text = strip_html(str(data.get("body", "")))
                title = str(data.get("title", "")).strip()
                if title and text.startswith(title):
                    text = text[len(title) :].lstrip("\n ")
                text = _redact_secrets(text)[: self.service.max_body_chars]
                if self.tts_read_mode == "summary":
                    text = self._summarize(text)
                return text or (_prompt("empty_note") or "That note is empty.")
            if op == "create":
                data = self.service.create(str(params["title"]), str(params.get("body", "")))
                _set_last_note_title(str(data.get("title", "")))
                logger.info("Notes op=create ok")
                return (_prompt("created") or "Created note {title} in {folder}.").format(
                    title=data.get("title", ""), folder=data.get("folder", "")
                )
            if op == "append":
                text = str(params.get("text", "")).strip()
                if not text or text.lower() in {"this", "that", "it"}:
                    return _prompt("missing_text") or "What should I add to the note?"
                target_title = params.get("title")
                if not target_title and params.get("same_note"):
                    target_title = _get_last_note_title()
                if not target_title and not params.get("note_id"):
                    return _prompt("missing_target") or "Tell me which note to append to."
                data = self.service.append(text, title=target_title, note_id=params.get("note_id"))
                _set_last_note_title(str(data.get("title", "")))
                logger.info("Notes op=append ok")
                return (_prompt("appended") or "Appended to {title}.").format(
                    title=data.get("title", "")
                )
            return (
                _prompt("help")
                or "Try: list note folders, search notes for X, read note titled X, or note that X."
            )
        except NotesWriteDisabled:
            logger.info("Notes op blocked: writes disabled")
            return (
                _prompt("write_disabled")
                or "Notes writes are disabled. Set notes.allow_write: true to enable them."
            )
        except NotesError as exc:
            logger.info("Notes op failed: code=%s", exc.code)
            return _format_error(exc)
        except Exception:
            logger.exception("Notes agent failed unexpectedly")
            return (
                _prompt("unavailable")
                or "I couldn't reach Notes. Make sure Notes is installed and allowed to be controlled."
            )
