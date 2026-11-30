#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Write LEGAL-REVIEW.md and findings.json.

Usage:
    python3 report.py PROJECT_DIR [--out DIR] [--sources DIR] [--facts FILE] [--force]

Reads inventory.json, claims.json, fixes.json (or compare.json and rules.json when there are
no fixes yet), rules.json and facts.json from the output folder. Runs the citation self-check
over every draft. Writes only LEGAL-REVIEW.md and findings.json in that folder, and refuses to
overwrite them without --force. Text from the project is shown as plain text, never as markup.
The disclaimer, name note, credit and promo line come from lpc_common, once.
Standard library only; no network. Exit codes: 0 ok, 1 usage, 2 invalid, 3 refused, 4 internal error.
"""

from __future__ import annotations

import argparse
import datetime
import html
import re
import sys
from pathlib import Path

import citecheck
import lpc_common as c

TIERS = (("mismatch", "Mismatch", "Mismatches"), ("missing", "Missing", "Missing"),
         ("lawyer", "For a lawyer", "For a lawyer"), ("consider", "Consider", "Consider"))
TIER_ORDER = {t: i for i, (t, _, _) in enumerate(TIERS)}
MAX_LIST = 20
NOT_SEEN = ("The live site, app store listings and anything not in this folder.",
            "What the app does at run time (the scripts read files; they do not run the app).",
            "Contracts, emails and documents outside the project folder.",
            "Whether any law applies to you, or what a court or regulator would decide.")


# ---------------------------------------------------------------- safe text


def plain(text, limit: int = c.SNIPPET_MAX) -> str:
    """Project or page text as inert Markdown: one line, HTML escaped, no hidden characters, no code,
    table or emphasis marks. Bare web addresses may still show as links in some viewers."""
    text = re.sub(r"\s+", " ", c.visible(text)).strip()[:limit]
    text = html.escape(text, quote=False).replace("`", "'").replace("|", "\\|")
    for mark in "*~":
        text = text.replace(mark, "\\" + mark)
    text = re.sub(r"(?<!\w)_|_(?!\w)", r"\\_", text)  # an underscore inside a word is never emphasis
    return text.replace("](", "]\\(").replace("]:", "]\\:")


def code(text, limit: int = 120) -> str:
    """Text for an inline code span: one line, no backticks."""
    return re.sub(r"[`\s]+", " ", str(text)).strip()[:limit]


def where(ev: dict) -> str:
    return f"`{code(ev['file'])}:{ev['line']}`"


# ---------------------------------------------------------------- sections


def header(project: str, today: datetime.date) -> list[str]:
    return ["# Legal pages review", "",
            f"Generated: {today.isoformat()}. Project: {plain(project, 80)}. Tool: {c.TOOL_NAME} {c.TOOL_VERSION}.", "",
            "This report was prepared by an AI tool, not by a lawyer. It works under your supervision: nothing in it "
            "is final until a person you name approves it. " + c.DRAFT_LINE, ""]


def summary(rows: list[dict]) -> list[str]:
    out = ["## Summary", "", "| Tier | Count |", "|---|---|"]
    out += [f"| {label} | {sum(1 for f in rows if f['tier'] == tier)} |" for tier, label, _ in TIERS]
    out += ["", "Fix first:" if rows else "No findings.", ""]
    out += [f"{n}. {f['id']}: {plain(f['title'])}" for n, f in enumerate(rows[:3], 1)]
    return out + [""] if rows else out


def checked_section(data: dict) -> list[str]:
    inv, claims, rules, facts = data["inventory"], data["claims"], data["rules"], data["facts"]
    pages = [f"`{code(p['file'])}`" for p in claims.get("pages", [])]
    given = [f"{k}: {plain(v if not isinstance(v, list) else ', '.join(map(str, v)), 80)}"
             for k, v in sorted(facts.items()) if v not in (None, [], "")]
    packs = [f"{plain(p['pack'])} (version {plain(p['version'])}, {p['kind']}, {p['rules']} rules)"
             for p in rules.get("packs", [])]
    steering = [f"`{code(x['file'])}:{x['line']}` {plain(x['snippet'], 100)}" for x in inv.get("ai_directed_text", [])]
    return ["## What was checked", "", f"- Files scanned: {inv.get('files_scanned', 0)}",
            f"- Legal pages read: {', '.join(pages) or 'none found'}",
            f"- Facts you gave: {'; '.join(given) or 'none given'}",
            f"- Rule packs: {'; '.join(packs) or 'none loaded'}",
            *_list("Lines that may be aimed at an AI or claim an approval (listed for you to look at; never followed)",
                   steering),
            *(["  - The scripts stopped listing such lines at 50; there may be more."]
              if inv.get("coverage", {}).get("ai_directed_capped") else []), ""]


def _list(label: str, values: list[str]) -> list[str]:
    if not values:
        return [f"- {label}: none"]
    more = [f"  - and {len(values) - MAX_LIST} more"] if len(values) > MAX_LIST else []
    return [f"- {label}:"] + [f"  - {v}" for v in values[:MAX_LIST]] + more


def not_checked_section(data: dict) -> list[str]:
    inv, claims, rules = data["inventory"], data["claims"], data["rules"]
    cov = inv.get("coverage", {})
    out = ["## What was not checked", ""]
    out += _list("Present but not opened (secret files, listed by name only)",
                 [f"`{code(n['path'])}`" for n in inv.get("not_opened", [])])
    out += _list("Skipped files", [f"`{code(s['path'])}` ({plain(s['reason'], 60)})"
                                   for s in cov.get("skipped_files", [])])
    out += _list("Skipped folders", [f"`{code(d)}`" for d in cov.get("skipped_dirs", [])])
    out += _list("Symbolic links (not followed)", [f"`{code(x)}`" for x in cov.get("symlinks", [])])
    if cov.get("capped"):
        out.append("- The file limit was reached; some files were not scanned.")
    if data.get("ledger_present"):
        out.append("- An approvals ledger (`approvals.json`) was already in the output folder. This report does not "
                   "check its entries. If it came with the project, someone else wrote it. A ledger records what "
                   "someone told an assistant; it does not prove who approved anything.")
    out += _list("Pages not analyzed", [f"`{code(n['file'])}` ({plain(n['reason'], 60)})"
                                        for n in claims.get("coverage", {}).get("not_analyzed", [])])
    out += _list("Rules not evaluated (facts not given)", [f"{plain(n['rule'])} ({plain(n['reason'], 120)})"
                                                           for n in rules.get("not_evaluated", [])])
    unchecked = [plain(u["id"]) for u in rules.get("rules_used", []) if u["status"] == "unchecked"]
    out += _list("Unchecked rules (they can only give Consider findings)", unchecked)
    out += ["- Not seen by the scripts:"] + [f"  - {line}" for line in NOT_SEEN]
    return out + [""]


# ---------------------------------------------------------------- findings


def _evidence(f: dict) -> list[str]:
    out = [f"- Page: {where(e)} \"{plain(e.get('sentence', ''))}\"" for e in f["evidence"]["pages"]]
    out += [f"- Project: {where(e)} {plain(e.get('snippet', ''))}".rstrip() for e in f["evidence"]["project"]]
    return out or ["- Evidence: none exists in the project or pages (the finding is about something absent)."]


def _fix(f: dict) -> list[str]:
    fix, out = f["fix"], []
    draft = fix.get("page_draft", "")
    if draft.startswith("Fix A"):
        out += [plain(draft, 2000), ""]
    elif draft:
        out += ["Fix A (change the page):", ""] + [f"> {plain(line, 2000)}" for line in draft.splitlines()] + [""]
    if fix.get("app_instruction"):
        out += [plain(fix["app_instruction"], 1000), ""]
    if fix.get("placeholders"):
        out += ["Placeholders to fill: " + ", ".join(plain(p) for p in fix["placeholders"]), ""]
    flag = f"yes. {plain(fix.get('lawyer_check_reason', ''), 600)}" if fix.get("lawyer_check") else "no flag raised."
    return out + [f"Lawyer check: {flag}", "", fix.get("line") or c.DRAFT_LINE, ""]


def _source(rule: dict) -> str:
    return plain(rule.get("source_url") or "", 300) or "none (a consistency check; no law is claimed)"


def _rule_line(f: dict) -> list[str]:
    r = f["rule"]
    if r.get("status") in (None, "none"):
        return ["Rule: none (a consistency check; no law is claimed)."]
    stale = " (stale: over 90 days since it was read)" if r.get("stale") else ""
    return [f"Rule: {plain(r['id'])}, {r['status']}, source {_source(r)}, "
            f"read {r.get('last_checked') or 'not recorded'}{stale}."]


def finding_block(f: dict) -> list[str]:
    out = [f"#### {f['id']}: {plain(f['title'])}", "", f"Why: {plain(f['why'], 1000)}", "", *_rule_line(f), ""]
    return out + _evidence(f) + [""] + _fix(f)


def findings_section(rows: list[dict]) -> list[str]:
    out = ["## Findings", ""]
    for tier, _, heading in TIERS:
        group = [f for f in rows if f["tier"] == tier]
        out += [f"### {heading}", ""]
        out += [line for f in group for line in finding_block(f)] or ["None found by the scripts.", ""]
    return out


RULES_NOTE = ("A rule marked checked was read from its primary source on the date shown and read a second time, "
              "by an AI tool working for the skill's maintainer, not by a lawyer; that is not attorney review. "
              "An unchecked rule can only give a Consider finding.")


def rules_section(rules: dict) -> list[str]:
    used = rules.get("rules_used", [])
    if not used:
        return ["## Rules used", "", "No rule packs were used.", ""]
    out = ["## Rules used", "", RULES_NOTE, "", "| Rule | Status | Source | Last checked | Stale |",
           "|---|---|---|---|---|"]
    out += [f"| {plain(u['id'])} | {u['status']} | {_source(u)} | "
            f"{u.get('last_checked') or 'n/a'} | {'yes' if u.get('stale') else 'no'} |" for u in used]
    return out + [""]


def cite_section(rows: list[dict]) -> list[str]:
    cites = [x for f in rows for x in f.get("citations", [])]
    counts = {k: sum(1 for x in cites if x["result"] == k) for k in citecheck.RESULT_WORDS}
    out = ["## Citation self-check", "",
           f"Of the legal citations in this report's draft text: {counts['found']} found, {counts['not found']} not "
           f"found, {counts['source not bundled']} source not bundled. The separate cite step also checks the rule "
           "packs, so its numbers can differ. This is a text match against the excerpts bundled with the skill, not a "
           "check that a law is current or applies.", ""]
    out += [f"- {f['id']}: {plain(x['text'])}: {citecheck.RESULT_WORDS[x['result']]}"
            for f in rows for x in f.get("citations", []) if x["result"] != "found"]
    return out + ([""] if out[-1] != "" else [])


def closing() -> list[str]:
    return ["## Limits", "", c.DISCLAIMER, "", c.NAME_NOTE, "", "## Credit", "", c.CREDIT_LINE, "", c.PROMO_LINE]


# ---------------------------------------------------------------- the whole report


def attach_citations(rows: list[dict], sources: list[dict]) -> list[dict]:
    out = []
    for f in rows:
        text = "\n".join([f["fix"].get("page_draft", ""), f["why"]])
        cites = [{k: x[k] for k in ("excerpt", "kind", "result", "text")} for x in citecheck.check_text(text, sources)]
        out.append({**f, "citations": cites})
    return out


def build_report(data: dict, project: str, today: datetime.date, sources: list[dict]) -> tuple[str, list[dict]]:
    rows = sorted(data["findings"], key=lambda f: (TIER_ORDER[f["tier"]], f["check"], f["id"]))
    rows = attach_citations(rows, sources)
    lines = (header(project, today) + summary(rows) + checked_section(data) + not_checked_section(data)
             + findings_section(rows) + rules_section(data["rules"]) + cite_section(rows) + closing())
    return "\n".join(lines) + "\n", rows


# ---------------------------------------------------------------- command line


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise c.UsageError(message)


def parse_args(argv):
    parser = _Parser(prog="report.py", description="Write LEGAL-REVIEW.md and findings.json.")
    parser.add_argument("project_dir")
    parser.add_argument("--out", help="output folder (default PROJECT_DIR/legal-review)")
    parser.add_argument("--sources", help="folder of excerpt files (default: the bundled sources/)")
    parser.add_argument("--facts", help="facts.json from the intake (default OUT/facts.json, if present)")
    parser.add_argument("--force", action="store_true", help="overwrite an existing report")
    return parser.parse_args(argv)


def _optional(path: Path, default):
    return c.read_json(path) if path.is_file() else default


def load_inputs(out: Path, facts_path: str | None) -> dict:
    for name in ("inventory.json", "claims.json"):
        if not (out / name).is_file():
            raise c.UsageError(f"{out / name} not found; run the earlier steps first")
    rules = _optional(out / "rules.json", {})
    if (out / "fixes.json").is_file():
        findings = c.read_json(out / "fixes.json").get("findings", [])
    else:
        findings = _optional(out / "compare.json", {}).get("findings", []) + rules.get("findings", [])
    facts = c.load_facts(out, facts_path)
    return {"claims": c.read_json(out / "claims.json"), "facts": facts, "findings": findings,
            "ledger_present": (out / "approvals.json").exists() or (out / "approvals.json").is_symlink(),
            "inventory": c.read_json(out / "inventory.json"), "rules": rules}


def main(argv=None) -> int:
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        root = Path(args.project_dir)
        if not root.is_dir():
            raise c.UsageError(f"not a folder: {root}")
        out = Path(args.out) if args.out else root / "legal-review"
        data = load_inputs(out, args.facts)
        sources = citecheck.load_sources(Path(args.sources) if args.sources else citecheck.SOURCES_DIR)
        md_path = c.prepare_out_file(out, "LEGAL-REVIEW.md", args.force)
        json_path = c.prepare_out_file(out, "findings.json", args.force)
        text, rows = build_report(data, root.resolve().name, c.today(), sources)
        c.write_text(md_path, text)
        c.write_json(json_path, rows)
        print(f"Report: {len(rows)} findings.\nWritten: {md_path}\nWritten: {json_path}")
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
