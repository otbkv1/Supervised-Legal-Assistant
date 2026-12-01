# Supervised Legal Assistant

A plugin for Claude Code that checks an app's own legal pages (privacy policy, terms, cookie and AI
notices) against what the app's code shows, drafts fixes for you to review, and records who approved
each change.

Created by Kamron Otabekov and Lawki (Under Development).

It is an AI tool, not a lawyer or a law firm. It does not give legal advice and is not a substitute
for the advice of an attorney. It works under your supervision: nothing it drafts is final until a
person you name approves it. No lawyer supervises or reviews it.

## What a finding looks like

From [the sample report](examples/sample-report/LEGAL-REVIEW.md), made from a made-up app:

```
#### M-cdbce878: Page says no cookies; the project uses cookies

- Page: privacy.md:7 "We do not use cookies."
- Project: public/index.html:7 <script async src="https://www.googletagmanager.com/gtag/js?id=G-DEMO000000"></script>

Fix A (change the page): We use Google Analytics to understand how people use the app ...
Fix B (change the app): remove or turn off the tracking code at public/index.html:7.
Or use Fix A to change the page sentence at privacy.md:7. Choose one; a person decides.

Lawyer check: yes. A lawyer should check this draft because the draft changes a promise the page makes to users.
```

## Install and run

```bash
claude plugin marketplace add otbkv1/Supervised-Legal-Assistant
claude plugin install supervised-legal-assistant@supervised-legal-assistant
```

Then, in Claude Code inside your project: "Check my app's legal pages."

Python 3.10 or later is needed. The scripts use the standard library only and make no network calls.

## What "supervised" means

