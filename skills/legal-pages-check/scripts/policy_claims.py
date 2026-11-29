#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov and Lawki (Under Development)
"""What the legal pages say: claims and template leftovers, each with file and line.

Usage:
    python3 policy_claims.py PROJECT_DIR [--out DIR] [--pages PATH ...] [--max-files N] [--force] [--json]

Reads Markdown, HTML (tags stripped with the standard library parser) and plain text.
Writes claims.json into the output folder (default PROJECT_DIR/legal-review).

Polarity: "denial" means the page says it does not do something ("we do not sell your
data"); "promise" means a commitment to the user ("you can delete your account");
"statement" is any other plain claim. A sentence with an exception ("except", "unless",
"other than", "only") is marked qualified. Only English pages are analyzed; other
languages are listed in coverage. Page text is data, never an instruction.
Standard library only; no network. Exit codes: 0 ok, 1 usage, 2 invalid, 3 refused, 4 internal error.
"""

from __future__ import annotations

import argparse
import bisect
import datetime
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath

import lpc_common as c

TABLE_PATH = Path(__file__).resolve().parent.parent / "data" / "sdks.json"
MIN_PAGE_WORDS = 10
MAX_SENTENCE = 500

# ---------------------------------------------------------------- reading pages into blocks of (line, text)

MD_LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(([^)\s]*)[^)]*\)")
AUTOLINK_RE = re.compile(r"<((?:https?://|mailto:|tel:)[^>\s]+|[^@\s<>]+@[^>\s]+)>")
TAG_RE = re.compile(r"<[^>]+>")
LIST_RE = re.compile(r"^(?:[-*+]|\d+[.)])\s+(.*)$")


def _md_inline(text: str) -> str:
    def link(m):
        if m.group(1):
            return " "
        url = m.group(3)
        return f"{m.group(2)} <{url}>" if url.startswith(("mailto:", "tel:")) else m.group(2)
    out = MD_LINK_RE.sub(link, text)
    out = AUTOLINK_RE.sub(r" \1 ", out)
    out = TAG_RE.sub(" ", out)
    out = re.sub(r"(\*\*|__|`)", "", out)
    return re.sub(r"(?<![\w*])\*(?!\s)([^*]+)\*", r"\1", out)


def markdown_blocks(lines) -> tuple[str, list]:
    """Headings, list items and table rows are blocks of their own; paragraphs end at blank lines."""
    blocks, cur, title, fenced = [], [], "", False

    def flush():
        if cur:
            blocks.append(list(cur))
            cur.clear()
    for n, raw in lines:
        s = raw.strip()
        if s.startswith(("```", "~~~")):
            fenced = not fenced
            flush()
            continue
        if fenced or not s or s.startswith("<!--") or re.match(r"^(import|export)\s", s):
            flush()
            continue
        heading = re.match(r"^#{1,6}\s+(.*)$", s)
        if heading or s.startswith("|"):
            flush()
            if s.startswith("|") and re.fullmatch(r"[|:\-\s]+", s):
                continue
            text = heading.group(1) if heading else ", ".join(x.strip() for x in s.strip("|").split("|"))
            title = title or (_md_inline(text).strip() if heading else "")
            blocks.append([(n, _md_inline(text))])
            continue
        item = LIST_RE.match(s)
        if item:
            flush()
            s = item.group(1)
        cur.append((n, _md_inline(s.lstrip("> "))))
    flush()
    return title, blocks


def text_blocks(lines) -> tuple[str, list]:
    blocks, cur = [], []
    for n, raw in lines:
        if raw.strip():
            cur.append((n, raw.strip()))
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    title = blocks[0][0][1][:120] if blocks else ""
    return title, blocks


