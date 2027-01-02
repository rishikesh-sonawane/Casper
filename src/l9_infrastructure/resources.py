"""Device-budget measurement for the 16 GB contract in last-plan.md §4.

Pure measurement and evaluation live here so they can be tested without starting
the daemon or touching the machine's real process table.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

from src.shared.utils import get_setting

GIB = 1024**3
MIB = 1024**2

DAEMON_PATTERN = "src.main"
SELF_MARKER = "measure_resources"

Profiles = ("idle", "research", "deep")


@dataclass(frozen=True)
class Measurement:
    """One row of the budget table. A row can have a ceiling, a floor, or both."""

    name: str
    value: float | None
    unit: str
    ceiling: float | None = None
    minimum: float | None = None
    note: str = ""

    @property
    def breached(self) -> bool:
        if self.value is None:
            return False
        if self.ceiling is not None and self.value > self.ceiling:
            return True
        return self.minimum is not None and self.value < self.minimum


@dataclass(frozen=True)
class BudgetConfig:
    baseline_file: Path
    idle_headroom_pct: float
    max_idle_rss_gb: float
    max_task_rss_gb: float
    max_deep_research_rss_gb: float
    min_free_disk_gb: float
    runtime_venv: str
    runtime_venv_growth_mb: float
    max_playwright_cache_mb: float
    max_heavy_processes: int
    heavy_processes: tuple[str, ...]

    @classmethod
    def from_settings(cls, root: Path) -> BudgetConfig:
        def get(key: str, default: Any) -> Any:
            return get_setting("budget", key, default=default)

        baseline = Path(str(get("baseline_file", "data/state/resource_baseline.json")))
        return cls(
            baseline_file=baseline if baseline.is_absolute() else root / baseline,
            idle_headroom_pct=float(get("idle_headroom_pct", 15)),
            max_idle_rss_gb=float(get("max_idle_rss_gb", 3.0)),
            max_task_rss_gb=float(get("max_task_rss_gb", 4.5)),
            max_deep_research_rss_gb=float(get("max_deep_research_rss_gb", 5.0)),
            min_free_disk_gb=float(get("min_free_disk_gb", 100)),
            runtime_venv=str(get("runtime_venv", ".venv-tts")),
            runtime_venv_growth_mb=float(get("runtime_venv_growth_mb", 600)),
            max_playwright_cache_mb=float(get("max_playwright_cache_mb", 900)),
            max_heavy_processes=int(get("max_heavy_processes", 0)),
            heavy_processes=tuple(
                str(name)
                for name in get("heavy_processes", ["searxng", "whisper-cli", "ms-playwright"])
            ),
        )


def idle_ceiling(baseline_gb: float | None, hard_cap_gb: float, headroom_pct: float) -> float:
    """Idle may drift headroom_pct over the baseline, but never past the hard cap."""
    if baseline_gb is None:
        return hard_cap_gb
    return min(hard_cap_gb, baseline_gb * (1 + headroom_pct / 100))


def daemon_rss_gb(pattern: str = DAEMON_PATTERN) -> float | None:
    """Resident memory of Casper's daemon, or None when it is not running."""
    total = 0
    found = False
    for proc in psutil.process_iter(["cmdline"]):
        try:
            cmdline = " ".join(proc.info.get("cmdline") or [])
        except psutil.Error:
            continue
        if pattern in cmdline and SELF_MARKER not in cmdline:
            try:
                total += proc.memory_info().rss
            except psutil.Error:
                continue
            found = True
    return total / GIB if found else None


def heavy_process_rows(patterns: Sequence[str]) -> list[tuple[str, float]]:
    """Heavy components that should be task-scoped: (pattern, RSS MB)."""
    rows: list[tuple[str, float]] = []
    for proc in psutil.process_iter(["cmdline"]):
        try:
            cmdline = " ".join(proc.info.get("cmdline") or [])
        except psutil.Error:
            continue
        if not cmdline or SELF_MARKER in cmdline:
            continue
        for pattern in patterns:
            if pattern in cmdline:
                try:
                    rows.append((pattern, proc.memory_info().rss / MIB))
                except psutil.Error:
                    pass
                break
    return rows


def directory_size_bytes(path: Path) -> int:
    """Sum of regular-file sizes under a path, symlinks not followed."""
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                continue
    return total


def venv_sizes_mb(root: Path) -> dict[str, float]:
    sizes: dict[str, float] = {}
    for entry in sorted(root.iterdir()):
        if entry.name.startswith(".venv") and entry.is_dir():
            sizes[entry.name] = directory_size_bytes(entry) / MIB
    return sizes


def playwright_cache_mb() -> float | None:
    cache = Path.home() / "Library" / "Caches" / "ms-playwright"
    if not cache.is_dir():
        return None
    return directory_size_bytes(cache) / MIB


def disk_free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / GIB


