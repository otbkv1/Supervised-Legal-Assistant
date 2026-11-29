# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov and Lawki (Under Development)
"""Tests for skills/legal-pages-check/scripts/lpc_common.py.

Every project built here is made up for the test. The secret files hold a marker
string; no walker output and no reader result may ever contain it.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "legal-pages-check" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import lpc_common as c  # noqa: E402

MARKER = "MADE-UP-SECRET-MARKER-7731"


def build_project(root: Path) -> None:
    """A made-up project with secrets, skipped folders, odd files and symlinks."""
    (root / "src").mkdir()
    (root / "src" / "app.js").write_text("// made-up app\nfetch('/api')\n", encoding="utf-8")
    (root / "privacy.md").write_text("# Privacy (made up)\nWe do not sell data.\n", encoding="utf-8")
    for name in [".env", ".env.local", "id_rsa", "id_ed25519.pub", "server.pem", "tls.key",
                 "credentials.json", "secrets.yaml", "service-account-prod.json", ".npmrc"]:
        (root / name).write_text(f"{MARKER}\n", encoding="utf-8")
    (root / ".ssh").mkdir()
    (root / ".ssh" / "config").write_text(f"{MARKER}\n", encoding="utf-8")
    (root / "GoogleService-Info.plist").write_text(f"{MARKER}\n", encoding="utf-8")
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "node_modules" / "pkg" / "index.js").write_text(f"{MARKER}\n", encoding="utf-8")
    (root / "legal-review").mkdir()
    (root / "legal-review" / "old.json").write_text(f"{MARKER}\n", encoding="utf-8")
    (root / "logo.png").write_bytes(b"\x89PNG\x00\x00" + MARKER.encode())
    (root / "huge.txt").write_text("x" * (c.MAX_FILE_BYTES + 1), encoding="utf-8")
    (root / "garbled.txt").write_bytes(b"\xff\xfe\xfa" * 400)
    outside = root.parent / (root.name + "-outside")
    outside.mkdir()
    (outside / "leak.txt").write_text(f"{MARKER}\n", encoding="utf-8")
    os.symlink("/etc", root / "etc-link")
    os.symlink(outside / "leak.txt", root / "leak-link.txt")
    os.symlink(root / "privacy.md", root / "inside-link.md")


class DenyListTests(unittest.TestCase):
    def test_denied_names(self):
        for rel in [".env", ".env.production", "a/b/id_rsa", "x.PEM", "k.key", "c.p12", "c.pfx",
                    "a.jks", "a.keystore", "id_ed25519", "v.kdbx", ".npmrc", ".pypirc", ".netrc",
                    "credentials.json", "secrets.txt", "service-account-1.json", "a.mobileprovision",
                    ".ssh/known_hosts", "home/.aws/config", ".gnupg/pubring.kbx"]:
            self.assertTrue(c.is_denied(rel), rel)

    def test_allowed_names(self):
        for rel in ["src/app.js", "privacy.md", "env.md", "docs/secret-sauce-recipe.md.txt.bak",
                    "keys.md", "README.md", "environment.ts"]:
            self.assertFalse(c.is_denied(rel), rel)

    def test_name_only(self):
        self.assertTrue(c.is_name_only("ios/GoogleService-Info.plist"))
        self.assertTrue(c.is_name_only("android/app/google-services.json"))
        self.assertFalse(c.is_name_only("src/app.js"))


class PathTests(unittest.TestCase):
    def test_normalize_rel(self):
        self.assertEqual(c.normalize_rel("a/./b//c.md"), "a/b/c.md")
        self.assertEqual(c.normalize_rel("a\\b.md"), "a/b.md")

    def test_dotdot_and_absolute_are_refused(self):
        for bad in ["../x", "a/../../x", "/etc/passwd", "a/../..", "C:\\x"]:
            with self.assertRaises(c.UnsafePath, msg=bad):
                c.normalize_rel(bad)

    def test_safe_join_stays_inside(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(c.safe_join(root, "a/b.md"), root.resolve() / "a" / "b.md")
            with self.assertRaises(c.UnsafePath):
                c.safe_join(root, "../escape.md")


class WalkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        self.root.mkdir()
        build_project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_walk_lists_only_safe_text_files(self):
        result = c.walk(self.root)
        self.assertEqual(result.files, ["privacy.md", "src/app.js"])

    def test_walk_reports_what_it_did_not_open(self):
        result = c.walk(self.root)
        not_opened = {item["path"]: item["reason"] for item in result.not_opened}
        for name in [".env", ".env.local", "id_rsa", "server.pem", "tls.key", "credentials.json",
                     "secrets.yaml", "service-account-prod.json", ".npmrc", ".ssh"]:
            self.assertIn(name, not_opened)
        self.assertEqual(result.name_only, ["GoogleService-Info.plist"])
        self.assertIn("node_modules", result.skipped_dirs)
        self.assertIn("legal-review", result.skipped_dirs)
        skipped = {item["path"]: item["reason"] for item in result.skipped_files}
        self.assertEqual(skipped.get("logo.png"), "binary")
        self.assertEqual(skipped.get("huge.txt"), "too large")
        self.assertEqual(skipped.get("garbled.txt"), "not text")
        self.assertEqual(sorted(result.symlinks), ["etc-link", "inside-link.md", "leak-link.txt"])

    def test_no_secret_content_anywhere_in_walk_output(self):
        dumped = json.dumps(c.walk(self.root).to_dict(), sort_keys=True)
        self.assertNotIn(MARKER, dumped)

    def test_walk_cap(self):
        result = c.walk(self.root, max_files=1)
        self.assertTrue(result.capped)
        self.assertEqual(len(result.files), 1)

    def test_walk_refuses_a_missing_root(self):
        with self.assertRaises(c.UsageError):
            c.walk(self.root / "missing")


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        self.root.mkdir()
        build_project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_lines_numbers_lines(self):
        lines = c.read_lines(self.root, "privacy.md")
        self.assertEqual(lines[0], (1, "# Privacy (made up)"))
        self.assertEqual(lines[1], (2, "We do not sell data."))

    def test_read_lines_handles_crlf_and_bad_bytes(self):
        # One bad byte in a longer line stays under the 5 percent replacement limit.
        (self.root / "mixed.txt").write_bytes(b"one\r\ntwo \xff here, in a line of ordinary made-up text\r\n")
        lines = c.read_lines(self.root, "mixed.txt")
        self.assertEqual(lines[0], (1, "one"))
        self.assertEqual(lines[1][1], "two \ufffd here, in a line of ordinary made-up text")

    def test_reader_refuses_denied_outside_and_symlinks(self):
        for rel in [".env", "id_rsa", ".ssh/config", "GoogleService-Info.plist", "../project-outside/leak.txt",
                    "leak-link.txt", "etc-link/hosts"]:
            with self.assertRaises(c.UnsafePath, msg=rel):
                c.read_lines(self.root, rel)


class JsonTests(unittest.TestCase):
    def test_write_and_read_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.json"
            c.write_json(path, {"b": 1, "a": "\u00e9"})
            raw = path.read_bytes()
            self.assertEqual(raw, b'{\n  "a": "\xc3\xa9",\n  "b": 1\n}\n')
            self.assertEqual(c.read_json(path), {"a": "\u00e9", "b": 1})

    def test_read_json_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(c.InvalidData):
                c.read_json(path)
            with self.assertRaises(c.InvalidData):
                c.read_json(Path(tmp) / "missing.json")

    def test_prepare_out_dir_refuses_overwrite_without_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "legal-review"
            c.prepare_out_dir(out, force=False)
            (out / "x.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(c.Refused):
                c.prepare_out_dir(out, force=False)
            c.prepare_out_dir(out, force=True)


class IdTests(unittest.TestCase):
    def test_stable_ids(self):
        a = c.stable_id("inv", "analytics", "src/app.js", "posthog")
        self.assertEqual(a, c.stable_id("inv", "analytics", "src/app.js", "posthog"))
        self.assertRegex(a, r"^inv-[0-9a-f]{8}$")
        self.assertNotEqual(a, c.stable_id("inv", "analytics", "src/app.js", "other"))

    def test_normalize_sentence(self):
        self.assertEqual(c.normalize_sentence("  We  do NOT sell\n your data. "), "we do not sell your data")

    def test_finding_id_uses_tier_letter(self):
        fid = c.finding_id("mismatch", "cmp-no-cookies-vs-analytics", "privacy.md", "We use no cookies.")
        self.assertRegex(fid, r"^M-[0-9a-f]{8}$")
        self.assertTrue(c.finding_id("missing", "r", "p", "k").startswith("X-"))
        self.assertTrue(c.finding_id("lawyer", "r", "p", "k").startswith("L-"))
        self.assertTrue(c.finding_id("consider", "r", "p", "k").startswith("C-"))
        with self.assertRaises(ValueError):
            c.finding_id("other", "r", "p", "k")


class StructureTests(unittest.TestCase):
    def test_inventory_item_shape(self):
        item = c.InventoryItem.make("analytics", "posthog", "src/app.js", 3, "posthog.init(...)")
        d = item.to_dict()
        self.assertEqual(sorted(d), ["category", "evidence", "id", "name"])
        self.assertEqual(d["evidence"], {"file": "src/app.js", "line": 3, "snippet": "posthog.init(...)"})
        with self.assertRaises(ValueError):
            c.InventoryItem.make("not-a-category", "x", "f", 1, "s")

    def test_claim_shape(self):
        claim = c.Claim.make("no_sale", "denial", "privacy.md", 2, "We do not sell data.")
        d = claim.to_dict()
        self.assertEqual(sorted(d), ["evidence", "id", "polarity", "qualified", "type", "value"])
        self.assertRegex(d["id"], r"^clm-[0-9a-f]{8}$")
        with self.assertRaises(ValueError):
            c.Claim.make("no_sale", "maybe", "privacy.md", 2, "x")

    def test_finding_shape(self):
        finding = c.Finding.make(tier="consider", check="r.r1", title="t", why="w", key="k", page_file="p.md")
        d = finding.to_dict()
        self.assertEqual(sorted(d), ["check", "citations", "evidence", "fix", "id", "rule", "tier", "title", "why"])
        self.assertEqual(d["rule"]["status"], "none")
        self.assertEqual(d["fix"]["line"], c.DRAFT_LINE)
        with self.assertRaises(ValueError):
            c.Finding.make(tier="bad", check="r", title="t", why="w", key="k")

    def test_validate_facts(self):
        self.assertEqual(c.validate_facts({"user_regions": ["US", "EU"], "minimum_age": 13, "auto_renewal": None}), [])
        problems = c.validate_facts({"surprise": 1, "children_audience": "lots", "minimum_age": "13"})
        joined = "\n".join(problems)
        self.assertIn("surprise", joined)
        self.assertIn("children_audience", joined)
        self.assertIn("minimum_age", joined)


class ConstantTests(unittest.TestCase):
    def test_credit_text_is_exact(self):
        self.assertEqual(c.CREDIT, "Kamron Otabekov and Lawki (Under Development)")
        self.assertTrue(c.PROMO_LINE.startswith("Skill by " + c.CREDIT + "."))

    def test_exit_codes(self):
        self.assertEqual((c.EXIT_OK, c.EXIT_USAGE, c.EXIT_INVALID, c.EXIT_REFUSED, c.EXIT_INTERNAL), (0, 1, 2, 3, 4))

    def test_no_network_imports(self):
        source = (SCRIPTS / "lpc_common.py").read_text(encoding="utf-8")
        for name in ["socket", "urllib", "http.client", "requests", "subprocess", "ftplib", "smtplib"]:
            self.assertNotIn("import " + name, source)


if __name__ == "__main__":
    unittest.main()