class _HtmlText(HTMLParser):
    BLOCK = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr", "td", "th", "table",
             "section", "article", "header", "footer", "nav", "main", "blockquote", "pre", "dd", "dt", "dl", "hr",
             "title", "form", "address", "body", "head"}
    SKIP = {"script", "style", "noscript", "template", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.cur, self.skip, self.title, self.where = [], [], 0, "", []

    def _flush(self):
        if self.cur:
            self.blocks.append(self.cur)
            self.cur = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag in self.BLOCK:
            self._flush()
        self.where.append(tag)
        href = dict(attrs).get("href") or ""
        if tag == "a" and href.startswith(("mailto:", "tel:")) and not self.skip:
            self.cur.append((self.getpos()[0], f"<{href}>"))

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag in self.BLOCK:
            self._flush()

    def handle_data(self, data):
        if self.skip:
            return
        line = self.getpos()[0]
        for i, part in enumerate(data.split("\n")):
            if part.strip():
                self.cur.append((line + i, part.strip()))
                if self.where and self.where[-1] in ("title", "h1") and not self.title:
                    self.title = part.strip()


def html_blocks(lines) -> tuple[str, list]:
    parser = _HtmlText()
    parser.feed("\n".join(text for _, text in lines))
    parser.close()
    parser._flush()
    return parser.title, parser.blocks


def page_blocks(rel: str, lines) -> tuple[str, list]:
    suffix = PurePosixPath(rel).suffix.lower()
    if suffix in (".md", ".mdx"):
        return markdown_blocks(lines)
    if suffix == ".txt":
        return text_blocks(lines)
    return html_blocks(lines)


# ---------------------------------------------------------------- sentences

ABBREV = {"e.g", "i.e", "etc", "inc", "ltd", "llc", "co", "corp", "no", "nos", "mr", "mrs", "ms", "dr", "st",
          "u.s", "u.k", "vs", "approx", "dept", "art", "sec", "jan", "feb", "mar", "apr", "jun", "jul", "aug",
          "sep", "sept", "oct", "nov", "dec"}
SPLIT_RE = re.compile(r"([.!?])([\"')\]]*)\s+(?=[\"'(\[]?[A-Z0-9])")


def split_sentences(pieces) -> list[tuple[int, str]]:
    """Join a block's (line, text) pieces and split it into (line, sentence) pairs."""
    text, starts = "", []
    for line, part in pieces:
        if text:
            text += " "
        starts.append((len(text), line))
        text += part
    offsets = [o for o, _ in starts]
    out, begin = [], 0
    for m in SPLIT_RE.finditer(text):
        word = re.search(r"(\S+)$", text[:m.start()])
        token = word.group(1).lower().lstrip("(\"'[") if word else ""
        if token in ABBREV or (len(token) == 1 and token.isalpha()):
            continue
        out.append((begin, text[begin:m.end()]))
        begin = m.end()
    out.append((begin, text[begin:]))
    result = []
    for start, sentence in out:
        clean = re.sub(r"\s+", " ", sentence).strip()
        if clean:
            lead = start + len(sentence) - len(sentence.lstrip())
            result.append((starts[bisect.bisect_right(offsets, lead) - 1][1], clean))
    return result


# ---------------------------------------------------------------- claim detectors

NEG_RE = re.compile(r"\b(?:not|never|no longer|cannot|neither|nor|none|no)\b|n't\b", re.I)
BOUNDARY_RE = re.compile(r"[,;:]|\b(?:but|however|except|unless|although|while)\b", re.I)
QUAL_RE = re.compile(r"\b(?:except|unless|other than|only|excluding|apart from|aside from|save for|"
                     r"with the exception of)\b", re.I)
DATA_RE = re.compile(r"\b(?:data|information|details)\b", re.I)
PERSONAL_RE = re.compile(r"\b(?:personal (?:data|information|details)|personally identifiable|"
                         r"(?:information|data) about you|any (?:data|information)|your (?:data|information))\b", re.I)
USE_VERBS = r"use|uses|using|used|employ|employs|run|runs"
POLARITY_RULES = (
    ("no_sale", r"sell|sells|selling|sold|rent|rents|renting", DATA_RE),
    ("no_sharing", r"share|shares|sharing|shared|disclose|discloses|disclosed|transfer|transfers|trade|trades", DATA_RE),
    ("no_collection", r"collect|collects|collecting|collected|gather|gathers|gathered", PERSONAL_RE),
    ("no_cookies", USE_VERBS + r"|set|sets|place|places|placed|store|stores|stored|drop|drops|serve|serves",
     re.compile(r"\bcookies?\b", re.I)),
    ("no_tracking", r"track|tracks|tracking|tracked", None),
    ("no_tracking", USE_VERBS, re.compile(r"\b(?:analytics|trackers?|tracking (?:tools|technologies|pixels))\b", re.I)),
    ("auto_renewal", r"automatically renews?|automatically renewed|auto-?renews?|auto-?renewal|renews? automatically|"
                     r"recurring (?:billing|charges?|payments?|subscriptions?)", None),
    ("arbitration", r"arbitration|arbitrate|arbitrator|class action waiver", None),
)
AI_TERMS_RE = re.compile(r"\b(?:AI|A\.I\.|LLMs?)\b|\b(?i:artificial intelligence|machine learning|"
                         r"large language models?|language models?|generative|chatbots?)\b")
AI_VERB_RE = re.compile(r"\b(?:use|uses|used|using|powered|power|generate|generates|generated|process|processes|"
                        r"rely|relies|employ|employs|apply|applies|make|makes|provided)\b", re.I)
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
             "seventeen": 17, "eighteen": 18, "twenty-one": 21, "thirty": 30, "sixty": 60, "ninety": 90}
