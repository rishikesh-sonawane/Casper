"""Unit tests: CanvasManager (Timeline + Knowledge Map, L7)."""

from __future__ import annotations

import json

import pytest

from src.l7_memory.canvas_manager import CanvasManager, daily_note_stem


@pytest.fixture
def canvas(tmp_path) -> CanvasManager:
    return CanvasManager(tmp_path)


class TestDailyNoteStem:
    def test_matches_dated_names(self):
        assert daily_note_stem("2026-08-20")
        assert daily_note_stem("2026-08-20.md")

    def test_rejects_other_names(self):
        assert not daily_note_stem("Casper Memory.md")
        assert not daily_note_stem("Project X Goals.md")
        assert not daily_note_stem("")


class TestTimeline:
    def test_links_daily_notes_sequentially(self, canvas):
        path = canvas.write_timeline(["2026-08-18.md", "2026-08-19.md", "2026-08-20.md"])
        payload = json.loads(path.read_text(encoding="utf-8"))
        nodes = {n["file"] for n in payload["nodes"]}
        assert nodes == {"2026-08-18.md", "2026-08-19.md", "2026-08-20.md"}
        assert len(payload["edges"]) == 2

    def test_rewrite_is_idempotent(self, canvas):
        canvas.write_timeline(["2026-08-19.md", "2026-08-20.md"])
        first = json.loads(canvas.timeline_file.read_text(encoding="utf-8"))
        canvas.write_timeline(["2026-08-19.md", "2026-08-20.md"])
        second = json.loads(canvas.timeline_file.read_text(encoding="utf-8"))
        assert first == second


class TestKnowledgeMap:
    def test_hub_centered_anchors_linked(self, canvas):
        path = canvas.write_knowledge_map("Casper Memory", ["Family", "Project X Goals"], {})
        payload = json.loads(path.read_text(encoding="utf-8"))
        files = {n["file"] for n in payload["nodes"]}
        assert files == {"Casper Memory.md", "Family.md", "Project X Goals.md"}
        assert len(payload["edges"]) == 2

    def test_related_notes_linked(self, canvas):
        path = canvas.write_knowledge_map(
            "Casper Memory", ["Family"], {"Family.md": ["About Rishi.md"]}
        )
        payload = json.loads(path.read_text(encoding="utf-8"))
        files = {n["file"] for n in payload["nodes"]}
        assert "About Rishi.md" in files
        assert len(payload["edges"]) == 2

    def test_self_and_hub_links_skipped(self, canvas):
        path = canvas.write_knowledge_map(
            "Casper Memory", ["Family"], {"Family.md": ["Family", "Casper Memory"]}
        )
        payload = json.loads(path.read_text(encoding="utf-8"))
        files = {n["file"] for n in payload["nodes"]}
        assert files == {"Casper Memory.md", "Family.md"}
        assert len(payload["edges"]) == 1
