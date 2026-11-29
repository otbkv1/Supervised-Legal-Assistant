#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Build LAWYER-PACKET.md from the approvals ledger and findings.json (spec section 13.5).

Usage:
    python3 lawyerpacket.py PROJECT_DIR [--out DIR] [--facts FILE] [--force]

Includes every item whose current state in the ledger is "needs_lawyer", and no other item.
For each: the question a lawyer must decide, the evidence (file, line, short excerpt; never
from a secret file and never more than 10 lines of any one file), the draft, the rules with
their source, read date and status, what was not examined, and an empty block for the
lawyer's notes. The packet is a file the user hands over; nothing is sent anywhere.
Standard library only; no network. Exit codes: 0 ok, 1 usage, 2 invalid (broken ledger),
3 refused (would overwrite without --force), 4 internal error.
"""

from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

import ledger
import lpc_common as c
from report import code, plain

MAX_LINES_PER_FILE = 10
OPENING = ("This packet was prepared by an AI tool, not by a lawyer. It is not legal advice. It lists the "
           "items the tool marked for a lawyer's review. The lawyer must check every rule and source named "
           "here; the tool's reading of a rule may be wrong, out of date or not apply.")
NOT_EXAMINED = ("The live site, app store listings and anything outside the project folder.",
                "What the app does at run time; the scripts read files only.",
                "Whether the rule applies to this project; that is for the lawyer to decide.",
                "Contracts, emails and other documents the user did not provide.")


def _project_rows(rows: list[dict]) -> list[str]:
    out, per_file, hidden = [], {}, 0
    for e in rows:
        if c.is_denied(e["file"]):
            hidden += 1
            continue
        per_file[e["file"]] = per_file.get(e["file"], 0) + 1
        if per_file[e["file"]] <= MAX_LINES_PER_FILE:
            out.append(f"- Project: `{code(e['file'])}:{e['line']}` {plain(e.get('snippet', ''))}".rstrip())
    extra = sum(max(0, n - MAX_LINES_PER_FILE) for n in per_file.values())
    if extra:
        out.append(f"- {extra} more lines not shown (at most {MAX_LINES_PER_FILE} per file).")
    if hidden:
        out.append(f"- {hidden} references to secret files are not shown.")
    return out


def _rule_rows(f: dict) -> list[str]:
    r = f.get("rule", {})
    if r.get("status") in (None, "none"):
        return ["- None: a consistency check by the tool; no law is claimed."]
    return [f"- {plain(r['id'])}: {r['status']}; source {plain(r.get('source_url', ''), 300)}; "
            f"read {r.get('last_checked') or 'not recorded'}."]


def item_block(item: str, f: dict) -> list[str]:
    fix = f.get("fix", {})
    question = fix.get("lawyer_check_reason") or f.get("why", "")
    pages = [f"- Page: `{code(e['file'])}:{e['line']}` \"{plain(e.get('sentence', ''))}\"" for e in f["evidence"]["pages"]]
    evidence = pages + _project_rows(f["evidence"]["project"]) or ["- None: the item is about something absent."]
    draft = fix.get("page_draft") or fix.get("app_instruction") or "No draft was made for this item."
    return ([f"## Item {item}", "", f"Title: {plain(f.get('title', ''))}", "",
             "### Question for the lawyer", "", plain(question, 1000), "",
             "### Evidence", "", *evidence, "",
             "### Draft", "", *[f"> {plain(line, 2000)}" for line in draft.splitlines()], "", c.DRAFT_LINE, "",
             "### Rules involved", "", *_rule_rows(f), "",
             "### What was not examined", "", *[f"- {line}" for line in NOT_EXAMINED], "",
             "### Lawyer's notes", "", "(empty, for the lawyer)", "", ""])


def build_packet(out: Path, facts_path: str | None, today: datetime.date) -> str:
    entries = ledger.load(out)
    ledger.check_chain(entries)
    states = ledger.current_states(entries)
    findings = ledger.findings_by_id(out)
    path = Path(facts_path) if facts_path else Path(out) / "facts.json"
    facts = c.read_json(path) if (facts_path or path.is_file()) else {}
    given = [f"- {k}: {plain(', '.join(map(str, v)) if isinstance(v, list) else v, 120)}"
             for k, v in sorted(facts.items()) if v not in (None, "", [])]
    lines = ["# Lawyer packet", "", f"Prepared: {today.isoformat()}.", "", OPENING, "", c.LEDGER_NOTICE, "",
             "## Project facts (as the user gave them)", "", *(given or ["- None given."]), ""]
    items = [i for i, s in sorted(states.items()) if s == "needs_lawyer"]
    for item in items:
        f = ledger.finding_for(item, findings)
        lines += item_block(item, f) if f else [f"## Item {item}", "", "Not found in findings.json.", ""]
    if not items:
        lines += ["No items are marked for a lawyer.", ""]
    return "\n".join(lines).rstrip("\n") + "\n"


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise c.UsageError(message)


def main(argv=None) -> int:
    try:
        parser = _Parser(prog="lawyerpacket.py", description="Build LAWYER-PACKET.md from the ledger.")
        parser.add_argument("project_dir")
        parser.add_argument("--out", help="output folder (default PROJECT_DIR/legal-review)")
        parser.add_argument("--facts", help="facts.json from the intake (default OUT/facts.json, if present)")
        parser.add_argument("--force", action="store_true", help="overwrite an existing packet")
        args = parser.parse_args(sys.argv[1:] if argv is None else argv)
        root = Path(args.project_dir)
        if not root.is_dir():
            raise c.UsageError(f"not a folder: {root}")
        out = Path(args.out) if args.out else root / "legal-review"
        text = build_packet(out, args.facts, datetime.date.today())
        target = c.prepare_out_file(out, "LAWYER-PACKET.md", args.force)
        target.write_text(text, encoding="utf-8")
        print(f"Written: {target}\nNothing was sent anywhere; hand the file over yourself.")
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
