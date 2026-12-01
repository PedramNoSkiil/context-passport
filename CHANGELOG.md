# Changelog

## 0.2.0

- Schema 1.1 (versioned): two optional sections, `constraints` and `discoveries`; a new
  `heuristic_statement` basis; extended handoff targets (`chatgpt`, `gemini`). Schema 1.0
  passports remain fully valid and readable.
- Unstructured-extraction heuristics: conservative sentence-pattern matching for decisions,
  completed work, pending work, bugs/blockers, constraints and discoveries. Every heuristic
  item keeps its source evidence id, is capped per section, is deduplicated against literal
  marker statements, and is labelled so it can never be mistaken for an explicit statement.
  Disable with `create --no-heuristics`.
- Persistent project memory (new `memory` command family): local SQLite store (stdlib only),
  versioned schema, duplicate detection, supersede-with-history, status tracking
  (active/superseded/outdated), age review aid, passport ingestion with basis→kind mapping,
  JSON export and non-destructive import.
- Handoff profiles: `prompt --profile full|compact|developer|security|task`.
- Optional MCP server (`context-passport mcp`): six read-mostly tools over stdio JSON-RPC.
  Core functionality does not depend on MCP; the server is exercised by in-process tests.
- `security-check` command: best-effort credential-shape scan and advisory prompt-injection
  review candidates for a transcript or passport. Read-only, advisory, no guarantees.
- Advisory prompt-injection review candidates are recorded in passports at build time.
- Optional provider-independent semantic interface (`semantic` module): no network access,
  no bundled providers, explicit opt-in, provider output treated as untrusted suggestions.
  Experimental by design.
- `create --dry-run`: build, validate and report without writing files.
- Examples regenerated with the 0.2.0 pipeline.

## 0.1.0

First public release.

- Explicit local transcript import for Claude, Claude Code, Codex, ChatGPT and role-labelled text.
- Deterministic extraction of handoff sections with source references and user notes.
- Recorded test-run evidence separated from assistant claims.
- Optional read-only Git status/diff capture with credential-path exclusions.
- Best-effort credential redaction before export.
- JSON bundle, Markdown handoff and an offline HTML review page.
- File-based target prompts for Claude, Codex or another assistant.
- Synthetic demo and English, Simplified Chinese, and Russian documentation.
