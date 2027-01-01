# 01 — Apple Notes Integration

**Status**: Implemented (2026-11-20; committed as `4ae7347`)
**Complexity**: S
**Estimated effort**: 0.5–1 day
**Risk**: Medium (personal data, TCC permission, write operations)
**Depends on**: nothing new
**Approval gates**: G1 (Automation/TCC), G2 (write/create/append)

---

## 1. Problem

Casper can open apps, set volume, take screenshots, and run AppleScript, but it cannot use Apple Notes. The user wants Casper to capture notes (“note that …”), create/append notes, find notes (“what did I note about …?”), and summarize notes for TTS (never read raw HTML). Notes is local, scriptable, and already part of macOS, so this is the cheapest high-value integration.

## 2. Goals

- List Notes accounts and folders.
- Search notes by title, with optional body search.
- Read a note and return clean plain text (Notes stores HTML).
- Create a note in the configured iCloud/Notes root account/folder.
- Append text to an existing note, preserving existing content.
- Summarize note content for TTS/spoken replies.
- Keep all operations local and offline.
- Enable create/append by default; delete is off.
- Never interpolate untrusted text into executable AppleScript source.

## 3. Non-goals

- Full rich-text/HTML fidelity, attachments, images, tables, or drawings.
- Editing locked notes or notes in accounts that require re-authentication.
- Moving notes between accounts, bulk export, or sync internals.
- Managing folders beyond resolving/creating the configured target.
- Delete in v1 unless explicitly approved later; user scope is create/append.
- Bulk export, multi-account writes, or guest accounts.
- A Notes GUI automation layer (menu clicks, windows).

## 4. Current state (code references)

> **Note (2026-12-12):** this section is the pre-implementation snapshot. The
> supervisor referenced below was replaced by `src/l5_orchestration/conductor.py`
> in P2 (2026-12-08); the Notes agent now lives in `src/l6_agents/notes_agent.py`.

- `src/l6_agents/mac_control_agent.py:24` — `MacControlAgent.run()` dispatches by keywords: volume, screenshot, clipboard, window, quit, open.
- `src/l6_agents/mac_control_agent.py:55` — fallback `run_apple_script(task)` executes the raw user task as AppleScript. This is an injection risk and must not be extended to Notes.
- `src/l4_router/direct_executor.py:27` — `run_apple_script()` runs `osascript -e <script>` with a 10s timeout.
- `src/l4_router/direct_executor.py:22` — `sanitize_app_name()` only strips `"` and `\`; it is not a general-purpose AppleScript escaper.
- `src/l5_orchestration/supervisor_agent.py:19` — `TOOL_TO_NODE` has `mac_control` but no `notes`.
- `src/l5_orchestration/supervisor_agent.py:40` — `SUPERVISOR_TOOLS` has no Notes tool.
- `config/settings.yaml:288` — routing keyword map; no Notes keywords.

Notes is scriptable via AppleScript/JXA:
- `tell application "Notes"` → accounts → folders → notes.
- `note` properties: `name` (title, read-only), `body` (HTML, writable), `creation date`, `modification date`, `id`, `container`.
- Create: `make new note at folder "Notes" with properties {name:..., body:...}`.
- JXA equivalent: `Application("Notes")`, `defaultAccount.folders`, `Note({name, body})`, `folder.notes.push(note)`.

## 5. Requirements

### Functional

| ID | Requirement |
|---|---|
| N-F1 | List accounts and folders with names and note counts. |
| N-F2 | Search notes by title; return title, folder, modified date, and a short snippet. |
| N-F3 | Optionally search note bodies, bounded by `notes.max_scan` and `notes.max_results`. |
| N-F4 | Read a note by exact title or id; return plain text capped at `notes.max_body_chars`. |
| N-F5 | Create a note with a title and body in iCloud/Notes root. |
| N-F6 | Append text to an existing note, preserving existing content. |
| N-F6b | Summarize note content via LLM for spoken/text replies; do not speak raw HTML. |
| N-F7 | Resolve missing account/folder with a clear error and the available choices. |
| N-F8 | Write operations require `notes.allow_write: true`; otherwise return a read-only message. |
| N-F9 | Deletion is unavailable unless `notes.allow_delete: true` and a future explicit confirmation flow exists. |

### Non-functional

| ID | Requirement |
|---|---|
| N-N1 | No user text is interpolated into AppleScript/JXA source; pass data via argv/JSON. |
| N-N2 | No shell execution; only `osascript` with a fixed script. |
| N-N3 | 10s default timeout per operation; bounded output. |
| N-N4 | Local-only; no network calls; no cloud Notes API. |
| N-N5 | Errors are user-readable; no stack traces or full note bodies in logs. |
| N-N6 | Works on macOS 26.x with Notes.app; handles “Notes not running” and iCloud sync delay. |
| N-N7 | Unit-testable without touching the user’s real notes. |

## 6. Design decisions

### D1 — New `notes` agent/tool, not more `mac_control` keyword branches

Add `src/l6_agents/notes_agent.py` with a `NotesAgent(BaseAgent)` and `NotesService`. Keep `MacControlAgent` for app/window/volume/screenshot. Add:

- `TOOL_TO_NODE["notes"] = "notes"` in `supervisor_agent.py`.
- `SUPERVISOR_TOOLS` entry: “Search, read, create, or append Apple Notes”.
- Keyword map entries: `notes`, `note`, `notebook`, `apple notes`.
- A LangGraph node (same pattern as `mac_control`) that calls `NotesAgent.run(task)`.

**Why**: Notes has its own data model and safety rules; keeping it separate avoids turning `MacControlAgent` into an ever-growing keyword parser.

### D2 — Use JXA with argv/JSON, not string-built AppleScript

Add a helper to `src/l4_router/direct_executor.py`:

```python
def run_jxa(script: str, args: list[str] | None = None, timeout_s: float = 10.0) -> str:
    cmd = ["osascript", "-l", "JavaScript", "-e", script]
    if args:
        cmd += ["--"] + args
    ...
