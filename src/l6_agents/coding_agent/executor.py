"""Layer 6: Subprocess execution sandbox.

Runs generated code inside ``sandbox/execution_space/temp_scripts`` with a
hard timeout and strict isolation, so it can never modify ``src/``.

Isolation guarantees (macOS):
- ``sandbox-exec`` profile: no network, no writes outside the sandbox root, no
  reads from the home folder or the project (``.env`` included), and no
  launching other programs.
- Python ``-I`` (isolated) mode: no user ``site-packages``, no ``PYTHONPATH``.
- ``RLIMIT_CPU`` soft limit, and two memory limits of ``max_addr_bytes``: the
  kernel's ``RLIMIT_AS`` refuses each process more, and on macOS the parent
  also kills the process group once its total passes the limit.
- ``start_new_session=True`` + process-group kill on timeout (kills children).
- Minimal environment (no HOME, no shell-derived vars).
- Working directory pinned to the sandbox root; temp scripts are deleted after run.
"""

from __future__ import annotations

import ctypes
import logging
import os
import resource
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from src.shared.logging_config import get_logger
from src.shared.utils import PROJECT_ROOT, ensure_dir, get_setting, project_path

logger: logging.Logger = get_logger("casper.l6.coding.executor")

_SANDBOX_EXEC = "/usr/bin/sandbox-exec"
# Later rules win. File metadata stays readable because Python stats every
# parent folder of its own prefix on startup.
_PROFILE = """(version 1)
(allow default)
(deny network*)
(deny appleevent-send)
(deny process-exec*)
(deny signal)
(allow signal (target self))
(deny file-write*)
(deny file-read-data (subpath (param "HOME")) (subpath (param "PROJECT")))
(allow file-read-data
    (subpath (param "VENV")) (subpath (param "PYTHON")) (subpath (param "EXTRA")))
(allow process-exec* (subpath (param "VENV")) (subpath (param "PYTHON")))
(allow file-read-data file-write* (subpath (param "ROOT")))
(allow file-write-data (literal "/dev/null"))
"""

# macOS counts ~400 GB of reserved addresses as used in every process and refuses
# a limit below that. The script's own process finds that floor, caps itself at
# ``limit`` above it (a hard limit, so it cannot be raised), and becomes the script.
_CAP_MEMORY = """
import os, resource, sys
none = resource.RLIM_INFINITY
def fits(size):
    try:
        resource.setrlimit(resource.RLIMIT_AS, (size, none))
    except ValueError:
        return False
    resource.setrlimit(resource.RLIMIT_AS, (none, none))
    return True
low, high = 0, 1 << 46
while high - low > 1 << 20:
    middle = (low + high) // 2
    low, high = (low, middle) if fits(middle) else (middle, high)
cap = high + int(sys.argv[1])
resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
os.execv(sys.argv[2], sys.argv[2:])
"""


def _confined(args: list[str], root: Path, extra: str) -> list[str]:
    """Wrap ``args`` in the macOS sandbox; Docker is the boundary elsewhere."""
    if sys.platform != "darwin":
        return args
    paths = {
        "HOME": Path.home(),
        "PROJECT": PROJECT_ROOT,
        "VENV": Path(sys.prefix),
        "PYTHON": Path(sys.base_prefix),
        "EXTRA": Path(extra) if extra else root,
        "ROOT": root,
    }
    params = [f"-D{name}={path.resolve()}" for name, path in paths.items()]
    return [_SANDBOX_EXEC, *params, "-p", _PROFILE, *args]


def _group_memory(pgid: int) -> int:
    """Bytes the process group holds on macOS, compressed memory included."""
    libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
    pids = (ctypes.c_int * 256)()
    libproc.proc_listpgrppids(pgid, pids, ctypes.sizeof(pids))
    usage = (ctypes.c_uint64 * 20)()  # rusage_info_v2: 16-byte uuid, then counters
    total = 0
    for pid in filter(None, pids):
        if libproc.proc_pid_rusage(pid, 2, ctypes.byref(usage)) == 0:
            total += usage[9]  # ri_phys_footprint
    return total


class SandboxExecutor:
    """Executes generated Python in the isolated sandbox."""

    def __init__(self, timeout_s: int = 120, max_addr_bytes: int = 2 * 1024**3) -> None:
        self.timeout_s = timeout_s
        self.max_addr_bytes = max_addr_bytes
        self.root = ensure_dir(project_path("sandbox", "execution_space", "temp_scripts"))

    def _limits(self) -> None:
        """Apply resource limits inside the child (runs pre-exec)."""
        resource.setrlimit(resource.RLIMIT_CPU, (self.timeout_s, self.timeout_s + 10))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
        if sys.platform != "darwin":  # there, _CAP_MEMORY does it
            resource.setrlimit(resource.RLIMIT_AS, (self.max_addr_bytes, self.max_addr_bytes))

    def _wait(self, proc: subprocess.Popen[str]) -> tuple[int, str, str]:
        """Collect the result, killing the script past its time or memory limit."""
        deadline = time.monotonic() + self.timeout_s
        while True:
            try:
                stdout, stderr = proc.communicate(timeout=0.05)
                if proc.returncode < 0 and not stderr:
                    stderr = (
                        f"Script crashed ({signal.Signals(-proc.returncode).name}), which happens "
                        f"when it runs out of memory; the limit is {self.max_addr_bytes // 1024**2} MB"
                    )
                return proc.returncode, stdout, stderr
            except subprocess.TimeoutExpired:
                if time.monotonic() >= deadline:
                    reason = f"Script exceeded {self.timeout_s}s timeout"
                elif sys.platform == "darwin" and _group_memory(proc.pid) > self.max_addr_bytes:
                    reason = f"Script exceeded the {self.max_addr_bytes // 1024**2} MB memory limit"
                else:
                    continue
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            logger.warning("Sandbox: %s", reason)
            return -1, "", reason

    def execute(self, code: str) -> tuple[int, str, str]:
        """Run ``code`` and return (returncode, stdout, stderr)."""
        env = {
            "PATH": "/usr/bin:/bin",
            "LANG": "en_US.UTF-8",
        }
        with tempfile.NamedTemporaryFile(
            dir=self.root, prefix="casper_", suffix=".py", delete=False
        ) as script:
            script.write(code.encode("utf-8"))
            script.flush()
            script_path = script.name

        # E9: optional curated site-packages, explicit and config-driven.
        extra = str(get_setting("sandbox", "extra_site_packages", default="") or "")
        bootstrap = ""
        if extra and Path(extra).is_dir():
            bootstrap = (
                "import sys; "
                f"sys.path.append({extra!r}); "
                f"exec(compile(open({script_path!r}).read(), {script_path!r}, 'exec'))"
            )
        args = [sys.executable, "-I"]
        if bootstrap:
            args += ["-c", bootstrap]
        else:
            args += [script_path]
        if sys.platform == "darwin":
            args = [sys.executable, "-I", "-c", _CAP_MEMORY, str(self.max_addr_bytes), *args]
        try:
            proc = subprocess.Popen(
                _confined(args, self.root, extra),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                cwd=self.root,
                start_new_session=True,
                preexec_fn=self._limits,  # noqa: PLW1509 — child is exec'd immediately
            )
            returncode, stdout, stderr = self._wait(proc)
            # Output goes into the reply, memory and the model's context.
            limit = int(get_setting("sandbox", "max_output_chars", default=4000))
            return returncode, stdout[:limit], stderr[-limit:]
        finally:
            if os.path.exists(script_path):
                os.remove(script_path)
