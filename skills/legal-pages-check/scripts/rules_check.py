#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Check the project against the bundled rule packs (spec section 4, rule pack file).

Usage:
    python3 rules_check.py PROJECT_DIR [--out DIR] [--rules DIR] [--facts FILE] [--force] [--json]

Reads inventory.json and claims.json from the output folder, the facts from facts.json
(if present), the legal pages named in claims.json, and every rules/*.json pack. Writes
rules.json: {"findings", "rules_used", "not_evaluated", "packs"}.

A requirement with tier_if_unmet "missing" gives a Missing finding only when its rule is
"checked" (primary source URL, read date, checker). An "unchecked" rule only ever gives
"consider". A rule whose conditions need a fact the user has not given is not evaluated and
is listed so the report can say so. A malformed pack stops the run with exit code 2.
Standard library only; no network. Exit codes: 0 ok, 1 usage, 2 invalid, 3 refused, 4 internal error.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

import lpc_common as c
import policy_claims

RULES_DIR = Path(__file__).resolve().parent.parent / "rules"
STALE_AFTER_DAYS = 90
PACK_KINDS = {"law", "platform", "consistency"}
TIERS_UNMET = {"missing", "lawyer", "consider"}
CHECK_TYPES = {"claim_present", "claim_absent", "text_mentions", "text_lacks", "inventory_has", "inventory_lacks",
               "fact_is", "link_present"}
RULE_KEYS = ("id", "title", "jurisdiction", "applies_when", "requirements", "status")
LAW_WORDS_RE = re.compile(r"(?i)\b(?:statute|statutory|regulation|U\.S\.C|C\.F\.R|CFR|required by law|the law requires|"
                          r"section \d|article \d|act of \d{4})\b|§")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIER_ORDER = {"mismatch": 0, "missing": 1, "lawyer": 2, "consider": 3}


# ---------------------------------------------------------------- validation


def _date_problem(value, today: datetime.date) -> str | None:
    if not isinstance(value, str) or not DATE_RE.match(value):
        return "is not a YYYY-MM-DD date"
    try:
        when = datetime.date.fromisoformat(value)
    except ValueError:
        return "is not a real date"
    return "is in the future" if when > today else None


def _check_problems(check) -> list[str]:
    if not isinstance(check, dict) or check.get("type") not in CHECK_TYPES:
        return [f"unknown check type: {check.get('type') if isinstance(check, dict) else check!r}"]
    kind, out = check["type"], []
    if kind.startswith("claim_") and check.get("claim") not in c.CLAIM_TYPES:
        out.append(f"unknown claim type in check: {check.get('claim')!r}")
    if kind.startswith("text_") and not (isinstance(check.get("any"), list) and check["any"]):
        out.append("text check needs a non-empty 'any' list")
    if kind.startswith("inventory_") and check.get("category") not in c.INVENTORY_CATEGORIES:
        out.append(f"unknown inventory category in check: {check.get('category')!r}")
    if kind == "fact_is" and (check.get("fact") not in c.FACT_SCHEMA or "equals" not in check):
        out.append("fact_is needs a known 'fact' and an 'equals' value")
    return out


def _requirement_problems(req, kind: str) -> list[str]:
    if not isinstance(req, dict) or not req.get("id") or not req.get("text"):
        return ["each requirement needs an id and a text"]
    out = [f"requirement {req['id']}: {p}" for p in _check_problems(req.get("check"))]
    if req.get("tier_if_unmet") not in TIERS_UNMET:
        out.append(f"requirement {req['id']}: tier_if_unmet must be one of {sorted(TIERS_UNMET)}")
    if kind == "consistency" and LAW_WORDS_RE.search(req["text"]):
        out.append(f"requirement {req['id']}: a consistency pack may not state a legal requirement")
    return out


def _source_problems(rule: dict, kind: str, today: datetime.date) -> list[str]:
    source, out = rule.get("source"), []
    if kind != "consistency":
        url = source.get("url") if isinstance(source, dict) else None
        if not url:
            out.append("needs a source with a url")
        elif not str(url).startswith("https://"):
            out.append("source url must be https")
    if rule.get("status") == "checked":
        problem = _date_problem(rule.get("last_checked"), today)
        if problem:
            out.append(f"last_checked {problem}")
        if not rule.get("checked_by"):
            out.append("a checked rule needs checked_by")
    return out


def _condition_problems(when) -> list[str]:
    out = []
    for cond in list(when.get("all", [])) + list(when.get("any", [])):
        if not isinstance(cond, dict):
            out.append(f"condition is not an object: {cond!r}")
        elif "fact" in cond:
            if cond["fact"] not in c.FACT_SCHEMA:
                out.append(f"condition names an unknown fact: {cond['fact']!r}")
        elif "inventory" in cond:
            if cond["inventory"] not in c.INVENTORY_CATEGORIES:
                out.append(f"condition names an unknown inventory category: {cond['inventory']!r}")
        elif "claim" in cond:
            if cond["claim"] not in c.CLAIM_TYPES:
                out.append(f"condition names an unknown claim type: {cond['claim']!r}")
        else:
            out.append(f"condition needs fact, inventory or claim: {cond!r}")
    return out


def rule_problems(rule, kind: str, today: datetime.date) -> list[str]:
    if not isinstance(rule, dict):
        return ["each rule must be a JSON object"]
    missing = [k for k in RULE_KEYS if k not in rule]
    if missing:
        return [f"missing keys: {', '.join(missing)}"]
    out = []
    if rule["status"] not in ("checked", "unchecked"):
        out.append("status must be checked or unchecked")
    if not isinstance(rule["applies_when"], dict):
        out.append("applies_when must be an object with 'all' and 'any' lists")
    else:
        out += _condition_problems(rule["applies_when"])
    if not isinstance(rule["requirements"], list) or not rule["requirements"]:
        return out + ["needs at least one requirement"]
    for req in rule["requirements"]:
        out += _requirement_problems(req, kind)
    return out + _source_problems(rule, kind, today)


def validate_pack(pack, today: datetime.date | None = None) -> list[str]:
    """Plain-words problems with one pack (empty when it is valid)."""
    today = today or datetime.date.today()
    if not isinstance(pack, dict) or not all(k in pack for k in ("pack", "version", "kind", "rules")):
        return ["a pack needs the keys pack, version, kind and rules"]
    out = [] if pack["kind"] in PACK_KINDS else [f"kind must be one of {sorted(PACK_KINDS)}"]
    if not isinstance(pack["rules"], list):
        return out + ["rules must be a list"]
    seen = set()
    for rule in pack["rules"]:
        rid = rule.get("id", "?") if isinstance(rule, dict) else "?"
        if rid in seen:
            out.append(f"rule {rid}: duplicate rule id")
        seen.add(rid)
        out += [f"rule {rid}: {p}" for p in rule_problems(rule, pack["kind"], today)]
    return out


def load_packs(rules_dir: Path, today: datetime.date) -> list[tuple[dict, str]]:
    packs, problems = [], []
    for path in sorted(Path(rules_dir).glob("*.json")):
        pack = c.read_json(path)
        problems += [f"{path.name}: {p}" for p in validate_pack(pack, today)]
        packs.append((pack, path.name))
    if problems:
        raise c.InvalidData("rule pack problems:\n  " + "\n  ".join(problems))
    return packs


# ---------------------------------------------------------------- inputs


def page_texts(root: Path, pages: list[str]) -> dict:
    """Sentences of each legal page, with line numbers (same reader as policy_claims)."""
    out = {}
    for rel in pages:
        _, blocks = policy_claims.page_blocks(rel, c.read_lines(root, rel))
        out[rel] = [s for block in blocks for s in policy_claims.split_sentences(block)]
    return out


class Inputs:
    def __init__(self, facts, inventory, claims, texts):
        self.facts = facts or {}
        self.items = inventory.get("items", [])
        self.claims = claims.get("claims", [])
        self.texts = texts

    def claims_of(self, cond: dict) -> list[dict]:
        return [k for k in self.claims if k["type"] == cond.get("claim")
                and ("polarity" not in cond or k["polarity"] == cond["polarity"])]

    def items_of(self, cond: dict, key: str = "category") -> list[dict]:
        return [i for i in self.items if i["category"] == cond.get(key)
                and ("name" not in cond or i["name"] == cond["name"])]

    def sentences_with(self, words) -> list[dict]:
        pats = [re.compile(r"(?<!\w)" + r"[\s\-]+".join(map(re.escape, w.split())) + r"(?!\w)", re.I) for w in words]
        return [{"file": f, "line": n, "sentence": c.snippet(s)} for f in sorted(self.texts)
                for n, s in self.texts[f] if any(p.search(s) for p in pats)]


# ---------------------------------------------------------------- conditions and checks


def _fact_condition(cond: dict, facts: dict):
    value = facts.get(cond["fact"])
    if value is None:
        return None
    if "equals" in cond:
        return value == cond["equals"]
    if "contains" in cond:
        return isinstance(value, list) and cond["contains"] in value
    if "in" in cond:
        return value in cond["in"]
    if cond.get("not_empty"):
        return bool(value)
    return bool(value)


def condition(cond: dict, inp: Inputs):
    """True, False, or None (a fact is unknown). Returns (result, evidence items)."""
    if "fact" in cond:
        return _fact_condition(cond, inp.facts), []
    if "inventory" in cond:
        found = inp.items_of(cond, "inventory")
        return bool(found), found
    if "claim" in cond:
        return bool(inp.claims_of(cond)), []
    raise c.InvalidData(f"unknown condition: {cond}")


def applies(rule: dict, inp: Inputs) -> tuple[str, list, list]:
    """("yes" | "no" | "unknown", evidence items, unknown fact names)."""
    when, evidence, unknown = rule["applies_when"], [], []
    for cond in when.get("all", []):
        result, ev = condition(cond, inp)
        if result is False:
            return "no", [], []
        if result is None:
            unknown.append(cond["fact"])
        evidence += ev
    any_results = [condition(cond, inp) for cond in when.get("any", [])]
    if any_results and not any(res for res, _ in any_results):
        if all(res is False for res, _ in any_results):
            return "no", [], []
        unknown += [cond["fact"] for cond, (res, _) in zip(when["any"], any_results) if res is None]
    evidence += [i for res, ev in any_results if res for i in ev]
    return ("unknown" if unknown else "yes"), evidence, sorted(set(unknown))


def evaluate(check: dict, inp: Inputs) -> tuple[bool, list, list]:
    """(met, page evidence, project evidence) for one requirement check."""
    kind = check["type"]
    if kind in ("claim_present", "claim_absent"):
        found = inp.claims_of(check)
        pages = [dict(k["evidence"]) for k in found]
        return (bool(found), [], []) if kind == "claim_present" else (not found, pages, [])
    if kind in ("text_mentions", "text_lacks"):
        found = inp.sentences_with(check["any"])
        return (bool(found), [], []) if kind == "text_mentions" else (not found, found, [])
    if kind in ("inventory_has", "inventory_lacks"):
        found = inp.items_of(check)
        project = [dict(i["evidence"]) for i in found]
        return (bool(found), [], []) if kind == "inventory_has" else (not found, [], project)
    if kind == "fact_is":
        return inp.facts.get(check["fact"]) == check["equals"], [], []
    links = [i for i in inp.items if i["category"] == "legal_link"
             and ("contains" not in check or check["contains"].lower() in i["name"].lower())]
    return bool(links), [], []


# ---------------------------------------------------------------- findings


def _stale(rule: dict, today: datetime.date) -> bool:
    if rule["status"] != "checked":
        return False
    return (today - datetime.date.fromisoformat(rule["last_checked"])).days > STALE_AFTER_DAYS


def rule_info(rule: dict, today: datetime.date) -> dict:
    source = rule.get("source") or {}
    return {"id": rule["id"], "last_checked": rule.get("last_checked") or "", "source_url": source.get("url", ""),
            "stale": _stale(rule, today), "status": rule["status"]}


def _why(rule: dict, req: dict, tier: str) -> str:
    why = f"Rule says: {req['text']}"
    if rule["status"] == "unchecked":
        why += " This rule is unchecked (not read from its primary source in a session), so it is only a suggestion."
    elif tier == "lawyer":
        why += " Whether this applies depends on facts a person must decide."
    return why


def requirement_finding(rule, req, inp, today, project_ev) -> dict | None:
    met, pages, project = evaluate(req["check"], inp)
    if met:
        return None
    tier = req["tier_if_unmet"] if rule["status"] == "checked" else "consider"
    evidence = {"pages": pages[:10], "project": (project or [dict(i["evidence"]) for i in project_ev])[:10]}
    f = c.Finding.make(tier, f"{rule['id']}.{req['id']}", rule["title"], _why(rule, req, tier),
                       f"{rule['id']}.{req['id']}", "", evidence=evidence, rule=rule_info(rule, today))
    return f.to_dict()


def check_rules(packs, facts, inventory, claims, texts, today: datetime.date | None = None) -> dict:
    """Return the rules.json structure from already validated packs: a list of (pack, file name)."""
    today = today or datetime.date.today()
    inp = Inputs(facts, inventory, claims, texts)
    findings, used, not_evaluated, pack_rows = {}, [], [], []
    for pack, name in packs:
        pack_rows.append({"file": name, "kind": pack["kind"], "pack": pack["pack"], "rules": len(pack["rules"]),
                          "version": pack["version"]})
        for rule in pack["rules"]:
            state, ev, unknown = applies(rule, inp)
            used.append({**rule_info(rule, today), "applied": state, "pack": pack["pack"], "title": rule["title"]})
            if state == "unknown":
                not_evaluated.append({"reason": "facts not given: " + ", ".join(unknown), "rule": rule["id"]})
            if state != "yes":
                continue
            for req in rule["requirements"]:
                f = requirement_finding(rule, req, inp, today, ev)
                if f:
                    findings.setdefault(f["id"], f)
    rows = sorted(findings.values(), key=lambda f: (TIER_ORDER[f["tier"]], f["check"]))
    return {"findings": rows, "not_evaluated": not_evaluated, "packs": pack_rows, "rules_used": used}


# ---------------------------------------------------------------- command line


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise c.UsageError(message)


def parse_args(argv):
    parser = _Parser(prog="rules_check.py", description="Check the project against the rule packs.")
    parser.add_argument("project_dir")
    parser.add_argument("--out", help="output folder holding inventory.json and claims.json (default PROJECT_DIR/legal-review)")
    parser.add_argument("--rules", help="folder of rule packs (default: the bundled rules/)")
    parser.add_argument("--facts", help="facts.json from the intake (default OUT/facts.json, if present)")
    parser.add_argument("--force", action="store_true", help="overwrite an existing rules.json")
    parser.add_argument("--json", action="store_true", help="print the JSON instead of a summary")
    return parser.parse_args(argv)


def load_inputs(root: Path, out: Path, facts_path: str | None):
    for name, step in (("inventory.json", "inventory"), ("claims.json", "claims")):
        if not (out / name).is_file():
            raise c.UsageError(f"{out / name} not found; run the {step} step first")
    inv, claims = c.read_json(out / "inventory.json"), c.read_json(out / "claims.json")
    path = Path(facts_path) if facts_path else out / "facts.json"
    facts = c.read_json(path) if (facts_path or path.is_file()) else {}
    problems = c.validate_facts(facts)
    if problems:
        raise c.InvalidData(f"{path}: " + "; ".join(problems))
    texts = page_texts(root, [p["file"] for p in claims.get("pages", [])])
    return inv, claims, facts, texts


def summary(result: dict, target: Path) -> str:
    counts = {t: 0 for t in TIER_ORDER}
    for f in result["findings"]:
        counts[f["tier"]] += 1
    checked = sum(1 for u in result["rules_used"] if u["status"] == "checked")
    rows = [f"Rules: {len(result['packs'])} packs, {len(result['rules_used'])} rules ({checked} checked).",
            f"  Missing: {counts['missing']}  For a lawyer: {counts['lawyer']}  Consider: {counts['consider']}",
            f"  Not evaluated (facts not given): {len(result['not_evaluated'])}", f"Written: {target}"]
    if not result["packs"]:
        rows.insert(1, "No rule packs found.")
    return "\n".join(rows)


def main(argv=None) -> int:
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        root = Path(args.project_dir)
        if not root.is_dir():
            raise c.UsageError(f"not a folder: {root}")
        rules_dir = Path(args.rules) if args.rules else RULES_DIR
        if args.rules and not rules_dir.is_dir():
            raise c.UsageError(f"rules folder not found: {rules_dir}")
        out = Path(args.out) if args.out else root / "legal-review"
        today = datetime.date.today()
        packs = load_packs(rules_dir, today) if rules_dir.is_dir() else []
        inv, claims, facts, texts = load_inputs(root.resolve(), out, args.facts)
        target = c.prepare_out_file(out, "rules.json", args.force)
        result = check_rules(packs, facts, inv, claims, texts, today)
        c.write_json(target, result)
        print(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False) if args.json else summary(result, target))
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