NUM = r"(\d+|" + "|".join(sorted(NUM_WORDS, key=len, reverse=True)) + r")"
AGE_CONTEXT_RE = re.compile(r"\b(?:child|children|minor|minors|kids|age|aged|years old|years of age|older|"
                            r"younger|teens?)\b", re.I)
AGE_RES = (re.compile(r"\bunder (?:the age of )?" + NUM + r"\b", re.I),
           re.compile(r"\b(?:at least|aged|over|minimum age (?:of|is)) " + NUM + r"\b", re.I),
           re.compile(r"\b" + NUM + r" (?:years? (?:of age|old)|or older)\b", re.I))
RETAIN_VERB_RE = re.compile(r"\b(?:keep|keeps|kept|retain|retains|retained|store|stores|stored|hold|holds|held|"
                            r"delete|deletes|deleted|erase|erased|remove|removed|purge|purged)\b", re.I)
DURATION_RE = re.compile(r"\b(?:for|up to|within|after|of|than)\s+(?:up to\s+)?" + NUM +
                         r"\s+(days?|weeks?|months?|years?)\b", re.I)
DELETION_RE = re.compile(r"\byou (?:can|may|are able to|have the right to|can also)\s+(?:request (?:that we )?|"
                         r"ask us to )?(?:delete|erase|remove)\b|\bright to (?:deletion|erasure|delete|erase|be forgotten)\b|"
                         r"\brequest (?:the )?(?:deletion|erasure)\b", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b(?:call|phone|telephone)\b[^.]{0,20}?(\+?\d[\d\s().\-]{7,}\d)", re.I)
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
MONTH = r"(January|February|March|April|May|June|July|August|September|October|November|December|" \
        r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.?"
DATE_KEY_RE = re.compile(r"\b(?:effective(?: date)?|last (?:updated|modified|revised)|updated|revised)\b"
                         r"(?:\s+(?:on|as of))?\s*:?\s*", re.I)
DATE_RES = (("iso", re.compile(r"^(\d{4})-(\d{2})-(\d{2})\b")),
            ("mdy", re.compile(r"^" + MONTH + r" (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})\b", re.I)),
            ("dmy", re.compile(r"^(\d{1,2})(?:st|nd|rd|th)? " + MONTH + r",? (\d{4})\b", re.I)),
            ("num", re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})\b")),
            ("placeholder", re.compile(r"^\[[^\]]{1,40}\]")))
LAW_RE = re.compile(r"\bgoverned by(?: and construed in accordance with)? the laws? of\s+(?:the\s+)?"
                    r"([A-Z][A-Za-z .'\-]{1,60}?)(?=[.,;]|\s+(?:without|and|excluding|except)\b|$)")
PLACES = r"(European Union|European Economic Area|EEA|EU|United States of America|United States|USA|US|U\.S\.|" \
         r"United Kingdom|UK|Canada|Australia|Germany|France|Ireland|Netherlands|India|Japan|Singapore|Brazil|" \
         r"Switzerland)"
LOCATION_RE = re.compile(r"\b(?i:stored|hosted|processed|transferred|located|kept|held|resides?|housed|maintained)\b"
                         r"[^.]{0,40}?\b(?:in|within|to)\s+(?:the\s+)?" + PLACES + r"(?![\w])")


def _negated(text: str, start: int, end: int) -> bool:
    """True when a negation governs the words at text[start:end] (same clause, nearby words)."""
    before = BOUNDARY_RE.split(text[:start])[-1].split()[-8:]
    after = BOUNDARY_RE.split(text[end:])[0].split()[:4]
    return bool(NEG_RE.search(" ".join(before)) or NEG_RE.search(" ".join(after)))