```

The JXA script reads `run(argv)` and parses a JSON request from `argv[0]`. The Python side sends:

```json
{"op": "create", "account": "iCloud", "folder": "Notes", "title": "...", "body_html": "..."}
```

**Why**: Passing user data as argv/JSON means quotes, backslashes, newlines, and Unicode cannot break out of a script literal. This is safer than trying to perfect an AppleScript escaper.

**Fallback**: If `osascript -l JavaScript` is unavailable (very old macOS), fail with a clear message; do not fall back to raw AppleScript interpolation.

### D3 — Read-first, write opt-in

Default config:

```yaml
notes:
  enabled: true
  default_account: "iCloud"
  default_folder: "Notes"
  allow_write: true        # user decision: create/append
  allow_delete: false
  tts_read_mode: "summary" # user decision: summarize for spoken replies
  max_results: 10
  max_scan: 200
  max_body_chars: 4000
  title_max_chars: 200
  timeout_s: 10
```

Read/search/list work when `enabled: true`. Create/append require `allow_write: true`. Delete requires `allow_delete: true` and is not implemented in v1.

**Why**: Reading is low-risk; writing into a personal notes database should be an explicit user choice.

### D4 — Body handling

- **Create/append**: escape plain text into HTML paragraphs. Convert `&`, `<`, `>`, `"`; split on blank lines into `<p>` blocks; preserve single newlines as `<br>`. Cap input at `max_body_chars`.
- **Read**: Notes returns HTML. Convert to plain text with the standard library `html.parser.HTMLParser` (no new dependency); collapse whitespace; cap output.
- **Search snippets**: strip tags from a bounded body slice; do not return full HTML.

**Why**: Notes’ `body` is HTML. Returning raw HTML to the chat/voice path would make TTS read tags; returning unescaped text on write could corrupt the note.

### D5 — Account/folder resolution

- Use `notes.default_account` and `notes.default_folder`.
- If the account/folder does not exist, return a message listing available accounts/folders; do not create a folder implicitly in v1.
- Optional future config: `notes.create_folder_if_missing: false`.

**Why**: Silently creating folders or writing to the wrong account is surprising. Listing choices lets the user correct the request.

### D6 — Search strategy

1. Title search first using a Notes `whose name contains` predicate (fast, server-side in Notes).
2. If no title matches and `notes.search_body: true`, scan up to `max_scan` notes and match the body text; stop at `max_results`.
3. Return title, folder, modified date, and a 160-character snippet.

**Why**: Full body scans of a large Notes database are slow. Title-first keeps the common case fast.

### D7 — Safety and confirmation

- Reject NUL and control characters in titles/bodies.
- Cap title length (e.g., 200 chars) and body length.
- Never accept a raw AppleScript/JXA program from the user.
- For create/append, require an explicit verb in the request (`create`, `add`, `make`, `append`, `note that`) and `allow_write: true`.
- Log operation metadata only: op, account, folder, result count, duration. Do not log note bodies by default.

## 7. Configuration changes

`config/settings.yaml` (new section):

```yaml
notes:
  enabled: true
  default_account: "iCloud"
  default_folder: "Notes"
  allow_write: true        # user decision: create/append
  allow_delete: false
  search_body: false
  tts_read_mode: "summary"
  max_results: 10
  max_scan: 200
  max_body_chars: 4000
  title_max_chars: 200
  timeout_s: 10
```

