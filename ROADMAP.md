# Roadmap

Statuses are honest: "done" means implemented and covered by automated tests in
this repository; "planned" means not implemented. Nothing on this list is
claimed as working before it actually ships.

## Done (0.2.0)

- Schema 1.1: optional `constraints` / `discoveries` sections, `heuristic_statement` basis.
- Conservative unstructured-sentence extraction with evidence preservation.
- Persistent local memory store (SQLite, versioned, duplicate/supersede/status handling).
- Handoff profiles (full / compact / developer / security / task).
- Optional stdio MCP server with six read-mostly tools.
- `security-check` command and advisory prompt-injection review candidates.
- Optional provider-independent semantic interface (no bundled providers, no network).

## Planned (not implemented — do not rely on these)

- Fuzzy near-duplicate detection in memory (currently exact-match after normalization).
- Ranked/semantic memory search (currently substring search).
- Gemini CLI session-log import (the Gemini *target* exists; no import format is
  implemented because no stable, documented export format is available to test against).
- Verified-against-clients MCP testing beyond in-process JSON-RPC round trips.
- Incremental memory ingestion from multiple passports with lineage tracking.
- Optional, explicitly opt-in semantic providers shipped as separate packages.

## Non-goals

- Network access by default, telemetry, accounts, or hosted storage.
- Executing any content found in transcripts or repositories.
- Automatic syncing between AI tools without an explicit user-selected file.
