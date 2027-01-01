"""Unit tests: Obsidian vault memory + MemoryService wiring (L7)."""

from __future__ import annotations

import pytest

from src.l7_memory.memory_service import MemoryService
from src.l7_memory.sqlite_manager import SQLiteManager
from src.l7_memory.vault_memory import VaultMemory


class FakeChroma:
    def forget_chats(self, fact: str) -> int:
        return 0

    def __init__(self) -> None:
        self._store: dict[str, dict[str, object]] = {}

    def upsert(self, collection, documents, ids, metadatas=None):
        for doc, _id in zip(documents, ids):
            self._store[_id] = {"document": doc}

    def delete(self, collection, ids):
        for _id in ids:
            self._store.pop(_id, None)

    def all_ids(self, collection):
        return list(self._store)

    def search(self, collection, query, top_k=5):
        items = list(self._store.values())[:top_k]
        return [{"document": it["document"], "distance": 0.0, "metadata": {}} for it in items]


class RankedChroma:
    def forget_chats(self, fact: str) -> int:
        return 0

    """Chroma stand-in that returns prepared (document, distance, source) hits."""

    def __init__(self, hits) -> None:
        self.hits = hits

    def upsert(self, collection, documents, ids, metadatas=None):
        return None

    def delete(self, collection, ids):
        return None

    def all_ids(self, collection):
        return []

    def search(self, collection, query, top_k=5):
        return [
            {"document": doc, "distance": dist, "metadata": {"source": source}}
            for doc, dist, source in self.hits[:top_k]
        ]


@pytest.fixture
def vault(tmp_path):
    (tmp_path / "note1.md").write_text("My favorite food is pizza.", encoding="utf-8")
    (tmp_path / "note2.md").write_text("I want to learn Spanish this year.", encoding="utf-8")
    return VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)


