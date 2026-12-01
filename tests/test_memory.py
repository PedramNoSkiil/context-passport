"""Persistent memory store: persistence, dedupe, supersede, export/import."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from context_passport.memory import (
    Entry, KINDS, MemoryError, MemoryStore, SECTIONS, content_hash, kind_for_basis,
)


def sample_passport():
    return {
        "id": "cp_abc123",
        "sections": {
            "goal": [{"text": "Ship the notes app search feature.",
                      "evidence": ["m0001"], "basis": "user_message"}],
            "decisions": [{"text": "Use SQLite for local storage.",
                           "evidence": ["m0002"], "basis": "transcript_statement"}],
            "completed": [],
            "next_steps": [{"text": "Wire the index rebuild.",
                            "evidence": ["m0003"], "basis": "user_note"}],
            "blockers": [],
            "constraints": [{"text": "Heuristic guess about constraints.",
                             "evidence": ["m0004"], "basis": "heuristic_statement"}],
        },
        "test_runs": [], "evidence": [], "git": None,
        "redactions": {"total": 0, "counts": {}}, "warnings": [],
        "schema_version": "1.1", "created_at": "2026-01-01T00:00:00+00:00", "target": "generic",
        "source": {"name": "t.jsonl", "sha256": "", "format": "codex",
                   "conversation_id": None, "message_count": 4},
    }


class MemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "memory.db"
        self.store = MemoryStore(self.path)

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()

    def test_schema_created_and_versioned(self):
        self.assertEqual(self.store.schema_version, 1)
        self.assertIn("schema_version", json.dumps(self.store.export_json()))

    def test_add_and_reopen_persists(self):
        entry, result = self.store.add("decisions", "Use SQLite for storage",
                                       kind="confirmed_fact", source="manual")
        self.assertEqual(result, "added")
        self.store.close()
        reopened = MemoryStore(self.path)
        found = reopened.entries(section="decisions")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].text, "Use SQLite for storage")
        self.assertEqual(found[0].kind, "confirmed_fact")
        reopened.close()

    def test_exact_duplicate_within_section_is_detected(self):
        self.store.add("decisions", "Use SQLite for storage")
        entry, result = self.store.add("decisions", "  use   SQLITE for storage  ")
        self.assertEqual(result, "duplicate")
        self.assertEqual(len(self.store.entries()), 1)

    def test_same_text_different_sections_is_not_duplicate(self):
        self.store.add("decisions", "Ship on Friday")
        _, result = self.store.add("next_steps", "Ship on Friday")
        self.assertEqual(result, "added")

    def test_supersede_preserves_history(self):
        original, _ = self.store.add("decisions", "Deploy on Fridays")
        replacement, result = self.store.add("decisions", "Deploy on Mondays",
                                             supersede=original.id)
        self.assertEqual(result, "superseded")
        self.assertEqual(replacement.supersedes, original.id)
        statuses = {entry.id: entry.status for entry in self.store.entries(status=None)}
        self.assertEqual(statuses[original.id], "superseded")
        self.assertEqual(statuses[replacement.id], "active")
        active = self.store.entries(section="decisions")
        self.assertEqual([entry.id for entry in active], [replacement.id])

    def test_supersede_requires_existing_same_section(self):
        with self.assertRaises(MemoryError):
            self.store.add("decisions", "x", supersede="mem_missing")
        other, _ = self.store.add("goal", "Other section")
        with self.assertRaises(MemoryError):
            self.store.add("decisions", "y", supersede=other.id)

    def test_search_is_substring_and_escaped(self):
        self.store.add("discoveries", "Path names contain 100%_cache tokens")
        self.assertEqual(len(self.store.search("100%_cache")), 1)
        self.assertEqual(len(self.store.search("cache")), 1)
        self.assertEqual(len(self.store.search("nonexistent")), 0)

    def test_conflicts_is_review_aid_only(self):
        first, _ = self.store.add("decisions", "Store uploads in S3 buckets")
        second, _ = self.store.add("decisions", "Store uploads on local disk")
        related = self.store.conflicts(first)
        self.assertIn(second.id, [entry.id for entry in related])

    def test_outdated_flags_by_age_only(self):
        old, _ = self.store.add("next_steps", "Very old pending item")
        fresh, _ = self.store.add("next_steps", "Brand new pending item")
        # Rewrite timestamps directly to simulate age without sleeping.
        self.store._conn.execute(
            "UPDATE entries SET updated_at = ? WHERE id = ?",
            ("2020-01-01T00:00:00+00:00", old.id))
        self.store._conn.commit()
        stale = self.store.outdated(older_than_days=30)
        self.assertIn(old.id, [entry.id for entry in stale])
        self.assertNotIn(fresh.id, [entry.id for entry in stale])

    def test_export_import_round_trip_with_dedupe(self):
        self.store.add("decisions", "Use SQLite")
        payload = self.store.export_json()
        self.assertEqual(payload["schema_version"], 1)
        other = MemoryStore(Path(self._tmp.name) / "other.db")
        try:
            summary = other.import_json(payload)
            self.assertEqual(summary["imported"], 1)
            again = other.import_json(payload)
            self.assertEqual(again["imported"], 0)
            self.assertEqual(again["duplicates"], 1)
        finally:
            other.close()

    def test_import_rejects_bad_payloads(self):
        with self.assertRaises(MemoryError):
            self.store.import_json({"schema_version": 99, "entries": []})
        with self.assertRaises(MemoryError):
            self.store.import_json({"schema_version": 1, "entries": "nope"})
        summary = self.store.import_json(
            {"schema_version": 1, "entries": [{"text": "ok", "section": "goal"},
                                              {"text": "bad", "section": "not-a-section"}]})
        self.assertEqual(summary["imported"], 1)
        self.assertEqual(summary["skipped"], 1)

    def test_from_passport_maps_basis_to_kind(self):
        summary = self.store.from_passport(sample_passport())
        self.assertEqual(summary["imported"], 4)
        by_kind = {}
        for entry in self.store.entries(status=None):
            by_kind.setdefault(entry.kind, []).append(entry)
        self.assertEqual(len(by_kind["user_intent"]), 1)
        self.assertEqual(len(by_kind["unverified_claim"]), 1)
        self.assertEqual(len(by_kind["confirmed_fact"]), 1)
        self.assertEqual(len(by_kind["suggestion"]), 1)
        goal = by_kind["user_intent"][0]
        self.assertTrue(goal.evidence[0].startswith("cp_abc123:"))

    def test_validation_errors(self):
        self.store.add("goal", "valid entry")
        for kwargs in ({"section": "nope", "text": "x"},
                       {"section": "goal", "text": "   "},
                       {"section": "goal", "text": "x", "kind": "bogus"},
                       {"section": "goal", "text": "x", "confidence": 5}):
            with self.assertRaises(MemoryError):
                self.store.add(**kwargs)
        with self.assertRaises(MemoryError):
            self.store.set_status("mem_missing", "outdated")
        entry_id = self.store.entries()[0].id
        with self.assertRaises(MemoryError):
            self.store.set_status(entry_id, "bogus")

    def test_text_size_limit(self):
        with self.assertRaises(MemoryError):
            self.store.add("goal", "x" * (MemoryStore.MAX_TEXT + 1))

    def test_kind_for_basis_mapping(self):
        self.assertEqual(kind_for_basis("user_note"), "confirmed_fact")
        self.assertEqual(kind_for_basis("user_message"), "user_intent")
        self.assertEqual(kind_for_basis("transcript_statement"), "unverified_claim")
        self.assertEqual(kind_for_basis("heuristic_statement"), "suggestion")
        self.assertEqual(kind_for_basis("unknown"), "unverified_claim")


class MemoryConstantsTests(unittest.TestCase):
    def test_constants_align(self):
        self.assertEqual(len(SECTIONS), 7)
        self.assertEqual(len(KINDS), 4)
        digest = content_hash("Hello World")
        self.assertEqual(digest, content_hash("hello   world"))
        self.assertNotEqual(digest, content_hash("other"))
        entry = Entry(id="mem_x", section="goal", kind="confirmed_fact", status="active",
                      text="t")
        self.assertEqual(entry.evidence, [])


if __name__ == "__main__":
    unittest.main()
