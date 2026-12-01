# Optional MCP server

Version 0.2 ships an optional Model Context Protocol server that exposes
carefully scoped tools over stdio. **Core context-passport functionality does
not depend on MCP**; the server is a separate module started explicitly.

## Start it

```bash
context-passport mcp --passport ./search-passport --memory ./project-memory.db
```

Both flags are optional; tools that need the missing store return clear errors.

## Tools

| tool | reads | notes |
|---|---|---|
| `passport_overview` | passport | validated summary: title, section counts, warnings |
| `get_next_steps` | passport | pending next steps and blockers |
| `get_decisions` | passport | decisions, optional keyword filter |
| `get_warnings` | passport | review warnings, excluded sensitive paths, redaction counts |
| `search_memory` | memory | substring search over entry text |
| `add_memory` | memory | appends one labelled entry (`kind` defaults to `unverified_claim`) |

Tool output passes through the same redaction engine as exports before it
leaves the process.

## Protocol notes

- Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout, standard MCP
  methods (`initialize`, `tools/list`, `tools/call`, `ping`,
  `notifications/initialized`), protocol version `2024-11-05`.
- Honesty: the server is verified by in-process JSON-RPC round-trip tests in
  this repository. It has not been validated against every MCP client
  implementation; if your client fails to connect, open an issue with the
  client name and version.
- Security posture: tool arguments are plain strings and paths are read through
  the same bounded loaders the CLI uses. Nothing returned to the client is ever
  executed, and nothing in a tool call can trigger command execution.
