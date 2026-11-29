# Adding or correcting a rule

Rules live in `rules/*.json` (one pack per file). Short excerpts of primary sources live in
`sources/*.txt`. Run `python3 tools/validate_rules.py` from the repository root after any change;
it must print PASS.

## The rule shape

```json
{
  "id": "area.short-name",
  "title": "Plain title",
  "jurisdiction": "US-CA",
  "applies_when": {"all": [{"fact": "user_regions", "contains": "US-CA"}], "any": []},
  "requirements": [
    {"id": "r1", "text": "Plain words: what the source says and what the pages are checked for.",
     "check": {"type": "text_mentions", "any": ["phrase one", "phrase two"]},
     "tier_if_unmet": "missing",
     "excerpt": "sources/area-short-name.txt"}
  ],
  "source": {"url": "https://primary.source/page", "title": "Source title",
             "retrieved": "2026-11-29", "reuse_basis": "why the excerpt may be copied"},
  "status": "checked",
  "last_checked": "2026-11-29",
  "checked_by": "who read it, and how"
}
```

Conditions in `applies_when`: `{"fact": K, "equals" | "contains" | "in" | "not_empty": ...}`,
`{"inventory": CATEGORY, "name": optional}`, `{"claim": TYPE, "polarity": optional}`. Check types:
`claim_present`, `claim_absent`, `text_mentions`, `text_lacks`, `link_present`, `inventory_has`,
`inventory_lacks`, `fact_is`. The validator lists the allowed facts, categories and claim types.

## The status rules (strict)

- `checked` only when the rule was read from its **primary source** (a government, court,
  regulator or platform page) in a session, with the date, and read a second time to confirm.
  Each requirement then names an excerpt file under `sources/`, or `not bundled (REASON)` when the
  source's terms do not allow copying.
- Everything else is `unchecked`. An unchecked rule can only give a Consider finding, whatever its
  `tier_if_unmet` says.
- Never write a statute number, deadline, fee or quotation from memory. Paraphrase in plain words,
  and cite a section only when its text is in a bundled excerpt (the citation self-check looks it up).
- A rule read more than 90 days ago is shown as stale in reports. Re-read it and update
  `last_checked`.

## Tiers

- `missing`: only for a checked rule whose requirement is clear from the source.
- `lawyer`: when facts or interpretation decide.
- `consider`: suggestions and good practice.
- Mismatch is never set by a rule pack; it is reserved for literal contradictions found by
  `compare.py`.

## Excerpt files

```
Source: https://primary.source/page
Title: Source title
Read: 2026-11-29
Reuse: the licence or public-domain basis
Cites: 16 CFR 312.10
---
The exact words of the passage, and nothing else.
```

At most 20 KiB. Never bundle a whole law.

## Before you open a pull request

Run `bash tools/run_checks.sh`. Say in the pull request which primary source you read, when, and
whether you read it twice. A reviewer reads the source again before merging.
