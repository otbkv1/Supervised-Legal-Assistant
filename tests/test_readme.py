# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests that README.md carries the credit, the disclaimer, the name note and the promo line once."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "legal-pages-check" / "scripts"))

import lpc_common as c  # noqa: E402


def flat(text):
    return " ".join(text.split())


class ReadmeTests(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "README.md").read_text(encoding="utf-8")

    def test_fixed_lines(self):
        self.assertIn(c.CREDIT_LINE, self.text)
        self.assertIn(flat(c.DISCLAIMER), flat(self.text))
        self.assertIn(flat(c.NAME_NOTE), flat(self.text))
        self.assertIn("Not affiliated with or endorsed by Anthropic.", self.text)
        self.assertEqual(self.text.count(c.PROMO_LINE), 1)

    def test_says_plainly_how_rules_were_read_and_what_is_not_proven(self):
        text = flat(self.text)
        self.assertIn("by an AI tool working for the maintainer, not by a lawyer", text)
        self.assertIn("It is not attorney review.", text)
        self.assertIn("All 8 Apple App Store rules are unchecked", text)
        self.assertIn("only English wording", text)
        self.assertIn("sampled runs", text)

    def test_install_names_match_the_manifests(self):
        self.assertIn("claude plugin marketplace add otbkv1/Supervised-Legal-Assistant", self.text)
        self.assertIn("claude plugin install supervised-legal-assistant@supervised-legal-assistant", self.text)

    def test_every_local_link_resolves(self):
        import re
        for target in re.findall(r"\]\(([^)#\s]+)\)", self.text):
            if not target.startswith("http"):
                self.assertTrue((ROOT / target).exists(), target)


if __name__ == "__main__":
    unittest.main()
