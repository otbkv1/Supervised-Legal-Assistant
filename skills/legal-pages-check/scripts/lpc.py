#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Legal Pages Check: one entry for every step.

Usage:
    python3 lpc.py inventory PROJECT_DIR [--out DIR] [--pages PATH ...] [--max-files N] [--force] [--json]
    python3 lpc.py claims    PROJECT_DIR [--out DIR] [--pages PATH ...] [--max-files N] [--force] [--json]
    python3 lpc.py compare   PROJECT_DIR [--out DIR] [--facts FILE] [--force] [--json]
    python3 lpc.py rules     PROJECT_DIR [--out DIR] [--rules DIR] [--facts FILE] [--force] [--json]
    python3 lpc.py cite      [PATH ...] [--rules DIR] [--sources DIR] [--strict] [--json]
    python3 lpc.py fix       PROJECT_DIR [--out DIR] [--clauses DIR] [--facts FILE] [--force] [--json]
    python3 lpc.py report    PROJECT_DIR [--out DIR] [--sources DIR] [--facts FILE] [--force]
    python3 lpc.py diff      BEFORE_FINDINGS_JSON AFTER_FINDINGS_JSON [--json]
    python3 lpc.py all       PROJECT_DIR [--out DIR] [--pages PATH ...] [--facts FILE] [--rules DIR] [--max-files N] [--force]
    python3 lpc.py ledger    init|propose|record|status|verify|export PROJECT_DIR [...]
    python3 lpc.py packet    PROJECT_DIR [--out DIR] [--facts FILE] [--force]

"all" runs inventory, claims, compare, rules, cite, fix and report in that order and stops at the
first step that fails (later steps need its output); its exit code is that step's code, or 0.
"all" never touches the approvals ledger: "ledger" and "packet" are separate steps, so a person
is always in the loop. "cite" with no paths checks the bundled rule packs and clauses.
Every step reads the project only and writes only inside the output folder (default
PROJECT_DIR/legal-review). Standard library only; no network.
Exit codes: 0 ok, 1 usage, 2 invalid, 3 refused, 4 internal error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import citecheck
import compare
import diff_reports
import fixdraft
import inventory
import lawyerpacket
import ledger
import lpc_common as c
import policy_claims
import report
import rules_check

SKILL_DIR = Path(__file__).resolve().parent.parent
STEPS = {"inventory": inventory.main, "claims": policy_claims.main, "compare": compare.main, "rules": rules_check.main,
         "fix": fixdraft.main, "report": report.main, "diff": diff_reports.main, "ledger": ledger.main,
         "packet": lawyerpacket.main}
SUBCOMMANDS = ("inventory", "claims", "compare", "rules", "cite", "fix", "report", "diff", "all", "ledger", "packet")
ALL_ORDER = ("inventory", "claims", "compare", "rules", "cite", "fix", "report")
STEP_OPTIONS = {
    "inventory": ("pages", "max_files"), "claims": ("pages", "max_files"), "compare": ("facts",),
    "rules": ("rules", "facts"), "fix": ("facts",), "report": ("facts",),
}
HELP = __doc__.split("\n\n", 2)[1] + "\n\n" + __doc__.split("\n\n", 2)[2]


def cite(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="lpc.py cite")
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--rules", help="a rule pack file or folder to check")
    parser.add_argument("--sources")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    try:
        args = parser.parse_args(argv)
    except SystemExit as done:
        return c.EXIT_OK if done.code == 0 else c.EXIT_USAGE
    paths = args.paths + ([args.rules] if args.rules else [])
    if not paths:
        paths = [str(p) for p in (SKILL_DIR / "rules", SKILL_DIR / "clauses") if p.is_dir()]
    if not paths:
        print("Citation self-check: no rule packs or clauses are bundled yet; nothing to check.")
        return c.EXIT_OK
    extra = (["--sources", args.sources] if args.sources else []) + (["--strict"] if args.strict else []) + \
            (["--json"] if args.json else [])
    return citecheck.main(paths + extra)


def _all_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lpc.py all")
    parser.add_argument("project_dir")
    parser.add_argument("--out")
    parser.add_argument("--pages", nargs="+", default=[])
    parser.add_argument("--facts")
    parser.add_argument("--rules")
    parser.add_argument("--max-files", type=int)
    parser.add_argument("--force", action="store_true")
    return parser


def _step_argv(step: str, args) -> list[str]:
    argv = [args.project_dir, "--out", args.out]
    for name in STEP_OPTIONS[step]:
        value = getattr(args, name)
        if value:
            flag = "--" + name.replace("_", "-")
            argv += [flag, *value] if isinstance(value, list) else [flag, str(value)]
    return argv + (["--force"] if args.force else [])


def run_all(argv: list[str]) -> int:
    try:
        args = _all_parser().parse_args(argv)
    except SystemExit as done:
        return c.EXIT_OK if done.code == 0 else c.EXIT_USAGE
    if not Path(args.project_dir).is_dir():
        print(f"Error: not a folder: {args.project_dir}", file=sys.stderr)
        return c.EXIT_USAGE
    args.out = args.out or str(Path(args.project_dir) / "legal-review")
    for step in ALL_ORDER:
        print(f"== {step}")
        code = cite([]) if step == "cite" else STEPS[step](_step_argv(step, args))
        if code != c.EXIT_OK:
            print(f"Stopped: the {step} step returned exit code {code}.", file=sys.stderr)
            return code
    print("Done. Review legal-review/LEGAL-REVIEW.md. Nothing is final until a person you name approves it.")
    return c.EXIT_OK


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in SUBCOMMANDS + ("-h", "--help"):
        print(HELP, file=sys.stderr)
        return c.EXIT_USAGE
    if argv[0] in ("-h", "--help"):
        print(HELP)
        return c.EXIT_OK
    name, rest = argv[0], argv[1:]
    if name == "all":
        return run_all(rest)
    if name == "cite":
        return cite(rest)
    return STEPS[name](rest)


if __name__ == "__main__":
    sys.exit(main())
