"""Context Passport command-line interface."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
from importlib.resources import files
import json
from pathlib import Path
import sys

from . import __version__


def _parser():
    parser = argparse.ArgumentParser(
        prog="context-passport",
        description="Carry your work between AI tools. Local, reviewable, source-backed handoffs.",
    )
    parser.add_argument("--version", action="version", version=f"Context Passport {__version__}")
    commands = parser.add_subparsers(dest="command")
    create = commands.add_parser("create", help="Create a handoff from an explicitly selected transcript")
    create.add_argument("--from", dest="source", required=True, help="Export JSON, JSONL, or text file")
    create.add_argument("--format", default="auto", choices=("auto", "claude", "claude-code", "codex", "chatgpt", "text"))
    create.add_argument("--conversation", help="Exact conversation id or title for multi-chat exports")
    create.add_argument("--repo", help="Explicit Git worktree path; omitted by default")
    create.add_argument("--no-diff", action="store_true", help="Record changed paths but omit diff text")
    create.add_argument("--no-heuristics", action="store_true",
                        help="Disable unstructured-sentence extraction; keep marker-only statements")
    create.add_argument("--title", help="Display title for the handoff")
    create.add_argument("--target", choices=("generic", "claude", "codex", "chatgpt", "gemini"), default="generic")
    create.add_argument("--out", required=True, help="Private output directory")
    create.add_argument("--dry-run", action="store_true",
                        help="Build, validate and report without writing any files")
    create.add_argument("--goal", action="append", default=[])
    create.add_argument("--decision", action="append", default=[])
    create.add_argument("--done", action="append", default=[])
    create.add_argument("--next", dest="next_step", action="append", default=[])
    create.add_argument("--blocker", action="append", default=[])
    create.add_argument("--force", action="store_true", help="Replace the three managed outputs only")
    inspect = commands.add_parser("inspect", help="Validate and summarize a passport")
    inspect.add_argument("path", help="passport.json file or output directory")
    inspect.add_argument("--json", action="store_true", help="Emit the sanitized JSON bundle")
    prompt = commands.add_parser("prompt", help="Print a validated handoff for the next assistant")
    prompt.add_argument("path", help="passport.json file or output directory")
    prompt.add_argument("--target", choices=("generic", "claude", "codex", "chatgpt", "gemini"))
    prompt.add_argument("--profile", choices=("full", "compact", "developer", "security", "task"),
                        default="full", help="Handoff verbosity profile (default: full)")
    conversations = commands.add_parser("conversations", help="List available chats without their contents")
    conversations.add_argument("path", help="Export JSON file")
    demo = commands.add_parser("demo", help="Create a passport from a bundled, explicitly synthetic session")
    demo.add_argument("--out", required=True)
    demo.add_argument("--target", choices=("generic", "claude", "codex", "chatgpt", "gemini"), default="codex")
    demo.add_argument("--force", action="store_true")

    security = commands.add_parser("security-check", help="Scan a transcript or passport for credential-shaped content and injection candidates")
    security.add_argument("path", help="Transcript export or passport.json / directory")
    security.add_argument("--json", action="store_true", help="Emit the report as JSON")

    memory = commands.add_parser("memory", help="Manage the persistent project memory store")
    memory_sub = memory.add_subparsers(dest="memory_command", required=True)
    memory_init = memory_sub.add_parser("init", help="Create or open a memory store")
    memory_init.add_argument("--db", required=True, help="SQLite memory file path")
    memory_add = memory_sub.add_parser("add", help="Add one entry to memory")
    memory_add.add_argument("--db", required=True)
    memory_add.add_argument("--section", required=True,
                            choices=("goal", "decisions", "completed", "next_steps", "blockers",
                                     "constraints", "discoveries"))
    memory_add.add_argument("--text", required=True)
    memory_add.add_argument("--kind", default="confirmed_fact",
                            choices=("confirmed_fact", "user_intent", "suggestion", "unverified_claim"))
    memory_add.add_argument("--supersede", help="ID of the entry this one replaces (keeps history)")
    memory_from = memory_sub.add_parser("from-passport", help="Ingest a passport's sections into memory")
    memory_from.add_argument("--db", required=True)
    memory_from.add_argument("path", help="passport.json file or output directory")
    memory_list = memory_sub.add_parser("list", help="List memory entries")
    memory_list.add_argument("--db", required=True)
    memory_list.add_argument("--section", choices=("goal", "decisions", "completed", "next_steps",
                                                   "blockers", "constraints", "discoveries"))
    memory_list.add_argument("--status", choices=("active", "superseded", "outdated", "all"),
                             default="active")
    memory_search = memory_sub.add_parser("search", help="Search memory entry text")
    memory_search.add_argument("--db", required=True)
    memory_search.add_argument("query")
    memory_update = memory_sub.add_parser("update", help="Change one entry's status")
    memory_update.add_argument("--db", required=True)
    memory_update.add_argument("--id", required=True, help="Entry id (mem_...)")
    memory_update.add_argument("--status", required=True, choices=("active", "superseded", "outdated"))
    memory_outdated = memory_sub.add_parser("outdated", help="List active entries older than N days (review aid)")
    memory_outdated.add_argument("--db", required=True)
    memory_outdated.add_argument("--older-than", type=float, default=30.0, help="Age threshold in days")
    memory_export = memory_sub.add_parser("export", help="Export all memory entries as JSON")
    memory_export.add_argument("--db", required=True)
    memory_export.add_argument("--out", required=True, help="Destination JSON file")
    memory_import = memory_sub.add_parser("import", help="Import memory entries from an export (non-destructive merge)")
    memory_import.add_argument("--db", required=True)
    memory_import.add_argument("path", help="Exported memory JSON file")

    mcp = commands.add_parser("mcp", help="Run the optional MCP server over stdio (read-mostly tools)")
    mcp.add_argument("--passport", help="passport.json file served to MCP clients")
    mcp.add_argument("--memory", help="SQLite memory file exposed to MCP clients")
    return parser


def _sanitized(data):
    from .redact import redact_value

    # Redaction counts are validated metadata, not credential-bearing content.
    # A category named "secret" must not cause its integer count to be scrubbed.
    previous = data.get("redactions", {}).get("counts", {}) if isinstance(data, dict) else {}
    content = {key: value for key, value in data.items() if key != "redactions"} if isinstance(data, dict) else data
    clean, counts = redact_value(content)
    if isinstance(clean, dict) and isinstance(data, dict) and "redactions" in data:
        merged = Counter(previous)
        merged.update(counts)
        clean["redactions"] = {"counts": dict(merged), "total": sum(merged.values())}
    return clean


def _valid_bundle(path):
    from .core import validate_passport
    from .storage import load_json

    raw = load_json(path)
    errors = validate_passport(raw)
    if errors:
        raise ValueError("Invalid passport: " + "; ".join(errors[:4]))
    return _sanitized(raw)


def _create(args, source=None, synthetic=False):
    from .core import build_passport, validate_passport
    from .git_capture import capture_git
    from .render import render_html, render_markdown
    from .storage import write_files
    from .transcripts import load_transcript

    path = Path(source or args.source).expanduser()
    transcript = load_transcript(path, format=getattr(args, "format", "auto"), conversation=getattr(args, "conversation", None))
    git = capture_git(Path(args.repo).expanduser(), include_diff=not args.no_diff) if getattr(args, "repo", None) else None
    notes = {key: getattr(args, flag, []) for key, flag in (
        ("goal", "goal"), ("decisions", "decision"), ("completed", "done"),
        ("next_steps", "next_step"), ("blockers", "blocker"),
    )}
    # The parser already bounded the input; read at most that same limit for provenance.
    with path.open("rb") as stream:
        raw = stream.read(25 * 1024 * 1024 + 1)
    if len(raw) > 25 * 1024 * 1024:
        raise ValueError("Transcript exceeds the 25 MiB input limit")
    data = build_passport(
        transcript, title=getattr(args, "title", None) or ("Notes app · synthetic demo" if synthetic else None),
        target=args.target, git=git, notes=notes, source_name=path.name,
        source_sha256=hashlib.sha256(raw).hexdigest(),
        heuristics=not getattr(args, "no_heuristics", False),
    )
    if synthetic:
        data["warnings"].insert(0, "SYNTHETIC DEMO: conversation and historical test output are fictional examples.")
    # Advisory prompt-injection review candidates from untrusted transcript text.
    from .security import scan_injection

    injection_hits = []
    for message in data["evidence"]:
        findings = scan_injection(message.get("text", ""))
        if findings:
            injection_hits.append((message["id"], findings))
    if injection_hits:
        data["warnings"].append(
            f"Prompt-injection review candidates found in {len(injection_hits)} evidence record(s); "
            "quoted instructions remain inert data and are never executed."
        )
        data["injection_candidates"] = [
            {"evidence": record_id, "findings": findings} for record_id, findings in injection_hits
        ]
    data = _sanitized(data)
    # Injection candidates carry only rule names, line numbers and excerpts.
    if "injection_candidates" in data:
        data["injection_candidates"] = _sanitized({"items": data["injection_candidates"]})["items"]
    errors = validate_passport(data)
    if errors:
        raise ValueError("Cannot export invalid passport: " + "; ".join(errors[:4]))
    payload = {
        "passport.json": json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        "HANDOFF.md": render_markdown(data),
        "review.html": render_html(data),
    }
    if getattr(args, "dry_run", False):
        print(f"Dry run for '{data['title']}': valid, no files written.")
        print(f"  {len(data['evidence'])} evidence records · {len(data['test_runs'])} recorded test runs "
              f"· {data['redactions']['total']} redactions · {len(data.get('injection_candidates', []))} injection candidates")
        for name in ("goal", "decisions", "completed", "next_steps", "blockers", "constraints", "discoveries"):
            count = len(data["sections"].get(name, []))
            if count:
                print(f"  {name}: {count} item(s)")
        return 0
    output = write_files(Path(args.out).expanduser(), payload, force=args.force, protected=[path])
    print(f"Created {data['title']}")
    print(f"  {len(data['evidence'])} evidence records · {len(data['test_runs'])} recorded test runs · {data['redactions']['total']} redactions")
    if data.get("injection_candidates"):
        print(f"  injection review candidates: {len(data['injection_candidates'])} record(s) — advisory only, review the evidence")
    for name, target in output.items():
        print(f"  {name}: {target}")
    print("Review the files before sharing. Secret detection is best-effort, not a guarantee.")
    return 0


def _security_check(args):
    """Scan a transcript or passport for credential shapes and injection candidates.

    Read-only and best-effort by design: pattern scans cannot prove absence of
    secrets, and injection findings are advisory review candidates.
    """
    from .security import scan_injection, scan_passport, scan_text

    path = Path(args.path).expanduser()
    if path.is_dir():
        path = path / "passport.json"
    if not path.is_file():
        raise ValueError("Select an existing transcript or passport.json file")
    size = path.stat().st_size
    if size > 25 * 1024 * 1024:
        raise ValueError("File exceeds the 25 MiB scan limit")
    raw = path.read_bytes().decode("utf-8-sig", errors="replace")
    stripped = raw.lstrip()
    report = {}
    if stripped.startswith(("{", "[")) and "sections" in raw:
        # Treat as passport data; locate findings, not just counts.
        from .storage import load_json

        data = load_json(path)
        secret_scan = scan_passport(data)
        injection = []
        for record in data.get("evidence", []):
            if isinstance(record, dict) and isinstance(record.get("text"), str):
                for finding in scan_injection(record["text"]):
                    injection.append({"evidence": record.get("id"), **finding})
        report = {"mode": "passport", "secret_total": secret_scan["total"],
                  "secret_locations": secret_scan["locations"],
                  "injection_candidates": injection}
    else:
        text_scan = scan_text(raw)
        injection = scan_injection(raw)
        report = {"mode": "transcript", "secret_total": text_scan["total"],
                  "secret_counts": text_scan["counts"],
                  "injection_candidates": injection}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    print(f"Security scan ({report['mode']}): {path.name}")
    print(f"  credential-shaped matches: {report['secret_total']}")
    if report["mode"] == "transcript":
        for kind, count in sorted(report["secret_counts"].items()):
            print(f"    {kind}: {count}")
    else:
        for location, counts in list(report["secret_locations"].items())[:20]:
            print(f"    {location}: {counts}")
    candidates = report["injection_candidates"]
    print(f"  prompt-injection review candidates: {len(candidates)}")
    for candidate in candidates[:10]:
        print(f"    {candidate.get('evidence', '?')} · {candidate['rule']} · line {candidate['line']}: {candidate['excerpt'][:100]}")
    print("  Scan is best-effort and advisory; a clean result never proves absence of secrets.")
    return 0


def _memory(args):
    from .memory import MemoryStore

    if args.memory_command == "init":
        store = MemoryStore(Path(args.db).expanduser())
        print(f"Memory store ready: {Path(args.db)} (schema v{store.schema_version})")
        store.close()
        return 0
    store = MemoryStore(Path(args.db).expanduser())
    try:
        if args.memory_command == "add":
            entry, result = store.add(args.section, args.text, kind=args.kind,
                                      supersede=args.supersede)
            if result == "duplicate":
                print(f"Duplicate of existing entry {entry.id}; nothing added.")
            else:
                print(f"{result}: {entry.id} [{entry.section}/{entry.kind}]")
        elif args.memory_command == "from-passport":
            data = _valid_bundle(Path(args.path).expanduser())
            summary = store.from_passport(data)
            print(f"Ingested {summary['imported']} entries "
                  f"({summary['duplicates']} duplicates skipped) from {summary['source']}")
        elif args.memory_command == "list":
            status = None if args.status == "all" else args.status
            entries = store.entries(section=args.section, status=status)
            if not entries:
                print("No entries found.")
            for entry in entries:
                confidence = f" · confidence {entry.confidence:.2f}" if entry.confidence is not None else ""
                supersedes = f" · supersedes {entry.supersedes}" if entry.supersedes else ""
                print(f"{entry.id} [{entry.section}/{entry.kind}/{entry.status}]{confidence}{supersedes}")
                print(f"  {entry.text[:160]}")
            print(f"{len(entries)} entry(ies).")
        elif args.memory_command == "search":
            found = store.search(args.query)
            if not found:
                print("No matches.")
            for entry in found:
                print(f"{entry.id} [{entry.section}/{entry.kind}] {entry.text[:160]}")
            print(f"{len(found)} match(es).")
        elif args.memory_command == "update":
            entry = store.set_status(args.id, args.status)
            print(f"{entry.id} status set to {entry.status}.")
        elif args.memory_command == "outdated":
            stale = store.outdated(args.older_than)
            if not stale:
                print(f"No active entries older than {args.older_than:g} days.")
            for entry in stale:
                print(f"{entry.id} [{entry.section}] updated {entry.updated_at}: {entry.text[:120]}")
            print(f"{len(stale)} candidate(s) for review; statuses are only changed by you.")
        elif args.memory_command == "export":
            payload = store.export_json()
            destination = Path(args.out).expanduser()
            if destination.is_dir():
                raise ValueError("Export target must be a file, not a directory")
            destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
            print(f"Exported {len(payload['entries'])} entries to {destination}")
        elif args.memory_command == "import":
            source = Path(args.path).expanduser()
            payload = json.loads(source.read_bytes().decode("utf-8-sig"))
            summary = store.import_json(payload)
            print(f"Imported {summary['imported']} entries "
                  f"({summary['duplicates']} duplicates skipped, {summary['skipped']} invalid rows skipped)")
    finally:
        store.close()
    return 0


def _mcp(args):
    from .mcp_server import run_server

    if not args.passport and not args.memory:
        raise ValueError("Start the MCP server with --passport and/or --memory")
    if args.passport:
        path = Path(args.passport).expanduser()
        if path.is_dir():
            path = path / "passport.json"
        if not path.is_file():
            raise ValueError("Passport file not found")
    return run_server(args.passport, args.memory)


def _dispatch(args):
    if args.command == "create":
        return _create(args)
    if args.command == "demo":
        return _create(args, source=files("context_passport").joinpath("data/demo-session.jsonl"), synthetic=True)
    if args.command == "conversations":
        from .redact import redact_value
        from .transcripts import list_conversations

        options, _ = redact_value(list_conversations(Path(args.path).expanduser()))
        print(json.dumps(options, ensure_ascii=False, indent=2))
        return 0
    if args.command == "security-check":
        return _security_check(args)
    if args.command == "memory":
        return _memory(args)
    if args.command == "mcp":
        return _mcp(args)
    data = _valid_bundle(Path(args.path).expanduser())
    if args.command == "prompt":
        from .render import render_markdown

        print(render_markdown(data, target=args.target, profile=args.profile), end="")
    elif args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(f"{data['title']}\nSchema {data['schema_version']} · target: {data['target']}")
        for item in data["sections"]["goal"]:
            print(f"Goal: {item['text']}")
        print(f"Evidence: {len(data['evidence'])} · recorded test runs: {len(data['test_runs'])}")
        print(f"Redactions: {data['redactions']['total']} · warnings: {len(data['warnings'])}")
        print("Validation: passed. Review source statements before continuing.")
    return 0


def main(argv=None):
    parser = _parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        return int(error.code)
    if not args.command:
        parser.print_help()
        return 0
    try:
        return _dispatch(args)
    except (ValueError, OSError, RecursionError) as error:
        from .redact import redact

        message = redact(str(error)).text[:700]
        print(f"context-passport: {message}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("context-passport: cancelled", file=sys.stderr)
        return 130