class TestVaultMemory:
    def test_index_counts_notes(self, vault):
        assert vault.index() == 2

    def test_index_skips_obsidian_metadata(self, tmp_path):
        (tmp_path / ".obsidian" / "workspace.json").parent.mkdir()
        (tmp_path / ".obsidian" / "workspace.json").write_text("{}", encoding="utf-8")
        (tmp_path / "real.md").write_text("content", encoding="utf-8")
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        assert v.index() == 1

    def test_recent_facts_returns_the_last_bullets(self, tmp_path):
        (tmp_path / "Casper Memory.md").write_text(
            "# Casper Memory\n\n- My name is Rishi\n\n- My sister's birthday is on 5 March.\n",
            encoding="utf-8",
        )
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        assert v.recent_facts(limit=1) == ["Casper Memory: My sister's birthday is on 5 March."]
        assert len(v.recent_facts(limit=5)) == 2

    def test_recent_facts_include_named_notes(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path / "vault")
        v.write_fact("My name is Rishi")
        v.write_fact("My sister's birthday is on 5 March.", "Family")

        facts = v.recent_facts(limit=5)

        assert "Casper Memory: My name is Rishi" in facts
        assert "Family: My sister's birthday is on 5 March." in facts
        # The sidecar index stays outside the vault itself.
        assert not any(p.name.startswith(".vault") for p in (tmp_path / "vault").iterdir())

    def test_recent_facts_lists_only_facts_casper_stored(self, tmp_path):
        # The Family note also holds the user's own bullets; "what did I ask you
        # to remember?" must not claim them as remembered facts.
        (tmp_path / "Family note.md").write_text(
            "# Family note\n\n- My favorite country is Japan\n", encoding="utf-8"
        )
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My sister's birthday is on 5 March.", "Family note")

        assert v.recent_facts(limit=5) == ["Family note: My sister's birthday is on 5 March."]

    def test_recent_facts_keep_facts_the_sidecar_never_recorded(self, tmp_path):
        # Live run 5: a fact written after the sidecar existed hid the three
        # earlier facts, because the sidecar was treated as the only source.
        (tmp_path / "Casper Memory.md").write_text(
            "# Casper Memory\n\n- My name is Rishi\n\n- My mom's name is Rajani\n",
            encoding="utf-8",
        )
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My favourite colour is teal.")

        facts = v.recent_facts(limit=10)

        assert "Casper Memory: My name is Rishi" in facts
        assert "Casper Memory: My mom's name is Rajani" in facts
        assert "Casper Memory: My favourite colour is teal." in facts

    def test_recent_facts_follow_a_correction(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path / "vault")
        v.write_fact("My passport expires in June 2027.")
        v.write_fact(
            "My passport expires in July 2027.",
            replace="My passport expires in June 2027.",
        )

        assert v.recent_facts(limit=5) == ["Casper Memory: My passport expires in July 2027."]

    def test_recent_facts_empty_without_a_memory_note(self, vault):
        assert vault.recent_facts() == []

    def test_search_returns_note_text(self, vault):
        vault.index()
        results = vault.search_text("what do I like to eat?", top_k=2)
        assert any("pizza" in r for r in results)

    def test_reindex_drops_removed_notes(self, vault):
        vault.index()
        (vault.vault_path / "note1.md").unlink()
        vault.index()
        results = vault.search_text("favorite food")
        assert not any("pizza" in r for r in results)

    def test_search_text_drops_unrelated_notes(self, tmp_path):
        chroma = RankedChroma([("# Session log\n- greetings", 1.8, "2026-11-18.md")])
        v = VaultMemory(chroma=chroma, vault_path=tmp_path)
        assert v.search_text("how do I install docker") == []

    def test_search_text_skips_structural_notes(self, tmp_path):
        chroma = RankedChroma(
            [
                ('{"key": "beetle"}', 0.9, "Research Threads.md"),
                ("- My favorite music is jazz", 0.95, "Casper Memory.md"),
            ]
        )
        v = VaultMemory(chroma=chroma, vault_path=tmp_path)
        results = v.search_text("what's my favorite music?")
        assert any("jazz" in r for r in results)
        assert not any("beetle" in r for r in results)

    def test_related_notes_links_only_relevant_notes(self, tmp_path):
        # The old fixed 0.45 cut-off never matched in this distance space, so
        # the knowledge map drew no connections at all.
        chroma = RankedChroma(
            [
                ("- My mom's name is Rajani", 1.28, "Casper Memory.md"),
                ("- Greetings and testing", 1.7, "2026-11-18.md"),
                ("- unrelated chatter", 1.9, "About Rishi.md"),
            ]
        )
        v = VaultMemory(chroma=chroma, vault_path=tmp_path)
        assert v.related_notes("what is my mom's name") == ["Casper Memory.md"]

    def test_related_notes_never_links_structural_notes(self, tmp_path):
        chroma = RankedChroma([('{"key": "netflix"}', 1.0, "Research Threads.md")])
        v = VaultMemory(chroma=chroma, vault_path=tmp_path)
        assert v.related_notes("research threads netflix") == []

    def test_named_notes_bypasses_relevance(self, tmp_path):
        (tmp_path / "Family note.md").write_text("- My favorite country is Japan")
        chroma = RankedChroma([("unrelated", 2.0, "other.md")])
        v = VaultMemory(chroma=chroma, vault_path=tmp_path)
        assert v.named_notes("use what's in my Family note") == [
            "Family note: - My favorite country is Japan"
        ]
        assert v.named_notes("what is the capital of France") == []

    def test_write_fact_default_note(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        path = v.write_fact("The user's mom's name is Rajani.")
        assert path.name == "Casper Memory.md"
        content = path.read_text(encoding="utf-8")
        assert "The user's mom's name is Rajani." in content

    def test_write_fact_does_not_accumulate_blank_lines(self, tmp_path):
        # Live run 5: every store added another blank line before its bullet.
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My name is Rishi.")
        v.write_fact("My favourite podcast is Darknet Diaries.")
        v.write_fact("My favourite tea is darjeeling.")
        content = (tmp_path / "Casper Memory.md").read_text(encoding="utf-8")

        assert "\n\n\n" not in content
        assert content.count("- My name is Rishi.") == 1
        assert content.count("- My favourite tea is darjeeling.") == 1

    def test_write_fact_appends_to_named_note(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("first", note="Family")
        v.write_fact("second", note="Family")
        content = (tmp_path / "Family.md").read_text(encoding="utf-8")
        assert "first" in content and "second" in content

    def test_write_fact_is_searchable_immediately(self, tmp_path):
        # Live bug: "remember my favourite colour is teal" followed by "what's
        # my favourite colour?" answered that nothing was stored, because the
        # watcher had not re-indexed the note yet.
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My favourite colour is teal.")
        assert any("teal" in doc for doc in v.search_text("what's my favourite colour?"))

    def test_fact_lines_finds_a_literal_line(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My favourite tea is darjeeling.")
        hits = v.fact_lines("what tea do I like?")
        assert hits and "darjeeling" in hits[0]
        assert v.fact_lines("what is the capital of France?") == []

    def test_resolve_note_matches_how_the_user_names_it(self, tmp_path):
        (tmp_path / "Family note.md").write_text("- existing", encoding="utf-8")
        (tmp_path / "Casper Memory.md").write_text("- existing", encoding="utf-8")
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        assert v.resolve_note("the Family note") == "Family note"
        assert v.resolve_note("Family note.md") == "Family note"
        assert v.resolve_note("Casper Memory") == "Casper Memory"
        assert v.resolve_note("Travel") is None

    def test_write_fact_replaces_the_superseded_bullet(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My sister's birthday is on 3 March.")
        v.write_fact(
            "My sister's birthday is on 5 March.",
            replace="My sister's birthday is on 3 March.",
        )
        content = (tmp_path / "Casper Memory.md").read_text(encoding="utf-8")
        assert content.count("sister's birthday") == 1
        assert "5 March" in content and "3 March" not in content

    def test_write_fact_replace_keeps_other_facts(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My name is Rishi.")
        v.write_fact("My sister's birthday is on 3 March.")
        v.write_fact("5 March.", replace="My sister's birthday is on 3 March.")
        content = (tmp_path / "Casper Memory.md").read_text(encoding="utf-8")
        assert "My name is Rishi." in content
        assert "5 March." in content

    def test_has_fact_ignores_case_and_punctuation(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My favourite colour is teal.")
        assert v.has_fact("my favourite colour is teal")
        assert not v.has_fact("My favourite colour is blue.")

    def test_fact_bullets_are_oldest_first_across_notes(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My name is Rishi.")
        v.write_fact("My sister's birthday is on 5 March.", "Family")
        assert v.fact_bullets(limit=2) == [
            ("Casper Memory", "My name is Rishi."),
            ("Family", "My sister's birthday is on 5 March."),
        ]

    def test_remove_fact_deletes_only_that_line(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My name is Rishi.")
        v.write_fact("My passport expires in June 2027.")
        assert v.remove_fact("Casper Memory", "My passport expires in June 2027.")
        content = (tmp_path / "Casper Memory.md").read_text(encoding="utf-8")
        assert "passport" not in content
        assert "My name is Rishi." in content

    def test_remove_fact_drops_the_sidecar_record(self, tmp_path):
        # "What did I ask you to remember?" must stop naming a forgotten fact.
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My name is Rishi.")
        v.write_fact("My passport expires in June 2027.", "Family")
        v.remove_fact("Family", "My passport expires in June 2027.")
        assert v.fact_bullets(limit=5) == [("Casper Memory", "My name is Rishi.")]

    def test_remove_fact_reindexes_the_note(self, tmp_path):
        # A forgotten fact must not survive in the searchable index either.
        chroma = FakeChroma()
        v = VaultMemory(chroma=chroma, vault_path=tmp_path)
        v.write_fact("My name is Rishi.")
        v.write_fact("My passport expires in June 2027.")
        assert v.remove_fact("Casper Memory", "My passport expires in June 2027.")
        indexed = [entry["document"] for entry in chroma._store.values()]
        assert indexed and all("passport" not in str(doc) for doc in indexed)

    def test_remove_fact_reports_a_miss(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        v.write_fact("My name is Rishi.")
        assert not v.remove_fact("Casper Memory", "My passport expires in June 2027.")
        assert not v.remove_fact("Missing note", "My name is Rishi.")

    def test_write_fact_creates_new_note(self, tmp_path):
        v = VaultMemory(chroma=FakeChroma(), vault_path=tmp_path)
        path = v.write_fact("brand new fact", note="__new__")
        assert path.exists()
        assert path.name.startswith("Casper Memory - ")


class TestMemoryService:
    def test_sqlite_records_tasks_and_prefs(self, tmp_path):
        db = tmp_path / "casper.db"
        sqlite = SQLiteManager(str(db))
        sqlite.set_preference("fact_123", "my favorite color is black")
        sqlite.record_task("remember my favorite color", "stored as fact")
        prefs = sqlite.all_preferences()
        assert any("favorite color" in str(v) for _, v in prefs)
        tasks = sqlite.recent_tasks(limit=5)
        assert any("favorite color" in t[1] for t in tasks)

    def test_service_starts_and_stops_watcher(self, tmp_path, monkeypatch):
        (tmp_path / "note.md").write_text("hello", encoding="utf-8")
        monkeypatch.setattr(
            "src.l7_memory.memory_service.ObsidianWatcher",
            lambda *a, **k: type(
                "W", (), {"start": lambda self: None, "stop": lambda self: None}
            )(),
        )
        svc = MemoryService(vault=VaultMemory(chroma=FakeChroma(), vault_path=tmp_path))
        svc.start()
        svc.stop()
