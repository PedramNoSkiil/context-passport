# feat: production-hardened context management (v0.2.0)

## What this PR does

Upgrades Context Passport from the early v0.1 implementation to a
production-grade, local-first AI context management tool. Everything runs on
the Python standard library; nothing contacts a network service by default.

## Changes

- **Persistent SQLite memory** (`memory.py` + `memory` CLI): versioned schema
  (v1) with migration mechanism, duplicate detection on ingest, entry status
  model (`confirmed_fact` / `user_intent` / `suggestion` / `unverified_claim`),
  staleness review aid (`memory outdated --older-than N`), JSON import/export
  with non-destructive merge.
- **Five handoff profiles** (`render.py` + `docs/PROFILES.md`): `full`,
  `compact`, `developer`, `security`, `task` — same validated passport,
  evidence references kept in every profile.
- **Security hardening** (`security.py`): credential-shaped secret detection,
  injection-candidate scanning (`security-check`), HTML sanitization for the
  fully offline `review.html`, path traversal guards, resource limits;
  imported data is untrusted and never executed.
- **Optional MCP server** (`mcp_server.py`, extra `mcp`): stdio transport,
  read-mostly tools; the core never depends on MCP.
- **Optional semantic providers** (`semantic.py`): strictly opt-in at the
  call site, no environment key access, zero external calls by default,
  graceful degradation.
- **AI adapter targets**: `generic`, `claude`, `codex`, `chatgpt`, `gemini`;
  transcript formats `claude`, `claude-code`, `codex`, `chatgpt`, `text` with
  auto-detection.
- **CLI**: new `memory`, `security-check`, `mcp` commands; `--profile`,
  `--target`, `--dry-run`, `--no-diff`, `--no-heuristics`, `--conversation`
  options. v0.1 commands and files (`HANDOFF.md`, `passport.json`,
  `review.html`) stay compatible.
- **Docs**: README rewrite, new `docs/CLI.md` (full flag reference),
  `docs/MEMORY.md`, `docs/PROFILES.md`, `docs/MCP.md`, updated
  `ARCHITECTURE.md` / `SCHEMA_CONTRACT.md` / `PRIVACY.md`, `CHANGELOG.md`,
  `ROADMAP.md`.

## Verification (executed locally, 2026-12-01)

- `python -m pytest tests/ -q` → **175 passed, 112 subtests passed**
- `python -m unittest discover -s tests` → **175 tests — OK**
- `python -m ruff check src tests` → **All checks passed**
- `python -m build .` → sdist + wheel built successfully
- `context-passport demo` → `inspect` → all 5 profiles render with evidence refs
- `review.html` → 0 external URLs (fully offline)
- memory round-trip: init (schema v1) → ingest 7 entries → export →
  re-import (7 duplicates skipped, non-destructive) → outdated → list
- CI workflow added: Linux (py3.10/3.12/3.14), Windows, macOS; lint + build

## Backward compatibility

Existing v0.1 `HANDOFF.md`, `passport.json` and `review.html` workflows keep
working; passports load through the versioned schema mechanism
(`docs/SCHEMA_CONTRACT.md`).

## Limitations

- Secret detection is best-effort; outputs must be reviewed before sharing.
- No concrete semantic/embedding provider is bundled (opt-in plumbing only).
- MCP server is import- and security-tested; not yet driven from a real MCP
  client.
