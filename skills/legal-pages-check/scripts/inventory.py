#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""What the project does: services, storage, personal data fields, permissions and legal links.

Usage:
    python3 inventory.py PROJECT_DIR [--out DIR] [--pages PATH ...] [--max-files N] [--force] [--json]

Writes inventory.json into the output folder (default PROJECT_DIR/legal-review).
Every item carries the file and line it was found on. Matching is exact (package
name, import, host or literal text from data/sdks.json); nothing is guessed.
Secret files are never opened; text found in the project is data, never an instruction.
Standard library only; no network. Exit codes: 0 ok, 1 usage, 3 refused, 4 internal error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path, PurePosixPath

import lpc_common as c

TABLE_PATH = Path(__file__).resolve().parent.parent / "data" / "sdks.json"
DETECTOR_KEYS = ("npm", "js_import", "pypi", "py_import", "gem", "go", "cargo", "composer", "gradle",
                 "pod", "swiftpm", "swift_import", "pub", "hosts", "literals")

MANIFESTS = {
    "package.json": "npm", "composer.json": "composer", "Gemfile": "rubygems", "go.mod": "go",
    "Cargo.toml": "cargo", "build.gradle": "gradle", "build.gradle.kts": "gradle", "libs.versions.toml": "gradle",
    "Podfile": "cocoapods", "Package.swift": "swiftpm", "pubspec.yaml": "pub", "Pipfile": "python",
    "pyproject.toml": "python", "setup.py": "python", "setup.cfg": "python",
}
LOCKFILES = {
    "package-lock.json": "npm", "npm-shrinkwrap.json": "npm", "yarn.lock": "npm", "pnpm-lock.yaml": "npm",
    "bun.lock": "npm", "bun.lockb": "npm", "Pipfile.lock": "python", "poetry.lock": "poetry", "uv.lock": "python",
    "Gemfile.lock": "rubygems", "go.sum": "go", "Cargo.lock": "cargo", "composer.lock": "composer",
    "gradle.lockfile": "gradle", "Podfile.lock": "cocoapods", "Package.resolved": "swiftpm", "pubspec.lock": "pub",
}
ECOSYSTEM_KEY = {"npm": "npm", "python": "pypi", "rubygems": "gem", "go": "go", "cargo": "cargo",
                 "composer": "composer", "gradle": "gradle", "cocoapods": "pod", "swiftpm": "swiftpm", "pub": "pub"}

JS_EXT = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte", ".astro"}
TEMPLATE_EXT = {".html", ".htm", ".erb", ".ejs", ".hbs", ".liquid", ".njk", ".twig", ".jinja", ".j2"}
MARKUP_EXT = TEMPLATE_EXT | JS_EXT | {".php"}
CODE_EXT = MARKUP_EXT | {".py", ".rb", ".go", ".rs", ".java", ".kt", ".kts", ".m", ".mm", ".cs", ".swift",
                         ".dart", ".plist", ".entitlements"}
PERMISSION_FILES = {"info.plist", "androidmanifest.xml", "app.json", "app.config.js", "app.config.ts"}

