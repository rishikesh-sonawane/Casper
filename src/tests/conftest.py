"""pytest fixtures + mocks for all 9 layers.

Also ensures the repo root is importable so tests can use ``from src...``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture(autouse=True)
def _isolated_notes_state(tmp_path, monkeypatch):
    """Keep the last-note state file in the temp dir, never in the real vault app."""
    from src.l5_orchestration import session

    monkeypatch.setattr(session, "_notes_state_path", lambda: tmp_path / "notes.json")
    yield


@pytest.fixture(autouse=True)
def _isolated_observability(tmp_path, monkeypatch):
    """Traces and job rows from a test run must never land in data/."""
    from src.l5_orchestration import jobs
    from src.l9_infrastructure import tracing

    monkeypatch.setattr(tracing, "_sink", tracing.TraceSink(tmp_path / "traces"))
    monkeypatch.setattr(jobs, "default_db_path", lambda: tmp_path / "jobs.db")
    yield


@pytest.fixture(autouse=True)
def _no_mac_notifications(monkeypatch):
    """A test reminder must not pop up on the real desktop."""
    from src.l5_orchestration import reminders

    monkeypatch.setattr(reminders, "run_jxa", lambda *args, **kwargs: "")
    monkeypatch.setattr(reminders, "_APP", Path("no-menu-bar-app"))
    yield


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path, tmp_path_factory, monkeypatch):
    """Tests must never write to the user's real vault, ChromaDB or SQLite."""
    from src.l7_memory import vault_memory
    from src.l7_memory.chroma_manager import ChromaManager
    from src.shared import utils

    # Tests see the shared settings plus these paths, never the developer's settings.local.yaml.
    # They live in a file, so reloading the settings cannot point a test back at real data.
    # Its own folder: some tests count what is in tmp_path.
    local = tmp_path_factory.mktemp("settings") / "settings.local.yaml"
    local.write_text(
        f"storage:\n  obsidian_vault_path: '{tmp_path / 'vault'}'\n"
        f"  sqlite_db_path: '{tmp_path / 'casper.db'}'\n"
    )
    monkeypatch.setattr(utils, "local_settings_path", lambda: local)
    monkeypatch.setattr(utils, "_SETTINGS", None)
    monkeypatch.setattr(ChromaManager.__init__, "__defaults__", (str(tmp_path / "chroma"),))
    monkeypatch.setattr(vault_memory, "_vault_memory", None)
    yield


@pytest.fixture
def fake_stt_result():
    from src.shared.data_structures import STTResult

    return STTResult(text="hello world", confidence=0.95, is_final=True)


@pytest.fixture
def fake_intent_result():
    from src.shared.data_structures import IntentResult

    return IntentResult(intent="research", confidence=0.9, entities=[], raw_text="research x")


@pytest.fixture
def fake_audio_chunk():
    from src.shared.data_structures import AudioChunk

    return AudioChunk(timestamp_ms=0, pcm_bytes=b"\x00" * 3200, sample_rate=16000)


@pytest.fixture
def sandbox_executor(tmp_path):
    """An executor pointed at a throwaway temp dir."""
    from src.l6_agents.coding_agent.executor import SandboxExecutor

    executor = SandboxExecutor.__new__(SandboxExecutor)
    executor.timeout_s = 10
    executor.max_addr_bytes = 2 * 1024**3
    executor.root = tmp_path
    return executor


@pytest.fixture(autouse=True)
def _no_provider_cooling():
    from src.l3_llm.gateway import _COOLING

    _COOLING.clear()


@pytest.fixture(autouse=True)
def _no_real_docker(monkeypatch):
    from src.l6_agents.research import searxng_service

    monkeypatch.setattr(searxng_service, "_healthy", lambda: False)
    monkeypatch.setattr(searxng_service, "_docker_running", lambda: False)
