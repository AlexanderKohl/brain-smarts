"""Behavioural tests for cards.py, development cards (slice S1: T1-T17 and T35 of the card).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_cards.py"

Until delegation.py registers the card commands, these tests build their own parser from
cards.add_parsers. All data is invented.
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
SKILL = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

import cards  # noqa: E402

NOW = "2026-09-15T08:00:00+10:00"
LATER = "2026-09-15T09:00:00+10:00"
CARD_REF = "/temp/delegation/cards/CARD-20260915-080000-fixture.md"
REVIEW_REF = "/temp/delegation/runs/RUN-B/W01.result.md"

CARD_FIELDS = {
    "id": "CARD-20260915-080000-fixture", "title": "Fixture card", "type": "development_card",
    "schema_version": "0.2", "contract": "/CONTRACT.md", "status": "draft", "run": "RUN-A", "parent": None,
    "design_model": "claude-fable-5-1", "check_level": "ordinary", "risk_areas": [], "examples_first": "false",
    "checked_at": None, "checked_hash": None, "paper_at": None, "paper_model": None, "paper_verdict": None,
    "paper_result": None, "paper_hash": None, "created": NOW, "updated": NOW, "owner": "brain-owner",
}

EXAMPLES = """### E1 (happy, write)
Given an empty widget store
When `widget add --name alpha` runs
Then /temp/widgets/alpha.md exists

### E2 (unhappy, write)
Given alpha exists
When `widget add --name alpha` runs again
Then exit 1 with `error: widget alpha already exists`

### E3 (unhappy, read)
Given no widget beta
When `widget show --name beta`
Then exit 1 with `error: widget beta does not exist`"""

TESTS = """| Test | Proves | Fails without |
|---|---|---|
| T1 `test_add_writes_widget` | E1 | `cmd_add` |
| T2 `test_second_add_is_refused` | E2 | the exists branch |
| T3 `test_missing_widget_is_reported` | E3 | the missing branch |"""

SLICES = """One slice: the work is sequential.

### S1 Widget commands

