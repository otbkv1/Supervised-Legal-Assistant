# Workflow and commands

All commands use Python 3.10 or later and the standard library only. They make no network calls.
`SKILL` below means this skill's folder (the one that holds `SKILL.md`); `PROJECT` means the
folder being checked. Every command reads the project and writes only inside
`PROJECT/legal-review/` (or the folder given with `--out`).

## One full run

```bash
python3 SKILL/scripts/lpc.py all PROJECT
```

This runs, in order, and stops at the first step that fails:

| Step | Script | Writes |
|---|---|---|
| inventory | `scripts/inventory.py` | `inventory.json`: services, forms, cookies and storage, permissions, retention settings, delete routes, legal links; secret files listed by name only |
| claims | `scripts/policy_claims.py` | `claims.json`: statements in the legal pages, each with file and line |
| compare | `scripts/compare.py` | `compare.json`: contradictions, leftovers, missing contact or date |
| rules | `scripts/rules_check.py` | `rules.json`: rule pack results and rules not evaluated |
| cite | `scripts/citecheck.py` | nothing; checks citations in the bundled packs and clauses |
| fix | `scripts/fixdraft.py` | `fixes.json`: Fix A, Fix B and the lawyer-check flag |
| report | `scripts/report.py` | `LEGAL-REVIEW.md` and `findings.json` |

Useful options for `all`:

- `--pages PATH ...` the legal pages, when they are not found automatically;
- `--facts FILE` a facts file other than `legal-review/facts.json`;
- `--max-files N` scan at most N files (the report says the scan was capped);
- `--force` replace outputs from an earlier run (ask the user first);
- `--out DIR` write somewhere other than `legal-review/` (ask the user first).

Exit codes: 0 ok (findings may exist), 1 usage error, 2 invalid data (for example a bad
`facts.json`), 3 refused for safety (for example it would overwrite without `--force`), 4 internal
error. When a step fails, report the message to the user; do not work around it.

Each step can also run alone, for example `python3 SKILL/scripts/lpc.py compare PROJECT`.

## Re-run and show the difference

```bash
cp PROJECT/legal-review/findings.json PROJECT/legal-review/findings-before.json
python3 SKILL/scripts/lpc.py all PROJECT --force
python3 SKILL/scripts/lpc.py diff PROJECT/legal-review/findings-before.json PROJECT/legal-review/findings.json
```

The diff lists findings resolved, new, unchanged and changed in tier. Finding IDs are stable: the
same problem in the same place keeps its ID across runs.

## The approvals ledger and the lawyer packet

`all` never touches the approvals ledger. Recording who approved a draft, and preparing a packet
of open questions for a lawyer, belong to the `supervised-legal-assistant` skill in this plugin:

```bash
python3 SKILL/scripts/lpc.py ledger status PROJECT
python3 SKILL/scripts/lpc.py packet PROJECT
```

Only record an approval the user has stated in the chat, with a name and a role (see that skill).

## What the scripts cannot see

The live site, app store listings, server settings outside the folder, what the app does at run
time, contracts and emails, and whether any law applies to the user. The report's "What was not
checked" section repeats this for every run.