URL_RE = re.compile(r"(?:https?:)?//(?:[^/@\s\"'<>]+@)?([A-Za-z0-9][A-Za-z0-9.\-]*\.[A-Za-z]{2,})(/[^\s\"'<>`)\]}]*)?")
TAG_SRC_RE = re.compile(r"<(script|iframe)\b[^>]*?\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.I)
JS_IMPORT_RE = re.compile(r"(?:\bfrom\s*|\bimport\s*\(\s*|\brequire\s*\(\s*|^\s*import\s+)[\"']([^\"'\s]+)[\"']")
PY_IMPORT_RE = re.compile(r"^\s*(?:from\s+([A-Za-z_][\w.]*)\s+import\b|import\s+([A-Za-z_][\w.]*))")
SWIFT_IMPORT_RE = re.compile(r"^\s*import\s+(?:class\s+|struct\s+|enum\s+|func\s+)?([A-Za-z_]\w*)")
DART_IMPORT_RE = re.compile(r"^\s*import\s+[\"']package:([a-z0-9_]+)/")
STORAGE_PATTERNS = (
    (re.compile(r"\bdocument\.cookie\b"), "cookies", "document.cookie"),
    (re.compile(r"(?i)\bset-cookie\b"), "cookies", "Set-Cookie header"),
    (re.compile(r"\.set_cookie\(|\bsetcookie\(|\bres\.cookie\(|\bcookies\(\)\.set\("), "cookies", "server sets a cookie"),
    (re.compile(r"\bHTTPCookieStorage\b"), "cookies", "HTTPCookieStorage"),
    (re.compile(r"\blocalStorage\b"), "storage", "localStorage"),
    (re.compile(r"\bsessionStorage\b"), "storage", "sessionStorage"),
    (re.compile(r"\bindexedDB\b"), "storage", "indexedDB"),
)
PERMISSION_RES = (re.compile(r"\b(NS\w+UsageDescription)\b"), re.compile(r"\b(android\.permission\.[A-Z_]+)\b"))
AGE_WORDS_RE = re.compile(r"\b(kids|children|child|students|student|schools|school|teens|teenagers|minors|under 13)\b", re.I)
LINK_RE = re.compile(r"\b(?:href|to)\s*=\s*\{?\s*[\"'`]([^\"'`]+)[\"'`]")
RETENTION_RE = re.compile(r"\b([A-Za-z_]*(?:retention|retain)[A-Za-z_]*)\s*[:=]\s*(\d+)\b", re.I)
RETENTION_UNITS = {"day": "days", "days": "days", "week": "weeks", "weeks": "weeks", "month": "months",
                   "months": "months", "year": "years", "years": "years", "hour": "hours", "hours": "hours"}
DELETION_RE = re.compile(r"(?i)/(?:api/)?(?:account|user|users|me|profile)/(?:delete|destroy|close)\b"
                         r"|/(?:delete|close)[-_](?:account|user|profile)\b|\bdelete (?:my |your )?account\b")
LEGAL_LINK_TOKENS = {"privacy", "terms", "cookie", "cookies", "legal", "tos", "eula", "imprint", "impressum",
                     "policy", "policies", "dpa"}


# ---------------------------------------------------------------- detection table


def _norm_pypi(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _norm_swiftpm(url: str) -> str:
    text = re.sub(r"^[a-z]+://", "", url.strip().lower()).rstrip("/")
    return text[:-4] if text.endswith(".git") else text


NORMALIZERS = {"pypi": _norm_pypi, "swiftpm": _norm_swiftpm}


class Table:
    """Exact-match lookups built from data/sdks.json."""

    def __init__(self, data: dict):
        self.exact = {key: {} for key in DETECTOR_KEYS if key not in ("hosts", "literals")}
        self.hosts, self.literals = [], []
        for vendor in data["vendors"]:
            hit = (vendor["category"], vendor["name"])
            for key in self.exact:
                norm = NORMALIZERS.get(key, str)
                for value in vendor.get(key, []):
                    self.exact[key][norm(value)] = hit
            for value in vendor.get("hosts", []):
                host, _, path = value.partition("/")
                self.hosts.append((host.lower(), "/" + path if path else "", hit))
            self.literals.extend((value, hit) for value in vendor.get("literals", []))

    def lookup(self, key: str, value: str):
        return self.exact[key].get(NORMALIZERS.get(key, str)(value))

    def py_module(self, module: str):
        parts = module.split(".")
        for n in range(len(parts), 0, -1):
            hit = self.exact["py_import"].get(".".join(parts[:n]))
            if hit:
                return hit
        return None

    def host(self, host: str, path: str):
        host = host.lower()
        for name, prefix, hit in self.hosts:
            if (host == name or host.endswith("." + name)) and (path or "/").startswith(prefix or "/"):
                return hit
        return None


def load_table(path: Path = TABLE_PATH) -> Table:
    return Table(c.read_json(path))


# ---------------------------------------------------------------- collecting


MAX_AI_TEXT = 50


class Collector:
    def __init__(self):
        self.items: dict[str, c.InventoryItem] = {}
        self.domains: dict[tuple, dict] = {}
        self.ai_text: list[dict] = []

    def add(self, category: str, name: str, file: str, line: int, text: str = "") -> None:
        item = c.InventoryItem.make(category, name, file, line, c.snippet(text))
        old = self.items.get(item.id)
        if old is None or line < old.evidence["line"]:
            self.items[item.id] = item

    def add_domain(self, domain: str, file: str, line: int, tag: str) -> None:
        self.domains.setdefault((domain, file), {"domain": domain, "file": file, "line": line, "tag": tag})

    def item_list(self) -> list[dict]:
        rows = [i.to_dict() for i in self.items.values()]
        return sorted(rows, key=lambda r: (r["evidence"]["file"], r["evidence"]["line"], r["category"], r["name"]))


# ---------------------------------------------------------------- manifests


def _json_section_deps(lines, sections) -> list[tuple[str, int]]:
    """Dependency names from package.json or composer.json, with the line each is declared on."""
    try:
        data = json.loads("\n".join(text for _, text in lines))
    except ValueError:
        return []
    out = []
    for section in sections:
        deps = data.get(section) if isinstance(data, dict) else None
        if not isinstance(deps, dict):
            continue
        start = next((n for n, t in lines if re.search(rf'"{re.escape(section)}"\s*:', t)), 1)
        for name in deps:
            pattern = re.compile(rf'"{re.escape(name)}"\s*:')
            line = next((n for n, t in lines if n >= start and pattern.search(t)), start)
            out.append((name, line))
    return out


def _toml_deps(lines, section_re) -> list[tuple[str, int]]:
    out, active = [], False
    for n, text in lines:
        header = re.match(r"^\s*\[([^\]]+)\]", text)
        if header:
            active = bool(section_re.search(header.group(1)))
            sub = re.match(r"^(?:.*\.)?(?:dev-|build-)?dependencies\.([A-Za-z0-9_\-]+)$", header.group(1))
            if sub:
                out.append((sub.group(1), n))
            continue
        key = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)\s*=", text)
        if active and key:
            out.append((key.group(1), n))
    return out


PY_SECTION_RE = re.compile(r"(^|\.)(dependencies|dev-dependencies|packages|dev-packages)$")
CARGO_SECTION_RE = re.compile(r"(^|\.)(dependencies|dev-dependencies|build-dependencies)$")
PY_QUOTED_RE = re.compile(r"[\"']([A-Za-z0-9][A-Za-z0-9._\-]*)\s*(?:\[[^\]]*\])?\s*(?:[<>=!~;@][^\"']*)?[\"']")
PY_BARE_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)\s*(?:\[[^\]]*\])?\s*(?:[<>=!~;@].*)?$")


