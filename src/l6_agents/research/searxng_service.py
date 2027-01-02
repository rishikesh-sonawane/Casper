"""Starts the local SearXNG container when research needs it, and stops it after."""

from __future__ import annotations

import logging
import subprocess
import threading
import time

import requests

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting, project_path

logger: logging.Logger = get_logger("casper.l6.research.searxng")

# Searches run side by side; only the first may start the container.
_lock = threading.Lock()
_ours = False
_failed_at = float("-inf")
_idle: threading.Timer | None = None


def _setting(key: str, default: object) -> object:
    return get_setting("research", "search", "searxng", key, default=default)


def _healthy() -> bool:
    base = str(_setting("base_url", "http://127.0.0.1:8081")).rstrip("/")
    try:
        return requests.get(f"{base}/healthz", timeout=1).ok
    except requests.RequestException:
        return False


def _docker_running() -> bool:
    # Docker Desktop is never opened for this: closed means use the next provider.
    try:
        return (
            subprocess.run(
                ["docker", "info"], capture_output=True, timeout=5, check=False
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def _script(command: str) -> bool:
    try:
        done = subprocess.run(
            [str(project_path("scripts", "searxng.sh")), command],
            capture_output=True,
            text=True,
            check=False,
            timeout=90,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("SearXNG %s failed: %s", command, exc)
        return False
    if done.returncode:
        logger.warning("SearXNG %s failed: %s", command, done.stderr.strip()[-200:])
    return done.returncode == 0


def ensure_running() -> None:
    """Start the container if it is down; never raises, search has other providers."""
    global _ours, _failed_at, _idle
    if not _setting("auto_start", True):
        return
    with _lock:
        if not _healthy():
            if time.monotonic() - _failed_at < 300 or not _docker_running():
                return
            _ours = True  # a half-started container still needs stopping
            if not _script("start"):
                _failed_at = time.monotonic()
                return
            logger.info("SearXNG started for research")
        if _ours:
            if _idle is not None:
                _idle.cancel()
            _idle = threading.Timer(float(str(_setting("idle_stop_s", 600))), stop)
            _idle.daemon = True
            _idle.start()


def stop() -> None:
    """Stop the container, if this process started it."""
    global _ours, _failed_at, _idle
    with _lock:
        if _idle is not None:
            _idle.cancel()
            _idle = None
        _failed_at = float("-inf")
        if _ours and _script("stop"):
            _ours = False
            logger.info("SearXNG stopped")
