# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for skills/legal-pages-check/scripts/lawyerpacket.py (spec section 13.5).

Every finding, fact and name here is made up for the test.
"""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "legal-pages-check" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tools"))

import lpc_common as c  # noqa: E402
import ledger  # noqa: E402
import lawyerpacket  # noqa: E402
import check_wording  # noqa: E402

DAY = date(2026, 12, 1)


def finding(tier, key, flagged, project=(), rule=None):
    fix = {"page_draft": f"Draft clause {key}.", "lawyer_check": flagged,
           "lawyer_check_reason": f"A lawyer should check this draft because question {key}." if flagged else ""}
    return c.Finding.make(tier, "cmp-test", f"Title {key}", f"Why {key}.", key, "privacy.md",
                          evidence={"pages": [{"file": "privacy.md", "line": 3, "sentence": f"Sentence {key}."}],
                                    "project": list(project)}, rule=rule, fix=fix).to_dict()


MANY = [{"file": "app.js", "line": n, "snippet": f"line {n}"} for n in range(1, 16)]
SECRET = [{"file": ".env", "line": 1, "snippet": "TOKEN=[REDACTED]"}]
RULE = {"id": "test.rule", "status": "unchecked", "source_url": "https://example.test/rule", "last_checked": ""}
A = finding("lawyer", "a", True, MANY + SECRET, RULE)
B = finding("consider", "b", False)
C = finding("lawyer", "c", True)
D = finding("lawyer", "d", True)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.out = self.root / "legal-review"
        self.out.mkdir()
        c.write_json(self.out / "findings.json", [A, B, C, D])
        c.write_json(self.out / "facts.json", {"operator_name": "Example Notes", "user_regions": ["US", "EU"]})
        ledger.init(self.out)
        ledger.propose(self.out, [A["id"], B["id"], C["id"], D["id"]], DAY)
        ledger.record(self.out, C["id"], "lawyer_checked", "Ana Example", "owner", "As stated.", False, DAY)
        ledger.record(self.out, D["id"], "rejected", "Ana Example", "owner", "As stated.", False, DAY)

    def tearDown(self):
        self.tmp.cleanup()

    def build(self):
        return lawyerpacket.build_packet(self.out, None, DAY)


class FactsFileTests(Base):
    """B3: a facts.json planted as a link, or holding keys the intake never asks, must not reach the packet."""

    def test_linked_facts_file_is_refused(self):
        secret = self.root / "secret.json"
        secret.write_text('{"operator_name": "LINKED-SENTINEL-3318"}', encoding="utf-8")
        (self.out / "facts.json").unlink()
        (self.out / "facts.json").symlink_to(secret)
        with self.assertRaises(c.Refused):
            self.build()

    def test_unknown_facts_are_refused(self):
        c.write_json(self.out / "facts.json", {"operator_name": "Example Notes", "pasted": "UNKNOWN-SENTINEL"})
        with self.assertRaises(c.InvalidData):
            self.build()


class ContentTests(Base):
    def test_only_needs_lawyer_items(self):
        text = self.build()
        self.assertIn(A["id"], text)
        for other in (B, C, D):
            self.assertNotIn(other["id"], text)

    def test_opening_notice_facts_and_ledger_notice(self):
        text = self.build()
        opening = text.split("## Project facts")[0]
        for words in ("prepared by an AI tool", "not by a lawyer", "not legal advice", "must check every rule and source"):
            self.assertIn(words, opening)
        self.assertIn(c.LEDGER_NOTICE, opening)
        facts = text.split("## Project facts")[1].split("## Item")[0]
        self.assertIn("operator_name: Example Notes", facts)
        self.assertIn("user_regions: US, EU", facts)

    def test_item_parts(self):
        text = self.build()
        item = text.split(f"## Item {A['id']}")[1]
        self.assertIn("question a", item)
        self.assertIn("`privacy.md:3`", item)
        self.assertIn("Draft clause a.", item)
        self.assertIn("test.rule", item)
        self.assertIn("https://example.test/rule", item)
        self.assertIn("unchecked", item)
        self.assertIn("What was not examined", item)
        self.assertIn("Lawyer's notes", item)

    def test_secret_files_never_shown_and_ten_lines_per_file(self):
        text = self.build()
        self.assertNotIn("TOKEN", text)
        self.assertNotIn("`.env:1`", text)
        self.assertEqual(text.count("`app.js:"), 10)

    def test_wording_scan_passes(self):
        self.assertEqual(check_wording.check_text(self.build()), [])

    def test_no_items(self):
        ledger.record(self.out, A["id"], "rejected", "Ana Example", "owner", "As stated.", False, DAY)
        text = self.build()
        self.assertIn("No items are marked for a lawyer.", text)


class CliTests(Base):
    def test_writes_refuses_overwrite_and_broken_ledger(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(lawyerpacket.main([str(self.root)]), 0)
            self.assertTrue((self.out / "LAWYER-PACKET.md").is_file())
            self.assertEqual(lawyerpacket.main([str(self.root)]), 3)
            path = self.out / "approvals.json"
            path.write_text(path.read_text(encoding="utf-8").replace("As stated.", "As changed."), encoding="utf-8")
            self.assertEqual(lawyerpacket.main([str(self.root), "--force"]), 2)

    def test_no_ledger_is_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(lawyerpacket.main([tmp]), 1)


if __name__ == "__main__":
    unittest.main()
