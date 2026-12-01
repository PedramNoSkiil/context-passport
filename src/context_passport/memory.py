"""Persistent, versioned project memory on top of the standard-library sqlite3.

The store keeps every entry's history: superseding an entry never deletes the
old one. Entries carry a kind that separates confirmed user facts, user
intentions, suggestions and unverified claims, plus a status, source passport
reference, evidence ids and timestamps. Duplicate detection is by normalized
content hash within a section; contradictions are surfaced by explicit
supersede links rather than guessed.
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

SCHEMA_VERSION = 1
KINDS = ("confirmed_fact", "user_intent", "suggestion", "unverified_claim")
STATUSES = ("active", "superseded", "outdated")
SECTIONS = ("goal", "decisions", "completed", "next_steps", "blockers",
            "constraints", "discoveries")

_BASIS_KIND = {
    "user_note": "confirmed_fact",
    "user_message": "user_intent",
    "transcript_statement": "unverified_claim",
    "heuristic_statement": "suggestion",
}

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS memory_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entries (
    id TEXT PRIMARY KEY,
    section TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    text TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '[]',
    source TEXT,
    confidence REAL,
    content_hash TEXT NOT NULL,
    supersedes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS entries_section_idx ON entries(section);
CREATE INDEX IF NOT EXISTS entries_status_idx ON entries(status);
CREATE INDEX IF NOT EXISTS entries_hash_idx ON entries(content_hash);
"""


class MemoryError(ValueError):
    """A memory store cannot be opened, migrated or updated safely."""


@dataclass
class Entry:
    id: str
    section: str
    kind: str
    status: str
    text: str
    evidence: list = field(default_factory=list)
    source: str | None = None
    confidence: float | None = None
    supersedes: str | None = None
    created_at: str = ""
    updated_at: str = ""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def content_hash(text: str) -> str:
    import hashlib
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def kind_for_basis(basis: str) -> str:
    return _BASIS_KIND.get(basis, "unverified_claim")


