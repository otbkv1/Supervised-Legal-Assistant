# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for the bundled rule packs (skills/legal-pages-check/rules/). Inputs are made up."""

import datetime
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "legal-pages-check"
sys.path.insert(0, str(SKILL / "scripts"))

import lpc_common as c  # noqa: E402
import rules_check as r  # noqa: E402

TODAY = datetime.date(2026, 12, 1)


def load(name):
    return json.loads((SKILL / "rules" / name).read_text(encoding="utf-8"))


def item(category, name):
    return c.InventoryItem.make(category, name, "app.js", 3, name).to_dict()


def run(pack, items=(), text="We care about your privacy.", facts=None):
    claims = {"claims": [], "pages": [{"file": "privacy.md"}]}
    return r.check_rules([(pack, "p.json")], facts or {}, {"items": list(items)}, claims,
                         {"privacy.md": [(1, text)]}, TODAY)


class ConsistencyPackTests(unittest.TestCase):
    def setUp(self):
        self.pack = load("consistency.json")

    def test_is_a_valid_consistency_pack_that_claims_no_law(self):
        self.assertEqual(self.pack["kind"], "consistency")
        self.assertEqual(r.validate_pack(self.pack, TODAY), [])
        for rule in self.pack["rules"]:
            self.assertEqual(rule["status"], "unchecked", rule["id"])
            self.assertTrue(rule["id"].startswith("consistency."), rule["id"])

    def test_unnamed_category_gives_consider_only(self):
        out = run(self.pack, [item("analytics", "Plausible"), item("advertising", "AdMob")])
        checks = {f["check"].rsplit(".", 1)[0] for f in out["findings"]}
        self.assertIn("consistency.analytics-not-mentioned", checks)
        self.assertIn("consistency.advertising-not-mentioned", checks)
        self.assertEqual({f["tier"] for f in out["findings"]}, {"consider"})

    def test_named_category_gives_nothing(self):
        out = run(self.pack, [item("analytics", "Plausible")], text="We use analytics to count visits.")
        checks = {f["check"].rsplit(".", 1)[0] for f in out["findings"]}
        self.assertNotIn("consistency.analytics-not-mentioned", checks)

    def test_nothing_in_the_project_gives_nothing(self):
        self.assertEqual(run(self.pack)["findings"], [])


class AllPacksTests(unittest.TestCase):
    def test_every_bundled_pack_is_valid_and_unchecked_never_gives_missing(self):
        for path in sorted((SKILL / "rules").glob("*.json")):
            pack = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(r.validate_pack(pack, TODAY), [], path.name)
            for rule in pack["rules"]:
                if rule["status"] == "unchecked":
                    unchecked = {**pack, "rules": [rule]}
                    out = r.check_rules([(unchecked, path.name)], {}, {"items": []}, {"claims": [], "pages": []},
                                        {}, TODAY)
                    self.assertNotIn("missing", {f["tier"] for f in out["findings"]}, rule["id"])


if __name__ == "__main__":
    unittest.main()