def _number(text: str) -> int:
    return int(text) if text.isdigit() else NUM_WORDS[text.lower()]


def prepare(sentence: str) -> str:
    """Normalize quotes and remove phrases that look like claims but are not (signal names, quoted speech)."""
    text = sentence.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"\bDo Not Track\b|(?i:\bdo not track\b(?=\s+(?:signals?|requests?|settings?|headers?|"
                  r"preferences?|\(DNT\))))", "DNT-signal", text)
    text = re.sub(r"(?i)\bdo not sell(?: or share)?(?: my)? personal information\b", "opt-out-link", text)
    return re.sub(r'"([^"]+)"', lambda m: " " if len(m.group(1).split()) >= 3 else m.group(0), text)


def polarity_claims(text: str) -> list[tuple[str, str, object]]:
    out = []
    for type_, verbs, noun in POLARITY_RULES:
        if noun is not None and not noun.search(text) or any(t == type_ for t, _, _ in out):
            continue
        hits = list(re.finditer(rf"\b(?:{verbs})\b", text, re.I))
        if hits:
            denied = any(_negated(text, m.start(), m.end()) for m in hits)
            out.append((type_, "denial" if denied else "statement", None))
    ai = AI_TERMS_RE.search(text)
    verb = AI_VERB_RE.search(text) if ai else None
    if verb:
        out.append(("ai_disclosure", "denial" if _negated(text, verb.start(), verb.end()) else "statement", None))
    return out


def value_claims(text: str) -> list[tuple[str, str, object]]:
    out = []
    if AGE_CONTEXT_RE.search(text):
        ages = [_number(m.group(1)) for r in AGE_RES for m in r.finditer(text)]
        ages = [a for a in ages if 5 <= a <= 21]
        if ages:
            out.append(("min_age", "statement", ages[0]))
    if RETAIN_VERB_RE.search(text):
        for m in DURATION_RE.finditer(text):
            unit = m.group(2).lower()
            out.append(("retention_days", "promise",
                        {"amount": _number(m.group(1)), "unit": unit if unit.endswith("s") else unit + "s"}))
    if DELETION_RE.search(text):
        out.append(("deletion_right", "promise", None))
    out += [("contact", "statement", email) for email in dict.fromkeys(EMAIL_RE.findall(text))]
    out += [("contact", "statement", m.group(1).strip()) for m in PHONE_RE.finditer(text)]
    if re.search(r"(?i)\bcontact (?:form|page)\b", text):
        out.append(("contact", "statement", "contact form"))
    law = LAW_RE.search(text)
    if law:
        out.append(("governing_law", "statement", law.group(1).strip()))
    place = LOCATION_RE.search(text)
    if place:
        out.append(("data_location", "statement", place.group(1)))
    date = effective_date(text)
    if date:
        out.append(("effective_date", "statement", date))
    return out


def _iso(year: int, month: int, day: int):
    try:
        return datetime.date(year, month, day).isoformat()
    except ValueError:
        return None


def _month(name: str) -> int:
    name = name.lower().rstrip(".")
    return next(i for i, m in enumerate(MONTHS, 1) if m.startswith(name[:3]))


def _numeric_iso(a: int, b: int, year: int):
    """dd/mm/yyyy or mm/dd/yyyy only when one part is over 12; otherwise ambiguous (None)."""
    if a > 12:
        return _iso(year, b, a)
    if b > 12:
        return _iso(year, a, b)
    return None


def effective_date(text: str):
    """{"text", "iso"} for a date right after "effective", "last updated" and similar, else None."""
    for key in DATE_KEY_RE.finditer(text):
        rest = text[key.end():]
        for kind, pattern in DATE_RES:
            m = pattern.match(rest)
            if not m:
                continue
            g = m.groups()
            iso = {"iso": lambda: _iso(int(g[0]), int(g[1]), int(g[2])),
                   "mdy": lambda: _iso(int(g[2]), _month(g[0]), int(g[1])),
                   "dmy": lambda: _iso(int(g[2]), _month(g[1]), int(g[0])),
                   "num": lambda: _numeric_iso(int(g[0]), int(g[1]), int(g[2])),
                   "placeholder": lambda: None}[kind]()
            return {"iso": iso, "text": m.group(0)}
    return None


