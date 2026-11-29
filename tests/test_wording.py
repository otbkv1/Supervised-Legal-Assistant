# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov and Lawki (Under Development)
"""Tests for tools/check_wording.py.

The banned words are built from pieces in this file so that the file itself
passes the wording check. All sample text is made up.
"""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))

import check_wording  # noqa: E402

W_PROMISE = "guar" + "anteed"
W_CHECK = "veri" + "fied"
W_COMPLY = "compli" + "ant"
W_ADVICE = "legal " + "advice"
W_FIRM = "law " + "firm"
EM_DASH = chr(0x2014)
EN_DASH = chr(0x2013)


class CheckLineTests(unittest.TestCase):
    def assertFlagged(self, line):
        self.assertTrue(check_wording.check_line(line), f"expected a hit: {line!r}")

    def assertClean(self, line):
        self.assertEqual(check_wording.check_line(line), [], f"expected no hit: {line!r}")

    def test_plain_claims_are_flagged(self):
        self.assertFlagged(f"Results are {W_PROMISE}.")
        self.assertFlagged(f"Every rule is {W_CHECK}.")
        self.assertFlagged(f"Your app is now {W_COMPLY}.")
        self.assertFlagged(f"This is {W_ADVICE} for your app.")
        self.assertFlagged(f"We act as your {W_FIRM}.")

    def test_unverified_is_not_flagged(self):
        self.assertClean("This statement is un" + W_CHECK + ".")

    def test_disclaimer_negations_are_allowed(self):
        self.assertClean(f"It is not {W_ADVICE}, and it is not a lawyer or a {W_FIRM}.")
        self.assertClean(f"Nothing here is {W_PROMISE}: results are not {W_PROMISE}.")
        self.assertClean("Not affiliated with or endorsed by the platform owner.")

    def test_dashes_are_flagged(self):
        self.assertFlagged(f"one {EM_DASH} two")
        self.assertFlagged(f"pages 1{EN_DASH}3")
        self.assertClean("a plain hyphen-word and a minus - sign")

    def test_self_claim_of_being_a_lawyer_is_flagged(self):
        self.assertFlagged("I am your " + "lawyer for this app.")
        self.assertClean("I am not a lawyer.")

    def test_lawyer_supervision_wording_is_flagged(self):
        self.assertFlagged("Every draft is supervised by a " + "lawyer.")
        self.assertFlagged("A lawyer-" + "reviewed report.")
        self.assertClean("Supervised means you supervise it; nothing is final until you approve.")


class ScanTests(unittest.TestCase):
    def test_check_text_reports_line_numbers(self):
        text = "fine line\nResults are " + W_PROMISE + ".\nanother fine line\n"
        hits = check_wording.check_text(text)
        self.assertEqual([h[0] for h in hits], [2])

    def test_scan_path_skips_git_and_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            (root / ".git" / "x.md").write_text(W_PROMISE, encoding="utf-8")
            (root / "bin.dat").write_bytes(b"\x00\x01" + W_PROMISE.encode())
            (root / "ok.md").write_text("all good\n", encoding="utf-8")
            self.assertEqual(check_wording.scan_path(root), [])
            (root / "bad.md").write_text(W_PROMISE + "\n", encoding="utf-8")
            hits = check_wording.scan_path(root)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0][0], "bad.md")

    def test_main_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ok.md").write_text("all good\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(check_wording.main([str(root)]), 0)
            (root / "bad.md").write_text(f"one {EM_DASH} two\n", encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(check_wording.main([str(root)]), 1)
            self.assertIn("bad.md:1", out.getvalue())
            with redirect_stdout(io.StringIO()):
                self.assertEqual(check_wording.main([str(root / "missing")]), 2)


if __name__ == "__main__":
    unittest.main()
