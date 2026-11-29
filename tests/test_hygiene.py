# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov and Lawki (Under Development)
"""Tests for tools/check_hygiene.py. All sample files are made up."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))

import check_hygiene  # noqa: E402


def make_repo(root: Path) -> None:
    (root / ".git").mkdir()
    (root / ".git" / "big").write_bytes(b"x" * (300 * 1024))  # ignored: inside .git
    (root / "a.py").write_text("print('made up')\n", encoding="utf-8")


class HygieneTests(unittest.TestCase):
    def test_clean_repo_has_no_problems(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            self.assertEqual(check_hygiene.find_problems(root), [])

    def test_ds_store_big_and_binary_files_are_problems(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            (root / "sub").mkdir()
            (root / "sub" / ".DS_Store").write_bytes(b"made up")
            (root / "huge.txt").write_text("x" * (257 * 1024), encoding="utf-8")
            (root / "blob.bin").write_bytes(b"\x00\x01\x02")
            problems = "\n".join(check_hygiene.find_problems(root))
            self.assertIn("sub/.DS_Store", problems)
            self.assertIn("huge.txt", problems)
            self.assertIn("blob.bin", problems)

    def test_file_count_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for n in range(5):
                (root / f"f{n}.txt").write_text("made up\n", encoding="utf-8")
            problems = check_hygiene.find_problems(root, max_files=4)
            self.assertTrue(any("5 files" in p for p in problems), problems)

    def test_release_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            problems = "\n".join(check_hygiene.find_problems(root, release=True))
            self.assertIn("LICENSE", problems)
            self.assertIn("README.md", problems)
            (root / "LICENSE").write_text("made up license\n", encoding="utf-8")
            (root / "README.md").write_text("word " * 40, encoding="utf-8")
            self.assertEqual(check_hygiene.find_problems(root, release=True), [])
            (root / "README.md").write_text("too short", encoding="utf-8")
            self.assertTrue(check_hygiene.find_problems(root, release=True))

    def test_root_claude_md_and_bin_are_problems(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            (root / "CLAUDE.md").write_text("made up\n", encoding="utf-8")
            (root / "bin").mkdir()
            (root / "bin" / "tool").write_text("made up\n", encoding="utf-8")
            problems = "\n".join(check_hygiene.find_problems(root))
            self.assertIn("CLAUDE.md", problems)
            self.assertIn("bin/", problems)

    def test_readme_words_in_code_blocks_do_not_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            (root / "LICENSE").write_text("made up license\n", encoding="utf-8")
            fence = "`" * 3
            (root / "README.md").write_text("short intro\n" + fence + "\n" + "word " * 50 + "\n" + fence + "\n", encoding="utf-8")
            self.assertTrue(check_hygiene.find_problems(root, release=True))

    def test_main_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_repo(root)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(check_hygiene.main([str(root)]), 0)
                (root / ".DS_Store").write_bytes(b"made up")
                self.assertEqual(check_hygiene.main([str(root)]), 1)
                self.assertEqual(check_hygiene.main([str(root / "missing")]), 2)


if __name__ == "__main__":
    unittest.main()
