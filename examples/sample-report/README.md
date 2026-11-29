# Sample report

`LEGAL-REVIEW.md` and `findings.json` here were written by the real scripts for the made-up
app in `examples/broken-app/`, with the date fixed to 2026-12-01. Nothing in them is about a real
company or person. A test (`tests/test_sample_report.py`) checks that a fresh run still writes
exactly these files.

To regenerate after a deliberate change:

```bash
LPC_TODAY=2026-12-01 python3 skills/legal-pages-check/scripts/lpc.py all examples/broken-app --out /tmp/sample --force
cp /tmp/sample/LEGAL-REVIEW.md /tmp/sample/findings.json examples/sample-report/
```

Then read the diff by hand before committing.
