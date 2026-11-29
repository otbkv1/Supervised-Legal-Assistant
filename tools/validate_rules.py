#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Check every rule pack and excerpt file in a skill folder.

Usage:
    python3 tools/validate_rules.py [SKILL_DIR]     (default: skills/legal-pages-check)

Checks each rules/*.json pack against the schema (the same checks rules_check.py runs:
required keys, https source URLs, real past read dates, checked_by, known facts, claim types
and inventory categories, no legal claims in a consistency pack). Each requirement of a
"checked" rule must name an excerpt: a file under sources/ that exists, or the words
"not bundled (REASON)". Each sources/*.txt file needs its header lines (Source, Read, Cites,
then ---) and must be at most 20 KiB.

Exit 0 = valid, 1 = problems found (listed), 2 = usage error. Standard library only.
"""

from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL = ROOT / "skills" / "legal-pages-check"
sys.path.insert(0, str(DEFAULT_SKILL / "scripts"))

import citecheck  # noqa: E402
import lpc_common as c  # noqa: E402
import rules_check  # noqa: E402

MAX_EXCERPT_BYTES = 20 * 1024
NOT_BUNDLED_RE = re.compile(r"^not bundled \(.{3,}\)$")


def excerpt_problem(value, skill: Path) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return "a checked rule needs an excerpt file or 'not bundled (reason)'"
    if value.startswith("not bundled"):
        return None if NOT_BUNDLED_RE.match(value) else "write 'not bundled (REASON)' with a reason"
    rel = Path(value)
    if rel.is_absolute() or ".." in rel.parts or rel.parts[:1] != ("sources",):
        return f"excerpt must be a path under sources/: {value}"
    return None if (skill / rel).is_file() else f"excerpt file not found: {value}"


def pack_problems(path: Path, skill: Path, today: datetime.date) -> list[str]:
    try:
        pack = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as err:
        return [f"not valid JSON: {err}"]
    out = rules_check.validate_pack(pack, today)
    for rule in pack.get("rules", []) if isinstance(pack, dict) and isinstance(pack.get("rules"), list) else []:
        if not isinstance(rule, dict):
            continue
        if rule.get("status") != "checked":
            out += [f"rule {rule.get('id')}: requirement {req.get('id')}: an unchecked rule may only give consider"
                    for req in rule.get("requirements") or []
                    if isinstance(req, dict) and req.get("tier_if_unmet") != "consider"]
            continue
        for req in rule.get("requirements") or []:
            problem = excerpt_problem(req.get("excerpt") if isinstance(req, dict) else None, skill)
            if problem:
                out.append(f"rule {rule.get('id')}: requirement {req.get('id') if isinstance(req, dict) else '?'}: {problem}")
    return out


def source_problems(path: Path) -> list[str]:
    if path.stat().st_size > MAX_EXCERPT_BYTES:
        return [f"over {MAX_EXCERPT_BYTES // 1024} KiB; bundle a short excerpt, never a whole law"]
    try:
        citecheck.parse_source(path.name, path.read_text(encoding="utf-8"))
    except c.InvalidData as err:
        return [str(err)]
    return []


def validate(skill: Path, today: datetime.date | None = None) -> tuple[list[str], int, int]:
    today = today or datetime.date.today()
    packs = sorted((skill / "rules").glob("*.json"))
    sources = sorted((skill / "sources").glob("*.txt"))
    problems = [f"rules/{p.name}: {x}" for p in packs for x in pack_problems(p, skill, today)]
    problems += [f"sources/{p.name}: {x}" for p in sources for x in source_problems(p)]
    return problems, len(packs), len(sources)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) > 1 or (argv and argv[0].startswith("-")):
        print(__doc__.strip().splitlines()[3], file=sys.stderr)
        return 2
    skill = Path(argv[0]) if argv else DEFAULT_SKILL
    if not skill.is_dir():
        print(f"Error: not a folder: {skill}", file=sys.stderr)
        return 2
    problems, n_packs, n_sources = validate(skill)
    for problem in problems:
        print(problem)
    print(f"{'FAIL' if problems else 'PASS'}: {n_packs} packs, {n_sources} excerpt files, {len(problems)} problems.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
