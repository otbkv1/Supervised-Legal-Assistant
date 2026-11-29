# How it works

The plugin has two skills. `supervised-legal-assistant` talks with you, one mode at a time
(intake, check, review, approve, packet, rerun). `legal-pages-check` does the checking with Python
scripts that use the standard library only and make no network calls.

## The steps

| Step | Script | Reads | Writes (inside `legal-review/`) |
|---|---|---|---|
| Intake | none (Claude asks) | your answers | `facts.json` |
| Inventory | `inventory.py` | the project's files, except secret files and skipped folders | `inventory.json` |
| Claims | `policy_claims.py` | the legal pages | `claims.json` |
| Compare | `compare.py` | the two files above and the facts | `compare.json` |
| Rule packs | `rules_check.py` | the bundled rules, the facts, inventory and claims | `rules.json` |
| Citation self-check | `citecheck.py` | the bundled rules, clauses and excerpts | nothing |
| Fix drafts | `fixdraft.py` | the findings and the bundled clauses | `fixes.json` |
| Report | `report.py` | all of the above | `LEGAL-REVIEW.md`, `findings.json` |
| Diff | `diff_reports.py` | two `findings.json` files | nothing (prints) |
| Ledger | `ledger.py` | `findings.json` and what you state | `approvals.json`, `approved/`, `APPROVALS.md` |
| Lawyer packet | `lawyerpacket.py` | the ledger and the findings | `LAWYER-PACKET.md` |

All scripts are in `skills/legal-pages-check/scripts/` and share `lpc_common.py`: the safe file
walker (no symlinks, no paths outside the project, secret files listed by name only), the
line-numbered reader, stable finding IDs and the JSON helpers. `lpc.py` is one entry point for all
of them.

## Tiers

- **Mismatch** only for literal contradictions (for example "we do not use cookies" next to an
  analytics script) and template leftovers. A qualified sentence ("we do not use cookies except
  ...") gives For a lawyer instead.
- **Missing** only from a rule marked `checked`, plus one consistency check with no rule: the pages have
  no contact method (shown as "Rule: none"; no law is claimed).
- **For a lawyer** when facts or interpretation decide.
- **Consider** for unchecked rules and good practice.

## Limits

The scripts read files; they do not run the app, open the live site or read app store listings.
They read English pages only (other languages are listed as not analyzed). They do not decide
whether a law applies to you. The seeded evaluation in `tools/eval_seeded.py` measures them on two
made-up apps only.