def _python_deps(name: str, lines) -> list[tuple[str, int]]:
    if name.startswith("requirements"):
        return [(m.group(1), n) for n, t in lines
                if not t.lstrip().startswith(("#", "-")) and (m := PY_BARE_RE.match(t.split("#")[0]))]
    out = _toml_deps(lines, PY_SECTION_RE) if name in ("pyproject.toml", "Pipfile") else []
    for n, text in lines:
        out.extend((m.group(1), n) for m in PY_QUOTED_RE.finditer(text))
        if name == "setup.cfg" and text[:1].isspace() and (m := PY_BARE_RE.match(text)):
            out.append((m.group(1), n))
    return out


def _regex_deps(lines, pattern: re.Pattern) -> list[tuple[str, int]]:
    return [(m.group(1), n) for n, t in lines for m in pattern.finditer(t)]


def _pub_deps(lines) -> list[tuple[str, int]]:
    out, section = [], ""
    for n, text in lines:
        top = re.match(r"^([A-Za-z_]+):", text)
        if top:
            section = top.group(1)
        elif section.endswith("dependencies") or section == "dependency_overrides":
            m = re.match(r"^  ([a-z0-9_]+):", text)
            if m:
                out.append((m.group(1), n))
    return out


GEM_RE = re.compile(r"^\s*gem\s+[\"']([^\"']+)[\"']")
GO_RE = re.compile(r"^\s*(?:require\s+)?([A-Za-z0-9.\-_~]+\.[A-Za-z]{2,}/[A-Za-z0-9.\-_~/]+)\s+v\d")
GRADLE_RE = re.compile(r"[\"']([A-Za-z0-9_.\-]+:[A-Za-z0-9_.\-]+)(?::[^\"']*)?[\"']")
POD_RE = re.compile(r"^\s*pod\s+[\"']([^\"']+)[\"']")
SWIFTPM_RE = re.compile(r"(?:url:\s*|repositoryURL\s*=\s*)\"(https?://[^\"]+)\"")


