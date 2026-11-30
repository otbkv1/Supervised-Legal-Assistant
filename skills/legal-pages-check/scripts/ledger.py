#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""The approvals ledger: an append-only, hash-chained record of decisions.

Usage:
    python3 ledger.py init    PROJECT_DIR [--out DIR]
    python3 ledger.py propose PROJECT_DIR (ITEM ... | --all) [--out DIR]
    python3 ledger.py record  PROJECT_DIR ITEM --state STATE --who NAME --role ROLE --note TEXT
                              [--override-lawyer-check] [--out DIR]
    python3 ledger.py status  PROJECT_DIR [--out DIR]
    python3 ledger.py verify  PROJECT_DIR [--out DIR]
    python3 ledger.py export  PROJECT_DIR [--file NAME] [--out DIR]

The assistant writes only "proposed" and "needs_lawyer". "record" always writes as the user,
and the orchestrator calls it only after the user has stated the decision in the chat, with a
name and a role. The script cannot know that a person really said something; this file shows
what the user told the assistant, not proof of who decided. approved/<item>.md holds a copy of
each item whose current state is "approved", and nothing else.
Standard library only; no network. Exit codes: 0 ok, 1 usage, 2 invalid (broken chain),
3 refused (a transition the table does not allow), 4 internal error.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import html
import json
import re
import sys
import unicodedata
from pathlib import Path

import lpc_common as c

LEDGER = "approvals.json"
ZERO = "0" * 64
STATES = {"proposed", "needs_lawyer", "approved", "rejected", "lawyer_checked"}
ASSISTANT_STATES = {"proposed", "needs_lawyer"}
ALLOWED = {
    (None, "proposed"): "assistant",
    ("proposed", "needs_lawyer"): "assistant",
    ("proposed", "approved"): "user", ("proposed", "rejected"): "user",
    ("needs_lawyer", "lawyer_checked"): "user", ("needs_lawyer", "rejected"): "user",
    ("needs_lawyer", "approved"): "user",
    ("lawyer_checked", "approved"): "user", ("lawyer_checked", "rejected"): "user",
    ("approved", "rejected"): "user",
}
MIN_OVERRIDE_NOTE = 10
ITEM_RE = re.compile(r"^(DRAFT-)?[MXLC]-[0-9a-f]{8}$")
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
KEYS = {"actor", "date", "hash", "item", "note", "override", "prev", "role", "seq", "state", "who"}
NOT_EXPORT_NAMES = {"legal-review.md", "lawyer-packet.md"}
EXPORT_FIRST = ("This record shows what the user told the assistant. It does not prove who approved, "
                "and it is not a legal record.")
AI_DRAFT_LINE = "This text is a draft prepared by an AI tool. It is not legal advice."


# ---------------------------------------------------------------- file and chain


def entry_hash(body: dict) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _path(out: Path) -> Path:
    """The ledger file. Refuses when the folder or the file is a symbolic link (a project could plant one)."""
    for link in (Path(out), Path(out) / LEDGER):
        if link.is_symlink():
            raise c.Refused(f"{link} is a symbolic link; the ledger is not read or written through links")
    return Path(out) / LEDGER


def load(out: Path) -> list[dict]:
    path = _path(out)
    if not path.is_file():
        raise c.UsageError(f"{path} not found; run 'ledger init' first")
    data = c.read_json(path)
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("entries"), list):
        raise c.InvalidData(f"{path}: not an approvals ledger (schema 1)")
    return data["entries"]


def check_item(item) -> str:
    """Items are finding IDs (or DRAFT- plus one); anything else could become a path."""
    if not isinstance(item, str) or not ITEM_RE.fullmatch(item):
        raise c.InvalidData(f"not a finding ID: {item!r}")
    return item


def _check_text(key: str, value) -> None:
    if value is None:
        return
    if not isinstance(value, str):
        raise c.Refused(f"{key} must be text")
    if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in value):
        raise c.Refused(f"{key} must be one line of visible text")


