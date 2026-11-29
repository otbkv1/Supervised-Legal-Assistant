#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Compare what the legal pages say with what the project does (spec section 6).

Usage:
    python3 compare.py PROJECT_DIR [--out DIR] [--facts FILE] [--force] [--json]

Reads inventory.json and claims.json from the output folder (default PROJECT_DIR/legal-review)
and writes compare.json: {"findings": [...], "candidates": [...], "checks_run": [...]}.

Tier "mismatch" is used only for literal contradictions and template leftovers. A qualified
sentence ("except", "unless", "other than", "only") never gives a mismatch; it can give a
"lawyer" finding. Candidates (a category the pages never name, an AI provider with no AI
disclosure) are not findings: the rule packs decide what they mean.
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

TIER_ORDER = {"mismatch": 0, "missing": 1, "lawyer": 2, "consider": 3}
CHECKS = ("cmp-no-cookies-vs-analytics", "cmp-no-collect-vs-forms", "cmp-no-sharing-vs-sdks", "cmp-min-age-vs-form",
          "cmp-retention", "cmp-named-third-party-unused", "cmp-deletion-promise", "cmp-leftovers",
          "cmp-no-contact", "cmp-no-date", "cmp-links", "cmp-no-pages")
MAX_EVIDENCE = 10
DENIAL_TARGETS = {
    "no_cookies": ({"analytics", "advertising", "cookies"}, "cookies",
                   "analytics or advertising code, or code that sets cookies"),
    "no_tracking": ({"analytics", "advertising"}, "tracking", "analytics or advertising code"),
}
PERSONAL_FIELDS = {"email field", "name field", "phone field", "date of birth field", "address field"}
SHARED_CATEGORIES = {"analytics", "advertising", "support_widget"}
SERVICE_CATEGORIES = ("analytics", "advertising", "payments", "auth", "email", "errors", "ai", "maps",
                      "social_login", "support_widget")
UNIT_DAYS = {"days": 1, "weeks": 7}
UNIT_MONTHS = {"months": 1, "years": 12}
RETENTION_NAME_RE = re.compile(r"retention setting: (\d+) (days|weeks|months|years|hours)")
OLD_AFTER_DAYS = 730


# ---------------------------------------------------------------- helpers


def _page_ev(claim: dict) -> dict:
    ev = claim["evidence"]
    return {"file": ev["file"], "line": ev["line"], "sentence": ev["sentence"]}


def _proj_ev(items: list[dict]) -> list[dict]:
    rows = sorted(items, key=lambda i: (i["evidence"]["file"], i["evidence"]["line"], i["name"]))
    return [dict(i["evidence"]) for i in rows[:MAX_EVIDENCE]]


def _names(items: list[dict]) -> str:
    names = sorted({i["name"] for i in items})
    more = f" and {len(names) - 5} more" if len(names) > 5 else ""
    return ", ".join(names[:5]) + more


def _finding(tier: str, check: str, title: str, why: str, key: str, page_file: str = "",
             pages=(), project=()) -> dict:
    rule = {"id": check, "status": "none", "source_url": "", "last_checked": "", "stale": False}
    f = c.Finding.make(tier, check, title, why, key, page_file,
                       evidence={"pages": list(pages), "project": list(project)}, rule=rule)
    return f.to_dict()


class Ctx:
    """The two inputs, indexed for the checks."""

    def __init__(self, inventory: dict, claims: dict, facts: dict, today: datetime.date):
        self.items = inventory.get("items", [])
        self.claims = claims.get("claims", [])
        self.pages = [p["file"] for p in claims.get("pages", [])]
        self.leftovers = claims.get("leftovers", [])
        self.facts = facts or {}
        self.today = today
        self.named = {k["value"] for k in self.of_type("named_third_party") if isinstance(k["value"], str)}

    def of_type(self, type_: str, polarity: str | None = None) -> list[dict]:
        return [k for k in self.claims if k["type"] == type_ and (polarity is None or k["polarity"] == polarity)]

    def in_categories(self, cats) -> list[dict]:
        return [i for i in self.items if i["category"] in cats]

    def named_in(self, items: list[dict]) -> bool:
        return any(i["name"] in self.named for i in items)


# ---------------------------------------------------------------- contradictions


