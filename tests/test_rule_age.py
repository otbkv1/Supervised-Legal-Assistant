# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for tools/rule_age.py: rules listed by days since they were read; stale over 90 days."""

import datetime
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import rule_age  # noqa: E402

TODAY = datetime.date(2026, 12, 1)


def pack(*rules):
    return {"pack": "test", "version": "2026-11-29", "kind": "law", "rules": list(rules)}


def rule(rid, status, last_checked):
    return {"id": rid, "status": status, "last_checked": last_checked}


class RuleAgeTests(unittest.TestCase):
    def write(self, folder, data):
        (Path(folder) / "test.json").write_text(json.dumps(data), encoding="utf-8")

    def test_rows_sorted_oldest_first_with_days_and_stale_flag(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, pack(rule("a.new", "checked", "2026-11-29"), rule("b.old", "checked", "2026-08-01"),
                               rule("c.none", "unchecked", "")))
            rows = rule_age.rows(Path(d), TODAY)
        self.assertEqual([r["id"] for r in rows], ["b.old", "a.new", "c.none"])
        self.assertEqual(rows[0]["days"], 122)
        self.assertTrue(rows[0]["stale"])
        self.assertEqual(rows[1]["days"], 2)
        self.assertFalse(rows[1]["stale"])
        self.assertIsNone(rows[2]["days"])

    def test_exit_1_only_when_a_rule_is_over_120_days(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, pack(rule("a", "checked", "2026-08-03")))  # 120 days: stale, not over the limit
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(rule_age.main(["--rules", d, "--today", "2026-12-01"]), 0)
            self.assertIn("stale", out.getvalue())
            self.write(d, pack(rule("a", "checked", "2026-08-02")))  # 121 days
            with redirect_stdout(io.StringIO()):
                self.assertEqual(rule_age.main(["--rules", d, "--today", "2026-12-01"]), 1)

    def test_bundled_rules_are_fresh_on_the_build_date(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(rule_age.main(["--today", "2026-11-29"]), 0)
        self.assertIn("87 rules", out.getvalue())

    def test_bad_date_is_a_usage_error(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(rule_age.main(["--today", "yesterday"]), 2)


if __name__ == "__main__":
    unittest.main()
