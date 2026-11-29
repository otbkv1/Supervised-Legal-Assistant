# Commands for each mode

`LPC` below means `python3 <plugin folder>/skills/legal-pages-check/scripts/lpc.py`, and `PROJECT`
the folder being checked. Every command writes only inside `PROJECT/legal-review/`, uses the
Python standard library only, and makes no network calls. Exit codes: 0 ok, 1 usage error,
2 invalid data, 3 refused (for example a transition the ledger does not allow), 4 internal error.
When a command refuses, tell the user the message; do not try to work around it.

## intake

Ask the questions in the module's `references/intake.md` and write `PROJECT/legal-review/facts.json`
with only the keys and values listed there. Tell the user the file was written.

## check

```bash
LPC all PROJECT
```

Then read `PROJECT/legal-review/LEGAL-REVIEW.md`. A second run needs `--force` (ask first).

## review

No command. Walk through the report by tier (Mismatch, Missing, For a lawyer, Consider), quote the
evidence lines, and offer Fix A (change the page) and Fix B (change the app) for each finding.

## approve

```bash
LPC ledger init PROJECT                      # once, creates legal-review/approvals.json
LPC ledger propose PROJECT --all             # the assistant proposes every finding not yet in the ledger
LPC ledger status PROJECT                    # current state of each item
```

`propose` writes `proposed`, and `needs_lawyer` for items whose draft carries the lawyer-check
flag. These are the only states the assistant writes.

Only after the user's latest message states a decision for a named item, with a name and a role:

```bash
LPC ledger record PROJECT M-79f698f6 --state approved --who "NAME" --role "ROLE" --note "the user's words"
```

`--state` is one of `approved`, `rejected`, `lawyer_checked`. One item per command. For an item
in `needs_lawyer`, `approved` is refused unless the user plainly chose to skip the lawyer check:
then add `--override-lawyer-check` and a note of at least 10 characters.

```bash
LPC ledger verify PROJECT                    # recompute every hash; names the first bad entry
LPC ledger export PROJECT                    # writes legal-review/APPROVALS.md, a readable copy
```

`record` also updates `legal-review/approved/`: each item whose current state is `approved` has a
copy of its draft there, headed with who approved it, the date, and whether a lawyer check was
recorded. The copy is removed when an approval is taken back.

## packet

```bash
LPC packet PROJECT
```

Writes `legal-review/LAWYER-PACKET.md` with every item whose current state is `needs_lawyer`, and
no other. It is never sent anywhere; the user hands it to a lawyer if they choose.

## rerun

```bash
cp PROJECT/legal-review/findings.json PROJECT/legal-review/findings-before.json
LPC all PROJECT --force
LPC diff PROJECT/legal-review/findings-before.json PROJECT/legal-review/findings.json
```

Show what was resolved, what is new and what is unchanged. A finding that changed is a new item for
the ledger; earlier approvals stay in the ledger's history.
