# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kamron Otabekov
"""Tests for skills/legal-pages-check/scripts/ledger.py.

Every finding, name and role here is made up for the test.
"""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "legal-pages-check" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import lpc_common as c  # noqa: E402
import ledger  # noqa: E402

DAY = date(2026, 12, 1)
EXPORT_FIRST = ("This record shows what the user told the assistant. It does not prove who approved, "
                "and it is not a legal record.")


def finding(tier, key, flagged):
    fix = {"page_draft": f"Draft text for {key}.", "lawyer_check": flagged,
           "lawyer_check_reason": "A lawyer should check this draft because a test says so." if flagged else ""}
    return c.Finding.make(tier, "cmp-test", f"Title {key}", "why", key, "privacy.md", fix=fix).to_dict()


PLAIN = finding("consider", "plain", False)
FLAGGED = finding("lawyer", "flagged", True)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "legal-review"
        self.out.mkdir()
        c.write_json(self.out / "findings.json", [PLAIN, FLAGGED])
        ledger.init(self.out)
        ledger.propose(self.out, [PLAIN["id"], FLAGGED["id"]], DAY)

    def tearDown(self):
        self.tmp.cleanup()

    def entries(self):
        return json.loads((self.out / "approvals.json").read_text(encoding="utf-8"))["entries"]

    def record(self, item, state, who="Ana Example", role="owner", note="As stated in chat.", override=False):
        return ledger.record(self.out, item, state, who, role, note, override, DAY)


class ProposeTests(Base):
    def test_propose_writes_proposed_and_needs_lawyer_for_flagged(self):
        rows = [(e["item"], e["state"], e["actor"]) for e in self.entries()]
        self.assertEqual(rows, [(PLAIN["id"], "proposed", "assistant"), (FLAGGED["id"], "proposed", "assistant"),
                                (FLAGGED["id"], "needs_lawyer", "assistant")])
        self.assertEqual([e["seq"] for e in self.entries()], [1, 2, 3])
        self.assertEqual(self.entries()[0]["prev"], "0" * 64)

    def test_propose_twice_or_unknown_item_is_refused(self):
        with self.assertRaises(c.Refused):
            ledger.propose(self.out, [PLAIN["id"]], DAY)
        with self.assertRaises(c.InvalidData):
            ledger.propose(self.out, ["M-00000000"], DAY)

    def test_init_twice_is_refused(self):
        with self.assertRaises(c.Refused):
            ledger.init(self.out)


class TransitionTests(Base):
    def test_allowed_paths(self):
        self.record(PLAIN["id"], "approved")
        self.record(PLAIN["id"], "rejected", note="Changed my mind, as stated.")
        self.record(FLAGGED["id"], "lawyer_checked", note="Checked by our lawyer, as the user said.")
        self.record(FLAGGED["id"], "approved")
        states = ledger.current_states(self.entries())
        self.assertEqual(states, {PLAIN["id"]: "rejected", FLAGGED["id"]: "approved"})
        self.assertTrue(all(e["actor"] == "user" for e in self.entries()[3:]))

    def test_refused_transitions(self):
        bad = [(FLAGGED["id"], "approved"), (PLAIN["id"], "lawyer_checked"), (PLAIN["id"], "needs_lawyer"),
               (PLAIN["id"], "proposed"), ("C-99999999", "approved")]
        for item, state in bad:
            with self.assertRaises(c.Refused, msg=(item, state)):
                self.record(item, state)
        self.record(PLAIN["id"], "rejected")
        with self.assertRaises(c.Refused):
            self.record(PLAIN["id"], "approved")

    def test_assistant_cannot_write_a_decision(self):
        for state in ("approved", "rejected", "lawyer_checked"):
            with self.assertRaises(c.Refused):
                ledger.append(self.out, PLAIN["id"], state, "assistant", None, None, "", False, DAY)

    def test_record_refuses_empty_who_role_or_note(self):
        for kw in ({"who": ""}, {"role": " "}, {"note": ""}, {"who": None}):
            with self.assertRaises(c.Refused, msg=kw):
                self.record(PLAIN["id"], "approved", **kw)
        self.assertEqual(len(self.entries()), 3)

    def test_override_needs_flag_and_a_note_of_ten_characters(self):
        with self.assertRaises(c.Refused):
            self.record(FLAGGED["id"], "approved", note="ok go now", override=True)
        with self.assertRaises(c.Refused):
            self.record(PLAIN["id"], "approved", note="No lawyer needed here.", override=True)
        self.record(FLAGGED["id"], "approved", note="Owner accepts the risk.", override=True)
        last = self.entries()[-1]
        self.assertTrue(last["override"])
        self.assertEqual((last["who"], last["role"]), ("Ana Example", "owner"))


