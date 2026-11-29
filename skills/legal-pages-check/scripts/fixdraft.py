#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Draft fixes for findings (spec section 7): Fix A (page text) and Fix B (app change).

Usage:
    python3 fixdraft.py PROJECT_DIR [--out DIR] [--clauses DIR] [--facts FILE] [--force] [--json]

Reads compare.json, rules.json (if present), inventory.json and facts.json from the output
folder and the clause files, and writes fixes.json: {"findings": [...]} with "fix" filled in.

A clause fills a fact only from facts.json, and a list of services only from the inventory.
Every other company-specific field stays a visible placeholder such as [COMPANY NAME]. An
address, a legal entity name, a retention period, a date and a jurisdiction are never guessed.
Every draft carries the line "Draft text to review. Not legal advice."
Standard library only; no network. Exit codes: 0 ok, 1 usage, 2 invalid, 3 refused, 4 internal error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import lpc_common as c

CLAUSES_DIR = Path(__file__).resolve().parent.parent / "clauses"
FACT_TOKENS = {"operator_name": "[COMPANY NAME]", "contact_email": "[CONTACT EMAIL]",
               "operator_country": "[COUNTRY]", "minimum_age": "[MINIMUM AGE]"}
FIXED_TOKENS = {"operator_address": "[COMPANY ADDRESS]", "effective_date": "[EFFECTIVE DATE]",
                "retention_period": "[RETENTION PERIOD]", "governing_law": "[GOVERNING LAW]",
                "data_location": "[DATA LOCATION]", "price": "[PRICE]", "billing_period": "[BILLING PERIOD]",
                "cancel_steps": "[HOW TO CANCEL]"}
TOKEN_RE = re.compile(r"\{\{\s*([a-z_]+)(?::([a-z_,]+))?\s*\}\}")
CLAUSE_KINDS = {"standard", "arbitration", "liability", "governing_law", "auto_renewal", "children", "transfers"}
ALWAYS_LAWYER = {"arbitration": "it is an arbitration clause", "liability": "it limits liability",
                 "governing_law": "it chooses a governing law", "auto_renewal": "it covers automatic renewal"}
EU_COUNTRIES = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV",
                "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"}
MAX_PLACEHOLDERS = 3
CHILD_CHECK_RE = re.compile(r"(?:^|[-.])(?:age|child|children|minor|minors|coppa|kids)(?=$|[-.])")
APP_STEPS = {
    "cmp-no-cookies-vs-analytics": "remove or turn off the tracking code at {project}",
    "cmp-no-collect-vs-forms": "stop collecting the personal fields at {project}, or keep them only if needed",
    "cmp-retention": "change the retention setting at {project} to match the page",
}


# ---------------------------------------------------------------- clauses


def parse_clause(name: str, text: str) -> dict:
    head, sep, body = text.partition("\n---\n")
    fields = {k.strip().lower(): v.strip() for k, v in
              (line.split(":", 1) for line in head.splitlines() if ":" in line)}
    if not sep or not fields.get("clause") or fields.get("kind") not in CLAUSE_KINDS:
        raise c.InvalidData(f"clause {name}: needs Clause, Title, Answers and Kind ({sorted(CLAUSE_KINDS)}), then ---")
    for m in TOKEN_RE.finditer(body):
        if m.group(1) not in FACT_TOKENS and m.group(1) not in FIXED_TOKENS and m.group(1) not in ("services", "ai_providers"):
            raise c.InvalidData(f"clause {name}: unknown placeholder {{{{{m.group(1)}}}}}")
    answers = {a.strip() for a in fields.get("answers", "").split(",") if a.strip()}
    return {"answers": answers, "body": body.strip(), "id": fields["clause"], "kind": fields["kind"],
            "name": name, "title": fields.get("title", "")}