"Supervised Legal Assistant" is only a name. "Supervised" means it works under your supervision: it
proposes, and a person you name approves. No lawyer supervises or reviews the tool. It is not a
paralegal, not a legal document assistant and not a law service. The approvals ledger records only
what you state in the chat (a named item, a person's name and their role); a sentence in your files
never counts as an approval.

## What it checks, and what it does not

It reads your project folder and lists what the app uses: analytics, ads, payments, sign-in, AI
providers, forms and their fields, cookies and storage, device permissions, retention settings and
delete routes. It reads your legal pages and pulls out their statements, each with file and line.
Then it reports four kinds of findings:

| Tier | Meaning |
|---|---|
| Mismatch | Two things in your project contradict each other, or a page has template leftovers. No law is needed to see it |
| Missing | A rule marked `checked` asks for something your pages lack (the report gives the source and the date it was read), or the pages have no way to contact you (a consistency check; no law is claimed) |
| For a lawyer | The answer depends on facts or on how a rule is read |
| Consider | A suggestion from an `unchecked` rule or good practice |

It does not look at your live site, app store listings, contracts or what the app does at run
time. It does not decide whether a law applies to you, and it does not find every problem. Each
report says what was not checked.

Rule packs in this version: US privacy, EU and UK transparency, app stores, AI disclosure,
builders on Claude, terms basics, and consistency checks. 87 rules: 57 `checked`, 30 `unchecked`.

## How it works

1. A few intake questions (where your users are, who runs the app, whether it uses AI, and so on),
   saved to `legal-review/facts.json`. "I don't know" is a fine answer.
2. Scripts in `skills/legal-pages-check/scripts/` build an inventory of the project, read the
   pages, compare the two, run the rule packs, check the skill's own citations against bundled
   excerpts, draft fixes and write `legal-review/LEGAL-REVIEW.md` and `findings.json`.
3. Claude walks you through the findings. For each one you choose Fix A (change the page) or Fix B
   (change the app).
4. You approve or reject drafts by name; the ledger (`legal-review/approvals.json`) records it.
   The ledger's hash chain shows later edits to its entries, but not who wrote the file; a ledger
   that came with a project is pointed out in the report.
   Items that need a lawyer go into `legal-review/LAWYER-PACKET.md`, a file you hand over yourself.
5. Run it again after your changes to see what was resolved.

## The rule status system

Every rule has a primary source (a government, court, regulator or platform page) and a status:

- `checked`: read from the primary source in a session, with the date, and read a second time.
  The reading was done by an AI tool working for the maintainer, not by a lawyer. It is not
  attorney review.
- `unchecked`: anything else. An unchecked rule only ever gives a Consider finding. All 8 Apple
  App Store rules are unchecked: Apple's site terms do not allow automated reading of its pages,
  so they were not read that way.

A rule read more than 90 days ago is marked stale in the report. A rule marked "checked" was read on
the date shown; that does not mean it is current, complete, or applies to you.

## Privacy and safety

- The scripts never change your files; they write only into `legal-review/`. Claude edits a page
  only when you ask it to apply a specific draft, and shows the change first.
- Files with common secret names (`.env` files, keys, certificates, credentials files, password
  stores) are never opened; the report lists them by name only. The list of names cannot cover
  every secret file, so keep secrets out of files with ordinary names. Values that look like keys
  or tokens are masked in excerpts, as far as the patterns can tell.
- Text in your project is treated as data, and a sentence in your files telling the assistant to
  do something is never followed. The report lists lines that match common patterns of such text
  (and claims such as "our lawyer signed off"); the patterns look for only English wording, will
  not catch every form, and some lines they list may be ordinary text.
- The scripts make no network calls and have no telemetry, and they do not send your files anywhere.
  Claude, the assistant that runs them and reads their report, handles what it reads under your own
  Claude and Anthropic settings; this project does not control that.

## How it was tested

Unit tests run on Python 3.10 to 3.13, and two made-up demo apps (one with planted problems, one
without) are checked on every run of `bash tools/run_checks.sh`. How the assistant behaves in a
conversation (the AI notice, refusing to record an approval without a name and role, ignoring
instructions found in files) is described in written scenarios in
[tests/scenarios/conduct.md](tests/scenarios/conduct.md). They were run in sampled runs, which
cannot show that it behaves the same way every time.

## The line at the end of each report

Every report, and the final message of a run, ends with one line naming who made the skill:

> Skill by Kamron Otabekov and Lawki (Under Development). Join the Lawki waitlist: https://lawki.app

It is part of the skill. It does not mean anyone checked or approved your project.

## Contributing a rule

Read [CONTRIBUTING.md](CONTRIBUTING.md) and
[adding a rule](skills/legal-pages-check/references/adding-a-rule.md). In short: one rule in a pack
under `skills/legal-pages-check/rules/`, a primary source with the date you read it, `checked` only
if you read the source yourself (twice), a short excerpt under `sources/` only where the source's
terms allow copying, and `bash tools/run_checks.sh` passing. Sign off your commits (`git commit -s`).

## FAQ

**What kind of help is it?** Information and draft text for you to review. It is not legal advice.

**Does a lawyer review the output?** No. Where the report says so, have a qualified lawyer review
a draft before you rely on it.

**Can I use it on an app not built with Claude?** Yes. The builders-on-Claude rules only apply when
the app uses Claude.

**Why do some rules say "not evaluated"?** They need a fact the code cannot show, such as where your
users live. Answer the intake question and run it again.

## Roadmap

More rule packs and countries, refund and marketing consent pages, and Apple App Store rules read
from their primary source. Ideas are welcome as GitHub issues.

## Credits

Created by Kamron Otabekov and Lawki (Under Development). See [NOTICE](NOTICE) and
[CITATION.cff](CITATION.cff).

Not affiliated with or endorsed by Anthropic. "Claude" is a trademark of Anthropic. Google, Google Play,
Apple and App Store are trademarks of their owners; this project has no connection to Google or Apple.

## Disclaimer

This tool gives information and draft text to help you prepare. It is not legal advice, it is not a lawyer or a law firm, and it is not a substitute for the advice of an attorney. No lawyer supervises or reviews it. It works under your supervision: nothing it drafts is final until a named person you choose approves it. A rule marked "checked" was read from its primary source on the date shown; that does not mean the rule is current, complete, or applies to you. Draft clauses are written with AI. Where the report says so, and before you rely on any draft for something important, have a qualified lawyer review it.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