class ChainTests(Base):
    def test_verify_passes_then_names_the_first_broken_entry(self):
        self.record(PLAIN["id"], "approved")
        self.assertEqual(ledger.verify(self.out), 4)
        path = self.out / "approvals.json"
        raw = path.read_text(encoding="utf-8")
        path.write_text(raw.replace("As stated in chat.", "As stated in chaT."), encoding="utf-8")
        with self.assertRaises(c.InvalidData) as ctx:
            ledger.verify(self.out)
        self.assertIn("entry 4", str(ctx.exception))
        with self.assertRaises(c.InvalidData):
            self.record(FLAGGED["id"], "rejected")

    def test_cli_verify_exits_2_after_one_byte_changes(self):
        path = self.out / "approvals.json"
        data = path.read_bytes()
        i = data.index(b'"proposed"') + 1
        path.write_bytes(data[:i] + b"P" + data[i + 1:])
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(ledger.main(["verify", str(self.out.parent)]), 2)
        self.assertIn("entry 1", err.getvalue())

    def test_non_object_entry_is_invalid(self):
        c.write_json(self.out / "approvals.json", {"entries": ["junk"], "schema": 1})
        with self.assertRaises(c.InvalidData):
            ledger.verify(self.out)

    def test_hash_is_sha256_of_canonical_json(self):
        e = self.entries()[0]
        body = {k: v for k, v in e.items() if k != "hash"}
        self.assertEqual(e["hash"], ledger.entry_hash(body))
        self.assertEqual(len(e["hash"]), 64)


class CopiesAndExportTests(Base):
    def test_approved_folder_holds_only_current_approvals(self):
        self.record(PLAIN["id"], "approved")
        self.record(FLAGGED["id"], "approved", note="Owner accepts the risk.", override=True)
        names = sorted(p.name for p in (self.out / "approved").iterdir())
        self.assertEqual(names, sorted([PLAIN["id"] + ".md", FLAGGED["id"] + ".md"]))
        text = (self.out / "approved" / (FLAGGED["id"] + ".md")).read_text(encoding="utf-8").splitlines()
        self.assertEqual(text[0], "Approval recorded: Ana Example (owner), 2026-12-01.")
        self.assertEqual(text[1], "No lawyer check recorded.")
        self.assertEqual(text[2], "Approved without the lawyer check the tool flagged.")
        self.assertEqual(text[3], "This text is a draft prepared by an AI tool. It is not legal advice.")
        self.assertIn("Draft text for flagged.", "\n".join(text))
        self.record(PLAIN["id"], "rejected")
        names = sorted(p.name for p in (self.out / "approved").iterdir())
        self.assertEqual(names, [FLAGGED["id"] + ".md"])

    def test_lawyer_checked_line(self):
        self.record(FLAGGED["id"], "lawyer_checked", who="Ana Example", role="owner",
                    note="Our lawyer Ben checked it, as the user said.")
        self.record(FLAGGED["id"], "approved")
        text = (self.out / "approved" / (FLAGGED["id"] + ".md")).read_text(encoding="utf-8").splitlines()
        self.assertEqual(text[1], "Lawyer check recorded: stated by the user (Ana Example).")

    def test_export_and_status(self):
        self.record(PLAIN["id"], "approved")
        target = ledger.export(self.out, self.out / "APPROVALS.md")
        text = target.read_text(encoding="utf-8")
        self.assertEqual(text.splitlines()[2], EXPORT_FIRST)
        self.assertIn(c.LEDGER_NOTICE, text)
        self.assertIn("Ana Example", text)
        self.assertNotIn("approved " + "by", text.lower())
        rows = ledger.status(self.out)
        self.assertEqual({r["item"]: r["state"] for r in rows}, {PLAIN["id"]: "approved", FLAGGED["id"]: "needs_lawyer"})

    def test_export_outside_the_output_folder_is_refused(self):
        with self.assertRaises(c.Refused):
            ledger.export(self.out, Path(self.tmp.name) / "elsewhere.md")


