# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for skills/legal-pages-check/scripts/citecheck.py.

The excerpt files here are made up for the test; their text is invented and is not a real
law. Citation numbers are used only as shapes to match.
"""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "legal-pages-check" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import citecheck  # noqa: E402

EXCERPT = """Source: https://example.test/title-16/part-312
Title: Made-up excerpt for tests
Read: 2026-11-29
Reuse: test fixture
Cites: 16 CFR 312.10; 16 CFR 312.4
---
The operator must keep a written data retention policy that sets out a timeframe for deletion.
"""
EXCERPT_EU = """Source: https://example.test/eu
Title: Made-up EU excerpt for tests
Read: 2026-11-29
Reuse: test fixture
Cites: Article 13 GDPR
---
The controller shall provide the identity and the contact details of the controller.
"""


def sources(tmp):
    folder = Path(tmp) / "sources"
    folder.mkdir()
    (folder / "test-cfr.txt").write_text(EXCERPT, encoding="utf-8")
    (folder / "test-eu.txt").write_text(EXCERPT_EU, encoding="utf-8")
    return citecheck.load_sources(folder)


class FinderTests(unittest.TestCase):
    def test_finds_common_shapes(self):
        text = ("See 15 U.S.C. § 8403 and 16 C.F.R. 312.10, Cal. Bus. & Prof. Code § 22575, "
                "Civil Code section 1798.100, Utah Code 13-77-103, Article 13(1) of the GDPR, "
                "Art. 50 of Regulation (EU) 2024/1689, PECR regulation 6, and Section 5 of the FTC Act.")
        keys = [(k, p) for k, p, _ in citecheck.find_citations(text)]
        self.assertEqual(keys, [("usc-15", "8403"), ("cfr-16", "312.10"), ("ca-bpc", "22575"),
                                ("ca-civ", "1798.100"), ("ut-code", "13-77-103"), ("eu-2016/679", "13"),
                                ("eu-2024/1689", "50"), ("uk-pecr", "6"), ("act-ftc act", "5")])

    def test_spacing_and_symbols_are_normalized(self):
        a = citecheck.find_citations("16 CFR 312.10")
        b = citecheck.find_citations("16  C.F.R.  §§ 312.10")
        self.assertEqual([(k, p) for k, p, _ in a], [(k, p) for k, p, _ in b])

    def test_plain_text_has_no_citations(self):
        self.assertEqual(citecheck.find_citations("We keep data for 30 days. See section 4 below."), [])


class CheckTests(unittest.TestCase):
    def test_real_citation_in_bundled_excerpt_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = citecheck.check_text("Per 16 CFR 312.10, keep a retention policy.", sources(tmp))
        self.assertEqual([(r["text"], r["result"], r["excerpt"]) for r in rows],
                         [("16 CFR 312.10", "found", "test-cfr.txt")])

    def test_made_up_section_of_a_bundled_source_is_not_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = citecheck.check_text("Per 16 CFR 312.99, operators must do more.", sources(tmp))
        self.assertEqual([r["result"] for r in rows], ["not found"])

    def test_source_not_bundled(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = citecheck.check_text("Under 15 U.S.C. 8403 the seller must disclose terms.", sources(tmp))
        self.assertEqual([r["result"] for r in rows], ["source not bundled"])

    def test_subsection_matches_its_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = citecheck.check_text("GDPR Article 13(1)(a) asks for the identity.", sources(tmp))
        self.assertEqual([r["result"] for r in rows], ["found"])

    def test_quotations_next_to_a_citation(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = sources(tmp)
            good = citecheck.check_text('16 CFR 312.10 says keep "a written data retention policy that sets out".', src)
            bad = citecheck.check_text('16 CFR 312.10 says "delete everything within one day of collection".', src)
            loose = citecheck.check_text('Your page says "we never collect any data at all".', src)
        self.assertEqual([(r["kind"], r["result"]) for r in good], [("citation", "found"), ("quotation", "found")])
        self.assertEqual([(r["kind"], r["result"]) for r in bad], [("citation", "found"), ("quotation", "not found")])
        self.assertEqual(loose, [])

    def test_curly_quotes_and_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = citecheck.check_text("Article 13 GDPR: “The Identity and the Contact Details”.", sources(tmp))
        self.assertEqual([r["result"] for r in rows], ["found", "found"])


class SourceFileTests(unittest.TestCase):
    def test_header_is_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "bad.txt").write_text("no header here\n", encoding="utf-8")
            with self.assertRaises(citecheck.c.InvalidData):
                citecheck.load_sources(folder)


class CliTests(unittest.TestCase):
    def test_reports_and_json_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            sources(tmp)
            root = Path(tmp)
            (root / "report.md").write_text("Line one.\nPer 16 CFR 312.99 do this.\n", encoding="utf-8")
            (root / "pack.json").write_text(json.dumps({"rules": [{"text": "See 16 CFR 312.4."}]}), encoding="utf-8")
            with redirect_stdout(io.StringIO()) as buf:
                code = citecheck.main([str(root / "report.md"), str(root / "pack.json"),
                                       "--sources", str(root / "sources"), "--json"])
            self.assertEqual(code, 0)
            rows = json.loads(buf.getvalue())["citations"]
            self.assertEqual([(r["file"], r["line"], r["result"]) for r in rows],
                             [("report.md", 2, "not found"), ("pack.json", 0, "found")])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(citecheck.main([str(root / "report.md"), "--sources", str(root / "sources"),
                                                 "--strict"]), 2)

    def test_summary_uses_plain_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            sources(tmp)
            root = Path(tmp)
            (root / "report.md").write_text("Per 16 CFR 312.10 keep a policy.\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()) as buf:
                citecheck.main([str(root / "report.md"), "--sources", str(root / "sources")])
            text = buf.getvalue().lower()
            self.assertIn("found in the bundled source", text)
            self.assertNotIn("verif" + "ied", text)

    def test_missing_file_is_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(citecheck.main([str(Path(tmp) / "nope.md")]), 1)


if __name__ == "__main__":
    unittest.main()
