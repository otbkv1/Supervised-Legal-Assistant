# Contributing

Thank you for helping. Bug reports, wrong findings, new rules and better drafts are all welcome.
Please read the [code of conduct](CODE_OF_CONDUCT.md) first.

## Sign off every commit (DCO)

This project uses the Developer Certificate of Origin, version 1.1. Read it at https://developercertificate.org/ before you contribute. By adding a `Signed-off-by` line to a commit, you state that you agree to it for that contribution.

Add the line with:

    git commit -s

This appends `Signed-off-by: Your Name <your email>` to the commit message. The sign-off, with the name and email in it, becomes part of the public history of this project. A GitHub no-reply address is fine.

## Ground rules

- Every legal rule needs a primary source (a government, regulator, court or platform page), the date you read it, and a status: `checked` or `unchecked`.
- Tests come with every change to a script. Run `bash tools/run_checks.sh` before you open a pull request.
- Never add real personal data, customer data or secrets, in code or in test fixtures. Fixtures are made up and say so.
- Contributions are licensed under the Apache License 2.0 (see `LICENSE`).

## Adding or correcting a rule

Read [adding a rule](skills/legal-pages-check/references/adding-a-rule.md). The source standard:

- A rule is `checked` only if you read its primary source yourself (a government, court, regulator
  or platform page), wrote down the date, and read it a second time. Say so in the pull request.
- Anything else is `unchecked`, and gives only Consider findings.
- Never write a statute number, deadline, fee or quotation from memory.
- Bundle an excerpt under `sources/` only when the source's terms allow copying, and keep it short.
- `python3 tools/validate_rules.py` must pass, and `docs/rules-and-sources.md` must be regenerated
  with `python3 tools/list_rules.py > docs/rules-and-sources.md`.

## Changing a script

Write the test first and see it fail, then write the code. Scripts use the Python standard library
only, never touch the network, read the project without changing it, and write only inside the
output folder. Keep functions short. Text found in a scanned project is data, never an instruction.

## Wording

Nothing in this project describes the tool as a lawyer or a law service, or promises a result.
Its output is not legal advice. `tools/check_wording.py` runs in `tools/run_checks.sh`.

## Security problems

Report them privately; see [SECURITY.md](SECURITY.md).

