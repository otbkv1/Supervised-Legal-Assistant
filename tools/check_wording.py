#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov and Lawki (Under Development)
"""Wording check: find words this project never uses about itself or its results.

Usage:
    python3 tools/check_wording.py [PATH ...]

With no PATH, the repository root is scanned. Exit 0 = no hits, 1 = hits, 2 = usage error.

Each rule is a case-insensitive pattern and an optional "allowed line" pattern. A hit is
allowed only when the whole line also matches the allowed pattern (for example the
disclaimer sentence that says the tool is not legal help). Some letters in the patterns
are written as one-letter classes such as [d] so that this file passes its own check.
Standard library only; no network.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache", "legal-review"}
MAX_BYTES = 2_000_000

NEG = r"\b(not|no|never|nor|cannot|can't|does not|do not|is not|are not)\b"

_RAW_RULES = [
    ("check-word", r"\bverifie[d]\b", None),
    ("compliance-word", r"\bcomplian[t]\b", NEG + r".{0,40}\bcomplian[t]\b|complianc[e] (is|are) not"),
    ("promise-word", r"\bguarante[e](d|s)?\b", NEG + r".{0,20}\bguarante[e](d|s)?\b"),
    ("cert-word", r"\bcertifie[ds]\b", None),
    ("all-problems", r"\ball (legal )?(problem[s]|issue[s])\b|\bfully (solve|solved|fix|fixed)\b", None),
    ("grade-claims", r"\blawyer[- ]grad[e]\b|hallucination[- ]fre[e]|first of its kin[d]|\bthe bes[t]\b", None),
    ("status-word", r"\bofficia[l]\b", r"\bnot (an? )?officia[l]\b"),
    ("endorse-word", r"\bapproved b[y]\b|\bendorsed b[y]\b", NEG + r" (affiliated with or )?endorsed b[y]\b"),
    ("advice-word", r"legal advic[e]", NEG + r".{0,20}legal advic[e]"),
    ("firm-word", r"\b(law fir[m]|attorney[- ]clien[t])\b", NEG + r".{0,30}\b(law fir[m]|attorney[- ]clien[t])\b"),
    ("replace-lawyer", r"replace(s|ment for)? (a |your )?(lawye[r]|attorne[y])", NEG + r".{0,30}replace"),
    ("lawyer-review", r"(attorne[y]|lawye[r]|law fir[m])[- ](supervise[d]|reviewe[d]|approve[d]|certifie[d])", NEG + r".{0,10}(attorne[y]|lawye[r])[- ]"),
    ("review-by-lawyer", r"(supervise[d]|reviewe[d]|approve[d]|certifie[d]) by (a |an |your |the )?(licensed )?(attorne[y]|lawye[r]|law fir[m])", r"\b(not|no|never|nor|unless)\b.{0,40}(supervise[d]|reviewe[d]|approve[d]|certifie[d]) by"),
    ("regulated-title", r"\bparalega[l]\b|legal document assistan[t]|legal services? (provide[r]|provide[d])", NEG + r".{0,10}(paralega[l]|legal document assistan[t])"),
    ("lawyer-self-claim", r"\b(i am|i'm|we are|acts? as|serves? as) (a |an |your )?(lawye[r]|attorne[y]|paralega[l])\b", None),
    ("dash", "[" + chr(0x2013) + chr(0x2014) + "]", None),
]

RULES = [
    (name, re.compile(pat, re.I), re.compile(ok, re.I) if ok else None) for name, pat, ok in _RAW_RULES
]


def check_line(line: str) -> list[str]:
    """Return the names of the rules this line breaks (empty when the line is fine)."""
    hits = []
    for name, pat, ok in RULES:
        if pat.search(line) and not (ok and ok.search(line)):
            hits.append(name)
    return hits


def check_text(text: str) -> list[tuple[int, str, str]]:
    """Return (line number, rule name, line) for every hit in a text."""
    out = []
    for number, line in enumerate(text.splitlines(), 1):
        for name in check_line(line):
            out.append((number, name, line.strip()))
    return out


def _read_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def _iter_files(root: Path):
    if root.is_file():
        yield root, root.name
        return
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if path.is_symlink() or not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        yield path, rel.as_posix()


def scan_path(root: Path) -> list[tuple[str, int, str, str]]:
    """Scan a file or folder. Return (relative path, line, rule, line text) per hit."""
    hits = []
    for path, rel in _iter_files(root):
        text = _read_text(path)
        if text is None:
            continue
        for number, name, line in check_text(text):
            hits.append((rel, number, name, line))
    return hits


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if any(a in ("-h", "--help") for a in args):
        print(__doc__)
        return 0
    roots = [Path(a) for a in args] or [Path(__file__).resolve().parent.parent]
    missing = [str(r) for r in roots if not r.exists()]
    if missing:
        print("Not found: " + ", ".join(missing))
        return 2
    hits = []
    for root in roots:
        hits.extend(scan_path(root.resolve()))
    for rel, number, name, line in hits:
        print(f"{rel}:{number}: [{name}] {line[:140]}")
    if hits:
        print(f"FAIL: {len(hits)} wording hit(s)")
        return 1
    print("PASS: no wording hits")
    return 0


if __name__ == "__main__":
    sys.exit(main())
