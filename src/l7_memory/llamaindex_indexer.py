"""Layer 7: Document indexing for the Obsidian vault (LlamaIndex)."""

from __future__ import annotations

import logging
from pathlib import Path

from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l7.index")


class LlamaIndexIndexer:
    """Reads markdown from the vault and builds a retrievable index."""

    def __init__(self, vault_path: str = "data/obsidian_vault") -> None:
        self.vault_path = Path(vault_path)

    def index(self) -> object:
        try:
            from llama_index.core import SimpleDirectoryReader, VectorStoreIndex

            reader = SimpleDirectoryReader(
                str(self.vault_path), recursive=True, required_exts=[".md"]
            )
            documents = reader.load_data()
            index = VectorStoreIndex.from_documents(documents)
            logger.info("Indexed %d documents", len(documents))
            return index
        except ImportError as exc:
            logger.warning("llama-index not installed: %s", exc)
            return None

    def query(self, index: object, question: str) -> str | None:
        if index is None:
            return None
        query_engine = index.as_query_engine()  # type: ignore[attr-defined]
        return str(query_engine.query(question))