def _check_fields(e: dict) -> None:
    for key in ("who", "role", "note"):
        _check_text(key, e.get(key))
    if not isinstance(e.get("override"), bool):
        raise c.Refused("override must be true or false")
    date = e.get("date") if isinstance(e.get("date"), str) else ""
    try:
        if not DATE_RE.fullmatch(date):
            raise ValueError(date)
        datetime.date.fromisoformat(date)
    except ValueError as err:
        raise c.Refused("date must be a date like 2026-12-01") from err


def _md(value) -> str:
    """Ledger text as inert Markdown: one line, HTML escaped, no table or link marks."""
    text = html.escape(" ".join(c.visible(value or "").split()), quote=False)
    return text.replace("|", "/").replace("](", "]\\(").replace("]:", "]\\:")


def _replay(e: dict, states: dict, n: int) -> None:
    """Every entry must follow the same transition rules as a new one (a shipped ledger could be made by hand)."""
    try:
        check_item(e.get("item"))
        if e.get("state") not in STATES or e.get("actor") not in ("assistant", "user"):
            raise c.Refused("unknown state or actor")
        _refuse_transition(states.get(e["item"]), e["state"], e["actor"], bool(e.get("override")),
                           str(e.get("note") or ""))
        _check_fields(e)
        if set(e) != KEYS:
            raise c.Refused("unexpected or missing fields")
        if e["actor"] == "assistant" and (e.get("who") or e.get("role")):
            raise c.Refused("an assistant entry has no name or role")
        if e["actor"] == "user" and not all((e.get(k) or "").strip() for k in ("who", "role", "note")):
            raise c.Refused("a decision needs a name, a role and a note")
    except (c.Refused, c.InvalidData) as err:
        raise c.InvalidData(f"approvals ledger is broken at entry {n}: {err}") from err
    states[e["item"]] = e["state"]


def check_chain(entries: list[dict]) -> None:
    prev, states = ZERO, {}
    for n, e in enumerate(entries, 1):
        if not isinstance(e, dict):
            raise c.InvalidData(f"approvals ledger is broken at entry {n}: not an entry")
        body = {k: v for k, v in e.items() if k != "hash"}
        if type(e.get("seq")) is not int or e.get("seq") != n or e.get("prev") != prev or entry_hash(body) != e.get("hash"):
            raise c.InvalidData(f"approvals ledger is broken at entry {n}: its contents or links do not match")
        _replay(e, states, n)
        prev = e["hash"]


def verify(out: Path) -> int:
    entries = load(out)
    check_chain(entries)
    return len(entries)


def current_states(entries: list[dict]) -> dict:
    return {e["item"]: e["state"] for e in entries}


def init(out: Path) -> Path:
    path = _path(out)
    if path.exists():
        raise c.Refused(f"{path} already exists; the ledger is never replaced")
    Path(out).mkdir(parents=True, exist_ok=True)
    c.write_json(path, {"entries": [], "schema": 1})
    return path


# ---------------------------------------------------------------- appending


def _refuse_transition(before, state: str, actor: str, override: bool, note: str) -> None:
    who_may = ALLOWED.get((before, state))
    if who_may is None:
        raise c.Refused(f"not allowed: {before or 'nothing'} -> {state}")
    if actor != who_may or (actor == "assistant" and state not in ASSISTANT_STATES):
        raise c.Refused(f"only the {who_may} may record {before or 'nothing'} -> {state}")
    needs_override = (before, state) == ("needs_lawyer", "approved")
    if needs_override and not override:
        raise c.Refused("this item is marked for a lawyer; approving it without the lawyer check needs "
                        "--override-lawyer-check and a note")
    if override and not needs_override:
        raise c.Refused("--override-lawyer-check applies only to approving an item marked for a lawyer")
    if override and len(note.strip()) < MIN_OVERRIDE_NOTE:
        raise c.Refused(f"an override needs a note of at least {MIN_OVERRIDE_NOTE} characters")


