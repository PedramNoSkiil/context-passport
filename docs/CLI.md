# CLI reference

`context-passport` (or the shorter alias `passport`) runs entirely locally.
No command contacts a network service. Every command that reads an export
treats its contents as untrusted data: text is extracted, never executed.

Global options:

| flag | meaning |
|---|---|
| `--version` | Print the installed version and exit |

## `context-passport create`

Build a passport from an explicitly selected transcript export.

| flag | meaning |
|---|---|
| `--from SOURCE` | Transcript export file (JSON, JSONL, or plain text) |
| `--format {auto,claude,claude-code,codex,chatgpt,text}` | Transcript structure; `auto` detects it |
| `--conversation CONVERSATION` | Select one conversation inside a multi-chat export |
| `--repo REPO` | Explicit Git worktree path (default: current repository) |
| `--no-diff` | Record changed paths but omit diff text |
| `--no-heuristics` | Disable unstructured-sentence extraction; keep `Goal:`/`Decision:`/`Done:`/`Next:` markers only |
| `--title TITLE` | Display title for the handoff |
| `--target {generic,claude,codex,chatgpt,gemini}` | Wording of the generated handoff preamble |
| `--out OUT` | Private output directory for `passport.json`, `HANDOFF.md`, `review.html` |
| `--dry-run` | Build, validate and report without writing any files |

Every statement in the resulting passport carries a source locator pointing
back to the conversation it came from; nothing is invented.

## `context-passport inspect`

Validate and summarize a passport.

| argument / flag | meaning |
|---|---|
| `path` | `passport.json` file or output directory |
| `--json` | Emit the sanitized JSON bundle |

## `context-passport prompt`

Print a validated handoff for the next assistant.

| argument / flag | meaning |
|---|---|
| `path` | `passport.json` file or output directory |
| `--target {generic,claude,codex,chatgpt,gemini}` | Preamble wording |
| `--profile {full,compact,developer,security,task}` | Verbosity profile (see [PROFILES.md](PROFILES.md)) |

## `context-passport conversations`

List available chats inside an export without printing their contents.

| argument | meaning |
|---|---|
| `path` | Export JSON file |

## `context-passport demo`

Create a passport from a bundled, explicitly synthetic session. Useful for
trying the workflow without exposing a real conversation.

| flag | meaning |
|---|---|
| `--out OUT` | Output directory (default: `passport-output/`) |
| `--target {generic,claude,codex,chatgpt,gemini}` | Preamble wording |
| `--force` | Overwrite an existing output directory |

## `context-passport security-check`

Scan a transcript or passport for credential-shaped content and injection
candidates. Best-effort detection, not a guarantee.

| argument / flag | meaning |
|---|---|
| `path` | Transcript export or `passport.json` / directory |
| `--json` | Emit the report as JSON |

## `context-passport memory`

Manage the persistent project memory store (SQLite, stdlib only).

| subcommand | meaning |
|---|---|
| `memory init --db DB` | Create or open a memory store |
| `memory add --db DB` | Add one entry to memory |
| `memory from-passport --db DB PATH` | Ingest a passport's sections into memory (duplicates skipped) |
| `memory list --db DB` | List memory entries |
| `memory search --db DB QUERY` | Search memory entry text |
| `memory update --db DB` | Change one entry's status |
| `memory outdated --db DB --older-than DAYS` | List active entries older than N days (review aid) |
| `memory export --db DB --out OUT` | Export all memory entries as JSON |
| `memory import --db DB PATH` | Import entries from an export (non-destructive merge) |

See [MEMORY.md](MEMORY.md) for the schema, dedup/contradiction handling and
staleness model.

## `context-passport mcp`

Run the optional MCP server over stdio with read-mostly tools. Requires the
optional `mcp` extra (`pip install 'context-passport[mcp]'`); the core CLI
never depends on it. See [MCP.md](MCP.md).

## Backward compatibility

`HANDOFF.md`, `passport.json` and `review.html` keep the same roles as in
v0.1: same filenames, same validation entry point, same offline review
page. Existing v0.1 passports load with the versioned schema mechanism
described in [SCHEMA_CONTRACT.md](SCHEMA_CONTRACT.md).
