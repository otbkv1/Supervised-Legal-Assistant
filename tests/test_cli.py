# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for skills/legal-pages-check/scripts/lpc.py, the single command-line entry.

The small project built here is made up for the test.
"""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "legal-pages-check" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import lpc  # noqa: E402

SUBCOMMANDS = ["inventory", "claims", "compare", "rules", "cite", "fix", "report", "diff", "all", "ledger", "packet"]
OUTPUTS = ["inventory.json", "claims.json", "compare.json", "rules.json", "fixes.json", "LEGAL-REVIEW.md",
           "findings.json"]


def project(tmp):
    root = Path(tmp) / "demo"
    root.mkdir()
    (root / "README.md").write_text("Made-up project for a test.\n", encoding="utf-8")
    (root / "privacy.md").write_text("# Privacy\n\nWe do not use cookies. Last updated: June 1, 2026.\n"
                                     "Contact us using our contact form.\n", encoding="utf-8")
    (root / "index.html").write_text('<a href="/privacy">Privacy</a>\n'
                                     '<script src="https://www.googletagmanager.com/gtag/js"></script>\n',
                                     encoding="utf-8")
    return root


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = lpc.main(args)
    return code, out.getvalue(), err.getvalue()


class HelpTests(unittest.TestCase):
    def test_help_lists_every_subcommand(self):
        code, out, _ = run(["--help"])
        self.assertEqual(code, 0)
        for name in SUBCOMMANDS:
            self.assertIn(name, out)

    def test_unknown_or_missing_subcommand_is_usage_error(self):
        self.assertEqual(run(["fly"])[0], 1)
        self.assertEqual(run([])[0], 1)


class AllTests(unittest.TestCase):
    def test_all_writes_every_output_and_finds_the_planted_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = project(tmp)
            out = Path(tmp) / "review"
            code, text, err = run(["all", str(root), "--out", str(out)])
            self.assertEqual(code, 0, err)
            for name in OUTPUTS:
                self.assertTrue((out / name).is_file(), name)
            rows = json.loads((out / "findings.json").read_text(encoding="utf-8"))
            self.assertIn("cmp-no-cookies-vs-analytics", [f["check"] for f in rows])
            self.assertFalse((root / "legal-review").exists())
            self.assertFalse((out / "approvals.json").exists())
            self.assertEqual(run(["all", str(root), "--out", str(out)])[0], 3)
            self.assertEqual(run(["all", str(root), "--out", str(out), "--force"])[0], 0)

    def test_steps_one_by_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = project(tmp)
            for step in ("inventory", "claims", "compare", "rules", "fix", "report"):
                self.assertEqual(run([step, str(root)])[0], 0, step)
            self.assertTrue((root / "legal-review" / "LEGAL-REVIEW.md").is_file())
            code, _, _ = run(["ledger", "init", str(root)])
            self.assertEqual(code, 0)
            self.assertEqual(run(["ledger", "propose", str(root), "--all"])[0], 0)
            self.assertEqual(run(["packet", str(root)])[0], 0)
            findings = root / "legal-review" / "findings.json"
            code, out, _ = run(["diff", str(findings), str(findings)])
            self.assertEqual(code, 0)
            self.assertIn("Resolved: 0", out)

    def test_cite_on_a_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "packs"
            folder.mkdir()
            (folder / "p.json").write_text(json.dumps({"rules": [{"text": "See 16 CFR 312.4."}]}), encoding="utf-8")
            empty = Path(tmp) / "no-sources"
            empty.mkdir()
            code, out, _ = run(["cite", "--rules", str(folder), "--sources", str(empty)])
            self.assertEqual(code, 0)
            self.assertIn("source not bundled", out)

    def test_bad_project_folder(self):
        self.assertEqual(run(["all", "/nonexistent/folder/x"])[0], 1)


if __name__ == "__main__":
    unittest.main()
