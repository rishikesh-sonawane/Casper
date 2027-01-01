# AGENTS.md — Session Instructions (read before starting)

These rules apply to **every** session. Load this file plus `.ai-memory/` before any work.

## 1. Memory bank (`.ai-memory/`) — update it yourself

The `.ai-memory/README` defines the protocol. Follow it continuously, **without being asked**:

- `active_task.md` → update at the **start** of each step (what you're doing now + next steps).
- `session_log.md` → **append** an entry after every completed step. Never rewrite it.
- `system_state.md` → tick checkboxes when a milestone flips.
- `architectural_decisions.md` → write a new ADR whenever a significant decision lands.
- `system-context.md` → structural anchor (mission, stack, constraints). Edit rarely.

The repo (code + this folder) is the source of truth. When memory and code conflict, **the code wins**; then fix the memory file.

**Start here**: `docs/HANDOFF.md` has the current status, the next step and the user's standing rules. Update it before a session ends.

**Roadmap**: `docs/plans/07-jarvis-roadmap.md` is the working list. When asked to continue the roadmap, take its first open item and update its status there.

## 2. No assumptions — always ask first

**Do not assume anything.** When a requirement, choice, or next action is not 100% clear, **stop and ask the user** rather than guessing.

- **Intent**: never invent requirements, features, names, or behavior. If the request is ambiguous, state what you think is being asked and confirm before proceeding.
- **Technical decisions**: library/framework choice, architecture changes, naming conventions, file placement, port/config values — ask before deciding unless the user explicitly delegated it.
- **Side effects**: before any action with a lasting effect — installing packages, running servers/builds, deleting or renaming files, modifying `.env`/config, Docker builds, model pulls — confirm first.
- **Scope**: only do what was asked. Don't expand scope, "improve" unrelated code, or add unrequested files.
- **When you are about to decide**: if you catch yourself choosing between options, list the options and ask which one the user wants.

**Before downloading or installing anything** (model, package, tool):

1. Check it works on this device: Apple Silicon Mac, 16 GB RAM, macOS, `.venv-tts` (Python 3.12), free disk.
2. Estimate its memory use, **added to the whole Casper suite** running at once (server with speech models, the browser, Docker/SearXNG, Ollama if used). Measure Casper with `footprint -p <pid>`; `ps` misses GPU memory.
3. Tell the user both results with the download size, and only download and install if it fits and they approve.
4. Afterwards, measure the real peak and report it; remove it if it does not fit.

## 3. Commits — always ask first

**NEVER commit without asking the user first.** Before any commit:

1. Ask for explicit approval.
2. Inspect `git status`, `git diff`, and `git log --oneline -10`.
3. Stage only intended files. Never commit `.env`, `data/`, `sandbox/`, or `.venv/` (they are git-ignored).
4. Use a concise message matching the repo style (e.g. `docs: memory sync — <what changed>`).
5. **No AI attribution** — never add `🤖 Generated with Codebuff`, `Co-Authored-By: Codebuff <noreply@codebuff.com>` or any similar trailer/footer to a commit message.

## 4. Code change discipline

- **Follow existing conventions** — check the surrounding code first; never guess a framework/library is available (verify it's already used before importing).
- **Minimal diffs** — change only what the task requires.
- **No unrequested comments** — don't add comments to code unless the user asks.
- **Config stays in `config/`** — no hardcoded prompts, model names, or magic numbers in source.
- **Sandbox rule** — generated code runs only under `sandbox/`; never let an agent modify `src/` through execution.
- **Don't touch what you're not asked to** — including `.env` values, storage paths, and git history.

## 5. Verify before finishing

Run the project checks after code changes:

```bash
make test    # pytest under src/tests/
make lint    # ruff + mypy
```

Update `docs/` and `CHANGELOG.md` when behavior or structure changes.