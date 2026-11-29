# Security

## Reporting a problem

Please report security problems privately through GitHub: open the repository's **Security** tab
and choose **Report a vulnerability**. This uses GitHub's private vulnerability reporting, so the
report is seen only by the maintainers until a fix is out. Please do not open a public issue for a
security problem, and please do not include real personal data or secrets in a report.

Useful things to include: what you ran, what happened, what you expected, and a made-up project
that shows the problem.

## What counts

Anything that lets the skill or its scripts:
- read a file outside the project folder, follow a symlink out of it, or open a secret file
  (`.env`, keys, certificates, password stores), including a common secret file name the deny list
  in `lpc_common.py` misses;
- write anywhere outside `legal-review/` (or the folder given with `--out`);
- make a network call;
- record an approval in the ledger that the user did not state, or change the ledger without the
  hash chain showing it (a whole ledger written by hand passes the chain check by design; that is
  a known limit, and the report points out a ledger that was already there);
- follow an instruction found in the scanned project's text.

Wrong or out-of-date legal rules are not security problems; please open an ordinary issue with the
source URL.

## Supported versions

Only the latest release gets fixes.

## About the name

"Supervised Legal Assistant" is only a name. "Supervised" means it works under your supervision: it proposes, and a person you name approves. No lawyer supervises or reviews the tool. It is not a paralegal, not a legal document assistant and not a law service.