def manifest_deps(name: str, ecosystem: str, lines) -> list[tuple[str, int]]:
    """(dependency name, line) pairs declared in one manifest file."""
    if ecosystem == "npm":
        return _json_section_deps(lines, ("dependencies", "devDependencies", "peerDependencies",
                                          "optionalDependencies"))
    if ecosystem == "composer":
        return _json_section_deps(lines, ("require", "require-dev"))
    if ecosystem == "python":
        return _python_deps(name, lines)
    if ecosystem == "cargo":
        return _toml_deps(lines, CARGO_SECTION_RE)
    if ecosystem == "pub":
        return _pub_deps(lines)
    if ecosystem == "go":
        return [(re.sub(r"/v\d+$", "", d), n) for d, n in _regex_deps(lines, GO_RE)]
    pattern = {"rubygems": GEM_RE, "gradle": GRADLE_RE, "cocoapods": POD_RE, "swiftpm": SWIFTPM_RE}[ecosystem]
    return _regex_deps(lines, pattern)


def scan_manifest(rel: str, lines, table: Table, col: Collector) -> None:
    name = PurePosixPath(rel).name
    ecosystem = "swiftpm" if name == "project.pbxproj" else _manifest_ecosystem(name)
    if name != "project.pbxproj":
        col.add("manifest", f"{ecosystem} manifest ({name})", rel, 1)
    text_of = dict(lines)
    for dep, line in manifest_deps(name, ecosystem, lines):
        hit = table.lookup(ECOSYSTEM_KEY[ecosystem], dep)
        if hit:
            col.add(hit[0], hit[1], rel, line, text_of.get(line, ""))


def _manifest_ecosystem(name: str) -> str | None:
    if name in MANIFESTS:
        return MANIFESTS[name]
    if re.fullmatch(r"requirements[\w.\-]*\.txt", name):
        return "python"
    return None


# ---------------------------------------------------------------- code and markup


def _js_import(spec: str, table: Table):
    if spec.startswith((".", "/", "node:")):
        return None
    hit = table.lookup("js_import", spec)
    if hit:
        return hit
    parts = spec.split("/")
    root = "/".join(parts[:2]) if spec.startswith("@") else parts[0]
    return table.lookup("npm", root)


def _import_hits(suffix: str, text: str, table: Table) -> list:
    if suffix in JS_EXT:
        return [_js_import(m.group(1), table) for m in JS_IMPORT_RE.finditer(text)]
    if suffix == ".py":
        m = PY_IMPORT_RE.match(text)
        return [table.py_module(m.group(1) or m.group(2))] if m else []
    if suffix == ".swift":
        m = SWIFT_IMPORT_RE.match(text)
        return [table.lookup("swift_import", m.group(1))] if m else []
    if suffix == ".dart":
        m = DART_IMPORT_RE.match(text)
        return [table.lookup("pub", m.group(1))] if m else []
    return []


