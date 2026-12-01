# Persistent project memory

Version 0.2 adds an optional, local memory store so context survives across
sessions. It uses Python's standard-library `sqlite3` — no daemons, no network,
no external dependencies. Nothing in the store is ever executed.

## Quick start

```bash
# one-time
context-passport memory init --db ./project-memory.db

# ingest an existing handoff (sections become memory entries)
context-passport memory from-passport --db ./project-memory.db ./search-passport

# add one entry yourself
context-passport memory add --db ./project-memory.db \
  --section decisions --kind confirmed_fact \
  --text "We ship from the release branch, never from main."

# find things later
context-passport memory search --db ./project-memory.db "release branch"
context-passport memory list --db ./project-memory.db --section decisions

# age review: entries untouched for more than 30 days
context-passport memory outdated --db ./project-memory.db --older-than 30

# a decision changed: supersede keeps the full history
context-passport memory add --db ./project-memory.db --section decisions \
  --kind confirmed_fact --text "We deploy on Mondays now." \
  --supersede mem_0123456789abcdef

# move a single entry out of the active set (never deletes it)
context-passport memory update --db ./project-memory.db \
  --id mem_0123456789abcdef --status outdated

# portable JSON export / non-destructive import
context-passport memory export --db ./project-memory.db --out ./memory-backup.json
context-passport memory import --db ./new-project.db ./memory-backup.json
```

## Trust model

Every entry carries a **kind** that states who is vouching for it:

| kind | meaning | set automatically from |
|---|---|---|
| `confirmed_fact` | the user wrote or confirmed it explicitly | passport items with basis `user_note` |
| `user_intent` | the user said it in conversation | basis `user_message` |
| `unverified_claim` | a transcript statement nobody verified | basis `transcript_statement` |
| `suggestion` | heuristic or provider output | basis `heuristic_statement` |

Entries also carry a **status** (`active`, `superseded`, `outdated`), source
passport id, evidence references, timestamps and (optionally) a confidence
value. Superseding never deletes history: the old entry stays with status
`superseded` and the new one links back via `supersedes`.

## Duplication, conflicts and staleness

- **Duplicates**: exact-duplicate detection normalizes whitespace and case per
  section (`Use SQLite` and `use   SQLITE` in the same section are the same
  entry). Near-duplicates in different wording are *not* detected — add them
  consciously or supersede the old one.
- **Conflicts**: `MemoryStore.conflicts()` only surfaces same-section entries
  that share keywords. Keyword overlap is a review aid; the tool never decides
  that two entries contradict each other.
- **Outdated**: `memory outdated` lists active entries by age. Statuses change
  only when you change them.

## Schema and migrations

The store records its schema version in a `memory_meta` table (currently
version 1). Opening a newer file with an older tool fails loudly instead of
guessing; future migrations will be explicit, versioned steps.

## Honest limitations

- Search is substring-based; there is no ranking and no embeddings.
- Duplicate detection is exact after normalization.
- The store is a single local SQLite file; treat it like any other private
  project file.
