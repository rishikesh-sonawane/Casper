# Contributing to Casper

Thanks for contributing! This is a local-first, sandboxed AI agent project.
Please follow the conventions below.

## Development workflow

1. **Sync memory** (`.ai-memory/`): append to `session_log.md` after each step,
   update `active_task.md` / `system_state.md` at milestones, and write an ADR
   in `architectural_decisions.md` for significant decisions.
2. **Run checks before pushing:**
   ```bash
   make lint      # ruff + mypy
   make test      # pytest under src/tests/
   make format    # black + isort
   ```

## Code conventions

- **9-layer layout**: new code goes in the matching `src/lN_*` directory —
  do not cross layer boundaries.
- **Shared utilities only**: types, error codes, logging, and metrics live in
  `src/shared/`; import them, don't reimplement.
- **Config in `config/`**: no hardcoded prompts, model names, or magic numbers.
- **Sandbox discipline**: generated code runs only under `sandbox/execution_space/`
  via `src/l6_agents/coding_agent/executor.py`.
- **Error handling**: use the layer's `error_handlers.py` with a registered
  `LAYER_COMPONENT_CODE` (see [ERROR_CODES.md](ERROR_CODES.md)).
- **Docstrings**: every module has a one-line purpose docstring; keep signatures typed.
- **No comments unless necessary**; prefer self-documenting code.

## Testing (90% coverage target, 85% enforced floor)

Coverage is measured over production code only (`src/tests/*` is omitted) and
`make test` fails below 85% — the measured figure on 2026-12-07, pinned in
`pyproject.toml` `[tool.coverage.report] fail_under`. Raise the floor as tests
are added; never lower it to make a build pass.

- **Unit tests (70%)** in `src/tests/unit/` — mock all external dependencies
  (models, Ollama, OS).
- **Integration tests (20%)** in `src/tests/integration/` — E2E workflows
  (user → code → output).
- Fixtures live in `src/tests/conftest.py`.

## Commit style

Follow the repo's commit conventions (e.g. `docs:`, `feat:`, `fix:`). Commit
only intended files and never commit `.env`, `data/`, or `sandbox/` artifacts.

## Docs

Keep these in sync when behavior changes:

- `docs/project_directory_structure.md`
- `docs/ERROR_CODES.md`
- `docs/API.md`
- `docs/high_level_architectural_design.md` / `docs/low_level_architectural_design.md` (for architecture-level changes)