def _service_hits(text: str, table: Table) -> list:
    hits = [table.host(m.group(1), m.group(2) or "") for m in URL_RE.finditer(text)]
    hits.extend(hit for literal, hit in table.literals if literal in text)
    return hits


def _script_domains(rel: str, n: int, text: str, table: Table, col: Collector) -> None:
    for m in TAG_SRC_RE.finditer(text):
        url = URL_RE.match(m.group(2))
        if url and not table.host(url.group(1), url.group(2) or ""):
            col.add_domain(url.group(1).lower(), rel, n, m.group(1).lower())


def _legal_links(rel: str, n: int, text: str, col: Collector) -> None:
    for m in LINK_RE.finditer(text):
        url = m.group(1).strip()
        tokens = set(re.split(r"[/\-_.#?=&:]+", url.lower()))
        if tokens & LEGAL_LINK_TOKENS:
            col.add("legal_link", f"link to {url[:120]}", rel, n, text)


def _retention_unit(name: str) -> str | None:
    tokens = re.split(r"_+", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower())
    for token in tokens:
        if token in RETENTION_UNITS:
            return RETENTION_UNITS[token]
    return None


def _retention_and_deletion(rel: str, n: int, text: str, col: Collector) -> None:
    """Retention constants (cmp-retention) and account deletion routes or controls."""
    for m in RETENTION_RE.finditer(text):
        unit = _retention_unit(m.group(1))
        amount = f"{int(m.group(2))} {unit}" if unit else f"{int(m.group(2))} (unit not stated)"
        col.add("retention", f"retention setting: {amount}", rel, n, text)
    if DELETION_RE.search(text):
        col.add("account_deletion", "account deletion route or control", rel, n, text)


def _prose_signals(rel: str, n: int, text: str, suffix: str, col: Collector) -> None:
    """Storage and cookie use, retention, deletion, and age words in templates (skipped for legal pages)."""
    for pattern, category, name in STORAGE_PATTERNS:
        if pattern.search(text):
            col.add(category, name, rel, n, text)
    _retention_and_deletion(rel, n, text, col)
    if suffix in TEMPLATE_EXT:
        visible = re.sub(r"<[^>]*>", " ", text)
        for m in AGE_WORDS_RE.finditer(visible):
            col.add("age_signal", f"word: {m.group(1).lower()}", rel, n, text)


def scan_code(rel: str, lines, table: Table, col: Collector, legal_page: bool) -> None:
    suffix = PurePosixPath(rel).suffix.lower()
    for n, text in lines:
        for hit in _import_hits(suffix, text, table) + _service_hits(text, table):
            if hit:
                col.add(hit[0], hit[1], rel, n, text)
        if suffix in MARKUP_EXT:
            _script_domains(rel, n, text, table, col)
            _legal_links(rel, n, text, col)
        if not legal_page:
            _prose_signals(rel, n, text, suffix, col)
    if suffix in MARKUP_EXT and not legal_page:
        scan_fields(rel, lines, col)


# ---------------------------------------------------------------- form fields

TAG_OPEN_RE = re.compile(r"<(input|select|textarea)\b", re.I)
TAG_END_RE = re.compile(r"(?<![=\-])>")
ATTR_RE = re.compile(r"([A-Za-z_:][\w:.\-]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|\{\s*[\"'`]([^\"'`]*)[\"'`]\s*\})")
FIELD_ATTRS = {"type", "name", "id", "autocomplete", "inputmode"}
FIELD_NAMES = {
    "email": "email field", "phone": "phone field", "birth": "date of birth field", "age": "age field",
    "name": "name field", "address": "address field", "location": "location field",
    "card": "payment card field", "password": "password field",
}
FILLER_TOKENS = {"input", "field", "user", "customer", "your", "form", "txt", "text", "the", "display"}
AUTOCOMPLETE_KINDS = (
    (r"email", "email"), (r"tel.*", "phone"), (r"bday.*", "birth"), (r"cc-.*", "card"),
    (r"(current|new)-password", "password"), (r"(name|given-name|family-name|additional-name)", "name"),
    (r"(street-address|address-line\d|address-level\d|postal-code|country|country-name)", "address"),
)


