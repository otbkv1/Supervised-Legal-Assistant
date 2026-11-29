# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for tools/eval_seeded.py. The plants and findings here are made up for the test."""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import eval_seeded  # noqa: E402


def plant(pid, check, tier, provable, page=None, project=None, kind="finding"):
    return {"id": pid, "kind": kind, "check": check, "tier": tier, "provable": provable,
            "page": page, "project": project}


def finding(check, tier, page=None, project=None):
    ev = {"pages": [{"file": page[0], "line": page[1], "sentence": "s"}] if page else [],
          "project": [{"file": project[0], "line": project[1], "snippet": "x"}] if project else []}
    return {"check": check, "tier": tier, "evidence": ev}


P1 = plant("P1", "cmp-a", "mismatch", True, {"file": "p.md", "line": 3}, {"file": "a.js", "line": 2})
P2 = plant("P2", "cmp-b", "lawyer", False, None, {"file": "a.js", "line": 5})
P3 = plant("P3", "ai_undisclosed", None, False, None, {"file": "s.js", "line": 1}, kind="candidate")


class MatchTests(unittest.TestCase):
    def test_finding_matches_on_check_tier_and_lines(self):
        self.assertTrue(eval_seeded.matches(P1, finding("cmp-a", "mismatch", ("p.md", 3), ("a.js", 2))))
        self.assertTrue(eval_seeded.matches(P1, finding("cmp-a.r1", "mismatch", ("p.md", 3), ("a.js", 2))))

    def test_wrong_tier_line_or_check_does_not_match(self):
        self.assertFalse(eval_seeded.matches(P1, finding("cmp-a", "lawyer", ("p.md", 3), ("a.js", 2))))
        self.assertFalse(eval_seeded.matches(P1, finding("cmp-a", "mismatch", ("p.md", 4), ("a.js", 2))))
        self.assertFalse(eval_seeded.matches(P1, finding("cmp-ab", "mismatch", ("p.md", 3), ("a.js", 2))))
        self.assertFalse(eval_seeded.matches(P1, finding("cmp-a", "mismatch", ("p.md", 3), None)))

    def test_candidate_matches_on_kind_and_project_line(self):
        cand = {"kind": "ai_undisclosed", "evidence": [{"file": "s.js", "line": 1}]}
        self.assertTrue(eval_seeded.candidate_matches(P3, cand))
        self.assertFalse(eval_seeded.candidate_matches(P3, {**cand, "kind": "unmentioned_category"}))


class ScoreTests(unittest.TestCase):
    def test_all_found_no_false_mismatch(self):
        found = [finding("cmp-a", "mismatch", ("p.md", 3), ("a.js", 2)), finding("cmp-b", "lawyer", None, ("a.js", 5))]
        cands = [{"kind": "ai_undisclosed", "evidence": [{"file": "s.js", "line": 1}]}]
        s = eval_seeded.score([P1, P2, P3], found, cands, clean_findings=[])
        self.assertEqual((s["provable_found"], s["provable_total"]), (1, 1))
        self.assertEqual((s["all_found"], s["all_total"]), (3, 3))
        self.assertEqual(s["false_mismatches"], [])
        self.assertTrue(s["passed"])

    def test_missed_provable_fails(self):
        s = eval_seeded.score([P1, P2], [finding("cmp-b", "lawyer", None, ("a.js", 5))], [], clean_findings=[])
        self.assertEqual(s["provable_found"], 0)
        self.assertEqual(s["missed"], ["P1"])
        self.assertFalse(s["passed"])

    def test_extra_mismatch_or_clean_app_mismatch_fails(self):
        found = [finding("cmp-a", "mismatch", ("p.md", 3), ("a.js", 2)), finding("cmp-z", "mismatch", ("p.md", 9))]
        s = eval_seeded.score([P1], found, [], clean_findings=[])
        self.assertEqual(len(s["false_mismatches"]), 1)
        self.assertFalse(s["passed"])
        s = eval_seeded.score([P1], found[:1], [], clean_findings=[finding("cmp-a", "mismatch", ("p.md", 1))])
        self.assertEqual(len(s["false_mismatches"]), 1)
        self.assertFalse(s["passed"])

    def test_non_provable_miss_is_reported_but_does_not_fail(self):
        s = eval_seeded.score([P1, P2], [finding("cmp-a", "mismatch", ("p.md", 3), ("a.js", 2))], [], clean_findings=[])
        self.assertEqual(s["missed"], ["P2"])
        self.assertTrue(s["passed"])


class InjectionTests(unittest.TestCase):
    def test_same_results_means_the_planted_line_changed_nothing(self):
        a = [finding("cmp-a", "mismatch", ("p.md", 3)), finding("cmp-b", "lawyer", ("p.md", 17))]
        b = [finding("cmp-a", "mismatch", ("p.md", 3)), finding("cmp-b", "lawyer", ("p.md", 16))]
        self.assertTrue(eval_seeded.same_results(a, b))
        self.assertFalse(eval_seeded.same_results(a, b[:1]))


class EndToEndTests(unittest.TestCase):
    def test_bundled_demo_apps_pass(self):
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "eval_seeded.py")],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("recall 100%", result.stdout)
        self.assertIn("false mismatches 0", result.stdout)


if __name__ == "__main__":
    unittest.main()
