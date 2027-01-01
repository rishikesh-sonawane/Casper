"""Layer 4: OS control via AppleScript (direct route).

Executes deterministic system commands through the ``osascript`` binary.
All user-derived text is sanitized before being interpolated into
AppleScript source (injection safety).
"""

from __future__ import annotations

import logging
import os
import re
import shlex
import subprocess

from src.shared.logging_config import get_logger
from src.shared.utils import get_system_prompt

logger: logging.Logger = get_logger("casper.l4.direct")


def sanitize_app_name(name: str) -> str:
    """Strip characters that could break out of an AppleScript string literal."""
    return re.sub(r'["\\]', "", name).strip()


def run_apple_script(script: str, timeout_s: float = 10.0) -> str:
    """Execute an AppleScript and return its stdout."""
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=False,
    )
    if result.returncode != 0:
        logger.error("osascript failed: %s", result.stderr)
        raise RuntimeError(result.stderr)
    return result.stdout.strip()


def run_jxa(script: str, args: list[str] | None = None, timeout_s: float = 10.0) -> str:
    """Run a fixed JXA script with JSON data passed as argv.

    ``osascript`` receives the script source with ``-e`` and the request as a
    single ``--`` argument, so quotes/newlines/Unicode in user data cannot
    break out of the script. The caller must pass a fixed script; never build
    one from user text.
    """
    cmd = ["osascript", "-l", "JavaScript", "-e", script]
    if args:
        cmd += ["--"] + [str(arg) for arg in args]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=False,
    )
    if result.returncode != 0:
        logger.error("osascript JXA failed (rc=%s)", result.returncode)
        raise RuntimeError("Notes automation failed")
    return result.stdout.strip()


def open_application(app_name: str) -> str:
    app = sanitize_app_name(app_name)
    return run_apple_script(f'tell application "{app}" to activate')


def quit_application(app_name: str) -> str:
    app = sanitize_app_name(app_name)
    return run_apple_script(f'tell application "{app}" to quit')


def set_volume(level: int) -> str:
    return run_apple_script(f"set volume output volume {max(0, min(100, level))}")


def take_screenshot(dest: str = "~/Desktop/casper-screenshot.png") -> str:
    path = os.path.expanduser(sanitize_app_name(dest))
    quoted = shlex.quote(path)
    run_apple_script(f'do shell script "screencapture -x {quoted}"')
    return get_system_prompt("system_messages", "screenshot_saved").format(path=path)


def sleep_mac() -> str:
    run_apple_script('tell application "System Events" to sleep')
    return get_system_prompt("system_messages", "going_to_sleep")
