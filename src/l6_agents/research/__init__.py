"""Layer 6: research pipeline — search → fetch → extract → rerank → cite.

Each stage is its own module so a stage can be swapped or rolled back without
touching the others (last-plan.md P4). The stages pass plain dataclasses down
the chain and never reach back up, which keeps the order enforceable in tests.
"""

from __future__ import annotations

__all__ = ["cite", "extract", "fetch", "rerank", "search"]
