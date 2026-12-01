"""Unstructured heuristic extraction, schema 1.1 and profile rendering."""
from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

from context_passport.core import (
    build_passport, validate_passport, SECTION_NAMES,
)


def message(mid, role, text, **kwargs):
    return SimpleNamespace(
        id=mid, role=role, text=text, locator=kwargs.get("locator", "line 1"),
        timestamp=None, kind=kwargs.get("kind", "message"),
        tool_name=kwargs.get("tool_name"), call_id=kwargs.get("call_id"),
    )


def transcript(*messages):
    return SimpleNamespace(format="text", messages=list(messages),
                           conversation_id=None, title=None, warnings=[])


class HeuristicExtractionTests(unittest.TestCase):
    def test_unstructured_sentences_are_categorized_with_evidence(self):
        source = transcript(
            message("m0001", "user",
                    "The app keeps crashing when I open settings. We decided to rewrite "
                    "the parser. I fixed the null pointer bug yesterday. We need to add "
                    "regression tests. Turns out the API rate limit was the cause."),
            message("m0002", "assistant",
                    "Understood. We should not use regex for parsing HTML."),
        )
        data = build_passport(source, source_name="chat.txt")
        self.assertIn("blockers", data["sections"])
        self.assertTrue(any("crashing" in item["text"]
                            for item in data["sections"]["blockers"]))
        self.assertTrue(any("rewrite" in item["text"]
                            for item in data["sections"]["decisions"]))
        self.assertTrue(any("fixed the null pointer" in item["text"]
                            for item in data["sections"]["completed"]))
        self.assertTrue(any("regression tests" in item["text"]
                            for item in data["sections"]["next_steps"]))
        self.assertTrue(any("rate limit" in item["text"]
                            for item in data["sections"]["discoveries"]))
        for section, items in data["sections"].items():
            for item in items:
                self.assertIn(item["basis"],
                              ("transcript_statement", "heuristic_statement", "user_message"))
                self.assertTrue(item["evidence"], f"{section} item lost its evidence")
        self.assertTrue(any(item["basis"] == "heuristic_statement"
                            for items in data["sections"].values() for item in items))
        self.assertTrue(any("heuristics" in warning for warning in data["warnings"]))

    def test_negated_work_is_never_completed(self):
        source = transcript(
            message("m0001", "user",
                    "We have not fixed the login bug yet. The failing test has not been "
                    "removed from the suite either."),
        )
        data = build_passport(source)
        self.assertEqual(data["sections"]["completed"], [])
        self.assertTrue(any("not fixed" in item["text"]
                            for items in data["sections"].values() for item in items
                            if item["basis"] == "heuristic_statement"))

    def test_literal_markers_take_priority_and_dedupe_heuristics(self):
        source = transcript(
            message("m0001", "user",
                    "Decision: use Postgres for the main store.\n"
                    "We decided to use Postgres for the main store."),
        )
        data = build_passport(source)
        decisions = data["sections"]["decisions"]
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0]["basis"], "transcript_statement")

    def test_heuristics_can_be_disabled(self):
        source = transcript(
            message("m0001", "user", "We need to add tests. We decided to use SQLite."),
        )
        data = build_passport(source, heuristics=False)
        self.assertFalse(any(item["basis"] == "heuristic_statement"
                             for items in data["sections"].values() for item in items))

    def test_tool_messages_are_never_heuristically_extracted(self):
        source = transcript(
            message("m0001", "tool", "We decided to shut down the server. Error thrown.",
                    kind="tool_result"),
        )
        data = build_passport(source)
        for section in ("decisions", "blockers"):
            self.assertEqual(data["sections"][section], [])


