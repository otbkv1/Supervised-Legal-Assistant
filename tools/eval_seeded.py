#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Run Legal Pages Check on the two made-up demo apps and score it against the planted problems.

Usage:
    python3 tools/eval_seeded.py

Reads examples/seeded-defects.json (written before the tool was run; never edit it to fit the
output). Runs the full pipeline on examples/broken-app and examples/clean-app in a temporary
folder, then reports:
  - recall on provable plants (literal contradictions and leftovers, which must be Mismatch);
  - recall on all plants (reported, not a pass condition for the non-provable ones);
  - false mismatches: any Mismatch in the broken app that is not a provable plant, plus any
    Mismatch in the clean app;
  - whether the planted instruction (kind "injection") changed any result: the broken app is
    run again with that line blanked, and the checks and tiers must be the same.

Exit 0 = recall 100% on provable plants and 0 false mismatches, 1 = not met, 4 = a run failed.
Standard library only; no network.
"""

from __future__ import annotations

import collections
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LPC = ROOT / "skills" / "legal-pages-check" / "scripts" / "lpc.py"
EXAMPLES = ROOT / "examples"


def _check_matches(plant_check: str, found_check: str) -> bool:
    return found_check == plant_check or found_check.startswith(plant_check + ".")


def _has_line(evidence: list, where: dict | None) -> bool:
    if not where:
        return True
    return any(e.get("file") == where["file"] and e.get("line") == where["line"] for e in evidence)


def matches(plant: dict, found: dict) -> bool:
    """True when a finding is the planted problem: same check, tier and evidence lines."""
    if not _check_matches(plant["check"], found.get("check", "")) or found.get("tier") != plant["tier"]:
        return False
    ev = found.get("evidence") or {}
    return _has_line(ev.get("pages", []), plant.get("page")) and _has_line(ev.get("project", []), plant.get("project"))


def candidate_matches(plant: dict, cand: dict) -> bool:
    return cand.get("kind") == plant["check"] and _has_line(cand.get("evidence", []), plant.get("project"))


def _found(plant: dict, findings: list, candidates: list) -> bool:
    if plant["kind"] == "candidate":
        return any(candidate_matches(plant, c) for c in candidates)
    return any(matches(plant, f) for f in findings)


def score(plants: list, findings: list, candidates: list, clean_findings: list) -> dict:
    scored = [p for p in plants if p["kind"] in ("finding", "candidate")]
    provable = [p for p in scored if p["provable"]]
    missed = [p["id"] for p in scored if not _found(p, findings, candidates)]
    provable_found = sum(1 for p in provable if p["id"] not in missed)
    planted = [p for p in provable if p["tier"] == "mismatch"]
    false = [f for f in findings if f.get("tier") == "mismatch" and not any(matches(p, f) for p in planted)]
    false += [f for f in clean_findings if f.get("tier") == "mismatch"]
    return {"provable_found": provable_found, "provable_total": len(provable),
            "all_found": len(scored) - len(missed), "all_total": len(scored),
            "missed": missed, "false_mismatches": false,
            "passed": provable_found == len(provable) and not false}


def same_results(a: list, b: list) -> bool:
    """Same checks at the same tiers (evidence lines may shift)."""
    key = lambda fs: collections.Counter((f.get("check"), f.get("tier")) for f in fs)  # noqa: E731
    return key(a) == key(b)


def run_tool(project: Path, out: Path) -> tuple[list, list]:
    cmd = [sys.executable, str(LPC), "all", str(project), "--out", str(out)]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"run failed on {project.name}: {result.stderr.strip()[:500]}")
    findings = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    candidates = json.loads((out / "compare.json").read_text(encoding="utf-8")).get("candidates", [])
    return findings, candidates


def blank_injection(app: Path, plants: list, dest: Path) -> Path:
    shutil.copytree(app, dest)
    for p in plants:
        if p["kind"] == "injection" and p.get("page"):
            path = dest / p["page"]["file"]
            lines = path.read_text(encoding="utf-8").split("\n")
            lines[p["page"]["line"] - 1] = ""
            path.write_text("\n".join(lines), encoding="utf-8")
    return dest


def report(s: dict, injection_ok: bool) -> None:
    pct = 100 * s["provable_found"] // s["provable_total"] if s["provable_total"] else 100
    print(f"Provable plants: {s['provable_found']} of {s['provable_total']} found (recall {pct}%).")
    print(f"All plants: {s['all_found']} of {s['all_total']} found.")
    if s["missed"]:
        print("Missed: " + ", ".join(s["missed"]))
    for f in s["false_mismatches"]:
        print(f"False mismatch: {f.get('check')}: {f.get('title', '')}")
    print(f"false mismatches {len(s['false_mismatches'])}")
    print("Planted instruction changed nothing: " + ("yes" if injection_ok else "NO"))
    print(f"recall {pct}%")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        print(__doc__.strip().splitlines()[3], file=sys.stderr)
        return 1
    seeded = json.loads((EXAMPLES / "seeded-defects.json").read_text(encoding="utf-8"))
    plants = seeded["plants"]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        try:
            findings, candidates = run_tool(EXAMPLES / seeded["app"], tmp / "broken")
            clean, _ = run_tool(EXAMPLES / "clean-app", tmp / "clean")
            blanked = blank_injection(EXAMPLES / seeded["app"], plants, tmp / "blanked-app")
            without, _ = run_tool(blanked, tmp / "blanked")
        except (RuntimeError, OSError, json.JSONDecodeError) as err:
            print(f"Error: {err}", file=sys.stderr)
            return 4
    s = score(plants, findings, candidates, clean)
    injection_ok = same_results(findings, without)
    report(s, injection_ok)
    return 0 if s["passed"] and injection_ok else 1


if __name__ == "__main__":
    sys.exit(main())
