"""Remove self-poisoning chat-history entries (production maintenance).

Dry-run by default; pass --apply to delete. Only removes turns where the
ASSISTANT asserted a personal fact that was never stated by the user.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Known hallucinated personal claims — extend only with verified incidents.
POISON_PHRASES = ("your name is aarav", "name is aarav")


def select_poisoned(documents: list[str], ids: list[str]) -> list[str]:
    """Return ids of assistant turns that assert a known false personal fact."""
    return [
        doc_id
        for doc_id, text in zip(ids, documents, strict=False)
        if text         and any(phrase in text.lower() for phrase in POISON_PHRASES)
        and "Casper:" in text
        and "your name is" in text.split("Casper:", 1)[1].lower()
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="actually delete the entries")
    args = parser.parse_args()

    from src.l7_memory.chroma_manager import ChromaManager

    manager = ChromaManager()
    manager.connect()
    collection = manager._collection("chat_history")
    result = collection.get(include=["documents"]) or {}
    ids = select_poisoned(list(result.get("documents") or []), list(result.get("ids") or []))
    print(f"Found {len(ids)} poisoned chat-history entries")
    for doc_id in ids:
        print(" -", doc_id)
    if args.apply and ids:
        manager.delete("chat_history", ids)
        print("Deleted.")
    elif not args.apply:
        print("Dry run — pass --apply to delete.")


if __name__ == "__main__":
    main()