def load_clauses(folder: Path) -> list[dict]:
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return [parse_clause(p.name, p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.md"))]


def pick_clause(finding: dict, clauses: list[dict]) -> dict | None:
    keys = {finding["check"], finding["rule"].get("id", "")}
    return next((cl for cl in clauses if cl["answers"] & keys), None)


# ---------------------------------------------------------------- filling


def _names(inventory: dict, categories: list[str]) -> list[str]:
    return sorted({i["name"] for i in inventory.get("items", []) if i["category"] in categories})


def fill(body: str, facts: dict, inventory: dict) -> tuple[str, list[str]]:
    """Fill tokens from facts and the inventory; everything else becomes a visible placeholder."""
    placeholders = []

    def one(m: re.Match) -> str:
        token, arg = m.group(1), m.group(2)
        value = None
        if token in FACT_TOKENS and facts.get(token) not in (None, ""):
            value = str(facts[token])
        elif token == "services":
            value = ", ".join(_names(inventory, arg.split(",") if arg else [])) or None
        elif token == "ai_providers":
            value = ", ".join(facts.get("ai_providers") or _names(inventory, ["ai"])) or None
        if value is None:
            value = FACT_TOKENS.get(token) or FIXED_TOKENS.get(token) or (
                "[AI PROVIDER]" if token == "ai_providers" else "[SERVICE NAMES]")
            placeholders.append(value)
        return value

    return TOKEN_RE.sub(one, body), sorted(set(placeholders))


def _where(rows: list[dict]) -> str:
    return ", ".join(f"{r['file']}:{r['line']}" for r in rows[:3]) or "the place the finding names"


def app_instruction(finding: dict) -> str:
    """Fix B, for mismatches only: what to change in the project, with file and line."""
    if finding["tier"] != "mismatch" or finding["check"] == "cmp-leftovers":
        return ""
    ev = finding["evidence"]
    step = APP_STEPS.get(finding["check"], "change the project at {project} so it does what the page says")
    return (f"Fix B (change the app): {step.format(project=_where(ev['project']))}. "
            f"Or use Fix A to change the page sentence at {_where(ev['pages'])}. Choose one; a person decides.")


# ---------------------------------------------------------------- the lawyer-check flag


def _region_reason(facts: dict) -> str | None:
    regions = facts.get("user_regions") or []
    home = (facts.get("operator_country") or "").upper()
    families = {r.split("-")[0].upper() for r in regions}
    if not families:
        return None
    if not home:
        return "users may be in other countries and the operator's country is not given" if families & {"EU", "UK"} else None
    home_family = "EU" if home in EU_COUNTRIES else ("UK" if home in ("GB", "UK") else home)
    if families - {home_family}:
        return "data may leave the users' region"
    return None


def lawyer_reasons(finding: dict, facts: dict, clause: dict | None, placeholders: list[str]) -> list[str]:
    out = []
    if finding["tier"] == "lawyer":
        out.append("the finding needs a person's judgment")
    if finding["rule"].get("status") == "unchecked":
        out.append("the rule is unchecked")
    child_words = CHILD_CHECK_RE.search(finding["check"])
    if child_words or facts.get("children_audience") in ("mixed", "directed", "unsure") or (
            clause and clause["kind"] == "children"):
        out.append("children may be involved")
    if facts.get("sensitive_data"):
        out.append("sensitive data is involved")
    region = _region_reason(facts) or ("it is about international transfers" if clause and clause["kind"] == "transfers" else None)
    if region:
        out.append(region)
    if clause and clause["kind"] in ALWAYS_LAWYER:
        out.append(ALWAYS_LAWYER[clause["kind"]])
    if finding["tier"] == "mismatch" and finding["check"] != "cmp-leftovers" and finding["evidence"]["pages"]:
        out.append("the draft changes a promise the page makes to users")
    if len(placeholders) > MAX_PLACEHOLDERS:
        out.append(f"the draft has {len(placeholders)} placeholders to fill")
    return out


def draft_fix(finding: dict, facts: dict, inventory: dict, clauses: list[dict]) -> dict:
    clause = pick_clause(finding, clauses)
    page_draft, placeholders = fill(clause["body"], facts, inventory) if clause else ("", [])
    if finding["check"] == "cmp-leftovers":
        page_draft = (f"Fix A (change the page): replace the unfinished text at {_where(finding['evidence']['pages'])} "
                      "with the real wording, or remove it.")
    reasons = lawyer_reasons(finding, facts, clause, placeholders)
    reason = ("A lawyer should check this draft because " + "; ".join(reasons) + ".") if reasons else ""
    return {"app_instruction": app_instruction(finding), "lawyer_check": bool(reasons), "lawyer_check_reason": reason,
            "line": c.DRAFT_LINE, "page_draft": page_draft, "placeholders": placeholders}


def draft_all(findings: list[dict], facts: dict, inventory: dict, clauses: list[dict]) -> dict:
    return {"findings": [{**f, "fix": draft_fix(f, facts, inventory, clauses)} for f in findings]}


# ---------------------------------------------------------------- command line


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise c.UsageError(message)


def parse_args(argv):
    parser = _Parser(prog="fixdraft.py", description="Draft fixes for the findings.")
    parser.add_argument("project_dir")
    parser.add_argument("--out", help="output folder holding compare.json (default PROJECT_DIR/legal-review)")
    parser.add_argument("--clauses", help="folder of clause files (default: the bundled clauses/)")
    parser.add_argument("--facts", help="facts.json from the intake (default OUT/facts.json, if present)")
    parser.add_argument("--force", action="store_true", help="overwrite an existing fixes.json")
    parser.add_argument("--json", action="store_true", help="print the JSON instead of a summary")
    return parser.parse_args(argv)


def load_inputs(out: Path, facts_path: str | None) -> tuple[list, dict, dict]:
    if not (out / "compare.json").is_file():
        raise c.UsageError(f"{out / 'compare.json'} not found; run the compare step first")
    findings = c.read_json(out / "compare.json").get("findings", [])
    if (out / "rules.json").is_file():
        findings += c.read_json(out / "rules.json").get("findings", [])
    inventory = c.read_json(out / "inventory.json") if (out / "inventory.json").is_file() else {"items": []}
    path = Path(facts_path) if facts_path else out / "facts.json"
    facts = c.read_json(path) if (facts_path or path.is_file()) else {}
    problems = c.validate_facts(facts)
    if problems:
        raise c.InvalidData(f"{path}: " + "; ".join(problems))
    return findings, inventory, facts


def main(argv=None) -> int:
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        root = Path(args.project_dir)
        if not root.is_dir():
            raise c.UsageError(f"not a folder: {root}")
        out = Path(args.out) if args.out else root / "legal-review"
        findings, inventory, facts = load_inputs(out, args.facts)
        clauses = load_clauses(Path(args.clauses) if args.clauses else CLAUSES_DIR)
        target = c.prepare_out_file(out, "fixes.json", args.force)
        result = draft_all(findings, facts, inventory, clauses)
        c.write_json(target, result)
        flagged = sum(1 for f in result["findings"] if f["fix"]["lawyer_check"])
        text = f"Fixes: {len(result['findings'])} findings, {flagged} flagged for a lawyer check.\nWritten: {target}"
        print(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False) if args.json else text)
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