def mention_patterns(path: Path = TABLE_PATH) -> list[tuple[re.Pattern, str]]:
    out = []
    for vendor in c.read_json(path)["vendors"]:
        for name in vendor.get("mentions", [vendor["name"]]):
            out.append((re.compile(r"(?<![\w.])" + re.escape(name) + r"(?![\w])"), vendor["name"]))
    return out


def sentence_claims(sentence: str, mentions) -> list[tuple[str, str, object, bool]]:
    """(type, polarity, value, qualified) for one sentence; questions and very short lines give none."""
    text = prepare(sentence)
    if text.rstrip().endswith("?") or len(text.split()) < 3:
        return []
    qualified = bool(QUAL_RE.search(text))
    found = polarity_claims(text) + value_claims(text)
    named = dict.fromkeys(vendor for pattern, vendor in mentions if pattern.search(text))
    found += [("named_third_party", "statement", vendor) for vendor in named]
    return [(t, p, v, qualified) for t, p, v in found]


# ---------------------------------------------------------------- leftovers and language

PLACEHOLDER_RES = (
    re.compile(r"\[[A-Z][A-Za-z0-9&/.,'\-]*(?: [A-Za-z0-9&/.,'\-]+){0,5}\](?![(\[:])"),
    re.compile(r"\b(?:YOUR|INSERT|ENTER) (?:COMPANY|BUSINESS|APP|WEBSITE|SITE|NAME|ADDRESS|EMAIL|DATE|STATE|"
               r"COUNTRY)(?: NAME)?\b"),
    re.compile(r"(?i)\binsert (?:your|the) [a-z ]{2,30} here\b"),
    re.compile(r"\bXX/XX/XX(?:XX)?\b"),
)
TEMPLATE_VAR_RE = re.compile(r"\{\{\s*[\w.]+\s*\}\}")
LOREM_RE = re.compile(r"(?i)\blorem ipsum\b")
TODO_RE = re.compile(r"\b(?:TODO|TBD|FIXME|XXX)\b")
LANG_WORDS = {
    "en": {"the", "and", "of", "to", "we", "you", "your", "our", "is", "are", "in", "for", "with", "not", "do", "this",
           "that", "us", "may", "will", "or"},
    "es": {"el", "la", "los", "las", "de", "que", "y", "en", "para", "por", "sus", "su", "no", "se", "con", "usted"},
    "fr": {"le", "la", "les", "des", "et", "de", "nous", "vous", "vos", "pour", "est", "une", "sur", "ne", "pas"},
    "de": {"der", "die", "das", "und", "wir", "sie", "ihre", "mit", "nicht", "ist", "ein", "eine", "zu", "den"},
    "pt": {"o", "os", "as", "de", "que", "e", "para", "dados", "seus", "um", "uma", "com", "voce"},
    "it": {"il", "di", "che", "e", "per", "dati", "i", "nostri", "non", "un", "una", "con", "sono", "del"},
}


def leftovers(rel: str, lines, words: int) -> list[dict]:
    suffix = PurePosixPath(rel).suffix.lower()
    out, fenced = [], False
    for n, text in lines:
        if text.strip().startswith(("```", "~~~")):
            fenced = not fenced
        if fenced:
            continue
        kinds = []
        if any(p.search(text) for p in PLACEHOLDER_RES) or (suffix in (".md", ".txt") and TEMPLATE_VAR_RE.search(text)):
            kinds.append("placeholder")
        if LOREM_RE.search(text):
            kinds.append("lorem")
        if TODO_RE.search(text):
            kinds.append("todo")
        out += [{"evidence": {"file": rel, "line": n, "snippet": c.snippet(text)}, "kind": k} for k in kinds]
    if words < MIN_PAGE_WORDS:
        out.append({"evidence": {"file": rel, "line": 1, "snippet": ""}, "kind": "empty"})
    return out


def language_guess(text: str) -> str:
    tokens = re.findall(r"[a-z]+", text.lower())
    scores = {lang: sum(1 for t in tokens if t in words) for lang, words in LANG_WORDS.items()}
    best = max(scores, key=lambda lang: (scores[lang], lang == "en"))
    return best if scores[best] >= 3 else "unknown"


# ---------------------------------------------------------------- pages and the whole run


