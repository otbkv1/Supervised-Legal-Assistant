# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for tools/list_rules.py and the generated docs/rules-and-sources.md."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import list_rules  # noqa: E402


class ListRulesTests(unittest.TestCase):
    def test_counts_and_every_rule_listed(self):
        text = list_rules.render(ROOT / "skills" / "legal-pages-check")
        self.assertIn("| consistency |", text)
        self.assertIn("`us-coppa.child_notice`", text)
        self.assertRegex(text, r"\d+ rules: \d+ checked, \d+ unchecked")

    def test_docs_file_is_current(self):
        expected = list_rules.render(ROOT / "skills" / "legal-pages-check")
        self.assertEqual((ROOT / "docs" / "rules-and-sources.md").read_text(encoding="utf-8"), expected,
                         "run: python3 tools/list_rules.py > docs/rules-and-sources.md")


if __name__ == "__main__":
    unittest.main()
