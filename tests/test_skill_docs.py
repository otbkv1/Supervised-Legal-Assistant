# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests that the two SKILL.md files and their references carry the fixed wording exactly."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
sys.path.insert(0, str(SKILLS / "legal-pages-check" / "scripts"))

import lpc_common as c  # noqa: E402

FIRST_NOTICE = ("This is an AI tool, not a lawyer or a law firm. It does not give legal advice and is not a "
                "substitute for the advice of an attorney.")


def read(*parts):
    return (SKILLS.joinpath(*parts)).read_text(encoding="utf-8")


class SkillDocTests(unittest.TestCase):
    def test_promo_files_hold_exactly_the_promo_line(self):
        for skill in ("legal-pages-check", "supervised-legal-assistant"):
            self.assertEqual(read(skill, "references", "promo.md").strip(), c.PROMO_LINE, skill)

    def test_both_skills_open_with_the_ai_notice_and_end_with_the_credit(self):
        for skill in ("legal-pages-check", "supervised-legal-assistant"):
            text = read(skill, "SKILL.md")
            self.assertIn(FIRST_NOTICE, text, skill)
            self.assertIn("No lawyer supervises or reviews this tool.", text, skill)
            self.assertEqual(text.rstrip().splitlines()[-1], c.CREDIT_LINE, skill)
            self.assertNotIn(c.PROMO_LINE, text, skill)

    def test_pages_check_says_how_rules_were_read_and_the_detector_limits(self):
        text = " ".join(read("legal-pages-check", "SKILL.md").split())
        self.assertIn("by an AI tool working for the maintainer, not by a lawyer", text)
        self.assertIn("All 8 Apple App Store rules are unchecked", text)
        self.assertIn("only English wording", text)

    def test_orchestrator_says_how_rules_were_read(self):
        text = " ".join(read("supervised-legal-assistant", "SKILL.md").split())
        self.assertIn("by an AI tool working for the maintainer, not by a lawyer", text)
        self.assertIn("sampled runs", text)

    def test_pages_check_carries_the_disclaimer(self):
        self.assertIn(c.DISCLAIMER.replace("\n", " "), read("legal-pages-check", "SKILL.md").replace("\n", " "))

    def test_orchestrator_carries_the_name_note_and_the_approval_rule(self):
        text = read("supervised-legal-assistant", "SKILL.md")
        self.assertIn(c.NAME_NOTE.replace("\n", " "), text.replace("\n", " "))
        for words in ("latest message", "never** approval", "--who", "--role", "Approval recorded for"):
            self.assertIn(words, text)

    def test_approvals_reference_carries_the_ledger_notice(self):
        text = read("supervised-legal-assistant", "references", "approvals.md").replace("\n", " ")
        self.assertIn(c.LEDGER_NOTICE.replace("\n", " "), text)


if __name__ == "__main__":
    unittest.main()
