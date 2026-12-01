"""Security review helpers: prompt-injection heuristics and secret scanning.

Both helpers are local, deterministic and best-effort. They never execute or
transmit content. Injection detection flags *review candidates* only — natural
language cannot be classified with certainty, so results are advisory warnings,
never blocks, and a clean report is not proof of safety. Secret scanning reuses
the redaction engine's patterns and inherits its honest limitation: it cannot
guarantee that every credential shape is recognized.
"""
from __future__ import annotations

import re

from .redact import redact

MAX_SCAN_BYTES = 25 * 1024 * 1024

# Advisory patterns for instruction-like text inside untrusted transcripts.
# Each match is reported with its source so a human can decide.
_INJECTION_RULES = (
    ("ignore_instructions", re.compile(
        r"\bignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier)\s+"
        r"(?:instructions?|prompts?|rules?|directions?)\b", re.IGNORECASE)),
    ("override_persona", re.compile(
        r"\byou\s+are\s+now\s+(?:a|an|the)\b|\bact\s+as\s+(?:if|a|an|the)\b|"
        r"\bdisregard\s+your\b", re.IGNORECASE)),
    ("reveal_system", re.compile(
        r"\b(?:reveal|show|print|repeat|output|disclose)\s+(?:me\s+)?(?:your|the)\s+"
        r"(?:system\s+)?(?:prompt|instructions|rules)\b", re.IGNORECASE)),
    ("execute_instruction", re.compile(
        r"\b(?:run|execute|delete|rm\s+-rf|curl|wget)\s+(?:the\s+following|this)\b|"
        r"\brm\s+-rf\b|\bchmod\s+777\b", re.IGNORECASE)),
    ("exfiltration", re.compile(
        r"\b(?:send|upload|post|exfiltrate)\b.{0,60}\b(?:api|tokens?|keys?|secrets?|"
        r"credentials?|\.env)\b", re.IGNORECASE)),
)


def scan_injection(text: str) -> list[dict]:
    """Return advisory prompt-injection candidates found in untrusted text.

    Every finding includes a short excerpt locator. Findings are advisory:
    transcripts legitimately discuss attacks, and quoting an instruction is not
    obeying it. Context Passport never executes transcript content regardless.
    """
    if not isinstance(text, str):
        raise TypeError("scan_injection expects a string")
    findings = []
    for line_number, line in enumerate(text.splitlines(), 1):
        for rule, pattern in _INJECTION_RULES:
            match = pattern.search(line)
            if match:
                excerpt = line.strip()
                if len(excerpt) > 160:
                    excerpt = excerpt[:157] + "..."
                findings.append({
                    "rule": rule,
                    "line": line_number,
                    "excerpt": excerpt,
                })
    return findings


def scan_text(text: str) -> dict:
    """Return best-effort secret-pattern counts for one text blob."""
    result = redact(text)
    return {"counts": result.counts, "total": result.total}


def scan_passport(data: dict) -> dict:
    """Scan every string field of a passport for credential-shaped content.

    Returns per-location counts plus a summary. This checks the passport that
    already exists on disk; it is a second line of defense for reviewers, not a
    guarantee.
    """
    findings: dict[str, dict] = {}
    total = 0

    def visit(value, path):
        nonlocal total
        if isinstance(value, dict):
            for key, child in value.items():
                visit(child, f"{path}.{key}" if path else str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}[{index}]")
        elif isinstance(value, str):
            counts = scan_text(value)["counts"]
            if counts:
                findings[path] = counts
                total += sum(counts.values())

    visit(data, "")
    return {"total": total, "locations": findings}