def append(out: Path, item: str, state: str, actor: str, who, role, note: str, override: bool,
           today: datetime.date) -> dict:
    """Append one entry after checking the chain and the transition table."""
    check_item(item)
    entries = load(out)
    check_chain(entries)
    if state not in STATES or actor not in ("assistant", "user"):
        raise c.Refused(f"unknown state or actor: {state}, {actor}")
    _refuse_transition(current_states(entries).get(item), state, actor, override, note)
    body = {"actor": actor, "date": today.isoformat(), "item": item, "note": note, "override": bool(override),
            "prev": entries[-1]["hash"] if entries else ZERO, "role": role, "seq": len(entries) + 1,
            "state": state, "who": who}
    entry = {**body, "hash": entry_hash(body)}
    c.write_json(_path(out), {"entries": entries + [entry], "schema": 1})
    return entry


def findings_by_id(out: Path) -> dict:
    path = Path(out) / "findings.json"
    if not path.is_file():
        raise c.UsageError(f"{path} not found; run the report step first")
    rows = c.read_json(path)
    return {f["id"]: f for f in rows} if isinstance(rows, list) else {}


def finding_for(item: str, findings: dict) -> dict | None:
    return findings.get(item[len("DRAFT-"):] if item.startswith("DRAFT-") else item)


def propose(out: Path, items: list[str], today: datetime.date) -> list[dict]:
    findings, written = findings_by_id(out), []
    for item in items:
        f = finding_for(item, findings)
        if f is None:
            raise c.InvalidData(f"{item} is not in findings.json")
        written.append(append(out, item, "proposed", "assistant", None, None, "", False, today))
        if f.get("fix", {}).get("lawyer_check"):
            reason = f["fix"].get("lawyer_check_reason", "")
            written.append(append(out, item, "needs_lawyer", "assistant", None, None, reason, False, today))
    return written


def record(out: Path, item: str, state: str, who, role, note, override: bool, today: datetime.date) -> dict:
    """Write a decision the user stated. Refuses an empty name, role or note, and the state "proposed"."""
    for label, value in (("--who", who), ("--role", role), ("--note", note)):
        if not isinstance(value, str) or not value.strip():
            raise c.Refused(f"record needs a non-empty {label}")
        _check_text(label, value.strip())
    if state == "proposed":
        raise c.Refused("only the assistant proposes; record a decision instead")
    check_item(item)
    _approved_targets(out, [item])
    findings = Path(out) / "findings.json"
    if findings.is_file() or findings.is_symlink():
        findings_by_id(out)  # refuses a linked or broken findings file before anything is written
    entry = append(out, item, state, "user", who.strip(), role.strip(), note.strip(), override, today)
    sync_approved(out)
    return entry


# ---------------------------------------------------------------- copies, status and export


def _approved_text(item: str, history: list[dict], finding: dict | None) -> str:
    last = history[-1]
    checks = [e for e in history if e["state"] == "lawyer_checked"]
    lines = [f"Approval recorded: {_md(last['who'])} ({_md(last['role'])}), {_md(last['date'])}.",
             f"Lawyer check recorded: stated by the user ({_md(checks[-1]['who'] or checks[-1]['role'])})."
             if checks else "No lawyer check recorded."]
    if last["override"]:
        lines.append("Approved without the lawyer check the tool flagged.")
    lines.append(AI_DRAFT_LINE)
    fix = (finding or {}).get("fix", {})
    body = fix.get("page_draft") or fix.get("app_instruction") or (finding or {}).get("title", item)
    return "\n".join(lines + ["", f"Item: {item}", "", body, "", c.DRAFT_LINE, ""])


def _approved_targets(out: Path, items) -> dict:
    """Paths of the approved copies; refused before anything is written when a link is planted there."""
    folder = Path(out) / "approved"
    if folder.is_symlink():
        raise c.Refused(f"{folder} is a symbolic link; not writing there")
    targets = {item: folder / f"{item}.md" for item in items}
    for target in targets.values():
        if target.is_symlink():
            raise c.Refused(f"{target} is a symbolic link; not writing there")
    return targets


def sync_approved(out: Path) -> None:
    """approved/ holds one file per item whose current state is approved, and nothing else."""
    entries = load(out)
    states = current_states(entries)
    targets = _approved_targets(out, states)
    (Path(out) / "approved").mkdir(exist_ok=True)
    findings = findings_by_id(out) if (Path(out) / "findings.json").is_file() else {}
    keep = set()
    for item, state in states.items():
        target = targets[item]
        if state == "approved":
            history = [e for e in entries if e["item"] == item]
            c.write_text(target, _approved_text(item, history, finding_for(item, findings)))
            keep.add(target.name)
    for path in (Path(out) / "approved").iterdir():
        if path.name not in keep and (path.is_symlink() or path.is_file()):
            path.unlink()  # removes a link itself, never what it points to


