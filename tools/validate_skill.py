#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov and Lawki (Under Development)
"""Check one skill folder against the Agent Skills format rules this project follows.

Usage:
    python3 tools/validate_skill.py SKILL_DIR

Checks: SKILL.md exists and starts with YAML frontmatter; no tab characters in the
frontmatter; only the six portable keys are used; `name` is 1 to 64 characters of lowercase letters, digits and single
hyphens, does not start or end with a hyphen, contains no reserved word, and equals the
folder name; `description` is present, at most 1024 characters and has no XML tags; SKILL.md is at most
500 lines; every relative file path that SKILL.md links to or names in backticks exists;
links into references/ go only one level deep.

Exit 0 = valid, 1 = problems found (listed), 2 = usage error. Standard library only.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_LINES = 500
RESERVED_WORDS = ("anthropic", "claude")
PORTABLE_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
TICK_RE = re.compile(r"`((?:references|scripts|assets)/[^`\s]+)`")


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def parse_frontmatter(text: str) -> tuple[dict, list[str]]:
    """Parse the simple YAML subset used in SKILL.md frontmatter."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, ["SKILL.md does not start with a '---' frontmatter line"]
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return {}, ["frontmatter has no closing '---' line"]
    block = lines[1:end]
    problems = [f"frontmatter line {i + 2} contains a tab" for i, l in enumerate(block) if "\t" in l]
    meta: dict = {}
    key = None
    for line in block:
        if line.startswith((" ", "\t")) and key:
            meta[key] = (meta[key] + " " + line.strip()).strip()
            continue
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line.replace("\t", " "))
        if not match:
            continue
        key, value = match.group(1), match.group(2)
        meta[key] = "" if value.strip() in (">", "|", ">-", "|-") else _unquote(value)
    return meta, problems


def name_problems(name: str, folder: str) -> list[str]:
    problems = []
    if not name:
        return ["name is missing"]
    if len(name) > MAX_NAME:
        problems.append(f"name is {len(name)} characters (limit {MAX_NAME})")
    if not NAME_RE.match(name):
        problems.append("name must be lowercase letters, digits and single hyphens, not starting or ending with a hyphen")
    for word in RESERVED_WORDS:
        if word in name:
            problems.append(f"name contains the reserved word '{word}'")
    if name != folder:
        problems.append(f"name '{name}' does not equal the folder name '{folder}'")
    return problems


def _mentioned_paths(body: str) -> list[str]:
    paths = []
    for target in LINK_RE.findall(body) + TICK_RE.findall(body):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
            continue
        paths.append(target.split("#", 1)[0])
    return [p for p in paths if p]


def path_problems(skill: Path, body: str) -> list[str]:
    problems = []
    for rel in sorted(set(_mentioned_paths(body))):
        if not (skill / rel).exists():
            problems.append(f"SKILL.md mentions '{rel}', which does not exist")
        parts = Path(rel).parts
        if parts and parts[0] == "references" and len(parts) > 2:
            problems.append(f"'{rel}' is nested; references must be one level deep")
    return problems


def validate(skill: Path) -> list[str]:
    skill_md = skill / "SKILL.md"
    if not skill_md.is_file():
        return ["SKILL.md is missing"]
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    meta, problems = parse_frontmatter(text)
    if not meta and problems:
        return problems
    problems += name_problems(meta.get("name", ""), skill.name)
    for key in sorted(set(meta) - PORTABLE_KEYS):
        problems.append(f"frontmatter key '{key}' is not one of the portable keys: {', '.join(sorted(PORTABLE_KEYS))}")
    description = meta.get("description", "")
    if not description:
        problems.append("description is missing")
    elif len(description) > MAX_DESCRIPTION:
        problems.append(f"description is {len(description)} characters (limit {MAX_DESCRIPTION})")
    if re.search(r"<[A-Za-z/][^>]*>", description):
        problems.append("description contains an XML tag")
    line_count = len(text.splitlines())
    if line_count > MAX_LINES:
        problems.append(f"SKILL.md has {line_count} lines (limit {MAX_LINES})")
    problems += path_problems(skill, text)
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if args and args[0] in ("-h", "--help") else 2
    skill = Path(args[0]).resolve()
    if not skill.is_dir():
        print(f"Not a directory: {args[0]}")
        return 2
    problems = validate(skill)
    for problem in problems:
        print(f"{skill.name}: {problem}")
    if problems:
        print(f"FAIL: {len(problems)} problem(s) in {skill.name}")
        return 1
    print(f"PASS: {skill.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
