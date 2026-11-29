#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Compare two findings.json files: resolved, new, unchanged and changed-tier findings.

Usage:
    python3 diff_reports.py BEFORE_FINDINGS_JSON AFTER_FINDINGS_JSON [--json]

Finding IDs are "<tier letter>-<hash>". The hash comes from the check, the page and the
evidence key, not from the tier, so the same problem keeps its hash when its tier changes.
Prints only; writes nothing.
Standard library only; no network. Exit codes: 0 ok, 1 usage, 2 invalid, 3 refused, 4 internal error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import lpc_common as c

TIER_NAMES = {"mismatch": "Mismatch", "missing": "Missing", "lawyer": "For a lawyer", "consider": "Consider"}


def _by_hash(rows, label: str) -> dict:
    if not isinstance(rows, list):
        raise c.InvalidData(f"{label}: findings.json must be a list of findings")
    out = {}
    for f in rows:
        if not isinstance(f, dict) or "-" not in str(f.get("id", "")) or f.get("tier") not in TIER_NAMES:
            raise c.InvalidData(f"{label}: each finding needs an id like X-1234abcd and a tier")
        out[f["id"].split("-", 1)[1]] = f
    return out


def _row(f: dict) -> dict:
    return {"check": f["check"], "id": f["id"], "tier": f["tier"], "title": f.get("title", "")}


def diff(before, after) -> dict:
    old, new = _by_hash(before, "before"), _by_hash(after, "after")
    changed = [{"after": new[h]["tier"], "before": old[h]["tier"], "check": new[h]["check"], "id_after": new[h]["id"],
                "id_before": old[h]["id"], "title": new[h].get("title", "")}
               for h in sorted(old.keys() & new.keys()) if old[h]["tier"] != new[h]["tier"]]
    return {"changed_tier": changed,
            "new": [_row(new[h]) for h in sorted(new.keys() - old.keys())],
            "resolved": [_row(old[h]) for h in sorted(old.keys() - new.keys())],
            "unchanged": [_row(new[h]) for h in sorted(old.keys() & new.keys()) if old[h]["tier"] == new[h]["tier"]]}


def summary(result: dict) -> str:
    lines = [f"Resolved: {len(result['resolved'])}  New: {len(result['new'])}  "
             f"Changed tier: {len(result['changed_tier'])}  Unchanged: {len(result['unchanged'])}"]
    for label, key in (("Resolved", "resolved"), ("New", "new"), ("Unchanged", "unchanged")):
        lines += [f"{label}: {r['id']} {r['title']}" for r in result[key]]
    lines += [f"Changed tier: {r['id_before']} -> {r['id_after']} {r['title']} "
              f"({TIER_NAMES[r['before']]} -> {TIER_NAMES[r['after']]})" for r in result["changed_tier"]]
    return "\n".join(lines)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise c.UsageError(message)


def main(argv=None) -> int:
    try:
        parser = _Parser(prog="diff_reports.py", description="Compare two findings.json files.")
        parser.add_argument("before")
        parser.add_argument("after")
        parser.add_argument("--json", action="store_true", help="print JSON instead of a list")
        args = parser.parse_args(sys.argv[1:] if argv is None else argv)
        for path in (args.before, args.after):
            if not Path(path).is_file():
                raise c.UsageError(f"not found: {path}")
        result = diff(c.read_json(Path(args.before)), c.read_json(Path(args.after)))
        print(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False) if args.json else summary(result))
        return c.EXIT_OK
    except SystemExit as done:
        return done.code if isinstance(done.code, int) else c.EXIT_USAGE
    except c.LpcError as err:
        print(f"Error: {err}", file=sys.stderr)
        return err.exit_code
    except Exception as err:  # noqa: BLE001  last-resort guard: report, never crash silently
        print(f"Internal error: {err}", file=sys.stderr)
        return c.EXIT_INTERNAL


if __name__ == "__main__":
    sys.exit(main())
