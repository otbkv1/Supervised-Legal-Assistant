#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Check the skill's own legal citations and quotations against the bundled excerpts.

Usage:
    python3 citecheck.py FILE_OR_FOLDER ... [--sources DIR] [--strict] [--json]

Finds citations in a report, clause file or rule pack (US Code, Code of Federal Regulations,
a few state codes, EU and UK instruments by article, "Section N of the X Act") and quoted
words on the same line as a citation. Each one is reported as:
  found               the citation, or the quoted words, are in a bundled excerpt file
  not found           an excerpt of that instrument is bundled, but this part is not in it
  source not bundled  no excerpt of that instrument is bundled, so it was not checked
This is a text match only. It does not say whether a law is current or correctly applied.

Excerpt files (sources/*.txt) start with header lines and a "---" line:
  Source: URL / Title: ... / Read: YYYY-MM-DD / Reuse: ... / Cites: 16 CFR 312.10; 16 CFR 312.4
Standard library only; no network. Exit codes: 0 ok, 1 usage, 2 invalid (or "not found" with
--strict), 3 refused, 4 internal error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import lpc_common as c

SOURCES_DIR = Path(__file__).resolve().parent.parent / "sources"
RESULT_WORDS = {"found": "found in the bundled source", "not found": "not found in the bundled source",
                "source not bundled": "source not bundled (not checked)"}
SECTION = r"\s*(?:§+\s*|sections?\s+|parts?\s+)?"
SUB = r"((?:\([A-Za-z0-9]+\))*)"
NAMED = (("uk gdpr", "uk-gdpr"), ("gdpr", "eu-2016/679"), ("ai act", "eu-2024/1689"),
         ("eprivacy directive", "eu-2002/58"))
NAME_ALT = r"UK\s+GDPR|GDPR|AI\s+Act|ePrivacy\s+Directive|Regulation\s*\((?:EU|EC)\)\s*(?:No\s*)?\d{4}/\d+|" \
           r"Directive\s*\d{4}/\d+/(?:EC|EU)"
ART = r"\bArt(?:icle|s?\.)\s*(\d+)" + r"((?:\(\d+[a-z]?\)|\([a-z]\))*)"
PATTERNS = (
    ("usc", re.compile(r"\b(\d+)\s*U\.?\s?S\.?\s?C\.?(?:\s*A\.?)?" + SECTION + r"(\d+[a-z]?)" + SUB)),
    ("cfr", re.compile(r"\b(\d+)\s*C\.?\s?F\.?\s?R\.?" + SECTION + r"(\d+(?:\.\d+)?)" + SUB)),
    ("ca-bpc", re.compile(r"\b(?:Cal(?:ifornia|\.)?\s*)?(?:Bus(?:iness|\.)?\s*(?:&|and)\s*Prof(?:essions|\.)?\s*Code|BPC)"
                          + SECTION + r"(\d+(?:\.\d+)?)" + SUB, re.I)),
    ("ca-civ", re.compile(r"\b(?:Cal(?:ifornia|\.)?\s*)?Civ(?:il|\.)\s*Code" + SECTION + r"(\d+(?:\.\d+)?)" + SUB, re.I)),
    ("ut-code", re.compile(r"\bUtah\s+Code(?:\s+Ann\.?)?" + SECTION + r"(\d+[a-z]?-\d+[a-z]?-\d+(?:\.\d+)?)" + SUB)),
    ("va-code", re.compile(r"\bVa\.?(?:rginia)?\s+Code(?:\s+Ann\.?)?" + SECTION + r"(\d+(?:\.\d+)?-\d+(?:\.\d+)?)" + SUB)),
    ("art-of", re.compile(ART + r"\s*(?:of\s+)?(?:the\s+)?(" + NAME_ALT + r")", re.I)),
    ("name-art", re.compile(r"\b(" + NAME_ALT + r"),?\s*" + ART, re.I)),
    ("pecr", re.compile(r"\bPECR,?\s*reg(?:ulation|\.)?\s*(\d+)" + SUB, re.I)),
    ("reg-pecr", re.compile(r"\breg(?:ulation|\.)?\s*(\d+)" + SUB + r"\s*(?:of\s+)?(?:the\s+)?PECR\b", re.I)),
    ("act", re.compile(r"\bSection\s+(\d+[a-z]?)" + SUB + r"\s+of\s+the\s+((?:[A-Z][\w&.'\-]*\s+){0,6}Act)\b")),
)
QUOTE_RE = re.compile(r"[\"“]([^\"“”]{8,400})[\"”]")
MIN_QUOTE_WORDS = 4


# ---------------------------------------------------------------- normalizing and finding


def normalize(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text.replace("§", " ")).strip().lower()


def _instrument(name: str) -> str:
    low = normalize(name)
    for word, key in NAMED:
        if low == word:
            return key
    number = re.search(r"\d{4}/\d+", low)
    return f"eu-{number.group(0)}" if number else low


def _key_pin(kind: str, g: tuple) -> tuple[str, str]:
    if kind in ("usc", "cfr"):
        return f"{kind}-{g[0]}", g[1]
    if kind == "art-of":
        return _instrument(g[2]), g[0]
    if kind == "name-art":
        return _instrument(g[0]), g[1]
    if kind in ("pecr", "reg-pecr"):
        return "uk-pecr", g[0]
    if kind == "act":
        return "act-" + normalize(g[2]), g[0]
    return kind, g[0]


def find_citations(text: str) -> list[tuple[str, str, str]]:
    """(instrument key, section without subsections, matched text) in order, no overlaps."""
    hits = []
    for kind, pattern in PATTERNS:
        for m in pattern.finditer(text):
            key, pin = _key_pin(kind, m.groups())
            hits.append((m.start(), m.end(), key, pin, m.group(0).strip().rstrip(",")))
    out, end = [], -1
    for start, stop, key, pin, matched in sorted(hits, key=lambda h: (h[0], -h[1])):
        if start >= end:
            out.append((key, pin, matched))
            end = stop
    return out


# ---------------------------------------------------------------- bundled sources


def parse_source(name: str, text: str) -> dict:
    head, sep, body = text.partition("\n---")
    fields = dict(line.split(":", 1) for line in head.splitlines() if ":" in line)
    fields = {k.strip().lower(): v.strip() for k, v in fields.items()}
    missing = [k for k in ("source", "read", "cites") if not fields.get(k)]
    if not sep or missing:
        raise c.InvalidData(f"excerpt {name}: needs header lines Source, Read and Cites, then a --- line")
    cites = {(k, p) for k, p, _ in find_citations(fields["cites"] + "\n" + body)}
    return {"body": normalize(body), "cites": cites, "keys": {k for k, _ in cites}, "name": name,
            "read": fields["read"], "source": fields["source"]}


def load_sources(folder: Path) -> list[dict]:
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return [parse_source(p.name, p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.txt"))]


# ---------------------------------------------------------------- checking


def _cite_row(key: str, pin: str, matched: str, sources: list[dict]) -> dict:
    covering = [s for s in sources if key in s["keys"]]
    hit = next((s for s in covering if (key, pin) in s["cites"]), None)
    result = "found" if hit else ("not found" if covering else "source not bundled")
    return {"excerpt": hit["name"] if hit else "", "kind": "citation", "result": result, "text": matched}


def _quote_rows(line: str, keys: set, sources: list[dict]) -> list[dict]:
    covering = [s for s in sources if s["keys"] & keys]
    rows = []
    for m in QUOTE_RE.finditer(line):
        quote = m.group(1).strip().rstrip(".,;")
        if len(quote.split()) < MIN_QUOTE_WORDS:
            continue
        hit = next((s for s in covering if normalize(quote) in s["body"]), None)
        result = "found" if hit else ("not found" if covering else "source not bundled")
        rows.append({"excerpt": hit["name"] if hit else "", "kind": "quotation", "result": result, "text": quote})
    return rows


def check_text(text: str, sources: list[dict]) -> list[dict]:
    """Rows for every citation, and every quotation on a line that has a citation."""
    rows = []
    for n, line in enumerate(text.splitlines() or [text], 1):
        cites = find_citations(line)
        for key, pin, matched in cites:
            rows.append({**_cite_row(key, pin, matched, sources), "line": n})
        if cites:
            rows += [{**r, "line": n} for r in _quote_rows(line, {k for k, _, _ in cites}, sources)]
    return rows


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k in sorted(value):
            yield from _strings(value[k])
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def check_file(path: Path, sources: list[dict]) -> list[dict]:
    if path.suffix.lower() == ".json":
        rows = []
        for text in _strings(c.read_json(path)):
            rows += [{**r, "line": 0} for r in check_text(text, sources)]
        return rows
    return check_text(path.read_text(encoding="utf-8", errors="replace"), sources)


def input_files(paths: list[str]) -> list[Path]:
    files = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            files += sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in (".json", ".md", ".txt"))
        elif p.is_file():
            files.append(p)
        else:
            raise c.UsageError(f"not found: {p}")
    return files


# ---------------------------------------------------------------- command line


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise c.UsageError(message)


def parse_args(argv):
    parser = _Parser(prog="citecheck.py", description="Check citations and quotations against the bundled excerpts.")
    parser.add_argument("paths", nargs="+", help="report, clause or rule pack files, or folders of them")
    parser.add_argument("--sources", help="folder of excerpt files (default: the bundled sources/)")
    parser.add_argument("--strict", action="store_true", help="exit 2 if any citation or quotation is not found")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a list")
    return parser.parse_args(argv)


def run(paths: list[str], sources_dir: Path) -> dict:
    sources = load_sources(sources_dir)
    files = input_files(paths)
    base = os.path.commonpath([str(f.resolve().parent) for f in files]) if files else "."
    rows = []
    for f in files:
        shown = os.path.relpath(f.resolve(), base)
        rows += [{**r, "file": shown} for r in check_file(f, sources)]
    counts = {k: sum(1 for r in rows if r["result"] == k) for k in RESULT_WORDS}
    return {"citations": rows, "counts": counts, "sources": [s["name"] for s in sources]}


def summary(result: dict) -> str:
    lines = [f"{r['file']}:{r['line']}  {r['text']}  {RESULT_WORDS[r['result']]}" for r in result["citations"]]
    counts = result["counts"]
    lines.append(f"Citation self-check: {counts['found']} found, {counts['not found']} not found, "
                 f"{counts['source not bundled']} source not bundled. A text match only.")
    return "\n".join(lines)


def main(argv=None) -> int:
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        result = run(args.paths, Path(args.sources) if args.sources else SOURCES_DIR)
        print(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False) if args.json else summary(result))
        return c.EXIT_INVALID if args.strict and result["counts"]["not found"] else c.EXIT_OK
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