`config/settings.yaml` routing keyword map:

```yaml
routing:
  keyword_map:
    notes: notes
    note: notes
    notebook: notes
```

No prompts or model names in source.

## 8. Data flow

```
user text
  -> supervisor / keyword router
  -> notes node
  -> NotesAgent.run(task)
  -> intent parse (list | search | read | create | append)
  -> NotesService.<op>(...)
  -> run_jxa(script, [json_request])
  -> osascript -l JavaScript
  -> Notes.app
  -> formatted reply (plain text / confirmation)
```

Create/append path:

```
task -> extract title/body -> check allow_write -> escape to HTML
     -> JXA create/append -> return note name + folder (+ id if available)
```

## 9. Implementation phases

### Phase 1 — JXA helper (no Notes behavior yet)

- Add `run_jxa()` to `src/l4_router/direct_executor.py`.
- Add unit tests that mock `subprocess.run` and assert:
  - argv contains `osascript -l JavaScript -e <script> -- <json>`.
  - timeout and error handling match `run_apple_script`.
  - JSON is passed as a single argv element, not interpolated.
- `make test`, `make lint`.

### Phase 2 — Read-only NotesService

- Create `src/l6_agents/notes_agent.py` with:
  - `NotesService.list_accounts()`
  - `NotesService.list_folders(account)`
  - `NotesService.search(query, limit)`
  - `NotesService.read(title_or_id)`
- JXA scripts:
  - list accounts/folders;
  - title search (`whose name contains`);
  - read by name/id;
  - return JSON (`{"ok": true, "notes": [...]}`) to Python.
- Unit tests with a fake `run_jxa` returning JSON fixtures.
- Test error cases: Notes not running, account missing, folder missing, empty results, malformed JSON, timeout.

### Phase 3 — Supervisor wiring

- Add `notes` to `TOOL_TO_NODE`, `SUPERVISOR_TOOLS`, keyword map.
- Add the LangGraph node (mirror `mac_control`).
- Add `test_notes_agent.py` routing tests.
- Manual: “list my note folders”, “search notes for casper”, “read note titled X”.

### Phase 4 — Create/append (opt-in)

- Add `NotesService.create(title, body, account, folder)`.
- Add `NotesService.append(title, text, account, folder)`.
- Check `notes.allow_write`; return a read-only message when false.
- Escape text to HTML; cap sizes.
- Unit tests: allow_write false, success, missing folder, duplicate title behavior (Notes allows duplicate titles; define behavior: create a new note, return id/name; append targets the most recently modified exact-title match, or refuses if ambiguous).
- Manual: create a test note in a dedicated `Casper Test` folder; verify in Notes.app; append; read back.

### Phase 5 — Docs and memory

- `docs/API.md`: no HTTP/WS change; document the new agent/tool behavior if the supervisor tool list is documented.
- `docs/setup-rishi.md`: TCC permission steps, test commands, how to disable writes.
- `CHANGELOG.md`: Added.
- `.ai-memory`: active task, session log, system state, ADR for “Notes uses JXA argv + opt-in writes”.
- `make test`, `make lint`; ask before commit.

## 10. Testing strategy

### Unit

- `src/tests/unit/test_notes_agent.py`
  - list accounts/folders parsing.
  - title search result formatting.
  - body search bounded by `max_scan`.
  - read strips HTML to plain text and caps length.
  - create/append blocked when `allow_write: false`.
  - create/append success with escaped HTML.
  - missing account/folder error.
  - malformed JSON / osascript failure.
  - control characters rejected.
- `src/tests/unit/test_direct_executor.py`
  - `run_jxa` argv construction, timeout, non-zero exit.

### Integration

- Optional `src/tests/integration/test_notes_live.py`, marked `@pytest.mark.live` and skipped by default:
  - Creates a note in a dedicated `Casper Test` folder, reads it, appends, deletes it (cleanup), then verifies the folder is empty.
  - Never touches the user’s real notes.
  - Not run in CI.

### Manual checklist

- [ ] First Notes command triggers the macOS Automation prompt; approve it.
- [ ] “List my note folders” returns real folders.
- [ ] “Search notes for <known title>” returns the expected note.
- [ ] “Read note titled <known title>” returns readable plain text.
- [ ] With `allow_write: false`, “create a note …” is refused with guidance.
- [ ] With `allow_write: true`, create a note in `Casper Test`; verify in Notes.app.
- [ ] Append to that note; verify content is preserved and extended.
- [ ] A request containing quotes/newlines/HTML does not break the script.
- [ ] “Delete note …” is refused in v1.
- [ ] Notes closed / account missing / locked note produce friendly errors.

