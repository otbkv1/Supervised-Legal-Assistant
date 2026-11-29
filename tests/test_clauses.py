# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for the bundled clause library (skills/legal-pages-check/clauses/)."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "legal-pages-check"
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(ROOT / "tools"))

import lpc_common as c  # noqa: E402
import fixdraft  # noqa: E402
import check_wording  # noqa: E402

PLAN_TOPICS = {"contact", "data-collected", "purposes", "service-providers", "analytics", "advertising", "cookies",
               "children", "retention", "rights", "transfers", "ai-features", "account-deletion", "changes",
               "governing-law", "liability", "arbitration", "auto-renewal"}


class ClauseLibraryTests(unittest.TestCase):
    def setUp(self):
        self.clauses = fixdraft.load_clauses(SKILL / "clauses")

    def test_every_topic_in_the_plan_has_a_clause(self):
        self.assertTrue(PLAN_TOPICS <= {cl["id"] for cl in self.clauses})

    def test_each_file_carries_the_draft_line_and_no_banned_words(self):
        for path in sorted((SKILL / "clauses").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            self.assertIn(c.DRAFT_LINE, text, path.name)
            self.assertEqual(check_wording.check_text(text), [], path.name)

    def test_empty_intake_leaves_company_facts_as_placeholders(self):
        for cl in self.clauses:
            filled, _ = fixdraft.fill(cl["body"], {}, {"items": []})
            self.assertNotIn("{{", filled, cl["id"])
            for token in ("operator_name", "contact_email", "retention_period", "governing_law"):
                self.assertNotRegex(filled, r"\b" + token + r"\b", cl["id"])

    def test_sensitive_kinds_always_raise_the_lawyer_check(self):
        for cl in self.clauses:
            if cl["kind"] in ("arbitration", "liability", "governing_law", "auto_renewal"):
                f = c.Finding.make("consider", "x", "t", "w", "k").to_dict()
                reasons = fixdraft.lawyer_reasons(f, {}, cl, [])
                self.assertTrue(reasons, cl["id"])

    def test_every_answers_id_is_a_bundled_rule_or_a_compare_check(self):
        import json
        rule_ids = {r["id"] for p in (SKILL / "rules").glob("*.json")
                    for r in json.loads(p.read_text(encoding="utf-8"))["rules"]}
        compare_src = (SKILL / "scripts" / "compare.py").read_text(encoding="utf-8")
        for cl in self.clauses:
            for answer in cl["answers"]:
                known = answer in rule_ids or (answer.startswith("cmp-") and f'"{answer}"' in compare_src)
                self.assertTrue(known, f"{cl['id']}: {answer}")

    def test_liability_and_arbitration_are_not_drafted(self):
        for cl in self.clauses:
            if cl["kind"] in ("arbitration", "liability"):
                self.assertIn("THIS TOOL DOES NOT DRAFT ONE", cl["body"])


if __name__ == "__main__":
    unittest.main()
