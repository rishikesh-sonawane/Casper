"""Layer 6: Mac Control Agent (AppleScript-based OS manipulation)."""

from __future__ import annotations

from pathlib import Path

from src.l4_router.direct_executor import (
    open_application,
    quit_application,
    run_apple_script,
    sanitize_app_name,
    set_volume,
    take_screenshot,
)
from src.l6_agents.base_agent import BaseAgent
from src.shared.logging_config import get_logger

logger = get_logger("casper.l6.mac")


class MacControlAgent(BaseAgent):
    agent_name = "mac_control"

    def run(self, task: str) -> str:
        """Dispatch a natural-language OS command to a safe AppleScript action."""
        lower = task.lower()
        if "volume" in lower:
            level = "".join(c for c in task if c.isdigit()) or "50"
            return set_volume(int(level))
        if "screenshot" in lower:
            if "file" in lower or "save" in lower:
                folder = Path(__file__).resolve().parents[2] / "sandbox" / "artifacts"
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / "mac-screenshot.png"
                return take_screenshot(str(path))
            return take_screenshot()
        if "clipboard" in lower or "pasteboard" in lower:
            if any(k in lower for k in ("set", "copy", "write")):
                value = task.split("to", 1)[-1].strip().replace('"', "")
                return run_apple_script(f'set the clipboard to "{sanitize_app_name(value)}"')
            return run_apple_script('do shell script "pbpaste"')
        if "window" in lower:
            if "list" in lower or "show" in lower:
                return run_apple_script(
                    'tell application "System Events" to get name of every process whose visible is true'
                )
            for verb in ("activate", "focus", "switch"):
                if verb in lower:
                    app = lower.split(verb, 1)[-1].strip().replace("window", "").strip().title()
                    return run_apple_script(
                        f'tell application "{sanitize_app_name(app)}" to activate'
                    )
        if any(kw in lower for kw in ("quit", "close")):
            app = task.split(" ", 1)[-1].strip().title()
            return quit_application(app)
        if any(kw in lower for kw in ("open", "launch", "start")):
            app = task.split(" ", 1)[-1].strip().title()
            return open_application(app)
        return run_apple_script(task)
