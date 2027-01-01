"""Layer 7: Obsidian vault memory — index + search your notes.

Reads every ``.md`` file under the vault, stores each note in a dedicated
``vault_notes`` ChromaDB collection (id = stable hash of the path), and
searches them so Casper can answer from your notes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, runtime_checkable

from src.l7_memory.chroma_manager import ChromaManager
from src.l7_memory.retrieval import states_fact
from src.shared.data_structures import VectorSearchResult
from src.shared.logging_config import get_logger
from src.shared.utils import get_setting

logger: logging.Logger = get_logger("casper.l7.vault")

COLLECTION = "vault_notes"

# Words that carry no fact on their own, used by the lexical fact lookup.
RECALL_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "you",
        "your",
        "what",
        "what's",
        "who",
        "do",
        "does",
        "did",
        "are",
        "is",
        "it",
        "that",
        "have",
        "has",
        "had",
        "been",
        "about",
        "remember",
        "with",
        "any",
        "much",
        "many",
        "something",
        "know",
        "tell",
        "can",
        "could",
        "would",
        "please",
        "again",
    }
)


@runtime_checkable
class ChromaBackend(Protocol):
    """Minimal Chroma surface VaultMemory needs (mockable in tests)."""

    def upsert(
        self,
        collection: str,
        documents: list[str],
        ids: list[str],
        metadatas: list[dict[str, object]] | None = None,
    ) -> None: ...

    def delete(self, collection: str, ids: list[str]) -> None: ...

    def all_ids(self, collection: str) -> list[str]: ...

    def forget_chats(self, fact: str) -> int: ...

    def search(self, collection: str, query: str, top_k: int = 5) -> list[VectorSearchResult]: ...


def _vault_path() -> Path:
    configured = str(get_setting("storage", "obsidian_vault_path", default="data/obsidian_vault"))
    path = Path(configured)
    if not path.is_absolute():
        from src.shared.utils import project_path

        path = project_path(configured)
    return path


def _doc_id(path: Path) -> str:
    return "note_" + hashlib.sha1(str(path).encode()).hexdigest()[:16]


def _normalise_note_name(name: str) -> str:
    """Compare note names the way people say them: no article, no "note"."""
    text = re.sub(r"\s+", " ", str(name).strip().lower())
    text = re.sub(r"\.md$", "", text)
    text = re.sub(r"^(?:the|my)\s+", "", text)
    text = re.sub(r"\s+note$", "", text)
    return text.strip(" \"'")


def _normalise_fact(text: str) -> str:
    """Case/punctuation-insensitive form used to dedupe a stored fact."""
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", str(text).lower()).split())


class VaultMemory:
    """Indexes and queries the Obsidian vault in ChromaDB."""

    def __init__(
        self,
        chroma: ChromaBackend | None = None,
        vault_path: Path | None = None,
        fact_index_path: Path | None = None,
    ) -> None:
        self.chroma: ChromaBackend = chroma or ChromaManager()
        self.vault_path = vault_path or _vault_path()
        # Sidecar list of notes a fact was explicitly stored in, so "what did I
        # ask you to remember?" can include named notes too. Kept outside the
        # vault so Obsidian only ever sees the user's notes.
        self.fact_index_path = fact_index_path or (
            self.vault_path.parent / f".{self.vault_path.name}.fact-notes.json"
        )

    def _notes(self) -> list[tuple[str, Path]]:
        """Return (content, path) for every .md file in the vault."""
        if not self.vault_path.is_dir():
            logger.warning("Vault not found: %s", self.vault_path)
            return []
        notes: list[tuple[str, Path]] = []
        for path in sorted(self.vault_path.rglob("*.md")):
            if ".obsidian" in path.parts:
                continue
            try:
                content = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError as exc:
                logger.warning("Unreadable note %s: %s", path, exc)
                continue
            if content:
                notes.append((content, path))
        return notes

    def index(self) -> int:
        """Re-index the whole vault (upsert current notes, drop removed ones)."""
        notes = self._notes()
        documents = [content for content, _ in notes]
        ids = [_doc_id(path) for _, path in notes]
        metadatas: list[dict[str, object]] = [
            {"source": str(path.relative_to(self.vault_path))} for _, path in notes
        ]
        if documents:
            self.chroma.upsert(COLLECTION, documents, ids, metadatas)
        stale = set(self.chroma.all_ids(COLLECTION)) - set(ids)
        if stale:
            self.chroma.delete(COLLECTION, sorted(stale))
        logger.info("Vault indexed: %d notes (%d removed)", len(notes), len(stale))
        return len(notes)

    def search(self, query: str, top_k: int = 3) -> list[VectorSearchResult]:
        """Find vault notes semantically related to ``query``."""
        try:
            return self.chroma.search(COLLECTION, query, top_k=top_k)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Vault search unavailable: %s", exc)
            return []

    def search_text(self, query: str, top_k: int | None = None) -> list[str]:
        """Return *relevant* note contents as plain text (for LLM context).

        Notes are skipped when they are structural (see
        ``retrieval.excluded_note``) or when they fail the relevance gate, so
        an unrelated question no longer drags in stale research threads and
        old session logs.
        """
        from src.l7_memory import retrieval

        limit = top_k if top_k is not None else retrieval.vault_top_k()
        results = [
            r
            for r in self.search(query, top_k=max(limit * 3, limit))
            if r["document"] and not retrieval.excluded_note(str(r["metadata"].get("source") or ""))
        ]
        kept = retrieval.filtered(query, results, limit=limit)
        documents: list[str] = []
        for result in kept:
            document = retrieval.trimmed(str(result["document"]))
            if document and document not in documents:
                documents.append(document)
        return documents

    def named_notes(self, text: str, limit: int = 2) -> list[str]:
        """Contents of the notes the user pointed at by name.

        "Use my Family note", "what's in Casper Memory" — when the user names
        a note, that note is the source whether or not it is semantically
        close to the request, so it bypasses the relevance gate.
        """
        from src.l7_memory import retrieval

        lowered = text.lower()
        found: list[str] = []
        for path in self.list_notes():
            stem = path.stem
            if len(stem) < 3 or stem.lower() not in lowered:
                continue
            try:
                content = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            if content:
                found.append(
                    f"{stem}: {retrieval.trimmed(content, retrieval.max_explicit_chars())}"
                )
            if len(found) >= limit:
                break
        return found

    def fact_lines(self, query: str, limit: int = 4) -> list[str]:
        """Note lines that literally share a content word with the query.

        Semantic retrieval is gated on distance, which can miss a short, fresh
        fact ("what tea do I like?" vs "My favourite tea is darjeeling"). This
        lexical pass makes a fact that is literally stored findable.
        """
        terms = {
            word
            for word in re.findall(r"[a-z']+", (query or "").lower())
            if len(word) > 2 and word not in RECALL_STOPWORDS
        }
        if not terms or not self.vault_path.is_dir():
            return []
        from src.l7_memory import retrieval

        hits: list[str] = []
        for path in sorted(self.vault_path.rglob("*.md")):
            if ".obsidian" in path.parts:
                continue
            source = str(path.relative_to(self.vault_path))
            if retrieval.excluded_note(source):
                continue
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for line in content.splitlines():
                cleaned = line.strip().lstrip("-* ").strip()
                if not cleaned or cleaned.startswith("#"):
                    continue
                tokens = set(re.findall(r"[a-z']+", cleaned.lower()))
                if terms & tokens:
                    hits.append(f"{path.stem}: {cleaned}")
                    if len(hits) >= limit:
                        return hits
        return hits

    def _fact_records(self) -> list[dict[str, str]]:
        """Facts Casper itself stored, oldest first (note + text).

        A fact is not every bullet in a note: the Family note may hold the
        user's own lines, and "what did I ask you to remember?" must not claim
        them. The sidecar records what ``write_fact`` wrote.
        """
        try:
            raw = json.loads(self.fact_index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(raw, list):
            return []
        return [
            {"note": str(item.get("note")), "fact": str(item.get("fact"))}
            for item in raw
            if isinstance(item, dict) and item.get("note") and item.get("fact")
        ]

    def _fact_notes(self) -> list[Path]:
        """Notes that hold remembered facts: the default note + write targets."""
        names = ["Casper Memory.md"]
        try:
            raw = json.loads(self.fact_index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = []
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    if item.get("note"):
                        names.append(f"{item['note']}.md")
                else:
                    names.append(str(item))
        paths: list[Path] = []
        for name in dict.fromkeys(names):
            path = self.vault_path / name
            if path.is_file() and path not in paths:
                paths.append(path)
        try:
            paths.sort(key=lambda item: item.stat().st_mtime)
        except OSError:
            pass
        return paths

    def fact_bullets(self, limit: int = 20) -> list[tuple[str, str]]:
        """Stored facts as (note title, fact), oldest first.

        The default note is Casper's own, so every bullet in it is a stored
        fact even when the sidecar does not know it — the sidecar is a cache,
        not the source of truth. Named notes are claimed only through their
        sidecar records, because their other bullets may be the user's own. A
        record whose line was deleted in Obsidian is no longer a stored fact.
        """
        entries: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()

        def add(note: str, fact: str) -> None:
            key = (note, _normalise_fact(fact))
            if fact and key not in seen:
                seen.add(key)
                entries.append((note, fact))

        default = self.vault_path / "Casper Memory.md"
        try:
            content = default.read_text(encoding="utf-8", errors="replace")
        except OSError:
            content = ""
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith(("-", "*")):
                add(default.stem, stripped.lstrip("-* ").strip())
        for record in self._fact_records():
            if self.has_fact(record["fact"], record["note"]):
                add(record["note"], record["fact"])
        return entries[-max(1, limit) :]

    def resolve_note(self, name: str) -> str | None:
        """The existing note title the user meant, or None if there is none.

        "the Family note" has to land in the existing ``Family note.md``, not
        in a new ``Family`` note that splits the facts in two.
        """
        wanted = _normalise_note_name(name)
        if not wanted:
            return None
        best: tuple[int, int, str] | None = None
        for path in self.list_notes():
            stem = path.stem
            plain = re.sub(r"\s+", " ", stem.strip().lower())
            normalised = _normalise_note_name(stem)
            if plain == re.sub(r"^(?:the|my)\s+", "", str(name).strip().lower()):
                score = 3
            elif normalised == wanted:
                score = 2
            elif len(normalised) >= 3 and normalised in wanted:
                score = 1
            else:
                continue
            # Higher score wins; on a tie the shortest title is the least odd.
            key = (score, -len(stem), stem)
            if best is None or key[:2] > best[:2]:
                best = key
        return best[2] if best else None

    def has_fact(self, fact: str, note: str | None = None) -> bool:
        """Is this exact fact already stored in the target note?"""
        wanted = _normalise_fact(fact)
        if not wanted:
            return False
        title = note.removesuffix(".md").strip() if note else "Casper Memory"
        path = self.vault_path / f"{title}.md"
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        for line in content.splitlines():
            cleaned = line.strip().lstrip("-* ").strip()
            if cleaned and _normalise_fact(cleaned) == wanted:
                return True
        return False

    def _remember_fact(self, path: Path, fact: str, replace: str | None = None) -> None:
        """Record a stored fact (or update the record it supersedes)."""
        raw: list[object] = []
        try:
            loaded = json.loads(self.fact_index_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                raw = loaded
        except (OSError, ValueError):
            raw = []
        if replace is not None:
            wanted = _normalise_fact(replace)
            for item in raw:
                if (
                    isinstance(item, dict)
                    and _normalise_fact(str(item.get("fact") or "")) == wanted
                ):
                    item["fact"] = fact
                    item["note"] = path.stem
                    break
        else:
            raw.append({"note": path.stem, "fact": fact})
        try:
            self.fact_index_path.parent.mkdir(parents=True, exist_ok=True)
            self.fact_index_path.write_text(json.dumps(raw[-200:], indent=2), encoding="utf-8")
        except OSError as exc:
            logger.debug("Fact index not written: %s", exc)

    def _forget_record(self, fact: str) -> None:
        """Drop a removed fact from the sidecar index (legacy names stay)."""
        raw: list[object] = []
        try:
            loaded = json.loads(self.fact_index_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                raw = loaded
        except (OSError, ValueError):
            raw = []
        wanted = _normalise_fact(fact)
        kept = [
            item
            for item in raw
            if not (
                isinstance(item, dict) and _normalise_fact(str(item.get("fact") or "")) == wanted
            )
        ]
        if len(kept) == len(raw):
            return
        try:
            self.fact_index_path.write_text(json.dumps(kept[-200:], indent=2), encoding="utf-8")
        except OSError as exc:
            logger.debug("Fact index not updated: %s", exc)

    def recent_facts(self, limit: int = 5) -> list[str]:
        """The last bullets stored as facts, across the default and named notes.

        Answers "what did I ask you to remember?", which shares no content
        words with the facts themselves and so cannot pass the evidence gate.
        """
        return [f"{note}: {line}" for note, line in self.fact_bullets(limit)]

    def write_fact(self, fact: str, note: str | None = None, replace: str | None = None) -> Path:
        """Write a remembered fact to a note in the vault; create it if missing.

        ``note`` may be an explicit note name (title, with or without ``.md``),
        or ``None`` to use the default ``Casper Memory`` note. If ``note`` is
        ``"__new__"`` a new dated note is created. When ``replace`` is an
        existing bullet, that line is overwritten instead of appending a
        second, contradictory fact. Returns the written path.
        """
        if note == "__new__":
            note = f"Casper Memory - {datetime.now(UTC).date().isoformat()}"
        name = (note or "Casper Memory").strip().removesuffix(".md").strip()
        safe = re.sub(r"[\\/:*?\"<>|]", "_", name).strip()
        if not safe:
            safe = "Casper Memory"
        path = self.vault_path / f"{safe}.md"
        self.vault_path.mkdir(parents=True, exist_ok=True)
        if replace and path.exists():
            self._replace_line(path, replace, fact)
        elif path.exists():
            # Replace the trailing newlines rather than adding to them: a
            # note that already ends with a blank line used to gain another
            # blank line with every fact.
            body = path.read_text(encoding="utf-8").rstrip()
            gap = "\n\n" if "\n\n- " in body else "\n"
            path.write_text(f"{body}{gap}- {fact}\n", encoding="utf-8")
        else:
            path.write_text(f"# {safe}\n\n- {fact}\n", encoding="utf-8")
        self._remember_fact(path, fact, replace=replace)
        # "My sister lives in Pune" → "… in Pune now" has not made the old turns wrong.
        if replace and not states_fact(fact, replace):
            self._forget_chats(replace)
        self._index_path(path)
        logger.info("Vault fact written to %s", path)
        return path

    @staticmethod
    def _replace_line(path: Path, old: str, new: str) -> None:
        """Overwrite the stored bullet ``old`` with ``new``, keeping the rest."""
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        wanted = _normalise_fact(old)
        lines = content.splitlines()
        for index, line in enumerate(lines):
            cleaned = line.strip().lstrip("-* ").strip()
            if cleaned and _normalise_fact(cleaned) == wanted:
                lines[index] = f"- {new}"
                break
        else:
            lines.append(f"- {new}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def remove_fact(self, note: str, fact: str) -> bool:
        """Delete one remembered fact from its note and the fact index.

        Forgetting must remove the line itself: dropping only the bookkeeping
        would still let recall answer from a fact the user asked to forget.
        Returns False when the line is not in that note.
        """
        name = (note or "Casper Memory").strip().removesuffix(".md").strip()
        path = self.vault_path / f"{name}.md"
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        wanted = _normalise_fact(fact)
        lines = content.splitlines()
        kept = [
            line for line in lines if _normalise_fact(line.strip().lstrip("-* ").strip()) != wanted
        ]
        if len(kept) == len(lines):
            return False
        remaining = "\n".join(kept).strip()
        path.write_text(f"{remaining}\n" if remaining else "", encoding="utf-8")
        self._forget_record(fact)
        self._forget_chats(fact)
        if remaining:
            self._index_path(path)
        else:
            try:
                self.chroma.delete(COLLECTION, [_doc_id(path)])
            except Exception as exc:  # noqa: BLE001 — indexing is best-effort
                logger.warning("Could not unindex %s: %s", path, exc)
        logger.info("Vault fact removed from %s", path)
        return True

    def _forget_chats(self, fact: str) -> None:
        """Past turns are recalled too, so an old fact must leave them as well."""
        try:
            self.chroma.forget_chats(fact)
        except Exception as exc:  # noqa: BLE001 — the note itself is already changed
            logger.warning("Could not remove past turns about a changed fact: %s", exc)

    def _index_path(self, path: Path) -> None:
        """Index one note now, so a recall right after a write can find it.

        The watcher only re-indexes after its debounce (~2 s), and a live
        "remember X" followed by "what is X?" landed inside that window and
        answered that nothing was stored.
        """
        try:
            content = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError as exc:
            logger.warning("Could not re-index %s: %s", path, exc)
            return
        if not content:
            return
        try:
            source = str(path.relative_to(self.vault_path))
            self.chroma.upsert(COLLECTION, [content], [_doc_id(path)], [{"source": source}])
        except Exception as exc:  # noqa: BLE001 — indexing is best-effort
            logger.warning("Could not index %s: %s", path, exc)

    def list_notes(self) -> list[Path]:
        """Return every .md note path in the vault (excluding .obsidian)."""
        if not self.vault_path.is_dir():
            return []
        return sorted(p for p in self.vault_path.rglob("*.md") if ".obsidian" not in p.parts)

    def append_session_summary(self, summary: str, date: str | None = None) -> Path:
        """Append a per-session summary to today's (or ``date``'s) daily log.

        The log lives at ``<vault>/<date>.md`` (e.g. ``2026-08-20.md``),
        with each session as a ``## Session`` section.
        """
        from datetime import datetime

        day = date or datetime.now(UTC).date().isoformat()
        daily_dir = str(get_setting("storage", "daily_log_dir", default=""))
        target_dir = (self.vault_path / daily_dir) if daily_dir else self.vault_path
        path = target_dir / f"{day}.md"
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%H:%M UTC")
        block = f"\n## Session {stamp}\n\n{summary.strip()}\n"
        if path.exists():
            with path.open("a", encoding="utf-8") as fh:
                fh.write(block)
        else:
            path.write_text(f"# {day}\n{block}", encoding="utf-8")
        logger.info("Daily log updated: %s", path)
        return path

    def related_notes(self, query: str, top_k: int = 4) -> list[str]:
        """Names of notes genuinely related to ``query`` (theme links only).

        Uses the same gate as retrieval (``src.l7_memory.retrieval``). The old
        fixed 0.45 cut-off never matched in this embedding space (real matches
        sit at 0.7–1.3), so the canvases were drawing no connections at all.
        Weak connections are still never forced.
        """
        from src.l7_memory import retrieval

        out: list[str] = []
        for result in self.search(query, top_k=max(top_k * 3, top_k)):
            source = str(result["metadata"].get("source") or "")
            if not source or retrieval.excluded_note(source):
                continue
            if (
                retrieval.is_relevant(query, str(result["document"]), result["distance"])
                and source not in out
            ):
                out.append(source)
            if len(out) >= top_k:
                break
        return out


_vault_memory: VaultMemory | None = None


def get_vault_memory() -> VaultMemory:
    """Process-wide singleton vault memory."""
    global _vault_memory
    if _vault_memory is None:
        _vault_memory = VaultMemory()
    return _vault_memory
