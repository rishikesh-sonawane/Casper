"""Layer 7: Obsidian Canvas (.canvas) management.

Builds and updates the visual knowledge maps that connect vault notes:

* ``Timeline.canvas`` — daily log notes linked sequentially (Yesterday -> Today).
* ``Knowledge Map.canvas`` — explicit memory anchors linked to the hub note
  (``Casper Memory.md``) and to semantically related notes.

Canvas files are JSON: a list of ``nodes`` (file or text) and ``edges``
connecting node ids. Node ids are stable hashes of the referenced note name,
so rewriting a canvas never duplicates nodes.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import logging
import re
from pathlib import Path
from typing import cast

from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l7.canvas")

_NODE_SPACING_X = 280
_NODE_SPACING_Y = 160


def _node_id(label: str) -> str:
    return "n_" + hashlib.sha1(label.encode()).hexdigest()[:12]


def _edge_id(a: str, b: str) -> str:
    return "e_" + hashlib.sha1(f"{a}->{b}".encode()).hexdigest()[:12]


def _file_node(note_path: str, x: float, y: float) -> dict[str, object]:
    return {
        "id": _node_id(note_path),
        "type": "file",
        "file": note_path,
        "x": x,
        "y": y,
        "width": 250,
        "height": 60,
    }


def _edge(from_node: str, to_node: str) -> dict[str, str]:
    return {
        "id": _edge_id(from_node, to_node),
        "fromNode": _node_id(from_node),
        "toNode": _node_id(to_node),
        "fromSide": "right",
        "toSide": "left",
    }


def _rel_note(name: str) -> str:
    """Normalize a note name to a vault-relative path (adds .md if missing)."""
    name = name.strip()
    if not name.lower().endswith(".md"):
        name = f"{name}.md"
    return name


class CanvasManager:
    """Reads/writes the Timeline and Knowledge Map canvas files."""

    def __init__(self, vault_path: Path) -> None:
        self.vault_path = vault_path
        self.timeline_file = vault_path / str(
            get_setting("storage", "timeline_canvas", default="Timeline.canvas")
        )
        self.knowledge_map_file = vault_path / str(
            get_setting("storage", "knowledge_map_canvas", default="Knowledge Map.canvas")
        )

    def write_timeline(self, daily_notes: list[str]) -> Path:
        """Lay out daily log notes left-to-right, linked sequentially."""
        notes = [_rel_note(n) for n in daily_notes]
        nodes = [_file_node(n, i * _NODE_SPACING_X, 0.0) for i, n in enumerate(notes)]
        edges = [_edge(a, b) for a, b in itertools.pairwise(notes)]
        self._write(self.timeline_file, nodes, edges)
        return self.timeline_file

    def write_knowledge_map(
        self,
        hub: str,
        anchors: list[str],
        related: dict[str, list[str]] | None = None,
    ) -> Path:
        """Hub at center; anchors around it, each linked to the hub and its
        semantically related notes.

        ``related`` maps an anchor note name to the names of notes it connects
        to (theme/dependency/cause-effect links only — callers decide what is
        actually related, this writer just renders it).
        """
        hub = _rel_note(hub)
        related = related or {}
        anchor_names = [_rel_note(a) for a in anchors]
        seen: set[str] = {hub}
        nodes = [_file_node(hub, 0.0, 0.0)]
        edges: list[dict[str, str]] = []

        for i, anchor in enumerate(anchor_names):
            x = (i - len(anchor_names) / 2) * _NODE_SPACING_X
            y = 2 * _NODE_SPACING_Y
            if anchor not in seen:
                nodes.append(_file_node(anchor, float(x), float(y)))
                seen.add(anchor)
            edges.append(_edge(anchor, hub))
            for rel in related.get(anchor, []):
                rel = _rel_note(rel)
                if rel == anchor or rel == hub:
                    continue
                if rel not in seen:
                    ry = y + _NODE_SPACING_Y
                    nodes.append(_file_node(rel, float(x), float(ry)))
                    seen.add(rel)
                edges.append(_edge(anchor, rel))

        self._write(self.knowledge_map_file, nodes, edges)
        return self.knowledge_map_file

    def _write(
        self, path: Path, nodes: list[dict[str, object]], edges: list[dict[str, str]]
    ) -> None:
        self.vault_path.mkdir(parents=True, exist_ok=True)
        payload = {"nodes": nodes, "edges": edges}
        path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
        logger.info("Canvas updated: %s (%d nodes, %d edges)", path.name, len(nodes), len(edges))

    def read(self, path: Path) -> dict[str, object]:
        if not path.exists():
            return {"nodes": [], "edges": []}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            return cast(dict[str, object], payload)
        except (json.JSONDecodeError, OSError):
            return {"nodes": [], "edges": []}


def daily_note_stem(name: str) -> bool:
    """True if ``name`` looks like a daily log note (YYYY-MM-DD)."""
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", name.removesuffix(".md")))
