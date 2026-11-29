# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov and Lawki (Under Development)
"""Tests for tools/validate_skill.py. All sample skills are made up."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))

import validate_skill  # noqa: E402

GOOD = """---
name: demo-skill
description: A made-up skill used only in tests. Use it when a test needs a skill.
license: Apache-2.0
---

# Demo

See [the guide](references/guide.md) and run `scripts/run.py`.
"""


def make_skill(root: Path, name: str = "demo-skill", text: str = GOOD) -> Path:
    skill = root / name
    (skill / "references").mkdir(parents=True)
    (skill / "scripts").mkdir()
    (skill / "references" / "guide.md").write_text("made up\n", encoding="utf-8")
    (skill / "scripts" / "run.py").write_text("print('made up')\n", encoding="utf-8")
    (skill / "SKILL.md").write_text(text, encoding="utf-8")
    return skill


class FrontmatterTests(unittest.TestCase):
    def test_parse_simple_and_folded_values(self):
        text = "---\nname: a-b\ndescription: >\n  first line\n  second line\nlicense: 'Apache-2.0'\n---\nbody\n"
        meta, problems = validate_skill.parse_frontmatter(text)
        self.assertEqual(problems, [])
        self.assertEqual(meta["name"], "a-b")
        self.assertEqual(meta["description"], "first line second line")
        self.assertEqual(meta["license"], "Apache-2.0")

    def test_missing_frontmatter(self):
        meta, problems = validate_skill.parse_frontmatter("# no frontmatter\n")
        self.assertTrue(problems)

    def test_tab_in_frontmatter(self):
        _, problems = validate_skill.parse_frontmatter("---\nname:\tx\n---\n")
        self.assertTrue(any("tab" in p for p in problems))


class NameTests(unittest.TestCase):
    def test_good_names(self):
        for name in ["a", "legal-pages-check", "x1-y2"]:
            self.assertEqual(validate_skill.name_problems(name, name), [], name)

    def test_bad_names(self):
        bad = ["Upper", "-lead", "trail-", "two--hyphens", "under_score", "a" * 65, "my-claude-skill", "anthropic-x"]
        for name in bad:
            self.assertTrue(validate_skill.name_problems(name, name), name)

    def test_name_must_match_directory(self):
        self.assertTrue(validate_skill.name_problems("demo-skill", "other-dir"))


class SkillTests(unittest.TestCase):
    def test_good_skill(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = make_skill(Path(tmp))
            self.assertEqual(validate_skill.validate(skill), [])

    def test_long_description_and_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = GOOD.replace("A made-up skill", "x" * 1100) + "line\n" * 500
            skill = make_skill(Path(tmp), text=text)
            problems = "\n".join(validate_skill.validate(skill))
            self.assertIn("description", problems)
            self.assertIn("lines", problems)

    def test_xml_tag_in_description(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = make_skill(Path(tmp), text=GOOD.replace("A made-up skill", "A <b>made-up</b> skill"))
            problems = "\n".join(validate_skill.validate(skill))
            self.assertIn("XML", problems)

    def test_non_portable_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = make_skill(Path(tmp), text=GOOD.replace("license:", "when_to_use: tests\nlicense:"))
            problems = "\n".join(validate_skill.validate(skill))
            self.assertIn("when_to_use", problems)

    def test_missing_referenced_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = make_skill(Path(tmp), text=GOOD + "\nAlso `references/missing.md`.\n")
            problems = "\n".join(validate_skill.validate(skill))
            self.assertIn("references/missing.md", problems)

    def test_nested_reference_is_a_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = make_skill(Path(tmp), text=GOOD + "\nSee [deep](references/sub/deep.md).\n")
            (skill / "references" / "sub").mkdir()
            (skill / "references" / "sub" / "deep.md").write_text("made up\n", encoding="utf-8")
            problems = "\n".join(validate_skill.validate(skill))
            self.assertIn("one level", problems)

    def test_main_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = make_skill(Path(tmp))
            with redirect_stdout(io.StringIO()):
                self.assertEqual(validate_skill.main([str(skill)]), 0)
                (skill / "SKILL.md").write_text("no frontmatter\n", encoding="utf-8")
                self.assertEqual(validate_skill.main([str(skill)]), 1)
                self.assertEqual(validate_skill.main([str(Path(tmp) / "missing")]), 2)


if __name__ == "__main__":
    unittest.main()
