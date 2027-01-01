# Building a New Specialist Agent

**Last Updated**: 2026-08-18

Adding a capability (e.g., Spotify control) to Casper is a 4-step process.

## 1. Create the agent module

```bash
touch src/l6_agents/spotify_agent.py
```

Implement `SpotifyAgent(BaseAgent)`:

```python
"""Layer 6: Spotify Control Agent."""

from __future__ import annotations

from src.l6_agents.base_agent import BaseAgent
from src.shared.logging_config import get_logger

logger = get_logger("casper.l6.spotify")


class SpotifyAgent(BaseAgent):
    agent_name = "spotify"

    def run(self, task: str) -> str:
        # implement AppleScript / Apple Music bridge here
        return f"SpotifyAgent handled: {task}"
```

> Agents must subclass `BaseAgent` and implement `run(task: str) -> str`.
> The abstract base lives in `base_agent.py`.

## 2. Register a typed tool (optional)

If the model should be able to call the capability directly, add a `Tool` in
`src/l5_orchestration/tools.py` (a pydantic parameter model plus one handler
returning a `ToolResult`) and register it in `DEFAULT_TOOLS`:

```python
Tool("spotify", "Control Spotify playback", SpotifyArgs, _spotify),
```

## 3. Wire routing

Add the route to `Route`/`ROUTES` and a method to `Conductor.run` in
`src/l5_orchestration/conductor.py`. Explicit requests get a fast-path entry
in `Conductor.fast_paths()` (with its reason code); everything else reaches
the route through the keyword map (`routing.keyword_map`) or the model.

Record the route in the 60 goldens in `src/tests/unit/test_conductor_routes.py`.

## 4. Test

```bash
touch src/tests/unit/test_spotify_agent.py
pytest src/tests/unit/test_spotify_agent.py -v
```

Mock external calls (AppleScript, HTTP) with `monkeypatch`. Add an
integration test under `src/tests/integration/` for the full handoff.

## Guidelines

- **Sandbox rule**: agents that run generated code must use
  `src/l6_agents/coding_agent/executor.py` — never write to `src/`.
- **Error handling**: raise the layer error via
  `src/l6_agents/error_handlers.py` using an `AGENT_*` code; add new codes to
  `config/error_codes.json`, `src/shared/error_codes.py`, and
  `docs/ERROR_CODES.md`.
- **Config**: never hardcode personality or model names — use
  `config/system_prompts.json` and `config/models.yaml`.
- **Telemetry**: wrap hot paths with `src/shared/metrics.py` `timed()`.