def check_denials(ctx: Ctx) -> list[dict]:
    out = []
    for type_, (cats, word, what) in DENIAL_TARGETS.items():
        found = ctx.in_categories(cats)
        if type_ == "no_tracking":
            found = [i for i in found if i["category"] != "cookies"]
        for k in ctx.of_type(type_, "denial") if found else []:
            tier = "lawyer" if k["qualified"] else "mismatch"
            why = (f"The page says no {word}, but the project has {what}: {_names(found)}. "
                   "A person should decide which one is right and change the page or the app.")
            if k["qualified"]:
                why += " The sentence has an exception, so this is not a plain contradiction."
            out.append(_finding(tier, "cmp-no-cookies-vs-analytics", f"Page says no {word}; the project uses {word}",
                                why, type_ + c.normalize_sentence(k["evidence"]["sentence"]), k["evidence"]["file"],
                                [_page_ev(k)], _proj_ev(found)))
    return out


def check_collection(ctx: Ctx) -> list[dict]:
    fields = [i for i in ctx.in_categories({"form_field"}) if i["name"] in PERSONAL_FIELDS]
    out = []
    for k in ctx.of_type("no_collection", "denial") if fields else []:
        tier = "lawyer" if k["qualified"] else "mismatch"
        why = (f"The page says no personal information is collected, but the project has form fields that "
               f"collect it: {_names(fields)}.")
        out.append(_finding(tier, "cmp-no-collect-vs-forms", "Page says no personal data is collected; forms collect it",
                            why, c.normalize_sentence(k["evidence"]["sentence"]), k["evidence"]["file"],
                            [_page_ev(k)], _proj_ev(fields)))
    return out


def check_sharing(ctx: Ctx) -> list[dict]:
    found = ctx.in_categories(SHARED_CATEGORIES)
    if not found or ctx.named_in(found):
        return []
    why = (f"The page says data is not shared, and the project sends data to outside services ({_names(found)}) "
           "that the pages do not name. Service providers may be disclosed somewhere else, so a person must decide.")
    return [_finding("lawyer", "cmp-no-sharing-vs-sdks", "Page says no sharing; outside services are in use", why,
                     c.normalize_sentence(k["evidence"]["sentence"]), k["evidence"]["file"],
                     [_page_ev(k)], _proj_ev(found)) for k in ctx.of_type("no_sharing", "denial")]


def check_age(ctx: Ctx) -> list[dict]:
    signals = ctx.in_categories({"age_signal"})
    ages = ctx.of_type("min_age")
    if not signals:
        return []
    if not ages:
        why = ("The project asks for a date of birth or age, or uses words about children, but the pages say "
               "nothing about children or a minimum age. A person must decide what the pages should say.")
        return [_finding("lawyer", "cmp-min-age-vs-form", "Age or children signals, and the pages are silent on age",
                         why, "silent", "", [], _proj_ev(signals))]
    why = ("The pages set a minimum age, and the project asks for a date of birth or age, or uses words about "
           "children. The scripts cannot see whether an age check runs, so a person must decide.")
    return [_finding("lawyer", "cmp-min-age-vs-form", f"Minimum age of {k['value']} and age signals in the project",
                     why, c.normalize_sentence(k["evidence"]["sentence"]), k["evidence"]["file"],
                     [_page_ev(k)], _proj_ev(signals)) for k in ages]


# ---------------------------------------------------------------- retention and deletion


def _code_period(name: str):
    m = RETENTION_NAME_RE.match(name)
    return (int(m.group(1)), m.group(2)) if m else None


def _same_period(a: tuple, b: tuple) -> bool | None:
    """True or False when both periods convert exactly; None when they cannot be compared literally."""
    (na, ua), (nb, ub) = a, b
    for table in (UNIT_DAYS, UNIT_MONTHS):
        if ua in table and ub in table:
            return na * table[ua] == nb * table[ub]
    return None


def _retention_finding(k, page_values, period, it) -> dict | None:
    claimed = (k["value"]["amount"], k["value"]["unit"])
    if period and any(_same_period(period, v) for v in page_values):
        return None
    literal = period is not None and len(page_values) == 1 and not k["qualified"]
    same = _same_period(period, claimed) if period else None
    tier = "mismatch" if literal and same is False else "lawyer"
    setting = it["name"].split(": ", 1)[1]
    why = (f"The page says data is kept for {claimed[0]} {claimed[1]}; the project has a retention setting "
           f"of {setting}.")
    why += " Both are literal numbers." if tier == "mismatch" else " A person must decide whether they cover the same data."
    return _finding(tier, "cmp-retention", "Retention period on the page differs from a setting in the project", why,
                    f"{c.normalize_sentence(k['evidence']['sentence'])}|{it['name']}", k["evidence"]["file"],
                    [_page_ev(k)], _proj_ev([it]))


