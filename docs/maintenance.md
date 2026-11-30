# Maintenance

How this project is kept current. Rules age: a law, a regulation or a platform policy can change
after its source was read, so the routine below is about re-reading sources, not only about code.

## Monthly routine

1. Run `python3 tools/rule_age.py`. It lists every rule by days since its source was read. A rule
   read more than 90 days ago is stale (the report marks it too); the tool exits 1 when any rule is
   over 120 days.
2. For each stale rule, open its primary source (the `source.url` in its pack) and read the part the
   rule relies on. Read it a second time. If the text still matches, set `last_checked` to the date
   you read it. If it changed, update the rule's text and its excerpt under `sources/`, or set the
   rule to `unchecked` until someone can read it properly. Never update a date without reading the
   source.
3. Run `bash tools/run_checks.sh`. Every step must pass, including the seeded evaluation of the
   demo apps.
4. Regenerate the rules list: `python3 tools/list_rules.py > docs/rules-and-sources.md`.
5. Write the changes in `CHANGELOG.md` under a new version.
6. Tag the release (`git tag -a vX.Y.Z -m "vX.Y.Z"`) and publish release notes that follow the
   wording rules in `skills/legal-pages-check/references/wording-rules.md`.

## Issues

Response target: a first reply within 7 days.

| Issue type | Template | What to do |
|---|---|---|
| Bug | `bug.md` | Reproduce it on a made-up project, write a failing test, fix it. |
| Wrong finding | `false-positive.md` | Add a made-up case to the demo apps or the tests so it cannot come back, then fix the check. |
| Rule request | `rule-request.md` | A rule needs a primary source (a government, court, regulator or platform page). Without one it can only be `unchecked`, which gives Consider findings only. See [adding a rule](../skills/legal-pages-check/references/adding-a-rule.md). |
| Security problem | none (private) | Never in a public issue. Use the Security tab's "Report a vulnerability" form; see [SECURITY.md](../SECURITY.md). |

Suggested labels: `bug`, `wrong finding`, `rule request`, `docs`, `stale rule`, `needs source`.

Never ask anyone to share a real customer's data, a real filing or a secret in an issue. If one
appears, hide or delete the content and tell the person why.

## What maintenance never does

- It never turns an `unchecked` rule into `checked` without reading the primary source twice.
- It never makes the scripts use the network.
- It never changes the disclaimer, the AI notice or the wording rules to promise more than the tool does.