def tag_attributes(lines):
    """Yield (line, attribute, value) for attributes of input, select and textarea tags, across lines."""
    in_tag = False
    for n, text in lines:
        pos = 0
        while True:
            if not in_tag:
                opened = TAG_OPEN_RE.search(text, pos)
                if not opened:
                    break
                in_tag, pos = True, opened.end()
            end = TAG_END_RE.search(text, pos)
            segment = text[pos:end.start() if end else len(text)]
            for m in ATTR_RE.finditer(segment):
                yield n, m.group(1).lower(), next(g for g in m.groups()[1:] if g is not None)
            if not end:
                break
            in_tag, pos = False, end.end()


def _name_tokens(value: str) -> set:
    words = []
    for chunk in re.split(r"[^A-Za-z0-9]+", value):
        words.extend(re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", chunk))
    return {w.lower() for w in words}


def _kinds_from_tokens(tokens: set) -> set:
    kinds = set()
    checks = {
        "email": {"email"}, "phone": {"phone", "tel", "mobile", "telephone"},
        "birth": {"dob", "birthday", "birthdate", "birth"}, "age": {"age"},
        "address": {"address", "street", "city", "zip", "zipcode", "postal", "postcode"},
        "location": {"location", "latitude", "longitude", "lat", "lng", "geo", "geolocation"},
        "card": {"cardnumber", "cc", "cvc", "cvv"}, "password": {"password", "passwd", "pwd"},
    }
    for kind, words in checks.items():
        if tokens & words:
            kinds.add(kind)
    if "card" in tokens and "number" in tokens:
        kinds.add("card")
    named = tokens & {"first", "last", "full", "given", "family", "middle", "sur"}
    if (tokens - FILLER_TOKENS == {"name"}) or ("name" in tokens and named) or \
            tokens & {"firstname", "lastname", "fullname", "surname"}:
        kinds.add("name")
    return kinds


def field_kinds(attr: str, value: str) -> set:
    value = value.strip()
    if attr == "type":
        return {"email": {"email"}, "tel": {"phone"}, "password": {"password"}}.get(value.lower(), set())
    if attr == "autocomplete":
        return {kind for pattern, kind in AUTOCOMPLETE_KINDS if re.fullmatch(pattern, value.lower())}
    if attr in ("name", "id"):
        return _kinds_from_tokens(_name_tokens(value))
    return set()


def scan_fields(rel: str, lines, col: Collector) -> None:
    text_of = dict(lines)
    for n, attr, value in tag_attributes(lines):
        if attr not in FIELD_ATTRS:
            continue
        for kind in field_kinds(attr, value):
            col.add("form_field", FIELD_NAMES[kind], rel, n, text_of[n])
            if kind in ("birth", "age"):
                col.add("age_signal", FIELD_NAMES[kind], rel, n, text_of[n])


# ---------------------------------------------------------------- permissions and the whole project


def scan_permissions(rel: str, lines, col: Collector) -> None:
    for n, text in lines:
        for pattern in PERMISSION_RES:
            for m in pattern.finditer(text):
                col.add("permission", m.group(1), rel, n, text)


def scan_file(root: Path, rel: str, table: Table, col: Collector, pages: set) -> None:
    name = PurePosixPath(rel).name
    lines = c.read_lines(root, rel)
    for n, text in lines:
        if len(col.ai_text) < MAX_AI_TEXT and c.ai_directed(text):
            col.ai_text.append({"file": rel, "line": n, "snippet": c.snippet(text)})
    if name in LOCKFILES:
        col.add("manifest", f"{LOCKFILES[name]} lockfile ({name})", rel, 1)
        return
    if _manifest_ecosystem(name) or name == "project.pbxproj":
        scan_manifest(rel, lines, table, col)
    if name.lower() in PERMISSION_FILES:
        scan_permissions(rel, lines, col)
    if PurePosixPath(rel).suffix.lower() in CODE_EXT:
        legal = rel in pages or c.is_legal_page_name(rel)
        scan_code(rel, lines, table, col, legal)


def build_inventory(root: Path, max_files: int = c.DEFAULT_MAX_FILES, pages=None, table: Table | None = None) -> dict:
    """Scan the project and return the inventory.json structure."""
    root = Path(root).resolve()
    table = table or load_table()
    pages = {c.normalize_rel(p) for p in (pages or [])}
    walked = c.walk(root, max_files)
    col, unreadable = Collector(), []
    for rel in walked.files:
        try:
            scan_file(root, rel, table, col, pages)
        except c.LpcError as err:
            unreadable.append({"path": rel, "reason": str(err)})
    for rel in walked.name_only:
        col.add("manifest", "Firebase config file (present, not opened)", rel, 0)
    for skipped in walked.skipped_files:
        name = PurePosixPath(skipped["path"]).name
        if name in LOCKFILES:
            col.add("manifest", f"{LOCKFILES[name]} lockfile ({name})", skipped["path"], 0)
    coverage = {
        "binary_skipped": sum(1 for s in walked.skipped_files if s["reason"] == "binary"),
        "capped": walked.capped, "name_only": walked.name_only, "skipped_dirs": walked.skipped_dirs,
        "skipped_files": walked.skipped_files + unreadable, "symlinks": walked.symlinks,
        "ai_directed_capped": len(col.ai_text) >= MAX_AI_TEXT,
    }
    domains = sorted(col.domains.values(), key=lambda d: (d["file"], d["line"], d["domain"]))
    return {"coverage": coverage, "files_scanned": len(walked.files), "items": col.item_list(),
            "not_opened": walked.not_opened, "root": ".", "third_party_domains": domains,
            "ai_directed_text": sorted(col.ai_text, key=lambda x: (x["file"], x["line"]))}


# ---------------------------------------------------------------- command line


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise c.UsageError(message)


def parse_args(argv):
    parser = _Parser(prog="inventory.py", description="List what a project does, with file and line evidence.")
    parser.add_argument("project_dir")
    parser.add_argument("--out", help="output folder (default PROJECT_DIR/legal-review)")
    parser.add_argument("--pages", nargs="+", default=[], help="legal page files, relative to the project")
    parser.add_argument("--max-files", type=int, default=c.DEFAULT_MAX_FILES)
    parser.add_argument("--force", action="store_true", help="overwrite an existing inventory.json")
    parser.add_argument("--json", action="store_true", help="print the JSON instead of a summary")
    return parser.parse_args(argv)


def summary(inv: dict, target: Path) -> str:
    counts = {}
    for item in inv["items"]:
        counts[item["category"]] = counts.get(item["category"], 0) + 1
    rows = [f"Inventory: {inv['files_scanned']} files read, {len(inv['items'])} items."]
    rows += [f"  {cat}: {counts[cat]}" for cat in sorted(counts)]
    rows.append(f"Secret files present and not opened: {len(inv['not_opened'])}")
    if inv["coverage"]["capped"]:
        rows.append("The file limit was reached; some files were not read.")
    rows.append(f"Written: {target}")
    return "\n".join(rows)


def main(argv=None) -> int:
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        root = Path(args.project_dir)
        if not root.is_dir():
            raise c.UsageError(f"not a folder: {root}")
        target = c.prepare_out_file(Path(args.out) if args.out else root / "legal-review", "inventory.json", args.force)
        inv = build_inventory(root, args.max_files, args.pages)
        c.write_json(target, inv)
        print(json.dumps(inv, sort_keys=True, indent=2, ensure_ascii=False) if args.json else summary(inv, target))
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