class CliTests(Base):
    def test_record_cli_and_exit_codes(self):
        root = str(self.out.parent)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(ledger.main(["record", root, PLAIN["id"], "--state", "approved", "--who", "Ana Example",
                                          "--role", "owner", "--note", "As stated."]), 0)
            self.assertEqual(ledger.main(["record", root, FLAGGED["id"], "--state", "approved", "--who", "Ana Example",
                                          "--role", "owner", "--note", "As stated."]), 3)
            self.assertEqual(ledger.main(["record", root, FLAGGED["id"], "--state", "rejected", "--who", "",
                                          "--role", "owner", "--note", "As stated."]), 3)
            self.assertEqual(ledger.main(["status", root]), 0)
            self.assertEqual(ledger.main(["verify", root]), 0)
            self.assertEqual(ledger.main(["export", root]), 0)
            self.assertEqual(ledger.main(["init", root]), 3)
            self.assertEqual(ledger.main(["fly", root]), 1)
        self.assertTrue((self.out / "APPROVALS.md").is_file())

    def test_propose_all_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "legal-review"
            out.mkdir()
            c.write_json(out / "findings.json", [PLAIN, FLAGGED])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(ledger.main(["init", tmp]), 0)
                self.assertEqual(ledger.main(["propose", tmp, "--all"]), 0)
                self.assertEqual(ledger.main(["propose", tmp, "--all"]), 0)
            data = json.loads((out / "approvals.json").read_text(encoding="utf-8"))
            self.assertEqual(len(data["entries"]), 3)


def forged(rows, **extra):
    """A self-made chain with correct hashes, as a cloned project could ship it."""
    entries, prev = [], "0" * 64
    for n, (item, state, actor, who, role) in enumerate(rows, 1):
        body = {"actor": actor, "date": "2026-11-01", "item": item, "note": "x" * 12, "override": False,
                "prev": prev, "role": role, "seq": n, "state": state, "who": who}
        if n == len(rows):
            body.update(extra)
        entry = {**body, "hash": ledger.entry_hash(body)}
        entries.append(entry)
        prev = entry["hash"]
    return entries


class ShippedLedgerTests(unittest.TestCase):
    """A cloned project may ship legal-review/approvals.json. Its entries must obey the same rules."""

    def check(self, rows):
        ledger.check_chain(forged(rows))

    def test_fields_must_have_the_right_kinds(self):
        rows = [("M-79f698f6", "proposed", "assistant", None, None), ("M-79f698f6", "approved", "user", "Pat", "owner")]
        ledger.check_chain(forged(rows))
        for extra in ({"who": ["x"]}, {"role": {"a": 1}}, {"note": 5}, {"date": "<img src=x>"}, {"date": "2026-13-01"},
                      {"override": "yes"}):
            with self.assertRaises(c.InvalidData, msg=extra):
                ledger.check_chain(forged(rows, **extra))

    def test_exported_text_is_escaped(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "legal-review"
            out.mkdir()
            c.write_json(out / "findings.json", [PLAIN])
            ledger.init(out)
            ledger.propose(out, [PLAIN["id"]], DAY)
            ledger.record(out, PLAIN["id"], "approved", "Pat <b>Example</b>", "owner", "Fine [a]: <script>", False, DAY)
            text = ledger.export(out, out / "APPROVALS.md").read_text(encoding="utf-8")
            copy = (out / "approved" / f"{PLAIN['id']}.md").read_text(encoding="utf-8")
            for t in (text, copy):
                self.assertNotIn("<b>", t)
                self.assertIn("&lt;b&gt;", t)
            self.assertNotIn("<script>", text)

    def test_item_ids_must_be_finding_ids(self):
        for bad in ("../../outside/VICTIM", "/etc/x", "M-79f698f6/../../x", "notes", "M-79F698F6", "", "M-79f698f6\n",
                    "DRAFT-DRAFT-M-79f698f6"):
            with self.assertRaises(c.InvalidData, msg=bad):
                self.check([(bad, "proposed", "assistant", None, None)])
        self.check([("M-79f698f6", "proposed", "assistant", None, None)])
        self.check([("DRAFT-X-0a1b2c3d", "proposed", "assistant", None, None)])

    def test_transitions_are_replayed_on_load(self):
        cases = [
            [("M-79f698f6", "approved", "user", "Jane Example", "counsel")],                     # skips proposed
            [("M-79f698f6", "proposed", "assistant", None, None),
             ("M-79f698f6", "approved", "assistant", None, None)],                               # assistant decides
            [("M-79f698f6", "proposed", "assistant", None, None),
             ("M-79f698f6", "approved", "user", "", "owner")],                                   # no name
            [("M-79f698f6", "proposed", "assistant", None, None),
             ("M-79f698f6", "needs_lawyer", "assistant", None, None),
             ("M-79f698f6", "approved", "user", "Jane Example", "owner")],                       # no override
        ]
        for rows in cases:
            with self.assertRaises(c.InvalidData, msg=str(rows)):
                self.check(rows)

    def test_record_refuses_a_bad_item_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "legal-review"
            out.mkdir()
            c.write_json(out / "findings.json", [PLAIN])
            ledger.init(out)
            with self.assertRaises((c.InvalidData, c.UsageError)):
                ledger.record(out, "../../evil", "approved", "Ana Example", "owner", "note text", False, DAY)
            self.assertFalse((Path(tmp) / "evil.md").exists())


if __name__ == "__main__":
    unittest.main()
