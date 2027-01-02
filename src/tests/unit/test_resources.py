"""Device-budget gate: thresholds, baseline round trip, and the table it prints."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import psutil
import pytest

from src.l9_infrastructure import resources


def make_config(tmp_path: Path) -> resources.BudgetConfig:
    return resources.BudgetConfig(
        baseline_file=tmp_path / "baseline.json",
        idle_headroom_pct=15.0,
        max_idle_rss_gb=3.0,
        max_task_rss_gb=4.5,
        max_deep_research_rss_gb=5.0,
        min_free_disk_gb=100.0,
        runtime_venv=".venv-tts",
        runtime_venv_growth_mb=600.0,
        max_playwright_cache_mb=900.0,
        max_heavy_processes=0,
        heavy_processes=("searxng", "ms-playwright"),
    )


class FakeProcess:
    def __init__(self, cmdline: list[str] | None, rss: int = 0) -> None:
        self.info: dict[str, Any] = {"cmdline": cmdline}
        self._rss = rss

    def memory_info(self) -> SimpleNamespace:
        return SimpleNamespace(rss=self._rss)


class DeniedProcess:
    @property
    def info(self) -> dict[str, Any]:
        raise psutil.AccessDenied(pid=1)

    def memory_info(self) -> SimpleNamespace:
        raise psutil.AccessDenied(pid=1)


class RSSDeniedProcess(FakeProcess):
    def memory_info(self) -> SimpleNamespace:
        raise psutil.AccessDenied(pid=2)


class TestMeasurement:
    def test_ceiling_breach(self):
        assert resources.Measurement("x", 3.0, "GB", ceiling=2.0).breached is True
        assert resources.Measurement("x", 2.0, "GB", ceiling=2.0).breached is False

    def test_floor_breach(self):
        assert resources.Measurement("x", 99.0, "GB", minimum=100.0).breached is True
        assert resources.Measurement("x", 101.0, "GB", minimum=100.0).breached is False

    def test_unknown_value_is_not_a_breach(self):
        assert resources.Measurement("x", None, "GB", ceiling=0.0).breached is False


class TestIdleCeiling:
    def test_uses_headroom_over_baseline(self):
        assert resources.idle_ceiling(2.0, 3.0, 15) == pytest.approx(2.3)

    def test_never_passes_the_hard_cap(self):
        assert resources.idle_ceiling(2.9, 3.0, 15) == 3.0

    def test_no_baseline_falls_back_to_hard_cap(self):
        assert resources.idle_ceiling(None, 3.0, 15) == 3.0


class TestCollect:
    def _probes(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *,
        rss: float | None = 1.0,
        heavy: tuple[tuple[str, float], ...] = (),
    ) -> None:
        monkeypatch.setattr(
            resources, "daemon_rss_gb", lambda pattern=resources.DAEMON_PATTERN: rss
        )
        monkeypatch.setattr(resources, "venv_sizes_mb", lambda root: {".venv-tts": 1200.0})
        monkeypatch.setattr(resources, "disk_free_gb", lambda root: 219.0)
        monkeypatch.setattr(resources, "playwright_cache_mb", lambda: 586.0)
        monkeypatch.setattr(resources, "heavy_process_rows", lambda patterns: list(heavy))

    def test_idle_rows_carry_baseline_ceiling(self, monkeypatch, tmp_path):
        self._probes(monkeypatch, rss=1.2)
        rows = resources.collect(
            make_config(tmp_path), tmp_path, profile="idle", baseline={"daemon_rss_gb": 1.0}
        )
        rss = next(row for row in rows if row.name == "daemon.rss")
        assert rss.value == pytest.approx(1.2)
        assert rss.ceiling == pytest.approx(1.15)
        assert rss.breached is True

    def test_research_profile_uses_the_task_ceiling(self, monkeypatch, tmp_path):
        self._probes(monkeypatch, rss=4.0)
        rows = resources.collect(make_config(tmp_path), tmp_path, profile="research")
        rss = next(row for row in rows if row.name == "daemon.rss")
        assert rss.ceiling == 4.5
        assert rss.breached is False

    def test_heavy_processes_are_only_counted_at_idle(self, monkeypatch, tmp_path):
        self._probes(monkeypatch, heavy=(("searxng", 300.0),))
        idle = resources.collect(make_config(tmp_path), tmp_path, profile="idle")
        research = resources.collect(make_config(tmp_path), tmp_path, profile="research")
        idle_row = next(row for row in idle if row.name == "heavy.processes")
        research_row = next(row for row in research if row.name == "heavy.processes")
        assert idle_row.value == 1.0 and idle_row.breached is True
        assert research_row.ceiling is None and research_row.breached is False

    def test_venv_growth_is_measured_from_the_baseline(self, monkeypatch, tmp_path):
        self._probes(monkeypatch)
        rows = resources.collect(
            make_config(tmp_path),
            tmp_path,
            profile="idle",
            baseline={"venvs_mb": {".venv-tts": 400.0}},
        )
        growth = next(row for row in rows if row.name.startswith("venv.growth"))
        assert growth.value == pytest.approx(800.0)
        assert growth.breached is True

    def test_deep_profile_uses_the_deep_ceiling(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        self._probes(monkeypatch, rss=4.9)
        rows = resources.collect(make_config(tmp_path), tmp_path, profile="deep")
        rss = next(row for row in rows if row.name == "daemon.rss")
        assert rss.ceiling == 5.0
        assert rss.breached is False

    def test_a_stopped_daemon_has_no_rss_ceiling_breach(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        self._probes(monkeypatch, rss=None)
        rows = resources.collect(make_config(tmp_path), tmp_path, profile="idle")
        rss = next(row for row in rows if row.name == "daemon.rss")
        assert rss.value is None
        assert rss.note == "not running"
        assert rss.breached is False

    def test_missing_runtime_venv_is_reported_without_a_ceiling(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        monkeypatch.setattr(
            resources, "daemon_rss_gb", lambda pattern=resources.DAEMON_PATTERN: 1.0
        )
        monkeypatch.setattr(resources, "venv_sizes_mb", lambda root: {".venv": 10.0})
        monkeypatch.setattr(resources, "disk_free_gb", lambda root: 219.0)
        monkeypatch.setattr(resources, "playwright_cache_mb", lambda: None)
        monkeypatch.setattr(resources, "heavy_process_rows", lambda patterns: [])
        rows = resources.collect(make_config(tmp_path), tmp_path, profile="idle")
        assert not any(row.name.startswith("venv.growth") for row in rows)
        cache = next(row for row in rows if row.name == "playwright.cache")
        assert cache.value is None and cache.breached is False

    def test_unknown_profile_is_rejected(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
        self._probes(monkeypatch)
        with pytest.raises(ValueError):
            resources.collect(make_config(tmp_path), tmp_path, profile="turbo")


class TestProbes:
    def test_daemon_rss_sums_matching_processes(self, monkeypatch: pytest.MonkeyPatch):
        procs = [
            FakeProcess([".venv-tts/bin/python", "-m", "src.main"], rss=resources.GIB),
            FakeProcess(["python", "-m", "src.main"], rss=resources.GIB // 2),
            FakeProcess(["python", "some_other_script.py"], rss=resources.GIB),
        ]
        monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: procs)
        assert resources.daemon_rss_gb() == pytest.approx(1.5)

    def test_daemon_rss_is_none_when_not_running(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: [])
        assert resources.daemon_rss_gb() is None

    def test_unreadable_processes_are_skipped(self, monkeypatch: pytest.MonkeyPatch):
        procs = [
            DeniedProcess(),
            RSSDeniedProcess(["python", "-m", "src.main"], rss=resources.GIB),
            FakeProcess(["python", "-m", "src.main"], rss=resources.GIB),
        ]
        monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: procs)
        assert resources.daemon_rss_gb() == pytest.approx(1.0)

    def test_measurement_does_not_count_itself(self, monkeypatch: pytest.MonkeyPatch):
        procs = [
            FakeProcess(["python", "scripts/measure_resources.py", "src.main"], rss=resources.GIB)
        ]
        monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: procs)
        assert resources.daemon_rss_gb() is None

    def test_heavy_rows_match_once_per_process(self, monkeypatch: pytest.MonkeyPatch):
        procs = [
            FakeProcess(["searxng", "--searxng-thing"], rss=resources.MIB * 300),
            FakeProcess(["python", "whisper-cli", "--model", "base.en"], rss=resources.MIB * 200),
            FakeProcess(["python", "worker.py"], rss=resources.MIB * 200),
            FakeProcess(None, rss=resources.MIB),
        ]
        monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: procs)
        rows = resources.heavy_process_rows(("searxng", "whisper-cli"))
        assert [name for name, _mb in rows] == ["searxng", "whisper-cli"]
        assert rows[0][1] == pytest.approx(300.0)

    def test_heavy_rows_survive_an_unreadable_process(self, monkeypatch: pytest.MonkeyPatch):
        class NoRSS(FakeProcess):
            def memory_info(self) -> SimpleNamespace:
                raise psutil.AccessDenied(pid=3)

        procs = [NoRSS(["searxng"], rss=resources.MIB), DeniedProcess()]
        monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: procs)
        assert resources.heavy_process_rows(("searxng",)) == []

    def test_directory_size_ignores_unreadable_entries(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        (tmp_path / "a.txt").write_text("12345")
        real_lstat = os.lstat
        calls = {"n": 0}

        def flaky_lstat(path: str):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("gone")
            return real_lstat(path)

        monkeypatch.setattr(os, "lstat", flaky_lstat)
        assert resources.directory_size_bytes(tmp_path) == 0

    def test_venv_sizes_only_counts_venvs(self, tmp_path: Path):
        (tmp_path / ".venv-a" / "lib").mkdir(parents=True)
        (tmp_path / ".venv-a" / "lib" / "x.so").write_bytes(b"0" * 2048)
        (tmp_path / "src").mkdir()
        sizes = resources.venv_sizes_mb(tmp_path)
        assert list(sizes) == [".venv-a"]
        assert sizes[".venv-a"] > 0

    def test_playwright_cache_is_optional(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
        assert resources.playwright_cache_mb() is None
        cache = tmp_path / "Library" / "Caches" / "ms-playwright"
        cache.mkdir(parents=True)
        (cache / "chrome.zip").write_bytes(b"0" * 1024)
        assert resources.playwright_cache_mb() == pytest.approx(1024 / resources.MIB)


class TestBaseline:
    def test_round_trip(self, tmp_path, monkeypatch):
        monkeypatch.setattr(resources, "daemon_rss_gb", lambda: 1.1)
        monkeypatch.setattr(resources, "venv_sizes_mb", lambda root: {".venv-tts": 100.0})
        monkeypatch.setattr(resources, "disk_free_gb", lambda root: 200.0)
        monkeypatch.setattr(resources, "playwright_cache_mb", lambda: 10.0)
        path = tmp_path / "state" / "baseline.json"
        resources.save_baseline(path, resources.capture_baseline(tmp_path))
        loaded = resources.load_baseline(path)
        assert loaded is not None
        assert loaded["daemon_rss_gb"] == pytest.approx(1.1)
        assert loaded["venvs_mb"][".venv-tts"] == pytest.approx(100.0)
        assert json.loads(path.read_text())["disk_free_gb"] == 200.0

    def test_missing_or_corrupt_baseline_reads_as_none(self, tmp_path):
        assert resources.load_baseline(tmp_path / "absent.json") is None
        corrupt = tmp_path / "corrupt.json"
        corrupt.write_text("{not json")
        assert resources.load_baseline(corrupt) is None


class TestTableAndSelfTest:
    def test_table_shows_status_per_row(self):
        rows = [
            resources.Measurement("daemon.rss", 1.0, "GB", ceiling=2.0),
            resources.Measurement("disk.free", 50.0, "GB", minimum=100.0),
        ]
        table = resources.format_table(rows, "idle")
        assert "profile idle" in table
        assert "daemon.rss" in table and "BREACH" in table
        assert table.count("ok") == 1

    def test_table_handles_a_missing_value(self):
        table = resources.format_table([resources.Measurement("daemon.rss", None, "GB")], "idle")
        assert "n/a" in table

    def test_breaches_selects_only_failing_rows(self):
        rows = [
            resources.Measurement("a", 1.0, "GB", ceiling=2.0),
            resources.Measurement("b", 3.0, "GB", ceiling=2.0),
        ]
        assert [row.name for row in resources.breaches(rows)] == ["b"]

    def test_numbers_are_rounded_for_display(self):
        assert resources._number(0.0685) == "0.07"
        assert resources._number(4.5) == "4.5"
        assert resources._number(600.0) == "600"

    def test_self_test_passes(self):
        ok, message = resources.self_test()
        assert ok is True, message


class TestConfig:
    def test_reads_the_repo_settings(self):
        config = resources.BudgetConfig.from_settings(Path.cwd())
        assert config.max_idle_rss_gb > 0
        assert config.min_free_disk_gb > 0
        assert config.runtime_venv.startswith(".venv")
        assert config.baseline_file.name.endswith(".json")
        assert config.heavy_processes
