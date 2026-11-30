# Changelog

All notable changes to this project are written here. Versions follow semantic versioning.

## 0.1.0

First version.

- Plugin `supervised-legal-assistant` with two skills: `legal-pages-check` (checks an app's legal
  pages against its code and drafts fixes) and `supervised-legal-assistant` (modes, approvals
  ledger, lawyer packet).
- Scripts (Python standard library only, no network): inventory, page claims, compare, rule packs,
  citation self-check, fix drafts, report, diff, approvals ledger, lawyer packet, and one entry
  point `lpc.py`.
- Rule packs: US privacy, EU and UK, app stores, AI disclosure, builders on Claude, terms basics,
  consistency. 87 rules: 57 checked, 30 unchecked.
- 19 draft clauses with visible placeholders; liability and arbitration are never drafted.
- Two made-up demo apps, a seeded evaluation and a sample report.
- `tools/rule_age.py` lists rules by days since their source was read; `docs/maintenance.md`
  gives the monthly routine and how issues are handled.