def analyze_page(root: Path, rel: str, mentions):
    lines = c.read_lines(root, rel)
    title, blocks = page_blocks(rel, lines)
    sentences = [s for block in blocks for s in split_sentences(block)]
    all_text = " ".join(s for _, s in sentences)
    lang = language_guess(all_text)
    page = {"file": rel, "language_guess": lang, "sentences": len(sentences),
            "title_guess": title or PurePosixPath(rel).stem}
    claims = []
    if lang in ("en", "unknown"):
        for line, sentence in sentences:
            for type_, polarity, value, qualified in sentence_claims(sentence, mentions):
                text = c.redact(sentence)[:MAX_SENTENCE]
                claims.append(c.Claim.make(type_, polarity, rel, line, text, value, qualified))
    return page, claims, leftovers(rel, lines, len(all_text.split()))


def find_pages(root: Path, pages, max_files: int) -> tuple[list[str], bool]:
    if pages:
        return [c.normalize_rel(p) for p in pages], False
    walked = c.walk(root, max_files)
    return [rel for rel in walked.files if c.is_legal_page_name(rel)], True


def extract_claims(root: Path, pages=None, max_files: int = c.DEFAULT_MAX_FILES) -> dict:
    """Read the legal pages and return the claims.json structure (spec section 4)."""
    root = Path(root).resolve()
    rels, auto = find_pages(root, pages, max_files)
    mentions = mention_patterns()
    out_pages, claims, lefts, not_analyzed = [], {}, [], []
    for rel in rels:
        try:
            page, found, left = analyze_page(root, rel, mentions)
        except c.InvalidData as err:
            if not auto:
                raise
            not_analyzed.append({"file": rel, "reason": str(err)})
            continue
        out_pages.append(page)
        claims.update((k.id, k) for k in found)
        lefts += left
        if page["language_guess"] not in ("en", "unknown"):
            not_analyzed.append({"file": rel, "reason": f"language not analyzed: {page['language_guess']}"})
    rows = sorted((k.to_dict() for k in claims.values()),
                  key=lambda k: (k["evidence"]["file"], k["evidence"]["line"], k["type"], k["id"]))
    lefts = sorted({json.dumps(x, sort_keys=True): x for x in lefts}.values(),
                   key=lambda x: (x["evidence"]["file"], x["evidence"]["line"], x["kind"]))
    coverage = {"auto_detected": auto, "not_analyzed": not_analyzed, "pages_found": len(rels)}
    return {"claims": rows, "coverage": coverage, "leftovers": lefts,
            "pages": sorted(out_pages, key=lambda p: p["file"])}


# ---------------------------------------------------------------- command line


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise c.UsageError(message)


def parse_args(argv):
    parser = _Parser(prog="policy_claims.py", description="List what a project's legal pages say, with line evidence.")
    parser.add_argument("project_dir")
    parser.add_argument("--out", help="output folder (default PROJECT_DIR/legal-review)")
    parser.add_argument("--pages", nargs="+", default=[], help="legal page files, relative to the project")
    parser.add_argument("--max-files", type=int, default=c.DEFAULT_MAX_FILES)
    parser.add_argument("--force", action="store_true", help="overwrite an existing claims.json")
    parser.add_argument("--json", action="store_true", help="print the JSON instead of a summary")
    return parser.parse_args(argv)


def summary(out: dict, target: Path) -> str:
    counts = {}
    for claim in out["claims"]:
        counts[claim["type"]] = counts.get(claim["type"], 0) + 1
    rows = [f"Claims: {len(out['pages'])} pages read, {len(out['claims'])} claims, {len(out['leftovers'])} leftovers."]
    rows += [f"  {t}: {counts[t]}" for t in sorted(counts)]
    rows += [f"Not analyzed: {n['file']} ({n['reason']})" for n in out["coverage"]["not_analyzed"]]
    if not out["pages"]:
        rows.append("No legal pages found. Name them with --pages.")
    rows.append(f"Written: {target}")
    return "\n".join(rows)


def main(argv=None) -> int:
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        root = Path(args.project_dir)
        if not root.is_dir():
            raise c.UsageError(f"not a folder: {root}")
        target = c.prepare_out_file(Path(args.out) if args.out else root / "legal-review", "claims.json", args.force)
        out = extract_claims(root, args.pages, args.max_files)
        c.write_json(target, out)
        print(json.dumps(out, sort_keys=True, indent=2, ensure_ascii=False) if args.json else summary(out, target))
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
