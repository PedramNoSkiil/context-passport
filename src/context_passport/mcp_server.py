"""Optional MCP (Model Context Protocol) server over stdio.

Exposes carefully scoped, read-mostly tools so an MCP client can inspect a
passport and a project memory file. Core context-passport functionality never
imports this module; the server is started explicitly with
``context-passport mcp --passport PATH [--memory PATH]``.

Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout, following the
standard MCP stdio conventions (initialize, tools/list, tools/call, ping).
Implementation notes, stated honestly:
- This server is exercised by in-process JSON-RPC round-trip tests in this
  repository; it has not been verified against every MCP client implementation.
- Tool arguments are plain strings; paths are bounded reads through the same
  safe loaders the CLI uses. Nothing returned to the client is ever executed.
- Memory updates require an explicit memory path and stay local.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

from .redact import redact_value

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "context-passport"
SERVER_VERSION = "0.2.0"

MAX_LINE_BYTES = 1024 * 1024


class MCPServer:
    def __init__(self, passport_path: str | None, memory_path: str | None = None,
                 stdin=None, stdout=None):
        self.passport_path = passport_path
        self.memory_path = memory_path
        self.stdin = stdin or sys.stdin
        self.stdout = stdout or sys.stdout

    # -- tool implementations ------------------------------------------------
    def _load_passport(self):
        if not self.passport_path:
            raise ValueError("No passport configured; start the server with --passport")
        from .storage import load_json
        return load_json(Path(self.passport_path))

    def _valid_passport(self):
        from .core import validate_passport
        data = self._load_passport()
        errors = validate_passport(data)
        if errors:
            raise ValueError("Invalid passport: " + "; ".join(errors[:4]))
        return data

    def _store(self):
        if not self.memory_path:
            raise ValueError("No memory store configured; start the server with --memory")
        from .memory import MemoryStore
        return MemoryStore(Path(self.memory_path))

    def _tool_overview(self, _arguments) -> dict:
        data = self._valid_passport()
        counts = {name: len(data["sections"].get(name, [])) for name in data["sections"]}
        return {
            "title": data["title"], "schema_version": data["schema_version"],
            "target": data["target"], "created_at": data["created_at"],
            "sections": counts,
            "test_runs": len(data.get("test_runs", [])),
            "warnings": data.get("warnings", []),
        }

    def _tool_get_next_steps(self, _arguments) -> dict:
        data = self._valid_passport()
        return {"next_steps": data["sections"].get("next_steps", []),
                "blockers": data["sections"].get("blockers", [])}

    def _tool_get_decisions(self, arguments) -> dict:
        data = self._valid_passport()
        decisions = data["sections"].get("decisions", [])
        query = arguments.get("query")
        if isinstance(query, str) and query.strip():
            terms = [term.casefold() for term in query.split() if term]
            decisions = [item for item in decisions
                         if any(term in item.get("text", "").casefold() for term in terms)]
        return {"decisions": decisions}

    def _tool_search_memory(self, arguments) -> dict:
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a nonempty string")
        store = self._store()
        try:
            found = store.search(query)
        finally:
            store.close()
        return {"results": [entry.__dict__ for entry in found]}

    def _tool_get_warnings(self, _arguments) -> dict:
        data = self._valid_passport()
        git = data.get("git") or {}
        return {"warnings": data.get("warnings", []),
                "excluded_paths": git.get("excluded_paths", []),
                "redactions": data.get("redactions", {})}

    def _tool_add_memory(self, arguments) -> dict:
        from .memory import SECTIONS, KINDS
        section, text = arguments.get("section"), arguments.get("text")
        kind = arguments.get("kind", "unverified_claim")
        if section not in SECTIONS:
            raise ValueError(f"section must be one of {', '.join(SECTIONS)}")
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text must be a nonempty string")
        store = self._store()
        try:
            entry, result = store.add(section, text, kind=kind,
                                      source=arguments.get("source") or "mcp")
            return {"result": result, "id": entry.id}
        finally:
            store.close()

    # -- protocol -------------------------------------------------------------
    def tools(self) -> list[dict]:
        return [
            {"name": "passport_overview", "description":
             "Validated overview of the configured passport: title, section counts, warnings.",
             "inputSchema": {"type": "object", "properties": {}}},
            {"name": "get_next_steps", "description":
             "Pending next steps and blockers from the configured passport.",
             "inputSchema": {"type": "object", "properties": {}}},
            {"name": "get_decisions", "description":
             "Recorded decisions, optionally filtered by a keyword query.",
             "inputSchema": {"type": "object", "properties": {
                 "query": {"type": "string", "description": "Keyword filter"}}}},
            {"name": "get_warnings", "description":
             "Review warnings, excluded sensitive paths and redaction counts.",
             "inputSchema": {"type": "object", "properties": {}}},
            {"name": "search_memory", "description":
             "Substring search in the configured project memory store.",
             "inputSchema": {"type": "object", "properties": {
                 "query": {"type": "string"}}, "required": ["query"]}},
            {"name": "add_memory", "description":
             "Add one entry to the project memory store (labelled, status active).",
             "inputSchema": {"type": "object", "properties": {
                 "section": {"type": "string", "enum": ["goal", "decisions", "completed",
                            "next_steps", "blockers", "constraints", "discoveries"]},
                 "text": {"type": "string"},
                 "kind": {"type": "string", "enum": ["confirmed_fact", "user_intent",
                          "suggestion", "unverified_claim"]}},
                 "required": ["section", "text"]}},
        ]

    def _dispatch_tool(self, name: str, arguments: dict) -> dict:
        handlers = {
            "passport_overview": self._tool_overview,
            "get_next_steps": self._tool_get_next_steps,
            "get_decisions": self._tool_get_decisions,
            "get_warnings": self._tool_get_warnings,
            "search_memory": self._tool_search_memory,
            "add_memory": self._tool_add_memory,
        }
        if name not in handlers:
            raise ValueError(f"Unknown tool: {name}")
        if arguments is not None and not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be an object")
        return handlers[name](arguments or {})

    def handle(self, request: dict) -> dict | None:
        """Handle one decoded JSON-RPC request; returns the response object."""
        if not isinstance(request, dict):
            return self._error(None, -32600, "Request must be an object")
        method = request.get("method")
        request_id = request.get("id")
        is_notification = "id" not in request
        try:
            if method == "initialize":
                return self._result(request_id, {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                })
            if method == "ping":
                return self._result(request_id, {})
            if method == "notifications/initialized":
                return None  # notification: no response
            if method == "tools/list":
                return self._result(request_id, {"tools": self.tools()})
            if method == "tools/call":
                params = request.get("params") or {}
                name = params.get("name")
                if not isinstance(name, str):
                    raise ValueError("params.name must be a string")
                payload = self._dispatch_tool(name, params.get("arguments") or {})
                # Redact before leaving the process: defense in depth for any
                # credential-shaped text that survived earlier passes.
                safe, _ = redact_value(payload)
                return self._result(request_id, {"content": [
                    {"type": "text", "text": json.dumps(safe, ensure_ascii=False, indent=2)},
                ], "isError": False})
            raise ValueError(f"Method not found: {method}")
        except ValueError as error:
            if is_notification:
                return None
            return self._error(request_id, -32602, str(error)[:500])
        except (OSError, RuntimeError) as error:
            if is_notification:
                return None
            return self._error(request_id, -32603, f"Internal error: {error.__class__.__name__}")

    @staticmethod
    def _result(request_id, result) -> dict:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id, code, message) -> dict:
        return {"jsonrpc": "2.0", "id": request_id,
                "error": {"code": code, "message": message}}

    def serve_forever(self) -> int:
        """Read line-delimited requests until EOF; write line-delimited replies."""
        while True:
            line = self.stdin.readline()
            if not line:
                return 0
            if len(line) > MAX_LINE_BYTES:
                response = self._error(None, -32700, "Request exceeds the 1 MiB line limit")
            else:
                try:
                    request = json.loads(line)
                except ValueError:
                    response = self._error(None, -32700, "Invalid JSON")
                else:
                    response = self.handle(request)
            if response is not None:
                self.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                self.stdout.flush()


def run_server(passport_path: str | None, memory_path: str | None = None) -> int:
    server = MCPServer(passport_path, memory_path)
    return server.serve_forever()
