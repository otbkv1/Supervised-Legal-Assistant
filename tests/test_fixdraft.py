# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for skills/legal-pages-check/scripts/fixdraft.py.

The clause files and findings here are made up for the test.
"""

import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "legal-pages-check" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import lpc_common as c  # noqa: E402
import fixdraft  # noqa: E402

COOKIES = """Clause: cookies
Title: Cookies and analytics
Answers: cmp-no-cookies-vs-analytics, test.rule
Kind: standard
---
{{operator_name}} uses cookies and analytics from {{services:analytics,advertising}}.
Questions: {{contact_email}}.
"""
CONTACT = """Clause: contact
Title: Contact
Answers: cmp-no-contact
Kind: standard
---
{{operator_name}}, {{operator_address}}, {{operator_country}}. Email {{contact_email}}.
This page took effect on {{effective_date}}. We keep data for {{retention_period}}.
"""
ARBITRATION = """Clause: arbitration
Title: Disputes
Answers: test.arbitration
Kind: arbitration
---
Disputes with {{operator_name}} go to arbitration under {{governing_law}} law.
"""
COMPANY_FIELDS = ("[COMPANY NAME]", "[COMPANY ADDRESS]", "[COUNTRY]", "[CONTACT EMAIL]", "[EFFECTIVE DATE]",
                  "[RETENTION PERIOD]")


def clauses(tmp, extra=None):
    folder = Path(tmp) / "clauses"
    folder.mkdir()
    for name, text in {"cookies.md": COOKIES, "contact.md": CONTACT, "arbitration.md": ARBITRATION,
                       **(extra or {})}.items():
        (folder / name).write_text(text, encoding="utf-8")
    return fixdraft.load_clauses(folder)


def finding(tier="mismatch", check="cmp-no-cookies-vs-analytics", status="none", project=None, pages=None):
    ev = {"pages": pages if pages is not None else [{"file": "privacy.md", "line": 4, "sentence": "We use no cookies."}],
          "project": project if project is not None else [{"file": "index.html", "line": 9, "snippet": "gtag("}]}
    return c.Finding.make(tier, check, "A title", "A reason.", "key", "privacy.md", evidence=ev,
                          rule={"id": check, "status": status}).to_dict()


def inventory(*pairs):
    return {"items": [c.InventoryItem.make(cat, name, "app.js", 1, name).to_dict() for cat, name in pairs]}


class FillTests(unittest.TestCase):
    def test_empty_intake_leaves_every_company_field_a_placeholder(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = fixdraft.draft_fix(finding("missing", "cmp-no-contact", pages=[], project=[]), {}, inventory(),
                                     clauses(tmp))
        for field in COMPANY_FIELDS:
            self.assertIn(field, fix["page_draft"])
            self.assertIn(field, fix["placeholders"])
        self.assertNotRegex(fix["page_draft"], r"\{\{")
        self.assertEqual(fix["line"], c.DRAFT_LINE)

    def test_facts_fill_and_retention_and_date_stay_placeholders(self):
        facts = {"operator_name": "Example Notes Ltd", "contact_email": "help" + "@" + "example.test",
                 "operator_country": "GB"}
        with tempfile.TemporaryDirectory() as tmp:
            fix = fixdraft.draft_fix(finding("missing", "cmp-no-contact", pages=[], project=[]), facts, inventory(),
                                     clauses(tmp))
        self.assertIn("Example Notes Ltd", fix["page_draft"])
        self.assertIn("GB", fix["page_draft"])
        self.assertIn("[RETENTION PERIOD]", fix["page_draft"])
        self.assertIn("[EFFECTIVE DATE]", fix["page_draft"])
        self.assertIn("[COMPANY ADDRESS]", fix["page_draft"])

    def test_services_come_from_the_inventory_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = clauses(tmp)
            fix = fixdraft.draft_fix(finding(), {}, inventory(("analytics", "Plausible"), ("payments", "Stripe")), src)
            empty = fixdraft.draft_fix(finding(), {}, inventory(), src)
        self.assertIn("Plausible", fix["page_draft"])
        self.assertNotIn("Stripe", fix["page_draft"])
        self.assertIn("[SERVICE NAMES]", empty["page_draft"])

    def test_unknown_token_is_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = COOKIES.replace("{{contact_email}}", "{{home_address_guess}}")
            with self.assertRaises(c.InvalidData):
                clauses(tmp, {"cookies.md": bad})


class FixBTests(unittest.TestCase):
    def test_mismatch_gets_an_app_instruction_with_file_and_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = fixdraft.draft_fix(finding(), {}, inventory(("analytics", "Plausible")), clauses(tmp))
        self.assertIn("index.html:9", fix["app_instruction"])
        self.assertIn("privacy.md:4", fix["app_instruction"])

    def test_leftover_and_non_mismatch_have_no_app_instruction(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = clauses(tmp)
            left = fixdraft.draft_fix(finding(check="cmp-leftovers", project=[]), {}, inventory(), src)
            other = fixdraft.draft_fix(finding("consider", "cmp-links"), {}, inventory(), src)
        self.assertIn("privacy.md:4", left["page_draft"] + left["app_instruction"])
        self.assertEqual(other["app_instruction"], "")

    def test_no_clause_means_no_page_draft_but_still_the_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = fixdraft.draft_fix(finding("consider", "cmp-links"), {}, inventory(), clauses(tmp))
        self.assertEqual(fix["page_draft"], "")
        self.assertEqual(fix["line"], c.DRAFT_LINE)


class LawyerCheckTests(unittest.TestCase):
    def flag(self, f, facts=None, inv=None):
        with tempfile.TemporaryDirectory() as tmp:
            return fixdraft.draft_fix(f, facts or {}, inv or inventory(), clauses(tmp))

    def test_each_spec_condition_sets_the_flag_with_a_reason(self):
        cases = [
            (finding("lawyer", "cmp-no-sharing-vs-sdks"), {}, "needs a person"),
            (finding("consider", "test.rule", status="unchecked"), {}, "unchecked"),
            (finding("lawyer", "cmp-min-age-vs-form"), {}, "children"),
            (finding("consider", "cmp-links"), {"children_audience": "mixed"}, "children"),
            (finding("consider", "cmp-links"), {"sensitive_data": ["health"]}, "sensitive"),
            (finding("consider", "cmp-links"), {"user_regions": ["EU"], "operator_country": "US"}, "region"),
            (finding("missing", "test.arbitration", status="checked"), {}, "arbitration"),
            (finding(), {}, "promise"),
            (finding("missing", "cmp-no-contact", pages=[], project=[]), {}, "placeholders"),
        ]
        for f, facts, word in cases:
            fix = self.flag(f, facts)
            self.assertTrue(fix["lawyer_check"], (f["check"], facts))
            self.assertIn(word, fix["lawyer_check_reason"].lower(), (f["check"], word))

    def test_plain_consider_has_no_flag(self):
        fix = self.flag(finding("consider", "cmp-links"), {"user_regions": ["US"], "operator_country": "US"})
        self.assertFalse(fix["lawyer_check"])
        self.assertEqual(fix["lawyer_check_reason"], "")

    def test_age_inside_another_word_is_not_a_children_signal(self):
        fix = self.flag(finding("consider", "cmp-no-pages", pages=[], project=[]))
        self.assertFalse(fix["lawyer_check"], fix["lawyer_check_reason"])


class CliTests(unittest.TestCase):
    def test_reads_compare_and_rules_and_writes_fixes(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "c"
            src.mkdir()
            (src / "cookies.md").write_text(COOKIES, encoding="utf-8")
            root = Path(tmp)
            out = root / "legal-review"
            out.mkdir()
            c.write_json(out / "inventory.json", inventory(("analytics", "Plausible")))
            c.write_json(out / "compare.json", {"candidates": [], "checks_run": [], "findings": [finding()]})
            c.write_json(out / "rules.json", {"findings": [finding("consider", "test.rule", status="unchecked")],
                                              "not_evaluated": [], "packs": [], "rules_used": []})
            with redirect_stdout(io.StringIO()):
                self.assertEqual(fixdraft.main([str(root), "--clauses", str(src)]), 0)
            data = json.loads((out / "fixes.json").read_text(encoding="utf-8"))
            self.assertEqual(len(data["findings"]), 2)
            self.assertTrue(all(f["fix"]["line"] == c.DRAFT_LINE for f in data["findings"]))
            self.assertTrue(re.search("Plausible", data["findings"][0]["fix"]["page_draft"]))
            with redirect_stdout(io.StringIO()):
                self.assertEqual(fixdraft.main([str(root), "--clauses", str(src)]), 3)


if __name__ == "__main__":
    unittest.main()
