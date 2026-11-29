# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Golden test: the sample report in examples/sample-report/ is what the real scripts write for the
made-up broken demo app on a fixed date. If a script change alters the report on purpose, regenerate
it (see examples/sample-report/README.md) and read the diff by hand before committing."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LPC = ROOT / "skills" / "legal-pages-check" / "scripts" / "lpc.py"
SAMPLE = ROOT / "examples" / "sample-report"
FIXED_DATE = "2026-12-01"


class SampleReportTests(unittest.TestCase):
    def test_sample_report_matches_a_fresh_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            env = {**os.environ, "LPC_TODAY": FIXED_DATE}
            result = subprocess.run([sys.executable, str(LPC), "all", str(ROOT / "examples" / "broken-app"),
                                     "--out", str(out)], capture_output=True, text=True, env=env, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            for name in ("LEGAL-REVIEW.md", "findings.json"):
                self.assertEqual((out / name).read_text(encoding="utf-8"),
                                 (SAMPLE / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