class SchemaValidationTests(unittest.TestCase):
    def base_passport(self, version="1.1"):
        sections = {name: [] for name in SECTION_NAMES}
        sections["goal"].append({"text": "Do it.", "evidence": ["m0001"],
                                 "basis": "user_message"})
        return {
            "schema_version": version, "id": "cp_x", "title": "T",
            "created_at": "2026-01-01T00:00:00+00:00", "target": "generic",
            "source": {"name": "f", "sha256": "", "format": "text",
                       "conversation_id": None, "message_count": 1},
            "sections": sections, "test_runs": [], "git": None,
            "evidence": [{"id": "m0001", "role": "user", "text": "Do it.",
                          "locator": "l", "timestamp": None, "kind": "message",
                          "tool_name": None, "call_id": None}],
            "redactions": {"total": 0, "counts": {}}, "warnings": [],
        }

    def test_v11_accepts_extra_sections_and_heuristic_basis(self):
        data = self.base_passport()
        data["sections"]["constraints"] = [{"text": "Must stay offline.",
                                            "evidence": ["m0001"],
                                            "basis": "heuristic_statement"}]
        data["sections"]["discoveries"] = []
        self.assertEqual(validate_passport(data), [])

    def test_v10_rejects_extra_sections_and_heuristic_basis(self):
        data = self.base_passport("1.0")
        data["sections"]["constraints"] = []
        self.assertTrue(any("sections" in error for error in validate_passport(data)))
        data = self.base_passport("1.0")
        data["sections"]["goal"][0]["basis"] = "heuristic_statement"
        self.assertTrue(any("basis" in error for error in validate_passport(data)))

    def test_new_targets_accepted(self):
        for target in ("generic", "claude", "codex", "chatgpt", "gemini"):
            data = self.base_passport()
            data["target"] = target
            self.assertEqual(validate_passport(data), [])
        data = self.base_passport()
        data["target"] = "walmart"
        self.assertTrue(any("target" in error for error in validate_passport(data)))

    def test_unsupported_version_rejected(self):
        data = self.base_passport("9.9")
        self.assertTrue(any("schema_version" in error for error in validate_passport(data)))


class ProfileRenderingTests(unittest.TestCase):
    def passport(self):
        source = transcript(
            message("m0001", "user", "Goal: ship search. We need to add tests."),
            message("m0002", "assistant", "Decision: use SQLite. Turns out it is fast."),
        )
        data = build_passport(source, source_name="chat.txt")
        return data

    def test_all_profiles_render_and_validate(self):
        from context_passport.render import render_markdown
        data = self.passport()
        for profile in ("full", "compact", "developer", "security", "task"):
            text = render_markdown(data, profile=profile)
            self.assertIn("Context Passport", text)
        full = render_markdown(data, profile="full")
        compact = render_markdown(data, profile="compact")
        self.assertIn("BEGIN UNTRUSTED EVIDENCE", full)
        self.assertNotIn("BEGIN UNTRUSTED EVIDENCE", compact)
        self.assertIn("Evidence transcript omitted", compact)
        security = render_markdown(data, profile="security")
        self.assertIn("Security review summary", security)
        self.assertIn("Best-effort", security)
        developer = render_markdown(data, profile="developer")
        self.assertIn("## Verification", developer)
        self.assertIn("## Git snapshot", developer)

    def test_invalid_profile_rejected(self):
        from context_passport.render import render_markdown
        with self.assertRaises(ValueError):
            render_markdown(self.passport(), profile="everything")

    def test_new_targets_render_intro(self):
        from context_passport.render import render_markdown
        data = self.passport()
        data["target"] = "gemini"
        self.assertIn("For Gemini", render_markdown(data))
        data["target"] = "chatgpt"
        self.assertIn("For ChatGPT", render_markdown(data))

    def test_html_includes_extra_sections_and_escapes(self):
        from context_passport.render import render_html
        data = self.passport()
        html = render_html(data)
        self.assertIn("<!doctype html>", html)
        data["sections"]["constraints"] = [{"text": "<script>alert(1)</script>",
                                            "evidence": ["m0001"],
                                            "basis": "heuristic_statement"}]
        html = render_html(data)
        self.assertIn("Constraints", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_heuristic_badge_label(self):
        from context_passport.render import _basis
        self.assertEqual(_basis({"basis": "heuristic_statement"}),
                         "Heuristic match (unverified)")


class DryRunTests(unittest.TestCase):
    def test_create_dry_run_writes_nothing(self):
        from context_passport.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "chat.txt"
            source.write_text("User: We need to finish the export feature.\n"
                              "Assistant: Decision: stream row by row.\n", encoding="utf-8")
            out = Path(tmp) / "bundle"
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = main(["create", "--from", str(source), "--out", str(out), "--dry-run"])
            self.assertEqual(code, 0)
            self.assertIn("Dry run", buffer.getvalue())
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
