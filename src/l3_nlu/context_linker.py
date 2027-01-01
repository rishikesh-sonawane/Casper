"""Layer 3: ChromaDB semantic search + preference lookup.

Pulls relevant context (Obsidian notes, prior conversations, preferences)
to enrich intent understanding.
"""

from __future__ import annotations

import logging
from typing import Any

from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l3.context")


class ContextLinker:
    """Searches the vector store for context relevant to the current input."""

    def __init__(self, collection_name: str = "chat_history") -> None:
        self.collection_name = collection_name
        self._client: Any | None = None
        self._collection: Any | None = None

    def connect(self, persist_dir: str = "data/chroma_db") -> None:
        import importlib.util

        if importlib.util.find_spec("chromadb") is None:
            logger.warning("chromadb not installed")
            return
        import chromadb
        from chromadb.config import Settings

        client = chromadb.PersistentClient(
            path=persist_dir, settings=Settings(anonymized_telemetry=False)
        )
        self._collection = client.get_or_create_collection(self.collection_name)
        logger.info("Context linker connected to ChromaDB")

    def search(self, query: str, top_k: int = 5) -> list[str]:
        if self._collection is None:
            return []
        results = self._collection.query(query_texts=[query], n_results=top_k)
        return list(results.get("documents", [[]])[0] or [])
