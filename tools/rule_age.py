#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""List every bundled rule by days since it was last read from its source, oldest first.

Usage:
    python3 tools/rule_age.py [--rules DIR] [--today YYYY-MM-DD]

A rule read more than 90 days ago is stale (the report marks it too). Exit 0 when no rule is
over 120 days old, 1 when at least one is (time to re-read its source), 2 for a bad argument.
Rules with no read date (unchecked rules, consistency checks) are listed last and never fail.
Standard library only; no network.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "skills" / "legal-pages-check" / "rules"
STALE_DAYS = 90
LIMIT_DAYS = 120


def rows(folder: Path, today: datetime.date) -> list[dict]:
    out = []
    for path in sorted(folder.glob("*.json")):
        for r in json.loads(path.read_text(encoding="utf-8")).get("rules", []):
            days = None
            if r.get("last_checked"):
                days = (today - datetime.date.fromisoformat(r["last_checked"])).days
            out.append({"id": r["id"], "status": r.get("status", ""), "last_checked": r.get("last_checked") or "",
                        "days": days, "stale": days is not None and days > STALE_DAYS})
    return sorted(out, key=lambda x: (x["days"] is None, -(x["days"] or 0), x["id"]))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="rule_age.py", description="List rules by days since they were read.")
    parser.add_argument("--rules", default=str(RULES), help="folder of rule packs")
    parser.add_argument("--today", default=None, help="date to count from (YYYY-MM-DD); default today")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
    except ValueError:
        print(f"Error: --today must be a date like 2026-12-01, not {args.today!r}")
        return 2
    table = rows(Path(args.rules), today)
    over = [r for r in table if r["days"] is not None and r["days"] > LIMIT_DAYS]
    print("| Rule | Status | Last read | Days | Stale |")
    print("|---|---|---|---|---|")
    for r in table:
        days = "n/a" if r["days"] is None else str(r["days"])
        print(f"| {r['id']} | {r['status']} | {r['last_checked'] or 'not recorded'} | {days} | "
              f"{'stale' if r['stale'] else 'no'} |")
    stale = sum(1 for r in table if r["stale"])
    print(f"\n{len(table)} rules; {stale} stale (over {STALE_DAYS} days); {len(over)} over {LIMIT_DAYS} days.")
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
