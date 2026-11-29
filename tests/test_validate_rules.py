# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for tools/validate_rules.py. The packs and excerpts here are made up for the test."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "skills" / "legal-pages-check" / "scripts"))

import validate_rules  # noqa: E402

EXCERPT = "Source: https://example.test/x\nTitle: Made up\nRead: 2026-11-29\nReuse: test\nCites: 16 CFR 312.10\n---\nText.\n"


def rule(excerpt, status="checked"):
    return {"id": "test.r", "title": "T", "jurisdiction": "TEST", "applies_when": {"all": [], "any": []},
            "requirements": [{"id": "r1", "text": "Plain words.", "tier_if_unmet": "missing", "excerpt": excerpt,
                              "check": {"type": "claim_present", "claim": "contact"}}],
            "source": {"url": "https://example.test/x", "title": "T", "retrieved": "2026-11-29", "reuse_basis": "t"},
            "status": status, "last_checked": "2026-11-29" if status == "checked" else None,
            "checked_by": "test" if status == "checked" else None}


def skill(tmp, excerpt, extra_source=None):
    folder = Path(tmp) / "skill"
    (folder / "rules").mkdir(parents=True)
    (folder / "sources").mkdir()
    (folder / "sources" / "x.txt").write_text(EXCERPT, encoding="utf-8")
    if extra_source:
        (folder / "sources" / "bad.txt").write_text(extra_source, encoding="utf-8")
    pack = {"pack": "t", "version": "2026-11-29", "kind": "law", "rules": [rule(excerpt)]}
    (folder / "rules" / "t.json").write_text(json.dumps(pack), encoding="utf-8")
    return folder


def run(folder):
    with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
        code = validate_rules.main([str(folder)])
    return code, out.getvalue()


class ValidateRulesTests(unittest.TestCase):
    def test_good_skill_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run(skill(tmp, "sources/x.txt"))[0], 0)
            self.assertEqual(run(skill(Path(tmp) / "b", "not bundled (platform policy: paraphrase only)"))[0], 0)

    def test_bad_copies_fail(self):
        cases = ["sources/missing.txt", "not bundled", "", "../outside.txt"]
        for excerpt in cases:
            with tempfile.TemporaryDirectory() as tmp:
                code, out = run(skill(tmp, excerpt))
                self.assertEqual(code, 1, excerpt)
                self.assertIn("test.r", out)

    def test_bad_excerpt_file_and_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run(skill(tmp, "sources/x.txt", "no header"))[0], 1)
        with tempfile.TemporaryDirectory() as tmp:
            big = EXCERPT + "x" * (21 * 1024)
            self.assertEqual(run(skill(tmp, "sources/x.txt", big))[0], 1)

    def test_pack_schema_problem_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = skill(tmp, "sources/x.txt")
            path = folder / "rules" / "t.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["rules"][0]["source"]["url"] = "http://example.test/x"
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(run(folder)[0], 1)

    def test_unchecked_rule_may_only_declare_consider(self):
        for tier, want in (("consider", 0), ("lawyer", 1), ("missing", 1)):
            with tempfile.TemporaryDirectory() as tmp:
                folder = skill(tmp, "sources/x.txt")
                path = folder / "rules" / "t.json"
                data = json.loads(path.read_text(encoding="utf-8"))
                data["rules"][0].update(status="unchecked", last_checked=None, checked_by=None)
                data["rules"][0]["requirements"][0]["tier_if_unmet"] = tier
                path.write_text(json.dumps(data), encoding="utf-8")
                code, out = run(folder)
                self.assertEqual(code, want, (tier, out))

    def test_bundled_skill_passes(self):
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "validate_rules.py")],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