```slice
objective: Write /tools/widget.py with the add and show commands.
writes: /tools/widget.py
tests: /tools/test_widget.py
test_command: python -m unittest tools/test_widget.py
waits: none
provides: none
uses: none
rung: bounded-judgement
```"""

SECTIONS = {
    "Intent": "Widgets for the invented example tool; nothing else changes.",
    "Surface": "- changes `/tools/widget.py` lines 1-40, the `add` and `show` commands.",
    "Contract": "`widget add --name N` writes `/temp/widgets/N.md`; `widget show --name N` prints it.",
    "Examples": EXAMPLES,
    "Unhappy paths": "| read | missing | exit 1 |\n| write | exists | exit 1 |",
    "Sequences and state": "A second add of the same name is refused; nothing is overwritten.",
    "Screen states": "no screen: a command-line tool.",
    "Tests": TESTS,
    "Out of scope": "Deleting widgets.",
    "Slices": SLICES,
    "Risk": "No risk areas; examples-first no; ordinary.",
    "Open questions": "none: nothing is undecided.",
    "Housekeeping": "Version note in the tool's README.",
}


def card_text(fields: dict | None = None, sections: dict | None = None, newline: str = "\n") -> str:
    meta = {**CARD_FIELDS, **(fields or {})}
    parts = {**SECTIONS, **(sections or {})}
    body = "\n# Fixture card\n\n" + "".join(f"## {name}\n\n{text}\n\n" for name, text in parts.items()
                                           if text is not None)
    return (cards.render_front_matter(meta) + body).replace("\n", newline)


def body_bytes(path: Path) -> bytes:
    """The bytes after the front matter."""
    raw = path.read_bytes().decode("utf-8")
    return raw[cards.FRONT_MATTER_RE.match(raw).end():].encode("utf-8")


def cli(*argv: str) -> tuple[int, str]:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root")
    parser.add_argument("--now")
    cards.add_parsers(parser.add_subparsers(dest="command", required=True))
    out = io.StringIO()
    with redirect_stdout(out):
        try:
            args = parser.parse_args(list(argv))
            code = args.func(args)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
            if not isinstance(exc.code, int):
                out.write(str(exc.code))
    return code, out.getvalue()


class CardsTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="brain-cards-"))
        (self.root / "CONTRACT.md").write_text("---\nid: x\n---\n# contract\n", encoding="utf-8")
        (self.root / "RULES.md").write_text("---\nid: r\n---\n# rules\n", encoding="utf-8")
        templates = self.root / "shared" / "skills" / "delegate-work" / "templates"
        templates.mkdir(parents=True)
        for name in ("run.template.md", "packet.template.md", "result.template.md", "card.template.md",
                     "definition-of-done.md"):
            shutil.copy(SKILL / "templates" / name, templates / name)
        run = self.root / "temp" / "delegation" / "runs" / "RUN-A"
        run.mkdir(parents=True)
        (run / "RUN.md").write_text("---\nid: RUN-A\ntype: delegation_run\nparent: TASK-0001\n---\n# Run\n",
                                    encoding="utf-8")
        review = self.root / REVIEW_REF.lstrip("/")
        review.parent.mkdir(parents=True)
        review.write_text("---\nid: review\n---\n# Review\n", encoding="utf-8")
        self.common = ["--root", str(self.root), "--now", NOW]

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    # ------------------------------------------------------------ helpers

    def make_card(self, ref: str = CARD_REF, newline: str = "\n", raw: str | None = None, **edits) -> Path:
        """Write a complete valid card (invented paths); `fields=` and `sections=` edit it."""
        path = self.root / ref.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        text = raw if raw is not None else card_text(edits.get("fields"), edits.get("sections"), newline)
        path.write_bytes(text.encode("utf-8"))
        return path

    def meta(self, path: Path) -> dict:
        return cards.split_front_matter(path.read_bytes().decode("utf-8"))[0]

    def check_card(self, ref: str = CARD_REF, now: str = NOW) -> tuple[int, str]:
        return cli("--root", str(self.root), "--now", now, "check-card", "--card", ref)

    def paper_check(self, ref: str = CARD_REF, model: str = "opus", verdict: str = "pass",
                    now: str = NOW) -> tuple[int, str]:
        return cli("--root", str(self.root), "--now", now, "paper-check", "--card", ref, "--model", model,
                   "--verdict", verdict, "--result", REVIEW_REF)

    def edit_body(self, path: Path, old: str, new: str) -> None:
        path.write_bytes(path.read_bytes().replace(old.encode("utf-8"), new.encode("utf-8")))

    # ------------------------------------------------------------ new-card

    def test_new_card_writes_skeleton_from_template(self) -> None:  # T1, E1
        code, out = cli(*self.common, "new-card", "--title", "Cards", "--run", "RUN-A")
        self.assertEqual(code, 0, out)
        ref = "/temp/delegation/cards/CARD-20260915-080000-cards.md"
        self.assertEqual(out.strip(), ref)
        fields, body, _ = cards.load_card(self.root, ref)
        self.assertEqual(fields["type"], "development_card")
        self.assertEqual(fields["status"], "draft")
        self.assertEqual(fields["run"], "RUN-A")
        self.assertEqual(fields["parent"], "TASK-0001")
        self.assertEqual(fields["examples_first"], "false")
        self.assertEqual(fields["risk_areas"], [])
        self.assertEqual(fields["design_model"], "unknown")
        self.assertEqual(fields["id"], "CARD-20260915-080000-cards")
        self.assertEqual((fields["created"], fields["updated"]), (NOW, NOW))
        self.assertIn("# Cards", body)
        for name in cards.REQUIRED_CARD_SECTIONS:
            self.assertIn(f"\n## {name}\n", body)

    def test_second_new_card_at_the_same_path_is_refused_and_the_first_kept(self) -> None:  # T2, E2
        code, out = cli(*self.common, "new-card", "--title", "Cards", "--run", "RUN-A")
        self.assertEqual(code, 0, out)
        path = self.root / "temp/delegation/cards/CARD-20260915-080000-cards.md"
        path.write_bytes(path.read_bytes() + b"\nA design worker's edit.\n")
        before = path.read_bytes()
        code, out = cli(*self.common, "new-card", "--title", "Cards", "--run", "RUN-A")
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), "error: card /temp/delegation/cards/CARD-20260915-080000-cards.md already exists")
        self.assertEqual(path.read_bytes(), before)

    # ------------------------------------------------------------ check-card

    def test_complete_card_passes_records_hash_and_keeps_body_bytes(self) -> None:  # T3, E3
        path = self.make_card()
        before = body_bytes(path)
        code, out = self.check_card()
        self.assertEqual(code, 0, out)
        fields = self.meta(path)
        digest = cards.spec_hash(fields, before.decode("utf-8"))
        self.assertEqual(out.strip(), f"waves: 1: S1 | widest: 1\nPASS: card CARD-20260915-080000-fixture complete "
                                      f"(hash {digest})")
        self.assertEqual(fields["checked_hash"], digest)
        self.assertEqual(fields["checked_at"], NOW)
        self.assertEqual(fields["status"], "checked")
        self.assertEqual(body_bytes(path), before)

    def test_missing_card_is_an_error_not_a_traceback(self) -> None:  # T4, E4
        code, out = self.check_card("/temp/delegation/cards/missing.md")
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), "error: card /temp/delegation/cards/missing.md does not exist")

    def test_unreadable_card_reports_the_reason(self) -> None:  # T5, E5
        (self.root / "temp/delegation/cards/folder.md").mkdir(parents=True)
        code, out = self.check_card("/temp/delegation/cards/folder.md")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("error: card /temp/delegation/cards/folder.md cannot be read: "), out)
        self.make_card()
        bad = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
        with mock.patch.object(Path, "read_bytes", side_effect=bad):
            code, out = self.check_card()
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), f"error: card {CARD_REF} cannot be read: {bad}")
        self.assertIn("invalid start byte", out)

    def test_card_outside_the_root_is_refused(self) -> None:  # T6, E6
        elsewhere = Path(tempfile.mkdtemp(prefix="brain-elsewhere-"))
        self.addCleanup(shutil.rmtree, elsewhere, True)
        outside = elsewhere / "CARD-x.md"
        outside.write_text(card_text(), encoding="utf-8")
        ref = outside.as_posix()
        code, out = self.check_card(ref)
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), f"error: card {ref} lies outside the repository root; copy it under "
                                      "/temp/delegation/cards/ first")

    def test_template_only_and_bare_none_sections_fail(self) -> None:  # T7, E7
        template_tests = cards.card_sections(cards._card_template_body(self.root))["Tests"]
        path = self.make_card(sections={"Tests": template_tests, "Open questions": "none"})
        code, out = self.check_card()
        self.assertEqual(code, 1)
        for name in ("Tests", "Open questions"):
            self.assertIn(f"ERROR section '## {name}' is empty, holds only the template's text, or says none "
                          "without a reason", out)
        self.assertIn("FAIL: ", out)
        self.assertIsNone(self.meta(path)["checked_hash"])

    def test_risk_areas_force_examples_first_and_values_round_trip_as_strings(self) -> None:  # T8, E8, C5
        path = self.make_card(fields={"risk_areas": ["stored-data"], "examples_first": "false"})
        code, out = self.check_card()
        self.assertEqual(code, 1)
        self.assertIn("ERROR risk areas named but examples_first is not true", out)
        cards.rewrite_front_matter(path, LATER, status="draft")
        fields, _, _ = cards.load_card(self.root, CARD_REF)
        self.assertEqual(fields["examples_first"], "false")
        self.assertEqual(fields["risk_areas"], ["stored-data"])
        self.assertEqual(fields["updated"], LATER)
        self.make_card(fields={"risk_areas": ["stored-data"], "examples_first": "true"})
        code, out = self.check_card()
        self.assertEqual(code, 0, out)

    def risk_card(self, line: str) -> Path:
        """A complete examples-first card whose risk_areas front matter is written as `line`."""
        text = card_text(fields={"examples_first": "true"})
        self.assertIn("risk_areas: []\n", text)
        return self.make_card(raw=text.replace("risk_areas: []\n", line + "\n"))

    def test_one_line_risk_areas_are_read_as_the_block_list(self) -> None:
        for line, areas in (("risk_areas: [stored-data, money]", ["stored-data", "money"]),
                            ("risk_areas: [money]", ["money"]),
                            ("risk_areas: []", []),
                            ("risk_areas: [ ]", []),
                            ("risk_areas:[stored-data,money]", ["stored-data", "money"]),
                            ("""risk_areas: [ "stored-data" , 'money' ]""", ["stored-data", "money"]),
                            ("risk_areas:\n  - stored-data\n  - money", ["stored-data", "money"])):
            with self.subTest(line=line):
                path = self.risk_card(line)
                self.assertEqual(self.meta(path)["risk_areas"], areas)
                code, out = self.check_card()
                self.assertEqual(code, 0, out)

    def test_unknown_area_in_the_one_line_form_is_refused(self) -> None:
        self.risk_card("risk_areas: [money, weather]")
        code, out = self.check_card()
        self.assertEqual(code, 1)
        self.assertIn("ERROR risk_areas holds weather, not one of credentials, logins-permissions, money, "
                      "personal-data, stored-data", out)
        self.assertIn("FAIL: 1 error(s)", out)

    def test_quoted_risk_areas_value_stays_one_text_area(self) -> None:
        self.risk_card('risk_areas: "[money]"')
        code, out = self.check_card()
        self.assertEqual(code, 1)
        self.assertIn("ERROR risk_areas holds [money], not one of ", out)

    def test_card_hash_is_the_same_for_both_list_forms(self) -> None:
        hashes = []
        for line in ("risk_areas: [stored-data, money]", "risk_areas:\n  - stored-data\n  - money"):
            path = self.risk_card(line)
            hashes.append(cards.spec_hash(*cards.split_front_matter(path.read_bytes().decode("utf-8"))))
        self.assertEqual(hashes[0], hashes[1])

    def test_each_input_kind_needs_an_unhappy_example(self) -> None:  # T9, E9
        examples = ("### E1 (happy, write)\nGiven a\nWhen b\nThen c\n\n"
                    "### E2 (happy, read)\nGiven a\nWhen b\nThen c")
        tests = "| Test | Proves | Fails without |\n|---|---|---|\n| T1 | E1 | x |\n| T2 | E2 | y |"
        self.make_card(sections={"Examples": examples, "Tests": tests})
        code, out = self.check_card()
        self.assertEqual(code, 1)
        self.assertIn("ERROR input kind write has examples but no unhappy one", out)
        self.assertIn("ERROR input kind read has examples but no unhappy one", out)
        self.assertIn("FAIL: 2 error(s)", out)

    def test_tests_must_prove_existing_examples_and_cover_all(self) -> None:  # T10, E10
        tests = "| Test | Proves | Fails without |\n|---|---|---|\n| T1 | E1, E2 | x |\n| T2 | E9 | y |"
        self.make_card(sections={"Tests": tests})
        code, out = self.check_card()
        self.assertEqual(code, 1)
        self.assertIn("ERROR test T2 proves E9, which is not an example", out)
        self.assertIn("ERROR example E3 is proved by no test", out)
        self.assertIn("FAIL: 2 error(s)", out)

    # ------------------------------------------------------------ paper-check

    def test_paper_check_records_fields_and_keeps_body_bytes(self) -> None:  # T11, E11
        path = self.make_card()
        self.assertEqual(self.check_card()[0], 0)
        before = body_bytes(path)
        checked = self.meta(path)["checked_hash"]
        code, out = self.paper_check(now=LATER)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip(), "PASS: card CARD-20260915-080000-fixture paper-checked by opus")
        fields = self.meta(path)
        self.assertEqual(fields["paper_at"], LATER)
        self.assertEqual(fields["paper_model"], "opus")
        self.assertEqual(fields["paper_verdict"], "pass")
        self.assertEqual(fields["paper_result"], REVIEW_REF)
        self.assertEqual(fields["paper_hash"], checked)
        self.assertEqual(fields["status"], "paper-checked")
        self.assertEqual(body_bytes(path), before)

    def test_front_matter_rewrite_preserves_odd_whitespace(self) -> None:  # T12, E3, E11, C1
        text = card_text(newline="\r\n")
        head, _, rest = text.partition("---\r\n\r\n# Fixture")
        odd = head + "---\r\n\r\n\r\n\r\n# Fixture" + rest.rstrip() + "  "
        path = self.make_card(raw=odd)
        before = body_bytes(path)
        self.assertTrue(before.startswith(b"\r\n\r\n\r\n# Fixture") and before.endswith(b"  "), before[:20])
        code, out = self.check_card()
        self.assertEqual(code, 0, out)
        self.assertEqual(body_bytes(path), before)
        code, out = self.paper_check()
        self.assertEqual(code, 0, out)
        self.assertEqual(body_bytes(path), before)
        self.assertEqual(self.meta(path)["status"], "paper-checked")

    def test_paper_check_refuses_the_design_model(self) -> None:  # T13, E12
        path = self.make_card()
        self.assertEqual(self.check_card()[0], 0)
        before = path.read_bytes()
        code, out = self.paper_check(model="claude-fable-5-1")
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), "error: the paper check needs a model other than the card's design_model "
                                      "claude-fable-5-1 (SMART-RULE-0016)")
        self.assertEqual(path.read_bytes(), before)

    def test_paper_check_refuses_a_card_changed_since_check(self) -> None:  # T14, E13
        path = self.make_card()
        self.assertEqual(self.check_card()[0], 0)
        checked = self.meta(path)["checked_hash"]
        self.edit_body(path, "Deleting widgets.", "Deleting and renaming widgets.")
        fields, body = cards.split_front_matter(path.read_bytes().decode("utf-8"))
        before = path.read_bytes()
        code, out = self.paper_check()
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), f"error: card CARD-20260915-080000-fixture changed since check-card (hash "
                                      f"{checked} vs {cards.spec_hash(fields, body)}): run check-card and "
                                      "paper-check again")
        self.assertEqual(path.read_bytes(), before)

    def test_check_card_after_an_edit_clears_the_paper_check_with_a_warning(self) -> None:  # T15, E14
        path = self.make_card()
        self.assertEqual(self.check_card()[0], 0)
        self.assertEqual(self.paper_check(now=LATER)[0], 0)
        old = self.meta(path)["checked_hash"]
        code, out = self.check_card(now=LATER)  # unchanged: the paper check stays
        self.assertEqual(code, 0, out)
        self.assertNotIn("WARN", out)
        self.assertEqual(self.meta(path)["status"], "paper-checked")
        self.edit_body(path, "Deleting widgets.", "Deleting and renaming widgets.")
        code, out = self.check_card(now="2026-09-15T10:00:00+10:00")
        self.assertEqual(code, 0, out)
        self.assertIn(f"WARN paper check cleared: the card changed since {LATER}", out)
        fields = self.meta(path)
        for name in cards.PAPER_FIELDS:
            self.assertIsNone(fields[name], name)
        self.assertEqual(fields["status"], "checked")
        self.assertNotEqual(fields["checked_hash"], old)

    # ------------------------------------------------------------ card-brief and refusals

    def test_card_brief_prints_sections_in_order_and_writes_nothing(self) -> None:  # T16, E31
        path = self.make_card()
        self.assertEqual(self.check_card()[0], 0)
        self.assertEqual(self.paper_check()[0], 0)
        before, mtime = path.read_bytes(), path.stat().st_mtime_ns
        digest = self.meta(path)["checked_hash"]
        for brief, names, closing in (
                ("paper", cards.PAPER_BRIEF, "You are a different model from the one that wrote the card "
                                             "(design_model: claude-fable-5-1)."),
                ("review", cards.REVIEW_BRIEF, "Review the diff against this list:")):
            code, out = cli(*self.common, "card-brief", "--card", CARD_REF, "--for", brief)
            self.assertEqual(code, 0, out)
            self.assertTrue(out.startswith(f"# Fixture card (CARD-20260915-080000-fixture, hash {digest})"), out)
            positions = [out.index(f"## {name}\n\n{SECTIONS[name]}\n") for name in names]
            self.assertEqual(positions, sorted(positions))
            self.assertIn(closing, out)
            self.assertLess(positions[-1], out.index(closing))
        self.assertIn("- D1 The packet's test command was run exactly as written", out)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(path.stat().st_mtime_ns, mtime)

    def test_check_card_prints_waves_before_pass(self) -> None:  # T10 of the slices card, E1
        slices = "".join(f"### S{n} Part {n}\n\n```slice\nobjective: Build part {n}.\nwrites: /tools/part{n}.py\n"
                         f"tests: /tools/test_part{n}.py\ntest_command: t{n}\nwaits: {waits}\nprovides: {provides}\n"
                         f"uses: {uses}\nrung: bounded-judgement\n```\n\n"
                         for n, waits, provides, uses in ((1, "none", "C2", "none"), (2, "none", "none", "none"),
                                                          (3, "none", "none", "none"), (4, "S1 S3", "none", "C2")))
        path = self.make_card(sections={"Slices": slices, "Surface": "- changes /tools/part1.py"})
        before = body_bytes(path)
        code, out = self.check_card()
        self.assertEqual(code, 0, out)
        digest = cards.spec_hash(self.meta(path), before.decode("utf-8"))
        self.assertEqual(out.strip().splitlines(), ["waves: 1: S1 S2 S3 | 2: S4 | widest: 3",
                                                    f"PASS: card CARD-20260915-080000-fixture complete (hash {digest})"])
        self.assertEqual(self.meta(path)["checked_hash"], digest)
        self.make_card(sections={"Slices": slices.replace("waits: none", "waits: S4", 1)})  # a cycle: no waves line
        code, out = self.check_card()
        self.assertEqual(code, 1)
        self.assertIn("ERROR slices wait in a cycle: S1 -> S4 -> S1", out)
        self.assertNotIn("waves:", out)

    def test_check_card_fails_prose_slices_with_k16(self) -> None:  # T11 of the slices card, E2
        path = self.make_card(sections={"Slices": "One slice: /tools/widget.py and its tests.",  # a card from before
                                        "Surface": "`/tools/widget.py` lines 1-40, the `add` and `show` commands."})
        before = path.read_bytes()
        code, out = self.check_card()
        self.assertEqual(code, 1)
        self.assertEqual(out.strip().splitlines(), [
            "ERROR Slices has no slice: write each as a heading '### S<n> <title>' followed by a ```slice block with "
            "objective, writes, tests, test_command, waits, provides, uses, rung (see "
            "/shared/skills/delegate-work/references/slices.md)", "FAIL: 1 error(s)"])
        self.assertEqual(path.read_bytes(), before)

    def test_paper_brief_includes_slices(self) -> None:  # T34 of the slices card, E31
        self.make_card()
        code, out = cli(*self.common, "card-brief", "--card", CARD_REF, "--for", "paper")
        self.assertEqual(code, 0, out)
        self.assertLess(out.index("\n## Tests\n"), out.index(f"\n## Slices\n\n{SLICES}\n"))
        self.assertLess(out.index("\n## Slices\n"), out.index("\n## Risk\n"))
        self.assertIn("### S1 Widget commands", out)
        self.assertEqual(cards.PAPER_BRIEF[cards.PAPER_BRIEF.index("Tests") + 1:cards.PAPER_BRIEF.index("Risk")],
                         ["Slices"])
        self.assertEqual(cards.REVIEW_BRIEF, ["Contract", "Examples", "Unhappy paths", "Tests", "Slices"])

    def test_wrong_type_is_refused_by_every_command(self) -> None:  # T17, E32
        path = self.make_card(fields={"type": "delegation_packet"})
        message = f"error: card {CARD_REF} is not a development_card (type delegation_packet)"
        for argv in (("check-card", "--card", CARD_REF),
                     ("card-brief", "--card", CARD_REF, "--for", "paper"),
                     ("paper-check", "--card", CARD_REF, "--model", "opus", "--verdict", "pass",
                      "--result", REVIEW_REF)):
            code, out = cli(*self.common, *argv)
            self.assertEqual((code, out.strip()), (1, message), argv)
        args = argparse.Namespace(check_level="ordinary", card=CARD_REF, card_role=None, no_card=None,
                                  tests_first=None, context=None)
        with self.assertRaises(SystemExit) as caught:
            cards.prepare(self.root, self.root / "temp/delegation/runs/RUN-A", args, NOW)
        self.assertEqual(str(caught.exception.code), message)
        self.assertIn("type: delegation_packet", path.read_text(encoding="utf-8"))

    def test_a_failed_write_leaves_the_card_whole(self) -> None:  # T35, X8
        path = self.make_card()
        before = path.read_bytes()
        with mock.patch.object(os, "replace", side_effect=OSError("disk full")):
            code, out = self.check_card()
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), f"error: cannot write {CARD_REF}: disk full")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])


if __name__ == "__main__":
    unittest.main()