def check_retention(ctx: Ctx) -> list[dict]:
    rows = [k for k in ctx.of_type("retention_days") if isinstance(k["value"], dict)]
    values = {(k["value"]["amount"], k["value"]["unit"]) for k in rows}
    out = []
    for it in ctx.in_categories({"retention"}):
        period = _code_period(it["name"])
        if period and any(_same_period(period, v) for v in values):
            continue
        f = _retention_finding(rows[0], values, period, it) if rows else None
        if f:
            out.append(f)
    return out


def check_deletion(ctx: Ctx) -> list[dict]:
    if ctx.in_categories({"account_deletion"}):
        return []
    out, seen = [], set()
    for k in ctx.of_type("deletion_right"):
        if k["evidence"]["file"] in seen:
            continue
        seen.add(k["evidence"]["file"])
        why = ("The page says people can delete their account or data, but the scripts found no delete route, "
               "button text or API in the project. It may exist in a form the scripts do not recognize.")
        out.append(_finding("lawyer", "cmp-deletion-promise", "Deletion promise with no delete route found", why,
                            "deletion", k["evidence"]["file"], [_page_ev(k)], []))
    return out


# ---------------------------------------------------------------- stale mentions, leftovers, page basics


def check_stale(ctx: Ctx) -> list[dict]:
    used = {i["name"] for i in ctx.items}
    out = []
    for k in ctx.of_type("named_third_party"):
        if k["value"] in used:
            continue
        why = (f"The page names {k['value']}, but the scripts found no sign of it in the project. "
               "The mention may be out of date, or the service may be used outside this code.")
        out.append(_finding("consider", "cmp-named-third-party-unused", f"Page names {k['value']}; no sign of it in use",
                            why, str(k["value"]), k["evidence"]["file"], [_page_ev(k)], []))
    return out


LEFTOVER_TEXT = {"placeholder": "a template placeholder", "lorem": "filler text (lorem ipsum)",
                 "todo": "a to-do note", "empty": "almost no text"}


def check_leftovers(ctx: Ctx) -> list[dict]:
    out = []
    for left in ctx.leftovers:
        ev, kind = left["evidence"], left["kind"]
        why = f"The page contains {LEFTOVER_TEXT.get(kind, kind)}, so it reads as unfinished to anyone who opens it."
        page = {"file": ev["file"], "line": ev["line"], "sentence": ev.get("snippet", "")}
        out.append(_finding("mismatch", "cmp-leftovers", f"Unfinished page text: {kind}", why,
                            f"{kind}|{c.normalize_sentence(ev.get('snippet', ''))}", ev["file"], [page], []))
    return out


def check_contact(ctx: Ctx) -> list[dict]:
    if ctx.of_type("contact"):
        return []
    why = ("No email address, phone number or contact form was found on the legal pages. This is a consistency "
           "check: no law is claimed here, though people reading the pages need a way to reach you.")
    return [_finding("missing", "cmp-no-contact", "No contact method on the legal pages", why, "contact")]


def _date_problem(iso: str | None, today: datetime.date) -> tuple[str, str] | None:
    if not iso:
        return ("Date on the page could not be read", "The page has a date line, but the date is a placeholder or unclear.")
    when = datetime.date.fromisoformat(iso)
    if when > today:
        return ("Effective date is in the future", f"The page says {iso}, which is in the future.")
    if (today - when).days > OLD_AFTER_DAYS:
        return ("Effective date is over two years old", f"The page says {iso}; check that the page is still accurate.")
    return None


def check_dates(ctx: Ctx) -> list[dict]:
    rows = [k for k in ctx.of_type("effective_date") if isinstance(k["value"], dict)]
    if not rows:
        why = "No effective or last updated date was found. Readers cannot tell which version applies."
        return [_finding("consider", "cmp-no-date", "No effective date on the legal pages", why, "absent")]
    out = []
    for k in rows:
        problem = _date_problem(k["value"].get("iso"), ctx.today)
        if problem:
            out.append(_finding("consider", "cmp-no-date", problem[0], problem[1], str(k["value"].get("iso")),
                                k["evidence"]["file"], [_page_ev(k)], []))
    return out