def status(out: Path) -> list[dict]:
    entries = load(out)
    last = {}
    for e in entries:
        last[e["item"]] = e
    return [{"date": e["date"], "item": i, "state": e["state"], "who": " ".join(c.visible(e["who"] or "").split())}
            for i, e in sorted(last.items())]


def export(out: Path, target: Path) -> Path:
    _path(out)  # refuses a linked output folder before anything is resolved
    if Path(target).is_symlink():
        raise c.Refused(f"{target} is a symbolic link; not writing there")
    name = Path(target).name
    if not name.lower().endswith(".md") or name.lower() in NOT_EXPORT_NAMES:
        raise c.Refused(f"export writes a Markdown file of its own, not {name}")
    if Path(target).is_file() and not Path(target).read_text(encoding="utf-8", errors="replace").startswith(
            "# Approvals record"):
        raise c.Refused(f"{name} exists and is not an approvals export; not replacing it")
    out, target = Path(out).resolve(), Path(target).resolve()
    if out not in target.parents:
        raise c.Refused(f"export writes only inside {out}")
    entries = load(out)
    check_chain(entries)
    rows = ["| Seq | Date | Item | State | Actor | Who | Role | Override | Note |", "|---|---|---|---|---|---|---|---|---|"]
    for e in entries:
        cells = [str(e["seq"]), e["date"], e["item"], e["state"], e["actor"], e["who"] or "", e["role"] or "",
                 "yes" if e["override"] else "no", e["note"]]
        rows.append("| " + " | ".join(_md(x) for x in cells) + " |")
    text = "\n".join(["# Approvals record", "", EXPORT_FIRST, "", c.LEDGER_NOTICE, "", *rows, ""])
    c.write_text(target, text)
    return target


# ---------------------------------------------------------------- command line


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise c.UsageError(message)


def parse_args(argv):
    parser = _Parser(prog="ledger.py", description="The approvals ledger.")
    parser.add_argument("command", choices=["init", "propose", "record", "status", "verify", "export"])
    parser.add_argument("project_dir")
    parser.add_argument("items", nargs="*")
    parser.add_argument("--out", help="output folder (default PROJECT_DIR/legal-review)")
    parser.add_argument("--all", action="store_true", help="propose every finding not yet in the ledger")
    parser.add_argument("--state")
    parser.add_argument("--who")
    parser.add_argument("--role")
    parser.add_argument("--note")
    parser.add_argument("--override-lawyer-check", action="store_true")
    parser.add_argument("--file", default="APPROVALS.md", help="export file name inside the output folder")
    return parser.parse_args(argv)


def run(args, out: Path, today: datetime.date) -> str:
    if args.command == "init":
        return f"Created: {init(out)}"
    if args.command == "propose":
        items = args.items
        if args.all:
            known = current_states(load(out))
            items = [i for i in findings_by_id(out) if i not in known]
        return f"Proposed: {len(propose(out, items, today))} entries written."
    if args.command == "record":
        if len(args.items) != 1:
            raise c.UsageError("record takes exactly one item")
        e = record(out, args.items[0], args.state or "", args.who, args.role, args.note, args.override_lawyer_check,
                   today)
        return f"Recorded: {e['item']} -> {e['state']} for {e['who']} ({e['role']}), as stated by the user."
    if args.command == "status":
        rows = status(out)
        return "\n".join(f"{r['item']}  {r['state']}  {r['date']}  {r['who']}" for r in rows) or "No entries."
    if args.command == "verify":
        return f"Ledger chain intact: {verify(out)} entries."
    return f"Written: {export(out, out / Path(args.file).name)}"


def main(argv=None) -> int:
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        root = Path(args.project_dir)
        if not root.is_dir():
            raise c.UsageError(f"not a folder: {root}")
        print(run(args, Path(args.out) if args.out else root / "legal-review", c.today()))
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
