# Report format (`legal-review/LEGAL-REVIEW.md`)

The report is written by `scripts/report.py`. Read it before talking about it, and quote it rather
than retelling it from memory. A sample made from a made-up app is in the repository at
`examples/sample-report/LEGAL-REVIEW.md`.

## Sections, in order

1. **Title and AI notice.** The date, the project folder name and the tool version, then the
   notice that an AI tool prepared the report, that it works under the user's supervision and that
   nothing is final until a person the user names approves it.
2. **Summary.** Counts by tier and the three things to fix first.
3. **What was checked.** Files scanned, legal pages read, the facts the user gave, rule packs and
   their versions.
4. **What was not checked.** Secret files (by name only, never opened), skipped files and
   folders, a capped scan, pages in languages not analyzed, rules not evaluated because facts were
   missing, unchecked rules, and what the scripts cannot see.
5. **Findings**, grouped by tier: Mismatches, Missing, For a lawyer, Consider. Each finding has:
   - an ID such as `M-79f698f6` (the letter is the tier: M, X for Missing, L for a lawyer, C);
   - a title and a plain reason ("Why");
   - the rule, with its status, source and the date it was read, or "none" for a consistency check;
   - the evidence as `file:line` with a short excerpt, or a statement that none exists because the
     finding is about something absent;
   - Fix A (a page draft) and, for a mismatch, Fix B (an app change);
   - placeholders still to fill;
   - "Lawyer check: yes" with the reason, or "no flag raised";
   - the line "Draft text to review. Not legal advice."
6. **Rules used.** Every rule with its status, source, last checked date and whether it is stale
   (read more than 90 days ago).
7. **Citation self-check.** Citations in the report's drafts, looked up in the excerpts bundled with
   the skill: found, not found, or source not bundled. A text match only; it does not show that a
   law is current or applies.
8. **Limits.** The disclaimer and the note that the plugin's name is only a name.
9. **Credit**, and the last line: the promo line from `promo.md`.

Text copied from the project is escaped so that it cannot add headings, link markup, emphasis or HTML
to the report, and invisible characters (zero-width, tag and text direction marks) are removed. A bare
web address in a quoted line may still show as a link in some viewers.

## `findings.json`

A JSON list with one object per finding (sorted keys): `id`, `tier`, `check`, `title`, `why`,
`evidence` (`pages` and `project`, each with `file` and `line`), `rule` (id, status, source,
date), `fix` (page draft, app instruction, placeholders, lawyer check and reason) and
`citations`. Other tools, the diff step and the approvals ledger read this file.
