#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov and Lawki (Under Development)
"""File hygiene check for this repository.

Usage:
    python3 tools/check_hygiene.py [REPO_DIR] [--release]

Checks (the .git folder is ignored): no .DS_Store files, no file over 256 KiB,
no binary file, no CLAUDE.md or bin/ at the root, at most 512 files, total size under 50 MiB. With --release it also
requires LICENSE and a README.md of at least 40 words outside code blocks.

Exit 0 = no problems, 1 = problems found (listed), 2 = usage error.
Standard library only; no network.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

MAX_FILE_BYTES = 256 * 1024
MAX_FILES = 512
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MIN_README_WORDS = 40
SKIP_DIRS = {".git"}
FORBIDDEN_AT_ROOT = ("CLAUDE.md", "bin/")
IGNORED_CACHE_DIRS = {"__pycache__", ".pytest_cache"}


def _files(root: Path) -> list[Path]:
    out = []
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if any(p in SKIP_DIRS or p in IGNORED_CACHE_DIRS for p in parts):
            continue
        if path.is_file() and not path.is_symlink():
            out.append(path)
    return out


def _is_binary(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return b"\x00" in handle.read(8192)
    except OSError:
        return True


def _release_problems(root: Path) -> list[str]:
    problems = []
    if not (root / "LICENSE").is_file():
        problems.append("LICENSE is missing")
    readme = root / "README.md"
    if not readme.is_file():
        problems.append("README.md is missing")
    else:
        text = readme.read_text(encoding="utf-8", errors="replace")
        prose = re.sub(r"^(```|~~~).*?^\1[^\n]*$", " ", text, flags=re.M | re.S)
        words = len(prose.split())
        if words < MIN_README_WORDS:
            problems.append(f"README.md has {words} words (needs {MIN_README_WORDS} or more)")
    return problems


def find_problems(root: Path, max_files: int = MAX_FILES, release: bool = False) -> list[str]:
    """Return a list of plain-words problems (empty when the repository is clean)."""
    problems = []
    files = _files(root)
    total = 0
    for path in files:
        rel = path.relative_to(root).as_posix()
        size = path.stat().st_size
        total += size
        if path.name == ".DS_Store":
            problems.append(f"{rel}: .DS_Store file")
        if size > MAX_FILE_BYTES:
            problems.append(f"{rel}: {size} bytes (limit {MAX_FILE_BYTES})")
        if _is_binary(path):
            problems.append(f"{rel}: binary file")
    for name in FORBIDDEN_AT_ROOT:
        if (root / name).exists():
            problems.append(f"{name} must not be at the repository root (it is also the plugin root)")
    if len(files) > max_files:
        problems.append(f"{len(files)} files (limit {max_files})")
    if total > MAX_TOTAL_BYTES:
        problems.append(f"total {total} bytes (limit {MAX_TOTAL_BYTES})")
    if release:
        problems.extend(_release_problems(root))
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if any(a in ("-h", "--help") for a in args):
        print(__doc__)
        return 0
    release = "--release" in args
    paths = [a for a in args if a != "--release"]
    if len(paths) > 1:
        print("Give at most one REPO_DIR")
        return 2
    root = Path(paths[0]) if paths else Path(__file__).resolve().parent.parent
    if not root.is_dir():
        print(f"Not a directory: {root}")
        return 2
    problems = find_problems(root.resolve(), release=release)
    for problem in problems:
        print(problem)
    if problems:
        print(f"FAIL: {len(problems)} hygiene problem(s)")
        return 1
    print(f"PASS: {len(_files(root))} files, no hygiene problems")
    return 0


if __name__ == "__main__":
    sys.exit(main())