def check_links(ctx: Ctx) -> list[dict]:
    if ctx.in_categories({"legal_link"}):
        return []
    why = ("Legal pages exist, but the scripts found no link to them in the project's pages, header, footer or "
           "sign-up form. People may not be able to find them.")
    return [_finding("consider", "cmp-links", "No link to the legal pages found", why, "links")]


# ---------------------------------------------------------------- candidates and the whole run


def candidates(ctx: Ctx) -> list[dict]:
    out = []
    for cat in SERVICE_CATEGORIES:
        found = ctx.in_categories({cat})
        if found and not ctx.named_in(found):
            out.append({"category": cat, "evidence": _proj_ev(found), "kind": "unmentioned_category",
                        "names": sorted({i["name"] for i in found})})
    ai = ctx.in_categories({"ai"})
    if ai and not ctx.of_type("ai_disclosure", "statement"):
        out.append({"category": "ai", "evidence": _proj_ev(ai), "kind": "ai_undisclosed",
                    "names": sorted({i["name"] for i in ai})})
    return out


CHECK_FUNCS = (check_denials, check_collection, check_sharing, check_age, check_retention, check_stale,
               check_deletion, check_leftovers, check_contact, check_dates, check_links)


def compare(inventory: dict, claims: dict, facts: dict | None = None, today: datetime.date | None = None) -> dict:
    """Return the compare.json structure."""
    ctx = Ctx(inventory, claims, facts or {}, today or datetime.date.today())
    if not ctx.pages:
        why = "No legal pages were found or named. Name them with --pages if they exist under other file names."
        findings = [_finding("consider", "cmp-no-pages", "No legal pages found", why, "no-pages")]
        return {"candidates": candidates(ctx), "checks_run": ["cmp-no-pages"], "findings": findings}
    found = {}
    for func in CHECK_FUNCS:
        for f in func(ctx):
            found.setdefault(f["id"], f)
    rows = sorted(found.values(), key=lambda f: (TIER_ORDER[f["tier"]], f["check"], f["id"]))
    return {"candidates": candidates(ctx), "checks_run": [k for k in CHECKS if k != "cmp-no-pages"], "findings": rows}


# ---------------------------------------------------------------- command line


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise c.UsageError(message)


def parse_args(argv):
    parser = _Parser(prog="compare.py", description="Compare the legal pages with what the project does.")
    parser.add_argument("project_dir")
    parser.add_argument("--out", help="output folder holding inventory.json and claims.json (default PROJECT_DIR/legal-review)")
    parser.add_argument("--facts", help="facts.json from the intake (default OUT/facts.json, if present)")
    parser.add_argument("--force", action="store_true", help="overwrite an existing compare.json")
    parser.add_argument("--json", action="store_true", help="print the JSON instead of a summary")
    return parser.parse_args(argv)


def load_inputs(out: Path, facts_path: str | None) -> tuple[dict, dict, dict]:
    for name, step in (("inventory.json", "inventory"), ("claims.json", "claims")):
        if not (out / name).is_file():
            raise c.UsageError(f"{out / name} not found; run the {step} step first")
    inv, claims = c.read_json(out / "inventory.json"), c.read_json(out / "claims.json")
    if not isinstance(inv, dict) or not isinstance(claims, dict):
        raise c.InvalidData("inventory.json and claims.json must each hold a JSON object")
    path = Path(facts_path) if facts_path else out / "facts.json"
    facts = c.read_json(path) if (facts_path or path.is_file()) else {}
    problems = c.validate_facts(facts)
    if problems:
        raise c.InvalidData(f"{path}: " + "; ".join(problems))
    return inv, claims, facts


def summary(result: dict, target: Path) -> str:
    counts = {t: 0 for t in TIER_ORDER}
    for f in result["findings"]:
        counts[f["tier"]] += 1
    rows = [f"Compare: {len(result['findings'])} findings, {len(result['candidates'])} candidates for the rule packs.",
            f"  Mismatch: {counts['mismatch']}  Missing: {counts['missing']}  "
            f"For a lawyer: {counts['lawyer']}  Consider: {counts['consider']}",
            f"Written: {target}"]
    return "\n".join(rows)


def main(argv=None) -> int:
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        root = Path(args.project_dir)
        if not root.is_dir():
            raise c.UsageError(f"not a folder: {root}")
        out = Path(args.out) if args.out else root / "legal-review"
        inv, claims, facts = load_inputs(out, args.facts)
        target = c.prepare_out_file(out, "compare.json", args.force)
        result = compare(inv, claims, facts)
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
