# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for skills/legal-pages-check/scripts/compare.py.

Every inventory item, claim and page here is made up for the test.
"""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "legal-pages-check" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import lpc_common as c  # noqa: E402
import compare  # noqa: E402

TODAY = date(2026, 12, 1)
PAGE = "privacy.md"


def item(category, name, file="app.js", line=1):
    return c.InventoryItem.make(category, name, file, line, f"{name} here").to_dict()


def claim(type_, polarity="statement", sentence="A sentence.", value=None, qualified=False, file=PAGE, line=3):
    return c.Claim.make(type_, polarity, file, line, sentence, value, qualified).to_dict()


def inventory(*items):
    return {"coverage": {}, "files_scanned": 1, "items": list(items), "not_opened": [], "root": ".",
            "third_party_domains": []}


def claims(*rows, pages=(PAGE,), leftovers=()):
    return {"claims": list(rows), "coverage": {"auto_detected": True, "not_analyzed": [], "pages_found": len(pages)},
            "leftovers": list(leftovers),
            "pages": [{"file": p, "language_guess": "en", "sentences": 10, "title_guess": ""} for p in pages]}


BASE = (claim("contact", value="a form", sentence="Use our contact form."),
        claim("effective_date", value={"iso": "2026-06-01", "text": "June 1, 2026"}, sentence="Effective June 1, 2026."))
LINK = item("legal_link", "link to /privacy", "footer.html", 4)


def run(inv_items=(), claim_rows=(), facts=None, **kw):
    inv = inventory(LINK, *inv_items)
    return compare.compare(inv, claims(*BASE, *claim_rows, **kw), facts or {}, TODAY)


def by_check(result, check):
    return [f for f in result["findings"] if f["check"] == check]


class CookieAndTrackingTests(unittest.TestCase):
    def test_no_cookies_with_analytics_is_a_mismatch(self):
        out = run([item("analytics", "Google Analytics", "index.html", 7)],
                  [claim("no_cookies", "denial", "We do not use cookies.")])
        found = by_check(out, "cmp-no-cookies-vs-analytics")
        self.assertEqual(len(found), 1)
        f = found[0]
        self.assertEqual(f["tier"], "mismatch")
        self.assertTrue(f["id"].startswith("M-"))
        self.assertEqual(f["evidence"]["pages"][0], {"file": PAGE, "line": 3, "sentence": "We do not use cookies."})
        self.assertEqual(f["evidence"]["project"][0]["file"], "index.html")
        self.assertEqual(f["evidence"]["project"][0]["line"], 7)

    def test_no_tracking_with_cookie_code_only_is_not_flagged(self):
        out = run([item("cookies", "server sets a cookie")], [claim("no_tracking", "denial", "We do not track you.")])
        self.assertEqual(by_check(out, "cmp-no-cookies-vs-analytics"), [])

    def test_qualified_denial_is_never_a_mismatch(self):
        out = run([item("analytics", "Google Analytics")],
                  [claim("no_cookies", "denial", "We do not use cookies except for sign-in.", qualified=True)])
        found = by_check(out, "cmp-no-cookies-vs-analytics")
        self.assertEqual([f["tier"] for f in found], ["lawyer"])

    def test_statement_or_no_code_gives_nothing(self):
        out = run([item("analytics", "Google Analytics")], [claim("no_cookies", "statement", "We use cookies.")])
        self.assertEqual(by_check(out, "cmp-no-cookies-vs-analytics"), [])
        out = run([], [claim("no_cookies", "denial", "We do not use cookies.")])
        self.assertEqual(by_check(out, "cmp-no-cookies-vs-analytics"), [])

    def test_ids_are_stable_across_runs_and_lines(self):
        a = run([item("analytics", "Google Analytics")], [claim("no_cookies", "denial", "We do not use cookies.")])
        b = run([item("analytics", "Google Analytics", line=40)],
                [claim("no_cookies", "denial", "We do not use cookies.", line=9)])
        self.assertEqual(by_check(a, "cmp-no-cookies-vs-analytics")[0]["id"],
                         by_check(b, "cmp-no-cookies-vs-analytics")[0]["id"])


class CollectionSharingAgeTests(unittest.TestCase):
    def test_no_collection_with_email_form_is_a_mismatch(self):
        out = run([item("form_field", "email field", "signup.html", 12), item("form_field", "password field")],
                  [claim("no_collection", "denial", "We do not collect personal information.")])
        found = by_check(out, "cmp-no-collect-vs-forms")
        self.assertEqual([f["tier"] for f in found], ["mismatch"])
        self.assertEqual([p["file"] for p in found[0]["evidence"]["project"]], ["signup.html"])

    def test_password_only_form_is_not_personal_data_for_this_check(self):
        out = run([item("form_field", "password field")],
                  [claim("no_collection", "denial", "We do not collect personal information.")])
        self.assertEqual(by_check(out, "cmp-no-collect-vs-forms"), [])

    def test_no_sharing_with_widget_not_named_is_for_a_lawyer(self):
        out = run([item("support_widget", "Intercom")], [claim("no_sharing", "denial", "We never share your data.")])
        self.assertEqual([f["tier"] for f in by_check(out, "cmp-no-sharing-vs-sdks")], ["lawyer"])

    def test_no_sharing_with_provider_named_gives_nothing(self):
        out = run([item("support_widget", "Intercom")],
                  [claim("no_sharing", "denial", "We never share your data."),
                   claim("named_third_party", value="Intercom", sentence="We use Intercom for support.")])
        self.assertEqual(by_check(out, "cmp-no-sharing-vs-sdks"), [])

    def test_min_age_with_birth_field_is_for_a_lawyer(self):
        out = run([item("form_field", "date of birth field", "signup.html", 14),
                   item("age_signal", "date of birth field", "signup.html", 14)],
                  [claim("min_age", value=13, sentence="Not for children under 13.")])
        found = by_check(out, "cmp-min-age-vs-form")
        self.assertEqual([f["tier"] for f in found], ["lawyer"])

    def test_birth_field_and_silent_pages_is_for_a_lawyer(self):
        out = run([item("age_signal", "date of birth field", "signup.html", 14)])
        found = by_check(out, "cmp-min-age-vs-form")
        self.assertEqual([f["tier"] for f in found], ["lawyer"])
        self.assertEqual(found[0]["evidence"]["pages"], [])


class RetentionDeletionTests(unittest.TestCase):
    def test_retention_days_differ_is_a_mismatch(self):
        out = run([item("retention", "retention setting: 365 days", "config.py", 2)],
                  [claim("retention_days", "promise", "We keep notes for 30 days.", {"amount": 30, "unit": "days"})])
        found = by_check(out, "cmp-retention")
        self.assertEqual([f["tier"] for f in found], ["mismatch"])
        self.assertIn("365", found[0]["why"])

    def test_retention_same_value_or_convertible_gives_nothing(self):
        out = run([item("retention", "retention setting: 30 days")],
                  [claim("retention_days", "promise", "We keep notes for 30 days.", {"amount": 30, "unit": "days"})])
        self.assertEqual(by_check(out, "cmp-retention"), [])
        out = run([item("retention", "retention setting: 2 weeks")],
                  [claim("retention_days", "promise", "Kept for 14 days.", {"amount": 14, "unit": "days"})])
        self.assertEqual(by_check(out, "cmp-retention"), [])

    def test_retention_unknown_unit_or_many_page_values_is_for_a_lawyer(self):
        out = run([item("retention", "retention setting: 90 (unit not stated)")],
                  [claim("retention_days", "promise", "Kept for 30 days.", {"amount": 30, "unit": "days"})])
        self.assertEqual([f["tier"] for f in by_check(out, "cmp-retention")], ["lawyer"])
        out = run([item("retention", "retention setting: 365 days")],
                  [claim("retention_days", "promise", "Logs: 90 days.", {"amount": 90, "unit": "days"}),
                   claim("retention_days", "promise", "Notes: 30 days.", {"amount": 30, "unit": "days"})])
        self.assertEqual([f["tier"] for f in by_check(out, "cmp-retention")], ["lawyer"])

    def test_months_against_days_is_not_literal(self):
        out = run([item("retention", "retention setting: 180 days")],
                  [claim("retention_days", "promise", "Kept for 6 months.", {"amount": 6, "unit": "months"})])
        self.assertEqual([f["tier"] for f in by_check(out, "cmp-retention")], ["lawyer"])

    def test_deletion_promise_without_route(self):
        promise = claim("deletion_right", "promise", "You can delete your account at any time.")
        out = run([], [promise])
        self.assertEqual([f["tier"] for f in by_check(out, "cmp-deletion-promise")], ["lawyer"])
        out = run([item("account_deletion", "account deletion route or control")], [promise])
        self.assertEqual(by_check(out, "cmp-deletion-promise"), [])


class StaleLeftoverPageTests(unittest.TestCase):
    def test_named_service_not_used_is_consider(self):
        out = run([item("analytics", "Plausible")],
                  [claim("named_third_party", value="Mixpanel", sentence="We use Mixpanel."),
                   claim("named_third_party", value="Plausible", sentence="We use Plausible.")])
        found = by_check(out, "cmp-named-third-party-unused")
        self.assertEqual([(f["tier"], f["evidence"]["pages"][0]["sentence"]) for f in found],
                         [("consider", "We use Mixpanel.")])

    def test_leftovers_are_mismatches(self):
        left = [{"evidence": {"file": "terms.md", "line": 5, "snippet": "[Company Name] runs this site."},
                 "kind": "placeholder"},
                {"evidence": {"file": "terms.md", "line": 1, "snippet": ""}, "kind": "empty"}]
        out = run(leftovers=left, pages=(PAGE, "terms.md"))
        found = by_check(out, "cmp-leftovers")
        self.assertEqual(sorted(f["tier"] for f in found), ["mismatch", "mismatch"])
        self.assertEqual({f["evidence"]["pages"][0]["file"] for f in found}, {"terms.md"})

    def test_no_contact_is_missing_without_a_law(self):
        inv = inventory(LINK)
        out = compare.compare(inv, claims(BASE[1]), {}, TODAY)
        found = by_check(out, "cmp-no-contact")
        self.assertEqual([f["tier"] for f in found], ["missing"])
        self.assertEqual(found[0]["rule"]["status"], "none")
        self.assertIn("no law", found[0]["why"].lower())

    def test_dates_absent_future_and_old(self):
        inv = inventory(LINK)
        cases = {None: "no effective", "2027-03-01": "future", "2023-01-01": "two years"}
        for iso, word in cases.items():
            rows = [BASE[0]]
            if iso:
                rows.append(claim("effective_date", value={"iso": iso, "text": iso}, sentence=f"Effective {iso}."))
            found = by_check(compare.compare(inv, claims(*rows), {}, TODAY), "cmp-no-date")
            self.assertEqual([f["tier"] for f in found], ["consider"], iso)
            self.assertIn(word, (found[0]["title"] + " " + found[0]["why"]).lower(), iso)
        self.assertEqual(by_check(run(), "cmp-no-date"), [])

    def test_no_link_to_pages_is_consider(self):
        out = compare.compare(inventory(), claims(*BASE), {}, TODAY)
        self.assertEqual([f["tier"] for f in by_check(out, "cmp-links")], ["consider"])
        self.assertEqual(by_check(run(), "cmp-links"), [])

    def test_no_pages_at_all(self):
        out = compare.compare(inventory(), claims(pages=()), {}, TODAY)
        self.assertEqual([f["check"] for f in out["findings"]], ["cmp-no-pages"])
        self.assertEqual(out["findings"][0]["tier"], "consider")


class CandidateTests(unittest.TestCase):
    def test_ai_and_unmentioned_categories_are_candidates_not_findings(self):
        out = run([item("ai", "Anthropic", "chat.js", 3), item("payments", "Stripe")],
                  [claim("named_third_party", value="Stripe", sentence="Payments go through Stripe.")])
        kinds = {(k["kind"], k["category"]) for k in out["candidates"]}
        self.assertIn(("ai_undisclosed", "ai"), kinds)
        self.assertIn(("unmentioned_category", "ai"), kinds)
        self.assertNotIn(("unmentioned_category", "payments"), kinds)
        self.assertFalse(any(f["check"].startswith("cmp-ai") for f in out["findings"]))

    def test_ai_disclosed_is_not_a_candidate(self):
        out = run([item("ai", "Anthropic")],
                  [claim("ai_disclosure", "statement", "Our assistant uses AI.")])
        self.assertNotIn("ai_undisclosed", {k["kind"] for k in out["candidates"]})


class CleanAndShapeTests(unittest.TestCase):
    def test_accurate_pages_give_no_mismatch(self):
        out = run([item("analytics", "Plausible"), item("form_field", "email field"),
                   item("retention", "retention setting: 30 days"), item("account_deletion", "account deletion route")],
                  [claim("named_third_party", value="Plausible", sentence="We use Plausible."),
                   claim("retention_days", "promise", "Kept for 30 days.", {"amount": 30, "unit": "days"}),
                   claim("deletion_right", "promise", "You can delete your account.")])
        self.assertEqual([f for f in out["findings"] if f["tier"] == "mismatch"], [])

    def test_output_is_sorted_and_every_finding_is_valid(self):
        out = run([item("analytics", "Google Analytics"), item("form_field", "email field")],
                  [claim("no_cookies", "denial", "We do not use cookies."),
                   claim("no_collection", "denial", "We do not collect personal information.")])
        order = [compare.TIER_ORDER[f["tier"]] for f in out["findings"]]
        self.assertEqual(order, sorted(order))
        for f in out["findings"]:
            self.assertEqual(set(f), {"check", "citations", "evidence", "fix", "id", "rule", "tier", "title", "why"})
            self.assertEqual(f["fix"]["line"], c.DRAFT_LINE)
        self.assertEqual(len({f["id"] for f in out["findings"]}), len(out["findings"]))
        self.assertIn("cmp-retention", out["checks_run"])


class CliTests(unittest.TestCase):
    def _project(self, tmp):
        root = Path(tmp)
        out = root / "legal-review"
        out.mkdir()
        c.write_json(out / "inventory.json", inventory(item("analytics", "Google Analytics")))
        c.write_json(out / "claims.json", claims(claim("no_cookies", "denial", "We do not use cookies.")))
        return root, out

    def test_writes_compare_json_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out = self._project(tmp)
            with redirect_stdout(io.StringIO()) as buf:
                self.assertEqual(compare.main([str(root)]), 0)
            self.assertIn("Mismatch", buf.getvalue())
            data = json.loads((out / "compare.json").read_text(encoding="utf-8"))
            self.assertEqual(data["findings"][0]["check"], "cmp-no-cookies-vs-analytics")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(compare.main([str(root)]), 3)
                self.assertEqual(compare.main([str(root), "--force"]), 0)

    def test_missing_inputs_and_bad_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(compare.main([str(root)]), 1)
            root, out = self._project(tmp)
            (out / "claims.json").write_text("{not json", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(compare.main([str(root), "--force"]), 2)

    def test_bad_facts_file_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out = self._project(tmp)
            c.write_json(out / "facts.json", {"children_audience": "lots"})
            with redirect_stdout(io.StringIO()):
                self.assertEqual(compare.main([str(root)]), 2)


if __name__ == "__main__":
    unittest.main()
