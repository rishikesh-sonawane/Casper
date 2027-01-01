"""Unit tests for coding artifact storage."""

from __future__ import annotations

from src.l6_agents.coding_agent.artifacts import CodingArtifactStore


def test_save_and_history(tmp_path):
    scripts = tmp_path / "scripts"
    history = tmp_path / "history.json"
    store = CodingArtifactStore(scripts_dir=scripts, history_file=history)

    artifact = store.save(
        task="write a palindrome script",
        code="print('radar' == 'radar'[::-1])",
        success=True,
        output="True",
    )
    assert artifact is not None
    assert (scripts / artifact["name"]).read_text(encoding="utf-8").startswith("print(")
    assert store.history()[0]["name"] == artifact["name"]
    assert store.path_for(artifact["name"]) == scripts / artifact["name"]
    assert store.path_for("../secret.py") is None


def test_history_is_bounded(tmp_path, monkeypatch):
    from src.shared.utils import settings

    monkeypatch.setitem(settings()["coding"]["artifacts"], "max_history", 2)
    store = CodingArtifactStore(
        scripts_dir=tmp_path / "scripts", history_file=tmp_path / "history.json"
    )
    for index in range(3):
        store.save(task=f"script {index}", code=f"print({index})", success=True)
    assert len(store.history()) == 2
    assert "script 2" in store.history()[0]["task"]


def test_coding_agent_saves_artifact(tmp_path):
    from src.l6_agents.coding_agent.coding_agent import CodingAgent

    class FakeGenerator:
        def generate(self, task):
            return "print('ok')"

    class FakeCorrector:
        last_code = "print('ok')"
        last_success = True

        def run(self, task, code, executor):
            return "ok"

    store = CodingArtifactStore(
        scripts_dir=tmp_path / "scripts", history_file=tmp_path / "history.json"
    )
    agent = CodingAgent(artifact_store=store)
    agent.generator = FakeGenerator()  # type: ignore[assignment]
    agent.corrector = FakeCorrector()  # type: ignore[assignment]

    agent.run("print ok")
    assert agent.last_artifact is not None
    assert agent.last_artifact["success"] is True
    assert len(store.history()) == 1
