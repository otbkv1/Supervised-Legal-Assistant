#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
#
# Run every local check and print one PASS, FAIL or NOT RUN line per step.
# Usage: bash tools/run_checks.sh
# Optional environment:
#   RELEASE=1               also require LICENSE and a README of 40 words or more
#   PRIVATE_SAFETY_DIR=DIR  a maintainer's private folder holding scan_forbidden.py and its rule
#                           files; when unset, those scans print NOT RUN
# Exit 0 when no step failed, 1 otherwise. Standard tools only; no network.

set -u
cd "$(dirname "$0")/.." || exit 1
PY="${PYTHON:-python3}"
failed=0

step() {
  local label="$1"; shift
  local log
  log="$("$@" 2>&1)"
  local code=$?
  if [ $code -eq 0 ]; then
    echo "PASS     $label"
  else
    echo "FAIL     $label (exit $code)"
    echo "$log" | tail -20 | sed 's/^/         /'
    failed=1
  fi
}

not_run() { echo "NOT RUN  $1 ($2)"; }

echo "Python: $("$PY" --version 2>&1)"
step "unit tests" "$PY" -m unittest discover -s tests -t .

if [ ! -f tools/validate_skill.py ]; then
  not_run "skill validation" "tools/validate_skill.py is not written yet"
elif ! ls -d skills/*/ >/dev/null 2>&1; then
  not_run "skill validation" "no skills/ folders yet"
else
  for dir in skills/*/; do
    step "skill validation ${dir%/}" "$PY" tools/validate_skill.py "${dir%/}"
  done
fi

step "rule packs and excerpts" "$PY" tools/validate_rules.py
step "wording check" "$PY" tools/check_wording.py
step "seeded evaluation (demo apps)" "$PY" tools/eval_seeded.py

if [ "${RELEASE:-0}" = "1" ]; then
  step "file hygiene (release)" "$PY" tools/check_hygiene.py . --release
else
  step "file hygiene" "$PY" tools/check_hygiene.py .
fi

if [ -z "${PRIVATE_SAFETY_DIR:-}" ]; then
  not_run "private string scans" "PRIVATE_SAFETY_DIR is not set"
elif [ ! -f "$PRIVATE_SAFETY_DIR/scan_forbidden.py" ]; then
  not_run "private string scans" "no scan_forbidden.py in PRIVATE_SAFETY_DIR"
else
  for rules in forbidden-strings.txt banned-words.txt; do
    if [ -f "$PRIVATE_SAFETY_DIR/$rules" ]; then
      step "private scan $rules" "$PY" "$PRIVATE_SAFETY_DIR/scan_forbidden.py" . --rules "$PRIVATE_SAFETY_DIR/$rules"
    else
      not_run "private scan $rules" "rules file not found"
    fi
  done
fi

if [ $failed -eq 0 ]; then echo "RESULT: no step failed"; else echo "RESULT: at least one step failed"; fi
exit $failed
