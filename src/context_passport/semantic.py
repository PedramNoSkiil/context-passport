"""Optional, provider-independent semantic extraction interface.

This module defines the seam where an external AI provider *could* plug in.
Nothing here performs network access, and no provider implementation ships with
context-passport. A provider is available only if a user explicitly registers
one in their own code (for example a thin wrapper around their own model API),
and every provider call requires explicit opt-in at the call site.

Design rules:
- Deterministic extraction (``core.build_passport``) remains the default and
  the fallback; a provider may only annotate, never replace, evidence-backed
  sections.
- Provider output is always labelled ``suggestion`` so it can never be mistaken
  for a confirmed user statement.
- No API keys, endpoints or credentials exist in this codebase, and none are
  read from the environment by this module.
"""
from __future__ import annotations

import re
from typing import Protocol

MAX_PROVIDER_ITEMS = 200


class SemanticProvider(Protocol):
    """Protocol for optional semantic backends registered by the user.

    Implementations receive already-redacted, already-bounded message dicts
    (the same shape as passport evidence records) and must return plain data.
    Implementations own their own networking and must document it honestly.
    """

    name: str

    def extract_items(self, messages: list[dict]) -> list[dict]:
        """Return candidate items: dicts with at least "text" and "section"."""
        ...

    def summarize(self, text: str) -> str:
        """Return a short summary of the given bounded text."""
        ...


class NullProvider:
    """The deterministic no-op provider: the always-available fallback."""

    name = "null"

    def extract_items(self, messages: list[dict]) -> list[dict]:
        return []

    def summarize(self, text: str) -> str:
        first = re.sub(r"\s+", " ", text).strip()
        return first[:200] + ("..." if len(first) > 200 else "")


_REGISTRY: dict[str, SemanticProvider] = {"null": NullProvider()}


def register_provider(provider: SemanticProvider) -> None:
    """Register a user-supplied provider. Raises ValueError on bad input."""
    name = getattr(provider, "name", None)
    if not isinstance(name, str) or not name or not re.fullmatch(r"[a-z0-9_-]{1,40}", name):
        raise ValueError("Provider name must be 1-40 chars of a-z, 0-9, _ or -")
    if not callable(getattr(provider, "extract_items", None)) or not callable(
            getattr(provider, "summarize", None)):
        raise ValueError("Provider must implement extract_items and summarize")
    _REGISTRY[name] = provider


def get_provider(name: str | None) -> SemanticProvider | None:
    """Return a registered provider, or None. Explicit opt-in happens at the
    call site; ``None`` means deterministic extraction only."""
    if name is None:
        return None
    return _REGISTRY.get(name)


def provider_items(provider: SemanticProvider, messages: list[dict]) -> list[dict]:
    """Validate and bound provider output into suggestion-basis items.

    Provider output is untrusted: only plain dicts with string text and a known
    section are accepted, everything else is dropped silently and bounded.
    """
    accepted = []
    try:
        raw_items = provider.extract_items(messages)
    except Exception:  # noqa: BLE001 - a failing provider must never break the pipeline
        return []
    if not isinstance(raw_items, list):
        return []
    sections = {"goal", "decisions", "completed", "next_steps", "blockers",
                "constraints", "discoveries"}
    for item in raw_items[:MAX_PROVIDER_ITEMS]:
        if not isinstance(item, dict):
            continue
        text, section = item.get("text"), item.get("section")
        if not isinstance(text, str) or not text.strip():
            continue
        if section not in sections:
            continue
        if len(text.encode("utf-8")) > 65536:
            continue
        accepted.append({
            "text": text.strip(), "evidence": [], "basis": "heuristic_statement",
            "provider": provider.name,
        })
    return accepted
