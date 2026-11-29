# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for skills/legal-pages-check/scripts/rules_check.py.

Every rule pack here is made up for the test and names no real law. The URLs use the
reserved example.test domain.
"""

import copy
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "legal-pages-check" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import lpc_common as c  # noqa: E402
import rules_check as r  # noqa: E402

TODAY = date(2026, 12, 1)


def rule(rid="test.contact", status="checked", check=None, tier="missing", applies=None, last="2026-11-29", **kw):
    out = {
        "id": rid, "title": "Test rule", "jurisdiction": "TEST",
        "applies_when": applies if applies is not None else {"all": [], "any": []},
        "requirements": [{"id": "r1", "text": "Pages give a contact method.",
                          "check": check or {"type": "claim_present", "claim": "contact"},
                          "tier_if_unmet": tier, "excerpt": "not bundled (made-up test rule)"}],
        "source": {"url": "https://example.test/rule", "title": "Made-up source", "retrieved": last,
                   "reuse_basis": "test"},
        "status": status, "last_checked": last if status == "checked" else None,
        "checked_by": "test fixture" if status == "checked" else None,
    }
    out.update(kw)
    return out


def pack(*rules, kind="law", name="test-pack"):
    return {"pack": name, "version": "2026-11-29", "kind": kind, "rules": list(rules)}


def claim(type_, polarity="statement", sentence="A sentence.", value=None):
    return c.Claim.make(type_, polarity, "privacy.md", 2, sentence, value).to_dict()


def item(category, name):
    return c.InventoryItem.make(category, name, "app.js", 3, name).to_dict()


class Inputs:
    def __init__(self, claims=(), items=(), facts=None, text="We care about your privacy."):
        self.claims = {"claims": list(claims), "coverage": {}, "leftovers": [],
                       "pages": [{"file": "privacy.md", "language_guess": "en", "sentences": 1, "title_guess": ""}]}
        self.inventory = {"items": list(items)}
        self.facts = facts or {}
        self.texts = {"privacy.md": [(1, text)]}

    def run(self, *packs):
        return r.check_rules([(p, "test.json") for p in packs], self.facts, self.inventory, self.claims,
                             self.texts, TODAY)


def checks(out):
    return [(f["check"], f["tier"]) for f in out["findings"]]


class ValidationTests(unittest.TestCase):
    def test_good_pack_has_no_problems(self):
        self.assertEqual(r.validate_pack(pack(rule()), TODAY), [])

    def test_checked_rule_needs_https_url_date_and_checker(self):
        bad = rule()
        bad["source"]["url"] = "http://example.test/rule"
        self.assertTrue(any("https" in p for p in r.validate_pack(pack(bad), TODAY)))
        for key, value, word in (("last_checked", None, "last_checked"), ("last_checked", "2026-02-30", "date"),
                                 ("last_checked", "2027-01-01", "future"), ("checked_by", "", "checked_by")):
            bad = rule()
            bad[key] = value
            problems = r.validate_pack(pack(bad), TODAY)
            self.assertTrue(any(word in p for p in problems), (key, value, problems))

    def test_missing_keys_and_bad_values(self):
        for key in ("id", "title", "jurisdiction", "applies_when", "requirements", "status"):
            bad = rule()
            del bad[key]
            self.assertTrue(r.validate_pack(pack(bad), TODAY), key)
        bad = rule(tier="urgent")
        self.assertTrue(any("tier_if_unmet" in p for p in r.validate_pack(pack(bad), TODAY)))
        bad = rule(check={"type": "guess"})
        self.assertTrue(any("check type" in p for p in r.validate_pack(pack(bad), TODAY)))
        bad = rule(check={"type": "claim_present", "claim": "no_such_claim"})
        self.assertTrue(any("claim" in p for p in r.validate_pack(pack(bad), TODAY)))
        self.assertTrue(r.validate_pack({"pack": "x"}, TODAY))
        self.assertTrue(any("duplicate" in p for p in r.validate_pack(pack(rule(), rule()), TODAY)))

    def test_conditions_must_name_known_facts_categories_and_claims(self):
        for cond in ({"fact": "favourite_colour", "equals": "red"}, {"inventory": "weather"}, {"claim": "nope"},
                     {"what": "x"}):
            bad = rule(applies={"all": [cond], "any": []})
            self.assertTrue(r.validate_pack(pack(bad), TODAY), cond)
        ok = rule(applies={"all": [{"fact": "accounts", "equals": True}], "any": [{"inventory": "ai"}]})
        self.assertEqual(r.validate_pack(pack(ok), TODAY), [])

    def test_consistency_pack_needs_no_source_but_may_not_claim_a_law(self):
        ok = rule(status="unchecked", source=None)
        self.assertEqual(r.validate_pack(pack(ok, kind="consistency"), TODAY), [])
        bad = rule(status="unchecked", source=None)
        bad["requirements"][0]["text"] = "Required by law under Section 5 of the statute."
        self.assertTrue(any("legal requirement" in p for p in r.validate_pack(pack(bad, kind="consistency"), TODAY)))

    def test_unchecked_law_rule_still_needs_a_source_url(self):
        bad = rule(status="unchecked", source=None)
        self.assertTrue(any("source" in p for p in r.validate_pack(pack(bad), TODAY)))


class TierTests(unittest.TestCase):
    def test_checked_rule_unmet_gives_missing(self):
        out = Inputs().run(pack(rule()))
        self.assertEqual(checks(out), [("test.contact.r1", "missing")])
        f = out["findings"][0]
        self.assertTrue(f["id"].startswith("X-"))
        self.assertEqual(f["rule"]["status"], "checked")
        self.assertEqual(f["rule"]["source_url"], "https://example.test/rule")
        self.assertEqual(f["rule"]["last_checked"], "2026-11-29")
        self.assertFalse(f["rule"]["stale"])

    def test_unchecked_rule_can_never_give_missing(self):
        for tier in ("missing", "lawyer", "consider"):
            out = Inputs().run(pack(rule(status="unchecked", tier=tier)))
            self.assertEqual([t for _, t in checks(out)], ["consider"], tier)

    def test_met_requirement_gives_nothing(self):
        out = Inputs(claims=[claim("contact", value="a form")]).run(pack(rule()))
        self.assertEqual(out["findings"], [])

    def test_stale_rule_is_marked(self):
        out = Inputs().run(pack(rule(last="2026-06-01")))
        self.assertTrue(out["findings"][0]["rule"]["stale"])
        self.assertTrue(out["rules_used"][0]["stale"])


class CheckTypeTests(unittest.TestCase):
    def test_claim_absent_and_polarity(self):
        chk = {"type": "claim_absent", "claim": "no_sale", "polarity": "denial"}
        self.assertEqual(Inputs().run(pack(rule(check=chk)))["findings"], [])
        found = Inputs(claims=[claim("no_sale", "denial", "We do not sell data.")]).run(pack(rule(check=chk)))
        self.assertEqual(len(found["findings"]), 1)
        self.assertEqual(found["findings"][0]["evidence"]["pages"][0]["sentence"], "We do not sell data.")

    def test_text_mentions_and_text_lacks(self):
        mention = {"type": "text_mentions", "any": ["Do Not Track"]}
        self.assertEqual(len(Inputs().run(pack(rule(check=mention)))["findings"]), 1)
        self.assertEqual(Inputs(text="We respond to do not track signals.").run(pack(rule(check=mention)))["findings"], [])
        self.assertEqual(len(Inputs(text="We respond to do-not-tracking.").run(pack(rule(check=mention)))["findings"]), 1)
        lacks = {"type": "text_lacks", "any": ["risk free"]}
        out = Inputs(text="Results are risk free.").run(pack(rule(check=lacks)))
        self.assertEqual(out["findings"][0]["evidence"]["pages"][0]["line"], 1)

    def test_inventory_has_lacks_fact_is_and_link_present(self):
        has = {"type": "inventory_has", "category": "account_deletion"}
        self.assertEqual(len(Inputs().run(pack(rule(check=has)))["findings"]), 1)
        self.assertEqual(Inputs(items=[item("account_deletion", "route")]).run(pack(rule(check=has)))["findings"], [])
        lacks = {"type": "inventory_lacks", "category": "analytics", "name": "Google Analytics"}
        out = Inputs(items=[item("analytics", "Google Analytics")]).run(pack(rule(check=lacks)))
        self.assertEqual(out["findings"][0]["evidence"]["project"][0]["file"], "app.js")
        fact = {"type": "fact_is", "fact": "auto_renewal", "equals": False}
        self.assertEqual(len(Inputs(facts={"auto_renewal": True}).run(pack(rule(check=fact)))["findings"]), 1)
        link = {"type": "link_present", "contains": "privacy"}
        self.assertEqual(len(Inputs().run(pack(rule(check=link)))["findings"]), 1)
        out = Inputs(items=[item("legal_link", "link to /privacy")]).run(pack(rule(check=link)))
        self.assertEqual(out["findings"], [])


class AppliesWhenTests(unittest.TestCase):
    def test_all_any_and_conditions(self):
        applies = {"all": [{"fact": "user_regions", "contains": "US-CA"}],
                   "any": [{"inventory": "analytics"}, {"claim": "no_sale"}]}
        p = pack(rule(applies=applies))
        self.assertEqual(Inputs(facts={"user_regions": ["US-CA"]}).run(p)["findings"], [])
        out = Inputs(facts={"user_regions": ["US-CA"]}, items=[item("analytics", "Plausible")]).run(p)
        self.assertEqual(len(out["findings"]), 1)
        self.assertEqual(out["findings"][0]["evidence"]["project"][0]["file"], "app.js")
        out = Inputs(facts={"user_regions": ["EU"]}, items=[item("analytics", "Plausible")]).run(p)
        self.assertEqual(out["findings"], [])
        self.assertEqual(out["rules_used"][0]["applied"], "no")

    def test_unknown_fact_is_not_evaluated_and_listed(self):
        applies = {"all": [{"fact": "sells", "in": ["subscriptions", "both"]}], "any": []}
        out = Inputs().run(pack(rule(applies=applies)))
        self.assertEqual(out["findings"], [])
        self.assertEqual(out["rules_used"][0]["applied"], "unknown")
        self.assertEqual(out["not_evaluated"][0]["rule"], "test.contact")
        self.assertIn("sells", out["not_evaluated"][0]["reason"])
        out = Inputs(facts={"sells": "both"}).run(pack(rule(applies=applies)))
        self.assertEqual(len(out["findings"]), 1)

    def test_equals_true_and_not_empty(self):
        applies = {"all": [{"fact": "uses_ai_features", "equals": True}, {"fact": "sensitive_data", "not_empty": True}],
                   "any": []}
        out = Inputs(facts={"uses_ai_features": True, "sensitive_data": ["health"]}).run(pack(rule(applies=applies)))
        self.assertEqual(len(out["findings"]), 1)
        out = Inputs(facts={"uses_ai_features": True, "sensitive_data": []}).run(pack(rule(applies=applies)))
        self.assertEqual(out["findings"], [])


class ShapeTests(unittest.TestCase):
    def test_finding_shape_rules_used_and_packs(self):
        out = Inputs().run(pack(rule(), rule("test.other", status="unchecked")))
        for f in out["findings"]:
            self.assertEqual(set(f), {"check", "citations", "evidence", "fix", "id", "rule", "tier", "title", "why"})
            self.assertIn("Pages give a contact method", f["why"])
        self.assertEqual([u["id"] for u in out["rules_used"]], ["test.contact", "test.other"])
        self.assertEqual(out["packs"], [{"file": "test.json", "kind": "law", "pack": "test-pack", "rules": 2,
                                         "version": "2026-11-29"}])
        self.assertIn("unchecked", out["findings"][1]["why"])

    def test_page_text_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "privacy.html").write_text("<p>We honor Do Not Track.</p>\n<script>x = 'cancel'</script>",
                                               encoding="utf-8")
            texts = r.page_texts(root, ["privacy.html"])
            joined = " ".join(s for _, s in texts["privacy.html"])
            self.assertIn("Do Not Track", joined)
            self.assertNotIn("cancel", joined)


class CliTests(unittest.TestCase):
    def _project(self, tmp, packs):
        root = Path(tmp)
        out = root / "legal-review"
        out.mkdir()
        (root / "privacy.md").write_text("# Privacy\n\nWe care about your privacy.\n", encoding="utf-8")
        c.write_json(out / "inventory.json", {"items": []})
        c.write_json(out / "claims.json", Inputs().claims)
        rules_dir = root / "packs"
        rules_dir.mkdir()
        for name, data in packs.items():
            c.write_json(rules_dir / name, data)
        return root, out, rules_dir

    def test_writes_rules_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out, rules_dir = self._project(tmp, {"a.json": pack(rule())})
            with redirect_stdout(io.StringIO()) as buf:
                self.assertEqual(r.main([str(root), "--rules", str(rules_dir)]), 0)
            self.assertIn("Missing: 1", buf.getvalue())
            data = json.loads((out / "rules.json").read_text(encoding="utf-8"))
            self.assertEqual(data["findings"][0]["tier"], "missing")

    def test_malformed_pack_exits_2_with_a_clear_message(self):
        bad = copy.deepcopy(pack(rule()))
        bad["rules"][0]["source"]["url"] = ""
        with tempfile.TemporaryDirectory() as tmp:
            root, out, rules_dir = self._project(tmp, {"bad.json": bad})
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                self.assertEqual(r.main([str(root), "--rules", str(rules_dir)]), 2)
            self.assertIn("bad.json", err.getvalue())
            self.assertIn("test.contact", err.getvalue())
            self.assertFalse((out / "rules.json").exists())

    def test_missing_rules_folder_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out, rules_dir = self._project(tmp, {})
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(r.main([str(root), "--rules", str(root / "nope")]), 1)


if __name__ == "__main__":
    unittest.main()
