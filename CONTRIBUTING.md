# Contributing

Thank you for helping. This file is a first version; a fuller guide comes before the first release.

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