def load_baseline(path: Path) -> dict[str, Any] | None:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_baseline(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")


def capture_baseline(root: Path) -> dict[str, Any]:
    venvs = venv_sizes_mb(root)
    return {
        "captured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "daemon_rss_gb": daemon_rss_gb(),
        "venvs_mb": venvs,
        "disk_free_gb": round(disk_free_gb(root), 1),
        "playwright_cache_mb": playwright_cache_mb(),
    }


def collect(
    config: BudgetConfig,
    root: Path,
    profile: str = "idle",
    baseline: dict[str, Any] | None = None,
) -> list[Measurement]:
    """Measure the machine and attach the ceilings of the requested profile."""
    if profile not in Profiles:
        raise ValueError(f"unknown profile {profile!r}; expected one of {Profiles}")

    baseline_rss = None
    if baseline:
        raw_rss = baseline.get("daemon_rss_gb")
        baseline_rss = float(raw_rss) if isinstance(raw_rss, (int, float)) else None

    rows: list[Measurement] = []

    rss = daemon_rss_gb()
    if profile == "idle":
        ceiling = idle_ceiling(baseline_rss, config.max_idle_rss_gb, config.idle_headroom_pct)
        note = (
            "not running"
            if rss is None
            else f"baseline {baseline_rss or 0:.2f} GB + {config.idle_headroom_pct:g}%"
        )
    elif profile == "research":
        ceiling = config.max_task_rss_gb
        note = "one browser + fetch in flight"
    else:
        ceiling = config.max_deep_research_rss_gb
        note = "deep research at full width"
    rows.append(
        Measurement(
            "daemon.rss",
            round(rss, 2) if rss is not None else None,
            "GB",
            ceiling=ceiling,
            note=note,
        )
    )

    venvs = venv_sizes_mb(root)
    runtime_mb = venvs.get(config.runtime_venv)
    baseline_venvs = (baseline or {}).get("venvs_mb") or {}
    baseline_runtime = (
        baseline_venvs.get(config.runtime_venv) if isinstance(baseline_venvs, dict) else None
    )
    if runtime_mb is not None:
        if isinstance(baseline_runtime, (int, float)):
            growth = runtime_mb - float(baseline_runtime)
            rows.append(
                Measurement(
                    f"venv.growth[{config.runtime_venv}]",
                    round(growth, 1),
                    "MB",
                    ceiling=config.runtime_venv_growth_mb,
                    note=f"{runtime_mb:.0f} MB installed",
                )
            )
        else:
            rows.append(
                Measurement(
                    f"venv.size[{config.runtime_venv}]",
                    round(runtime_mb, 1),
                    "MB",
                    ceiling=None,
                    note="no baseline yet",
                )
            )

    total_venv_mb = sum(venvs.values())
    rows.append(
        Measurement("venv.total", round(total_venv_mb, 0), "MB", note=f"{len(venvs)} venvs")
    )

    rows.append(
        Measurement(
            "disk.free",
            round(disk_free_gb(root), 1),
            "GB",
            minimum=config.min_free_disk_gb,
            note=f"root {root.name}",
        )
    )

    cache = playwright_cache_mb()
    rows.append(
        Measurement(
            "playwright.cache",
            round(cache, 0) if cache is not None else None,
            "MB",
            ceiling=config.max_playwright_cache_mb,
            note="browser binaries, reused across runs",
        )
    )

    heavy = heavy_process_rows(config.heavy_processes)
    heavy_detail = ", ".join(f"{name} {mb:.0f} MB" for name, mb in heavy)
    rows.append(
        Measurement(
            "heavy.processes",
            float(len(heavy)),
            "procs",
            ceiling=float(config.max_heavy_processes) if profile == "idle" else None,
            note=heavy_detail or "none resident",
        )
    )

    return rows


def breaches(rows: Iterable[Measurement]) -> list[Measurement]:
    return [row for row in rows if row.breached]


def _number(value: float) -> str:
    if abs(value) >= 100:
        return f"{value:.0f}"
    if abs(value) >= 1:
        return f"{value:.1f}"
    return f"{value:.2f}"


def format_table(rows: Sequence[Measurement], profile: str) -> str:
    lines = [f"Device budget — profile {profile}", ""]
    header = f"{'metric':<26}{'value':>13}{'limit':>14}  {'status':<7}note"
    lines.append(header)
    lines.append("-" * len(header))
    for row in rows:
        value = "n/a" if row.value is None else f"{_number(row.value)} {row.unit}"
        limits = []
        if row.ceiling is not None:
            limits.append(f"<= {_number(row.ceiling)}")
        if row.minimum is not None:
            limits.append(f">= {_number(row.minimum)}")
        limit = " ".join(limits) or "-"
        status = "BREACH" if row.breached else "ok"
        lines.append(f"{row.name:<26}{value:>13}{limit:>14}  {status:<7}{row.note}")
    return "\n".join(lines)


def self_test() -> tuple[bool, str]:
    """Prove the gate can fail: thresholds must reject a deliberately bad value."""
    checks = {
        "ceiling ok": Measurement("x", 1.0, "GB", ceiling=2.0).breached is False,
        "ceiling breach": Measurement("x", 3.0, "GB", ceiling=2.0).breached is True,
        "floor breach": Measurement("x", 1.0, "GB", minimum=2.0).breached is True,
        "unknown value": Measurement("x", None, "GB", ceiling=2.0).breached is False,
        "idle cap": idle_ceiling(2.0, 4.0, 15) == 2.3,
        "idle hard cap": idle_ceiling(3.0, 3.0, 100) == 3.0,
    }
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        return False, "self-test failed: " + ", ".join(failed)
    return True, f"self-test ok ({len(checks)} threshold checks)"
