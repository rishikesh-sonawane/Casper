"""Layer 7: ChromaDB vector store operations."""

from __future__ import annotations

import logging
from typing import Any

from src.shared.data_structures import VectorSearchResult
from src.shared.logging_config import get_logger

logger: logging.Logger = get_logger("casper.l7.chroma")

# One PersistentClient per path, shared by all instances (avoids reconnecting
# several times per conversational turn).
_SHARED_CLIENTS: dict[str, Any] = {}
_SHARED_COLLECTIONS: dict[str, dict[str, object]] = {}


class ChromaManager:
    """Wraps ChromaDB add/query operations."""

    def __init__(self, persist_dir: str = "data/chroma_db") -> None:
        self.persist_dir = persist_dir
        self._collections = _SHARED_COLLECTIONS.setdefault(persist_dir, {})
        self._client = _SHARED_CLIENTS.get(persist_dir)

    def shared_client(self) -> Any:
        return self._ensure_client()

    def connect(self) -> ChromaManager:
        self._ensure_client()
        return self

    def _ensure_client(self) -> Any:
        import chromadb
        from chromadb.config import Settings

        if self._client is None:
            self._client = _SHARED_CLIENTS.get(self.persist_dir)
        if self._client is None:
            self._client = chromadb.PersistentClient(
                path=self.persist_dir, settings=Settings(anonymized_telemetry=False)
            )
            _SHARED_CLIENTS[self.persist_dir] = self._client
            logger.info("ChromaDB connected at %s", self.persist_dir)
        client = self._client
        assert client is not None
        return client

    def _collection(self, name: str) -> Any:
        client = self._ensure_client()
        if name not in self._collections:
            self._collections[name] = client.get_or_create_collection(name)
        return self._collections[name]

    def add(
        self,
        collection: str,
        documents: list[str],
        ids: list[str],
        metadatas: list[dict[str, Any]] | None = None,
    ) -> None:
        self._collection(collection).add(
            documents=documents, ids=ids, metadatas=metadatas or [{}] * len(documents)
        )

    def upsert(
        self,
        collection: str,
        documents: list[str],
        ids: list[str],
        metadatas: list[dict[str, Any]] | None = None,
    ) -> None:
        """Insert or update documents by id (used by vault re-indexing)."""
        self._collection(collection).upsert(
            documents=documents, ids=ids, metadatas=metadatas or [{}] * len(documents)
        )

    def delete(self, collection: str, ids: list[str]) -> None:
        """Delete documents by id from a collection."""
        if ids:
            self._collection(collection).delete(ids=ids)

    def all_ids(self, collection: str) -> list[str]:
        """Return every document id in a collection."""
        col = self._collection(collection)
        result = col.get(include=[]) or {}
        return list(result.get("ids") or [])

    def search(self, collection: str, query: str, top_k: int = 5) -> list[VectorSearchResult]:
        result = self._collection(collection).query(query_texts=[query], n_results=top_k)
        docs = (result.get("documents") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        return [
            VectorSearchResult(document=d, distance=float(dist), metadata=m or {})
            for d, dist, m in zip(docs, distances, metadatas)
        ]

    def store_chat(self, user_text: str, reply: str, intent: str | None = None) -> None:
        """Persist one conversational turn to the ``chat_history`` collection."""
        import time

        combined = f"User: {user_text}\nCasper: {reply}"
        metadata: dict[str, Any] = {"intent": intent or ""}
        self.add("chat_history", [combined], [f"chat_{int(time.time() * 1000)}"], [metadata])

    def store_fact(self, fact: str) -> None:
        """Persist a standalone fact the user asked Casper to remember."""
        import time

        metadata: dict[str, Any] = {"intent": "fact"}
        self.add("chat_history", [fact], [f"fact_{int(time.time() * 1000)}"], [metadata])

    def forget_chats(self, fact: str) -> int:
        """Delete past turns that state ``fact``; returns how many."""
        from src.l7_memory.retrieval import states_fact

        stored = self._collection("chat_history").get(include=["documents"]) or {}
        pairs = zip(stored.get("ids") or [], stored.get("documents") or [], strict=True)
        ids = [turn_id for turn_id, document in pairs if states_fact(str(document), fact)]
        self.delete("chat_history", ids)
        return len(ids)

    def retrieve_chat(self, query: str, top_k: int | None = None) -> list[str]:
        """Return past turns that are actually relevant to ``query``.

        Retrieval is gated by ``src.l7_memory.retrieval``: the nearest turns
        are dropped unless they are close enough to stand alone or share a
        content word with the query. Returning top-k unconditionally fed
        unrelated conversations (and old research answers) into every prompt.
        """
        from src.l7_memory import retrieval

        limit = top_k if top_k is not None else retrieval.chat_top_k()
        results = self.search("chat_history", query, top_k=max(limit * 3, limit))
        kept = retrieval.filtered(query, results, limit=limit)
        documents: list[str] = []
        for result in kept:
            document = retrieval.trimmed(str(result["document"]))
            if document and document not in documents:
                documents.append(document)
        return documents
