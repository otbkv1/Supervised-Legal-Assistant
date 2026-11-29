# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for skills/legal-pages-check/scripts/diff_reports.py. All findings are made up."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "legal-pages-check" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import lpc_common as c  # noqa: E402
import diff_reports  # noqa: E402


def f(tier, key, title=None):
    return c.Finding.make(tier, "cmp-test", title or key, "why", key, "privacy.md").to_dict()


BEFORE = [f("mismatch", "a"), f("consider", "b"), f("missing", "c"), f("lawyer", "d")]
AFTER = [f("consider", "b"), f("lawyer", "c"), f("missing", "e"), f("lawyer", "d", "d renamed")]


class DiffTests(unittest.TestCase):
    def test_groups(self):
        out = diff_reports.diff(BEFORE, AFTER)
        self.assertEqual([x["title"] for x in out["resolved"]], ["a"])
        self.assertEqual([x["title"] for x in out["new"]], ["e"])
        self.assertEqual(sorted(x["title"] for x in out["unchanged"]), ["b", "d renamed"])
        self.assertEqual([(x["before"], x["after"]) for x in out["changed_tier"]], [("missing", "lawyer")])
        self.assertEqual(out["changed_tier"][0]["id_before"][0], "X")
        self.assertEqual(out["changed_tier"][0]["id_after"][0], "L")

    def test_same_lists_are_all_unchanged(self):
        out = diff_reports.diff(BEFORE, BEFORE)
        self.assertEqual((len(out["resolved"]), len(out["new"]), len(out["changed_tier"])), (0, 0, 0))
        self.assertEqual(len(out["unchanged"]), 4)

    def test_bad_input_is_invalid(self):
        with self.assertRaises(c.InvalidData):
            diff_reports.diff([{"no": "id"}], [])
        with self.assertRaises(c.InvalidData):
            diff_reports.diff({"findings": []}, [])


class CliTests(unittest.TestCase):
    def test_text_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.json", Path(tmp) / "b.json"
            c.write_json(a, BEFORE)
            c.write_json(b, AFTER)
            with redirect_stdout(io.StringIO()) as buf:
                self.assertEqual(diff_reports.main([str(a), str(b)]), 0)
            text = buf.getvalue()
            for word in ("Resolved: 1", "New: 1", "Changed tier: 1", "Unchanged: 2", "Missing -> For a lawyer"):
                self.assertIn(word, text)
            with redirect_stdout(io.StringIO()) as buf:
                self.assertEqual(diff_reports.main([str(a), str(b), "--json"]), 0)
            self.assertEqual(len(json.loads(buf.getvalue())["new"]), 1)

    def test_missing_file_and_bad_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(diff_reports.main([str(bad), str(bad)]), 2)
                self.assertEqual(diff_reports.main([str(Path(tmp) / "none.json"), str(bad)]), 1)


if __name__ == "__main__":
    unittest.main()