## 11. Observability

- Log at INFO: operation, account, folder, result count, duration_ms, success/failure.
- Log at WARNING: missing account/folder, TCC denial, osascript non-zero exit.
- Never log note bodies, titles with personal content at INFO (use a hash or length if needed), or full osascript stderr if it may contain note text.
- Optional metric: `notes_op_duration_ms{op=...}` if metrics infrastructure exists.

## 12. Rollback

- Set `notes.enabled: false` to disable the tool; the agent returns “Notes integration is disabled.”
- Remove the `notes` tool from `TOOL_TO_NODE`/`SUPERVISOR_TOOLS` if a full rollback is needed.
- No data migration; notes created by Casper remain in Notes.app (user can delete them manually).
- Set `allow_write: false` to roll back writes without removing the agent; the user-approved default is `true`.

## 13. Acceptance criteria

- [ ] Read/list/search work through the supervisor without raw AppleScript injection.
- [ ] Create/append work only when `allow_write: true`.
- [ ] No operation can execute arbitrary AppleScript from user text.
- [ ] TCC denial and missing account/folder are handled gracefully.
- [ ] Unit tests cover success and failure paths; `make test` and `make lint` pass.
- [ ] Manual checks pass on macOS 26.x.
- [ ] Docs, CHANGELOG, and memory are updated.
- [ ] User approves the diff and commit.

## 14. Risks and mitigations

| Risk | Mitigation |
|---|---|
| AppleScript/JXA injection | argv/JSON data channel; fixed scripts; no raw user script |
| Writing to the wrong account/folder | Explicit config + list choices on mismatch; no implicit folder creation |
| Duplicate note titles | Return id/name; append refuses ambiguous matches or targets the most recently modified with a clear message |
| Large note bodies / slow scans | Caps (`max_body_chars`, `max_scan`, `max_results`); title-first search |
| TCC prompt confusing or denied | Document the prompt; return a clear “grant Automation permission” message |
| iCloud sync delay | Return the created note id/name and note that sync may take a moment |
| Locked notes | Catch error; return “note is locked; unlock it in Notes.app” |
| Personal data in logs | Log metadata only; no bodies/titles at INFO |

## 15. Open questions (user decisions already answered)

1. Default account/folder: `iCloud` / `Notes` root (user-selected).
2. Access: read + create/append, no delete (user-selected).
3. TTS: summarize via LLM instead of reading raw note HTML (user-selected).
4. Enable `allow_write: true` immediately? Yes, with read-first trust prompt on first use.

## 15b. Open questions (for later or edge cases)

1. Multi-account/guest support.
2. Legacy migration when account/folder changes.
3. Legacy-Data search engine vs direct predicate search.
4. How to make voice/TTS reading summaries feel natural.

## 16. End result

The user can say:

- “Casper, list my note folders.”
- “Search my notes for the flight booking.”
- “Read the note titled Groceries.”
- “Note that I parked on level 3.” (only with `allow_write: true`)
- “Append ‘call the dentist’ to Groceries.” (only with `allow_write: true`)

Casper responds with clean text, creates/appends notes when enabled, summarizes for TTS, and never executes arbitrary AppleScript. Delete is not in v1 unless later explicitly approved.

## 17. Post-implementation fixes (2026-11-28)

The first implementation passed unit tests but natural-language use exposed
parser and lookup bugs. Fixed and re-verified live:

- **Case-insensitive / unique-substring title lookup** (`findNotesByTitle` in JXA):
  `read note groceries` now finds `Groceries`; an ambiguous substring returns
  the ambiguous-title error instead of silently picking one.
- **Append vs create ordering**: `add milk to the shopping note` is an append,
  not a note titled “milk to the shopping”; `add to note X: text` works.
- **Same-note appends**: the last successfully written title is remembered and
  used for “append X to the same note”; pronouns (“this/that/it”) ask for text,
  and a missing target asks which note instead of guessing.
- **Create phrasings**: `note that …`, `note: …`, `take a note: …`,
  `create/make/save/add a note [titled|called|named] X [with body Y]`,
  `new note X`, `write a note about X`.
- **Read phrasings**: `open my note called X`, `what's in my note X`, trailing
  punctuation stripped from titles.
- **Cleaner replies**: read output strips the duplicated title line; search
  snippets no longer repeat the title; summary prompts substitute `{text}`
  exactly once and strip a leading `[emotion]` tag.
- **Routing consistency**: `is_notes_request` delegates to the same parser, so
  chat like “I will note that down” stays in chat.
- Tests: `test_notes_agent.py` grew to 49 tests; full suite 405 passed;
  ruff + mypy clean. Live create/append/read/search/summary verified with
  temp notes and cleanup.
