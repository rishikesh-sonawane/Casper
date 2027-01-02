"""Unit tests for the coding agent sandbox executor (L6)."""

from __future__ import annotations

import sys

import pytest

from src.shared.utils import project_path


class TestSandboxExecutor:
    def test_execute_success(self, sandbox_executor):
        rc, out, _err = sandbox_executor.execute("print('hi')")
        assert rc == 0
        assert out.strip() == "hi"

    def test_execute_failure_returns_nonzero(self, sandbox_executor):
        rc, _out, err = sandbox_executor.execute("raise ValueError('nope')")
        assert rc != 0
        assert "nope" in err

    @pytest.mark.skipif(sys.platform != "darwin", reason="sandbox-exec is macOS only")
    @pytest.mark.parametrize(
        "code",
        [
            "open('../escaped.txt', 'w')",
            f"open({str(project_path('config', 'settings.yaml'))!r}).read()",
            "import os, pwd; os.listdir(pwd.getpwuid(os.getuid()).pw_dir)",
            "import socket; socket.create_connection(('127.0.0.1', 9), 1)",
            "import subprocess; subprocess.run(['/usr/bin/osascript', '-e', '1'])",
        ],
    )
    def test_escape_is_not_permitted(self, sandbox_executor, code):
        rc, _out, err = sandbox_executor.execute(code)
        assert rc != 0
        assert "Operation not permitted" in err

    def test_memory_bomb_is_stopped(self):
        from src.l6_agents.coding_agent.executor import SandboxExecutor

        # Bounded at 1 GB, so a missing limit fails the test without hurting the machine.
        bomb = "import time\nheld = [b'x' * 10_000_000 for _ in range(100)]\ntime.sleep(5)"
        code, _, err = SandboxExecutor(timeout_s=20, max_addr_bytes=200 * 1024**2).execute(bomb)

        assert code != 0
        assert "memory" in err.lower(), f"exit code {code}, stderr {err!r}"

    def test_execute_timeout(self, sandbox_executor):
        sandbox_executor.timeout_s = 1
        rc, _out, err = sandbox_executor.execute("import time; time.sleep(5)")
        assert rc == -1
        assert "timeout" in err.lower()


class TestCuratedSitePackages:
    def test_bootstrap_adds_configured_directory(self, monkeypatch, tmp_path):
        import subprocess

        from src.l6_agents.coding_agent.executor import SandboxExecutor

        calls: list[list[str]] = []

        class FakeProc:
            returncode = 0

            def communicate(self, timeout=None):
                return "ok", ""

        def fake_popen(args, **kwargs):
            calls.append(args)
            return FakeProc()

        monkeypatch.setattr(subprocess, "Popen", fake_popen)
        monkeypatch.setattr(
            "src.l6_agents.coding_agent.executor.get_setting",
            lambda section, key, default=None: (
                str(tmp_path) if key == "extra_site_packages" else default
            ),
        )
        SandboxExecutor().execute("print(1)")
        assert any("sys.path.append" in str(arg) for arg in calls[0])


def test_script_output_is_cut_to_the_limit():
    from src.l6_agents.coding_agent.executor import SandboxExecutor

    code, out, _ = SandboxExecutor(timeout_s=20).execute("print('x' * 100_000)")
    assert code == 0 and len(out) == 4000


def test_the_kernel_itself_refuses_memory_past_the_limit():
    """Reserved but never touched, so only the kernel's cap can notice it."""
    from src.l6_agents.coding_agent.executor import SandboxExecutor

    ask = "import mmap; mmap.mmap(-1, {} * 1024**2); print('given')"
    executor = SandboxExecutor(timeout_s=20, max_addr_bytes=200 * 1024**2)

    assert executor.execute(ask.format(50))[:2] == (0, "given\n")
    code, out, err = executor.execute(ask.format(400))
    assert code == 1 and not out and "Cannot allocate memory" in err


def test_a_script_cannot_raise_its_own_memory_limit():
    from src.l6_agents.coding_agent.executor import SandboxExecutor

    raise_it = "import resource as r; r.setrlimit(r.RLIMIT_AS, (r.RLIM_INFINITY,) * 2)"
    code, _, err = SandboxExecutor(timeout_s=20).execute(raise_it)
    assert code == 1 and "limit" in err