class MemoryStore:
    """A bounded SQLite-backed memory file. The file stays local; nothing here
    performs network access."""

    MAX_ENTRIES = 100000
    MAX_TEXT = 65536

    def __init__(self, path: Path):
        path = Path(path)
        if path.is_dir():
            raise MemoryError("Memory path must be a file, not a directory")
        try:
            self._conn = sqlite3.connect(str(path))
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(_SCHEMA)
        except sqlite3.Error as error:
            raise MemoryError(f"Cannot open memory store: {error.__class__.__name__}") from None
        self._migrate()
        self._conn.commit()

    # -- schema management ---------------------------------------------------
    def _migrate(self) -> None:
        row = self._conn.execute(
            "SELECT value FROM memory_meta WHERE key = 'schema_version'").fetchone()
        current = int(row["value"]) if row else None
        if current is None:
            self._conn.execute(
                "INSERT INTO memory_meta (key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),))
            return
        if current == SCHEMA_VERSION:
            return
        if current > SCHEMA_VERSION:
            raise MemoryError(
                f"Memory store schema v{current} is newer than this tool (v{SCHEMA_VERSION}); "
                "upgrade context-passport first.")
        # Future migrations chain here, one step per version, each wrapped in a
        # transaction by the caller. Version 1 has no predecessors.
        raise MemoryError(f"Unsupported memory schema version {current}")

    @property
    def schema_version(self) -> int:
        row = self._conn.execute(
            "SELECT value FROM memory_meta WHERE key = 'schema_version'").fetchone()
        return int(row["value"]) if row else SCHEMA_VERSION

    # -- write operations ----------------------------------------------------
    def add(self, section: str, text: str, kind: str = "unverified_claim",
            evidence: list | None = None, source: str | None = None,
            confidence: float | None = None, supersede: str | None = None) -> tuple[Entry, str]:
        """Insert one entry. Returns (entry, result) where result is
        "added", "duplicate" or "superseded"."""
        if section not in SECTIONS:
            raise MemoryError(f"Unknown section: {section}; choose one of {', '.join(SECTIONS)}")
        if kind not in KINDS:
            raise MemoryError(f"Unknown kind: {kind}; choose one of {', '.join(KINDS)}")
        if not isinstance(text, str) or not text.strip():
            raise MemoryError("Memory text must be a nonempty string")
        if len(text.encode("utf-8")) > self.MAX_TEXT:
            raise MemoryError("Memory text exceeds the 64 KiB limit")
        if confidence is not None and (not isinstance(confidence, (int, float))
                                       or not 0.0 <= confidence <= 1.0):
            raise MemoryError("confidence must be a number between 0 and 1")
        digest = content_hash(text)
        existing = self._conn.execute(
            "SELECT id, status FROM entries WHERE section = ? AND content_hash = ?",
            (section, digest)).fetchone()
        if existing and existing["status"] == "active" and supersede is None:
            return (self.get(existing["id"]), "duplicate")
        if supersede is not None:
            old = self.get(supersede)
            if old is None:
                raise MemoryError(f"Entry to supersede does not exist: {supersede}")
            if old.section != section:
                raise MemoryError("Superseding entry must belong to the same section")
            self._conn.execute(
                "UPDATE entries SET status = 'superseded', updated_at = ? WHERE id = ?",
                (_now(), supersede))
        count = self._conn.execute("SELECT COUNT(*) AS c FROM entries").fetchone()["c"]
        if count >= self.MAX_ENTRIES:
            raise MemoryError("Memory store reached the 100000 entry limit")
        stamp = _now()
        entry = Entry(
            id="mem_" + uuid4().hex[:16], section=section, kind=kind, status="active",
            text=text.strip(), evidence=[str(item) for item in (evidence or [])],
            source=source, confidence=confidence, supersedes=supersede,
            created_at=stamp, updated_at=stamp,
        )
        self._conn.execute(
            "INSERT INTO entries (id, section, kind, status, text, evidence, source,"
            " confidence, content_hash, supersedes, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (entry.id, entry.section, entry.kind, entry.status, entry.text,
             json.dumps(entry.evidence, ensure_ascii=False), entry.source,
             entry.confidence, digest, entry.supersedes, entry.created_at, entry.updated_at))
        self._conn.commit()
        return (entry, "superseded" if supersede else "added")

    def set_status(self, entry_id: str, status: str) -> Entry:
        if status not in STATUSES:
            raise MemoryError(f"Unknown status: {status}; choose one of {', '.join(STATUSES)}")
        row = self._conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            raise MemoryError(f"Entry not found: {entry_id}")
        self._conn.execute(
            "UPDATE entries SET status = ?, updated_at = ? WHERE id = ?",
            (status, _now(), entry_id))
        self._conn.commit()
        return self.get(entry_id)

    # -- read operations -----------------------------------------------------
    def get(self, entry_id: str) -> Entry | None:
        row = self._conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        return self._entry(row) if row else None

    def entries(self, section: str | None = None, status: str | None = "active",
                limit: int = 200) -> list[Entry]:
        query = "SELECT * FROM entries"
        conditions, params = [], []
        if section:
            conditions.append("section = ?")
            params.append(section)
        if status:
            conditions.append("status = ?")
            params.append(status)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(max(0, min(int(limit), 1000)))
        return [self._entry(row) for row in self._conn.execute(query, params)]

    def search(self, query: str, section: str | None = None, limit: int = 50) -> list[Entry]:
        """Substring search over entry text; no ranking claims, no network."""
        terms = [term for term in re.split(r"\s+", query.strip()) if term]
        if not terms:
            return []
        conditions = [" AND ".join("text LIKE ? ESCAPE '\\'" for _ in terms)]
        params = ["%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                  for term in terms]
        if section:
            conditions.append("section = ?")
            params.append(section)
        sql = ("SELECT * FROM entries WHERE " + " AND ".join(conditions)
               + " ORDER BY updated_at DESC LIMIT ?")
        params.append(max(0, min(int(limit), 200)))
        return [self._entry(row) for row in self._conn.execute(sql, params)]

    def conflicts(self, entry: Entry, limit: int = 20) -> list[Entry]:
        """Same-section active entries sharing a salient keyword with the given text.

        Keyword overlap is only a review aid; it never decides that two entries
        contradict each other. Use ``supersede`` to record an actual resolution.
        """
        words = [w for w in re.findall(r"[a-z0-9][a-z0-9_-]{3,}", normalize_text(entry.text))
                 if w not in {"that", "this", "with", "from", "have", "will", "should"}]
        if not words:
            return []
        conditions, params = [], []
        clauses = []
        for word in words[:8]:
            clauses.append("text LIKE ? ESCAPE '\\'")
            params.append("%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        conditions.append("(" + " OR ".join(clauses) + ")")
        conditions.append("section = ?")
        params.append(entry.section)
        conditions.append("status = 'active'")
        conditions.append("id != ?")
        params.append(entry.id)
        sql = "SELECT * FROM entries WHERE " + " AND ".join(conditions) + " LIMIT ?"
        params.append(max(0, min(int(limit), 100)))
        return [self._entry(row) for row in self._conn.execute(sql, params)]

    def outdated(self, older_than_days: float) -> list[Entry]:
        """Active entries last updated before the given age cutoff (review aid)."""
        if not isinstance(older_than_days, (int, float)) or older_than_days <= 0:
            raise MemoryError("older_than_days must be a positive number")
        from datetime import timedelta
        boundary = datetime.now(timezone.utc) - timedelta(days=older_than_days)
        rows = self._conn.execute(
            "SELECT * FROM entries WHERE status = 'active' ORDER BY updated_at ASC").fetchall()
        selected = []
        for row in rows:
            try:
                updated = datetime.fromisoformat(row["updated_at"])
            except ValueError:
                continue
            if updated < boundary:
                selected.append(self._entry(row))
        return selected

    # -- import / export -----------------------------------------------------
    def export_json(self) -> dict:
        entries = self._conn.execute(
            "SELECT * FROM entries ORDER BY created_at ASC").fetchall()
        return {
            "schema_version": SCHEMA_VERSION,
            "exported_at": _now(),
            "entries": [self._entry(row).__dict__ for row in entries],
        }

    def import_json(self, payload: dict, merge: bool = True) -> dict:
        """Import exported memory. Returns a summary; never executes content."""
        if not isinstance(payload, dict):
            raise MemoryError("Memory payload must be a JSON object")
        if payload.get("schema_version") != SCHEMA_VERSION:
            raise MemoryError(
                f"Unsupported memory payload schema_version: {payload.get('schema_version')!r}")
        rows = payload.get("entries")
        if not isinstance(rows, list):
            raise MemoryError("Memory payload entries must be a list")
        imported, duplicates, skipped = 0, 0, 0
        for row in rows:
            if not isinstance(row, dict):
                skipped += 1
                continue
            try:
                text = row["text"]
                section = row["section"]
                kind = row.get("kind", "unverified_claim")
                if section not in SECTIONS or kind not in KINDS or not isinstance(text, str):
                    skipped += 1
                    continue
                entry, result = self.add(section, text, kind=kind,
                                         evidence=row.get("evidence") or [],
                                         source=row.get("source"),
                                         confidence=row.get("confidence"))
                if result == "duplicate":
                    duplicates += 1
                else:
                    imported += 1
                    # Preserve the original timestamps and status when merging.
                    status = row.get("status")
                    if status in STATUSES and status != entry.status:
                        self._conn.execute(
                            "UPDATE entries SET status = ?, created_at = ?, updated_at = ?"
                            " WHERE id = ?",
                            (status,
                             str(row.get("created_at")) if isinstance(row.get("created_at"), str) else entry.created_at,
                             str(row.get("updated_at")) if isinstance(row.get("updated_at"), str) else entry.updated_at,
                             entry.id))
                        self._conn.commit()
            except (KeyError, TypeError, MemoryError):
                skipped += 1
                continue
        if not merge:
            raise MemoryError("merge=False import would replace existing entries; "
                              "non-destructive merge is the only supported mode")
        return {"imported": imported, "duplicates": duplicates, "skipped": skipped}

    def from_passport(self, passport: dict, source_name: str | None = None) -> dict:
        """Ingest a validated passport's sections into memory with kind mapping.

        user_note -> confirmed_fact, user_message -> user_intent,
        transcript_statement -> unverified_claim, heuristic_statement -> suggestion.
        Evidence references are prefixed with the passport id so they stay
        traceable to their origin.
        """
        if not isinstance(passport, dict) or "sections" not in passport:
            raise MemoryError("Passport data must be a JSON object with sections")
        passport_id = passport.get("id") if isinstance(passport.get("id"), str) else "unknown"
        label = source_name or passport_id
        imported, duplicates = 0, 0
        for section, items in passport["sections"].items():
            if section not in SECTIONS or not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                    continue
                basis = item.get("basis", "transcript_statement")
                refs = [f"{passport_id}:{ref}" for ref in item.get("evidence", [])
                        if isinstance(ref, str)]
                entry, result = self.add(
                    section, item["text"], kind=kind_for_basis(basis),
                    evidence=refs, source=label)
                if result == "duplicate":
                    duplicates += 1
                else:
                    imported += 1
        return {"imported": imported, "duplicates": duplicates, "source": label}

    def counts(self) -> dict:
        rows = self._conn.execute(
            "SELECT status, COUNT(*) AS c FROM entries GROUP BY status").fetchall()
        return {row["status"]: row["c"] for row in rows}

    def close(self) -> None:
        self._conn.close()

    def _entry(self, row: sqlite3.Row) -> Entry:
        try:
            evidence = json.loads(row["evidence"])
        except (ValueError, TypeError):
            evidence = []
        return Entry(
            id=row["id"], section=row["section"], kind=row["kind"], status=row["status"],
            text=row["text"], evidence=evidence if isinstance(evidence, list) else [],
            source=row["source"], confidence=row["confidence"],
            supersedes=row["supersedes"], created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
