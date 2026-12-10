"""Behavioural tests for development cards wired into delegation.py and results.py (slice S2: T18-T34).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_delegation*.py"

Every test drives the command line through delegation.main, as test_delegation.py does. All data is
invented.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
SKILL = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cards  # noqa: E402
import delegation  # noqa: E402
import packet_text  # noqa: E402
from test_cards import CARD_REF, REVIEW_REF, card_text  # noqa: E402
import test_delegation as today_tests  # noqa: E402  (a module, so its tests are not collected twice)
from test_delegation import roomy_machine, run_cli  # noqa: E402

NOW = "2026-09-15T08:00:00+10:00"
SECOND_REF = "/temp/delegation/cards/CARD-20260915-080000-second.md"
RUN = "RUN-TEST"
OLD_ITEM_8 = ("8. If you need an owner decision, stop, set `status: blocked` and put the question under "
              "Open questions. Do not guess.")
NEW_ITEM_8 = ("8. If the packet or its card leaves something undecided, write your result with status question "
              "(numbered questions, each with Proposed answer:) and wait to be resumed; a decision only the owner "
              "can take (a target, a tenant, a permission) is status blocked with the question. Never guess.")
R07 = ("error: check level ordinary needs a card: --card PATH that passed check-card and paper-check, or "
       "--no-card REASON (none and small need no card)")
QUESTIONS = "1. Does E7 apply to folders too?\nProposed answer: yes, a folder overlaps its files"

# Today's output (captured from delegation.py before slice S2, 2026-12-10) for a none and a small packet.

TODAY_KEYS = {
    'none': ['id', 'title', 'type', 'schema_version', 'contract', 'run', 'parent', 'context_mode', 'writes', 'write_paths', 'check_level', 'external', 'external_target', 'model', 'effort', 'model_reason', 'max_tool_calls', 'max_output_words', 'context_refs', 'facts_verified', 'created', 'updated'],
    'small': ['id', 'title', 'type', 'schema_version', 'contract', 'run', 'parent', 'context_mode', 'writes', 'write_paths', 'check_level', 'test_command', 'external', 'external_target', 'model', 'effort', 'model_reason', 'max_tool_calls', 'max_output_words', 'context_refs', 'facts_verified', 'created', 'updated'],
}

TODAY_RESULT_KEYS = {
    'none': ['id', 'title', 'type', 'schema_version', 'contract', 'run', 'packet', 'status', 'host', 'model', 'changed_paths', 'validation', 'artifacts', 'created', 'updated'],
    'small': ['id', 'title', 'type', 'schema_version', 'contract', 'run', 'packet', 'status', 'host', 'model', 'changed_paths', 'validation', 'artifacts', 'check_level', 'level_raise', 'created', 'updated'],
}

TODAY_NONE_BODY = (
    '# Read\n'
    '\n'
    'The script `/shared/skills/delegate-work/scripts/delegation.py new-packet` writes the front\n'
    'matter (`context_mode`, `writes`, `write_paths`, `external`, `external_target`, `model`, `effort`, `model_reason`,\n'
    '`max_tool_calls`, `max_output_words`, `context_refs`) and substitutes the placeholders below.\n'
    'Do not copy this file by hand.\n'
    '\n'
    '## Objective\n'
    '\n'
    'Check every SKILL.md.\n'
    '\n'
    '## Out of scope\n'
    '\n'
    '- Nothing beyond the objective above.\n'
    '\n'
    '## Context to read\n'
    '\n'
    'References, not copies. Read these and nothing else unless the objective requires it.\n'
    '\n'
    '- No files beyond the contract.\n'
    '\n'
    '## Facts verified at packet time\n'
    '\n'
    'Command output the conductor captured when writing this packet. Trust these over any number\n'
    'in the objective.\n'
    '\n'
    '- None recorded. Any count or identifier in the objective is unverified; treat it as a hint, not a fact.\n'
    '\n'
    '## Fork reason\n'
    '\n'
    'Not applicable: isolated context.\n'
    '\n'
    '## Check level\n'
    '\n'
    '`none`: this packet changes no code.\n'
    '\n'
    '## Acceptance\n'
    '\n'
    '- The objective is answered with evidence.\n'
    '\n'
    '## Worker instructions\n'
    '\n'
    '1. Bootstrap: read `/CONTRACT.md` section 1. This packet allows no durable writes, so the scoped bootstrap tier applies: read only the context files listed above.\n'
    '2. Do not modify any file in this repository outside the run folder (writes: none).\n'
    '3. Do not commit, stage or push. The conductor owns Git (`SMART-RULE-0014`).\n'
    '4. External systems and credentials: do not use any credential, vault entry, external API, email or browser session.\n'
    '5. Do not delegate further. Depth is one.\n'
    '6. Stay within about 15 tool calls and 800 words of result body.\n'
    '7. Write your report into `/temp/delegation/runs/RUN-TEST/W01.result.md` (the skeleton already exists): fill every section, set `status` to `completed`, `failed` or `blocked`, set `host` and `model` to what actually ran (write `unknown` rather than guessing), and list every changed path and artifact.\n'
    '8. If you need an owner decision, stop, set `status: blocked` and put the question under Open questions. Do not guess.\n'
    '9. Separate what you verified from what you assumed. Record what you ruled out and the evidence. Never include secrets, tokens or credentials.\n'
    '\n'
    'Result file: `/temp/delegation/runs/RUN-TEST/W01.result.md`\n'
)

TODAY_SMALL_BODY = (
    '# Audit skills\n'
    '\n'
    'The script `/shared/skills/delegate-work/scripts/delegation.py new-packet` writes the front\n'
    'matter (`context_mode`, `writes`, `write_paths`, `external`, `external_target`, `model`, `effort`, `model_reason`,\n'
    '`max_tool_calls`, `max_output_words`, `context_refs`) and substitutes the placeholders below.\n'
    'Do not copy this file by hand.\n'
    '\n'
    '## Objective\n'
    '\n'
    'Check every SKILL.md.\n'
    '\n'
    '## Out of scope\n'
    '\n'
    '- Nothing beyond the objective above.\n'
    '\n'
    '## Context to read\n'
    '\n'
    'References, not copies. Read these and nothing else unless the objective requires it.\n'
    '\n'
    '- No files beyond the contract.\n'
    '\n'
    '## Facts verified at packet time\n'
    '\n'
    'Command output the conductor captured when writing this packet. Trust these over any number\n'
    'in the objective.\n'
    '\n'
    '- None recorded. Any count or identifier in the objective is unverified; treat it as a hint, not a fact.\n'
    '\n'
    '## Fork reason\n'
    '\n'
    'Not applicable: isolated context.\n'
    '\n'
    '## Check level\n'
    '\n'
    "`small`: run only the project's affected-tests command (`SMART-RULE-0049`).\n"
    '\n'
    'Your test command, exactly as written:\n'
    '\n'
    '```text\n'
    'python -m unittest\n'
    '```\n'
    '\n'
    '## Acceptance\n'
    '\n'
    '- The objective is answered with evidence.\n'
    '\n'
    '## Worker instructions\n'
    '\n'
    '1. Bootstrap: read `/CONTRACT.md` section 1. This packet allows writes, so complete the full bootstrap before changing anything.\n'
    '2. Modify only these paths: `/RULES.md`. Nothing else outside the run folder.\n'
    '3. Do not commit, stage or push. The conductor owns Git (`SMART-RULE-0014`).\n'
    '4. External systems and credentials: do not use any credential, vault entry, external API, email or browser session.\n'
    '5. Do not delegate further. Depth is one.\n'
    '6. Stay within about 15 tool calls and 800 words of result body.\n'
    '7. Write your report into `/temp/delegation/runs/RUN-TEST/W02.result.md` (the skeleton already exists): fill every section, set `status` to `completed`, `failed` or `blocked`, set `host` and `model` to what actually ran (write `unknown` rather than guessing), and list every changed path and artifact.\n'
    '8. If you need an owner decision, stop, set `status: blocked` and put the question under Open questions. Do not guess.\n'
    '9. Separate what you verified from what you assumed. Record what you ruled out and the evidence. Never include secrets, tokens or credentials.\n'
    "10. Check level: `small` (`SMART-RULE-0024`). Test with the project's affected-tests command only (`SMART-RULE-0049`), never the full suite; the full suite is the conductor's. Run exactly `python -m unittest` (the Check level section); where it reports that the full suite is needed, report that and do not run it. Keep `check_level` in your result as it is. If your change turns out bigger than this level – more lines than it allows, or a new path for a secret, a permission or an outside write – finish it, check it at this level, and write the reason in `level_raise`; the conductor decides.\n"
    '\n'
    'Result file: `/temp/delegation/runs/RUN-TEST/W02.result.md`\n'
)

TODAY_RESULT_BODY = (
    '# Result: Read\n'
    '\n'
    'The script `/shared/skills/delegate-work/scripts/delegation.py new-packet` creates this\n'
    'skeleton beside the packet with `status: pending`. The worker fills every section and sets\n'
    '`status`, `host`, `model`, `changed_paths`, `validation` and `artifacts` in the front matter.\n'
    '`validate-result` rejects a result that is missing a section, reports changed paths a packet did\n'
    'not allow, names files that do not exist, or contains anything that looks like a secret.\n'
    '\n'
    '## Summary\n'
    '\n'
    'Three to six sentences the conductor can use without reading further.\n'
    '\n'
    '## Conclusion\n'
    '\n'
    'The recommendation or answer, with the acceptance criteria addressed one by one.\n'
    '\n'
    '## Verified\n'
    '\n'
    'Facts established by reading a file, running a command or observing a system, each with where\n'
    'it was seen.\n'
    '\n'
    '## Assumed or unverified\n'
    '\n'
    'Anything inferred, remembered or not checked. Say what would settle it.\n'
    '\n'
    '## Negative findings\n'
    '\n'
    'What was ruled out and the evidence that ruled it out.\n'
    '\n'
    '## Sources\n'
    '\n'
    'Files read, commands run, external systems consulted with retrieval time and scope\n'
    '(CONTRACT section 10.4).\n'
    '\n'
    '## Facts to route\n'
    '\n'
    'Durable facts the conductor should consider persisting, each with a proposed canonical home\n'
    '(`KNOWLEDGE.md`, `STATE.md`, `LOG.md` or a task) and whether it is verified.\n'
    '\n'
    '## Open questions\n'
    '\n'
    'Questions only the owner or the conductor can answer, with enough context to act on them. A\n'
    '`blocked` result must have at least one.\n'
    '\n'
    '## Suggested tasks\n'
    '\n'
    'Outstanding work that should outlive this run, phrased as an outcome with an owner and a next\n'
    'action. The conductor decides whether to create the `/memory/tasks/` record.\n'
)

TODAY_VALIDATE = 'PASS: 2 result(s) valid\n'

TODAY_CLOSE = '/temp/delegation/runs/RUN-TEST/RUN.md\n'

TODAY_SUMMARISE = (
    '# Run RUN-TEST: Trial\n'
    'status: open; host: None; parallel: None; parent: None\n'
    '\n'
    '| Packet | Title | Status | Host | Model | Changed paths | Artifacts |\n'
    '|---|---|---|---|---|---|---|\n'
    '| W01 | Read | completed | Test host | unknown | 0 | 0 |\n'
    '| W02 | Audit skills | completed | Test host | unknown | 1 | 0 |\n'
    '\n'
    '## Summary\n'
    '### W01\n'
    'Content for Summary.\n'
    '### W02\n'
    'Content for Summary.\n'
    '\n'
    '## Facts to route\n'
    '### W01\n'
    'Content for Facts to route.\n'
    '### W02\n'
    'Content for Facts to route.\n'
    '\n'
    '## Open questions\n'
    '### W01\n'
    'Content for Open questions.\n'
    '### W02\n'
    'Content for Open questions.\n'
    '\n'
    '## Suggested tasks\n'
    '### W01\n'
    'Content for Suggested tasks.\n'
    '### W02\n'
    'Content for Suggested tasks.\n'
)


class CardWiringTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="brain-delegation-cards-"))
        roomy_machine(self)
        (self.root / "CONTRACT.md").write_text("---\nid: x\n---\n# contract\n", encoding="utf-8")
        (self.root / "RULES.md").write_text("---\nid: r\n---\n# rules\n", encoding="utf-8")
        templates = self.root / "shared" / "skills" / "delegate-work" / "templates"
        templates.mkdir(parents=True)
        for name in ("run.template.md", "packet.template.md", "result.template.md", "card.template.md",
                     "definition-of-done.md"):
            shutil.copy(SKILL / "templates" / name, templates / name)
        review = self.root / REVIEW_REF.lstrip("/")
        review.parent.mkdir(parents=True)
        review.write_text("---\nid: review\n---\n# Review\n", encoding="utf-8")
        self.common = ["--root", str(self.root), "--now", NOW]
        self.skeletons: dict[Path, str] = {}

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    # ------------------------------------------------------------ helpers

    def cli(self, *argv: str) -> tuple[int, str]:
        return run_cli(*self.common, *argv)

    def new_run(self, run_id: str = RUN) -> str:
        code, out = self.cli("new-run", "--context-tokens", "1000", "--title", "Trial", "--why-parallel",
                             "three independent read-only audits", "--run-id", run_id)
        self.assertEqual(code, 0, out)
        return run_id

    def packet(self, *extra: str, run: str = RUN) -> tuple[int, str]:
        return self.cli("new-packet", "--context-tokens", "1000", "--run", run, "--title", "Build S1",
                        "--objective", "Build it.", "--model-reason", "x", *extra)

    def code_packet(self, path: str, *extra: str, run: str = RUN) -> tuple[int, str]:
        return self.packet("--writes", "paths", "--path", path, "--check-level", "ordinary", "--test-command", "t",
                           *extra, run=run)

    def checked_card(self, ref: str = CARD_REF, **edits) -> Path:
        """make_card + check-card + paper-check --model opus --verdict pass."""
        path = self.root / ref.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        fields = {"id": Path(ref).stem, **edits.get("fields", {})}
        path.write_bytes(card_text(fields, edits.get("sections")).encode("utf-8"))
        for argv in (("check-card", "--card", ref),
                     ("paper-check", "--card", ref, "--model", "opus", "--verdict", "pass", "--result", REVIEW_REF)):
            code, out = self.cli(*argv)
            self.assertEqual(code, 0, out)
        return path

    def examples_first_card(self) -> Path:
        return self.checked_card(fields={"risk_areas": ["money"], "examples_first": "true"})

    def run_path(self, short: str, run: str = RUN, result: bool = False) -> Path:
        return self.root / "temp/delegation/runs" / run / (f"{short}.result.md" if result else f"{short}.md")

    def meta(self, path: Path) -> dict:
        return delegation.load(path)[0]

    def packets(self, run: str = RUN) -> list[str]:
        return sorted(p.name for p in (self.root / "temp/delegation/runs" / run).glob("W??.md"))

    def fill_result(self, short: str, status: str = "completed", run: str = RUN, **fields) -> Path:
        """Fill every section; tick every Definition of Done item [x] with 'Evidence: fixture'."""
        path = self.run_path(short, run, result=True)
        meta, body = delegation.load(path)
        body = self.skeletons.setdefault(path, body)  # refill from the skeleton, not from an earlier fill
        meta.update({"status": status, "host": "Test host", "model": "unknown"})
        meta.update(fields)
        filled = []
        for line in body.splitlines():
            if line.startswith("- [ ] "):
                line = "- [x] " + line[6:]
            if line.strip() == "Evidence:":
                line = "  Evidence: fixture"
            filled.append(line)
            if line.startswith("## ") and line != "## Definition of Done":
                filled.append(f"Content for {line[3:]}.")
        delegation.write(path, meta, "\n".join(filled))
        return path

    def set_section(self, path: Path, name: str, text: str) -> None:
        raw = path.read_text(encoding="utf-8")
        path.write_text(raw.replace(f"Content for {name}.", text), encoding="utf-8")

    def set_item(self, path: Path, ident: str, mark: str, evidence: str) -> None:
        lines = path.read_text(encoding="utf-8").split("\n")
        for i, line in enumerate(lines):
            if line.startswith("- [") and line[6:].startswith(ident + " "):
                lines[i] = f"- [{mark}] " + line[6:]
                lines[i + 1] = f"  Evidence:{(' ' + evidence) if evidence else ''}"
        path.write_text("\n".join(lines), encoding="utf-8")

    def validate(self, *extra: str, run: str = RUN) -> tuple[int, str]:
        return self.cli("validate-result", "--run", run, *extra)

    def pair_tests_first(self, run: str = RUN) -> None:
        """W01 a completed test-writer packet of the examples-first card, W02 its build packet."""
        code, out = self.code_packet("/x/tests/test_a.py", "--card", CARD_REF, "--card-role", "test-writer", run=run)
        self.assertEqual(code, 0, out)
        (self.root / "x/tests").mkdir(parents=True, exist_ok=True)
        (self.root / "x/tests/test_a.py").write_text("# failing tests\n", encoding="utf-8")
        self.fill_result("W01", run=run, changed_paths=["/x/tests/test_a.py"], validation=["ran"])
        code, out = self.code_packet("/x/a.py", "--card", CARD_REF, "--tests-first", f"{run}/W01", run=run)
        self.assertEqual(code, 0, out)

    # ------------------------------------------------------------ new-packet with a card

    def test_build_packet_records_card_hash_role_refs_and_dod_and_leaves_the_card_unchanged(self) -> None:  # T18
        card = self.checked_card()
        before = card.read_bytes()
        digest = self.meta(card)["checked_hash"]
        self.new_run()
        code, out = self.code_packet("/shared/skills/x/scripts/cards.py", "--card", CARD_REF, "--context", "/RULES.md",
                                     "--context", CARD_REF)
        self.assertEqual(code, 0, out)
        meta, body = delegation.load(self.run_path("W01"))
        self.assertEqual((meta["card"], meta["card_hash"], meta["card_role"]), (CARD_REF, digest, "build"))
        self.assertNotIn("tests_first", meta)
        self.assertEqual(meta["context_refs"], [CARD_REF, "/RULES.md"])
        found = delegation.sections(body)
        self.assertEqual(found["Context to read"].splitlines()[2:], [f"- `{CARD_REF}`", "- `/RULES.md`"])
        self.assertIn(f"Card: {CARD_REF} (hash {digest}), role build. The card's Contract, Examples and Unhappy paths "
                      "are the specification. Answer every Definition of Done item in your result.",
                      found["Check level"])
        self.assertIn(NEW_ITEM_8, found["Worker instructions"])
        self.assertIn(f"11. The card is frozen: build what it says at hash {digest}; when it leaves something "
                      "undecided, use status question (item 8), never a silent choice.", found["Worker instructions"])
        _, result = delegation.load(self.run_path("W01", result=True))
        dod = delegation.sections(result)["Definition of Done"]
        self.assertEqual([line[:8] for line in dod.splitlines() if line.startswith("- [ ]")],
                         [f"- [ ] D{n}" for n in range(1, 9)])
        self.assertEqual(dod.count("  Evidence:"), 8)
        self.assertEqual(card.read_bytes(), before)

    def test_ordinary_or_whole_build_without_a_card_needs_no_card_reason(self) -> None:  # T19
        self.new_run()
        for level in ("ordinary", "whole-build"):
            code, out = self.packet("--writes", "paths", "--path", "/x.py", "--check-level", level, "--test-command", "t")
            self.assertEqual((code, out.strip()), (1, R07.replace("ordinary", level, 1)))
        self.assertEqual(self.packets(), [])
        code, out = self.code_packet("/x.py", "--no-card", "one-line fix the owner asked for today")
        self.assertEqual(code, 0, out)
        meta, body = delegation.load(self.run_path("W01"))
        self.assertEqual(meta["no_card_reason"], "one-line fix the owner asked for today")
        self.assertNotIn("card", meta)
        self.assertIn("No card: one-line fix the owner asked for today (conductor's decision).",
                      delegation.sections(body)["Check level"])
        self.assertNotIn("Definition of Done", self.run_path("W01", result=True).read_text(encoding="utf-8"))

    def test_card_at_small_and_no_card_at_none_are_refused(self) -> None:  # T20
        self.checked_card()
        self.new_run()
        cases = [
            (("--writes", "paths", "--path", "/x.py", "--check-level", "small", "--test-command", "t", "--card", CARD_REF),
             "error: a card is for check level ordinary or whole-build; small takes no --card"),
            (("--no-card", "x"), "error: --no-card is only for ordinary or whole-build without --card"),
            (("--writes", "paths", "--path", "/x.py", "--check-level", "ordinary", "--test-command", "t",
              "--no-card", "x", "--card", CARD_REF), "error: --no-card is only for ordinary or whole-build without --card"),
            (("--writes", "paths", "--path", "/x.py", "--check-level", "ordinary", "--test-command", "t",
              "--no-card", "x", "--tests-first", "RUN-C/W01"), "error: --tests-first and --card-role need --card"),
            (("--writes", "paths", "--path", "/x.py", "--check-level", "ordinary", "--test-command", "t",
              "--no-card", "x", "--card-role", "test-writer"), "error: --tests-first and --card-role need --card"),
            (("--writes", "paths", "--path", "/x.py", "--check-level", "ordinary", "--test-command", "t",
              "--no-card", "  "), "error: --no-card needs a reason in words"),
            (("--card-role", "build"), "error: --tests-first and --card-role need --card"),
            (("--writes", "paths", "--path", "/x.py", "--check-level", "ordinary", "--test-command", "t",
              "--card", CARD_REF, "--card-role", "reviewer"), "error: --card-role must be build or test-writer"),
        ]
        for extra, message in cases:
            code, out = self.packet(*extra)
            self.assertEqual((code, out.strip()), (1, message), extra)
        self.assertEqual(self.packets(), [])

    def test_unchecked_or_unpapered_or_stale_card_is_refused(self) -> None:  # T21
        self.new_run()
        path = self.root / CARD_REF.lstrip("/")
        path.parent.mkdir(parents=True)
        path.write_text(card_text(), encoding="utf-8")
        card_id = self.meta(path)["id"]
        code, out = self.code_packet("/x.py", "--card", CARD_REF)
        self.assertEqual((code, out.strip()), (1, f"error: card {card_id} has not passed check-card"))
        self.assertEqual(self.cli("check-card", "--card", CARD_REF)[0], 0)
        before = path.read_bytes()
        code, out = self.code_packet("/x.py", "--card", CARD_REF)
        self.assertEqual((code, out.strip()), (1, f"error: card {card_id} has not passed paper-check (verdict none)"))
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.cli("paper-check", "--card", CARD_REF, "--model", "opus", "--verdict", "pass",
                                  "--result", REVIEW_REF)[0], 0)
        checked = self.meta(path)["checked_hash"]
        path.write_bytes(path.read_bytes().replace(b"Deleting widgets.", b"Deleting and renaming widgets."))
        fields, body = cards.split_front_matter(path.read_text(encoding="utf-8"))
        code, out = self.code_packet("/x.py", "--card", CARD_REF)
        self.assertEqual((code, out.strip()), (1, f"error: card {card_id} changed since check-card (hash {checked} vs "
                                                  f"{cards.spec_hash(fields, body)}): run check-card and paper-check again"))
        self.assertEqual(self.cli("check-card", "--card", CARD_REF)[0], 0)
        code, out = self.code_packet("/x.py", "--card", CARD_REF)
        self.assertEqual((code, out.strip()), (1, f"error: card {card_id} has not passed paper-check (verdict none)"))
        self.assertEqual(self.packets(), [])

    def test_examples_first_build_needs_a_valid_tests_first_packet(self) -> None:  # T22
        card = self.examples_first_card()
        card_id, digest = self.meta(card)["id"], self.meta(card)["checked_hash"]
        self.checked_card(SECOND_REF)
        self.new_run()
        code, out = self.code_packet("/x/a.py", "--card", CARD_REF)
        self.assertEqual((code, out.strip()), (1, f"error: card {card_id} is examples-first: a build packet needs "
                                                  "--tests-first RUN/PACKET naming its test-writer packet"))
        for bad in ("RUN-x\\..\\../W01", "RUN-TEST", "RUN-TEST/W1"):
            code, out = self.code_packet("/x/a.py", "--card", CARD_REF, "--tests-first", bad)
            self.assertEqual((code, out.strip()), (1, "error: --tests-first must be RUN/PACKET, for example "
                                                      "RUN-20260915-080000/W01"), bad)
        head = f"error: --tests-first RUN-TEST/W01 is not a test-writer packet for card {card_id} at hash {digest}"
        code, out = self.code_packet("/x/a.py", "--card", CARD_REF, "--tests-first", "RUN-TEST/W01")
        self.assertEqual((code, out.strip()), (1, head + " (no such packet)"))
        self.assertEqual(self.code_packet("/y/b.py", "--card", SECOND_REF)[0], 0)  # W01: a build packet
        code, out = self.code_packet("/x/a.py", "--card", CARD_REF, "--tests-first", "RUN-TEST/W01")
        self.assertEqual((code, out.strip()), (1, head + " (card_role build)"))
        code, out = self.code_packet("/x/tests/test_a.py", "--card", CARD_REF, "--card-role", "test-writer")
        self.assertEqual(code, 0, out)  # W02: a test-writer packet, result pending
        head2 = head.replace("RUN-TEST/W01", "RUN-TEST/W02")
        code, out = self.code_packet("/x/a.py", "--card", CARD_REF, "--tests-first", "RUN-TEST/W02")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("error: --tests-first RUN-TEST/W02: its result does not pass validation ("), out)
        self.assertIn("(status pending)", out)
        w02 = self.run_path("W02")
        cards.rewrite_front_matter(w02, NOW, card_hash="0000000000000000")
        code, out = self.code_packet("/x/a.py", "--card", CARD_REF, "--tests-first", "RUN-TEST/W02")
        self.assertEqual((code, out.strip()), (1, head2 + " (card_hash 0000000000000000)"))
        cards.rewrite_front_matter(w02, NOW, card_hash=digest)
        inside = f"/temp/delegation/runs/{RUN}/W02.result.md"
        self.fill_result("W02", changed_paths=[inside], validation=["ran"])
        code, out = self.code_packet("/x/a.py", "--card", CARD_REF, "--tests-first", "RUN-TEST/W02")
        self.assertEqual((code, out.strip()), (1, "error: --tests-first RUN-TEST/W02: no changed path outside the run "
                                                  "folder"))
        code, out = self.packet("--writes", "worktree", "--check-level", "ordinary", "--test-command", "t", "--card",
                                CARD_REF, "--card-role", "test-writer")
        self.assertEqual(code, 0, out)  # W03: a worktree test-writer packet names no write paths
        self.fill_result("W03", changed_paths=["tests/test_a.py"], validation=["ran"])
        code, out = self.code_packet("/x/a.py", "--card", CARD_REF, "--tests-first", "RUN-TEST/W03")
        self.assertEqual((code, out.strip()), (1, "error: --tests-first RUN-TEST/W03: changed path tests/test_a.py lies "
                                                  "outside that packet's write paths"))
        self.assertEqual(self.packets(), ["W01.md", "W02.md", "W03.md"])

    def test_test_writer_then_build_records_tests_first_and_hash(self) -> None:  # T23
        card = self.examples_first_card()
        digest = self.meta(card)["checked_hash"]
        self.new_run()
        self.pair_tests_first()
        w01 = self.meta(self.run_path("W01"))
        self.assertEqual((w01["card_role"], w01["card_hash"]), ("test-writer", digest))
        self.assertIn("- [x] W6 ", self.run_path("W01", result=True).read_text(encoding="utf-8"))
        self.assertNotIn("D1 ", self.run_path("W01", result=True).read_text(encoding="utf-8"))
        meta, body = delegation.load(self.run_path("W02"))
        result = f"/temp/delegation/runs/{RUN}/W01.result.md"
        tests_hash = cards.file_hash(self.run_path("W01", result=True))
        self.assertEqual((meta["card_role"], meta["tests_first"], meta["tests_first_hash"]), ("build", result, tests_hash))
        self.assertIn(f"Tests first: the failing tests are in {result} (hash {tests_hash}); your result shows them "
                      "passing.", delegation.sections(body)["Check level"])

    # ------------------------------------------------------------ question results and answer

    def question_result(self, short: str, questions: str = QUESTIONS, run: str = RUN, **fields) -> Path:
        path = self.fill_result(short, status="question", run=run, **fields)
        self.set_section(path, "Open questions", questions)
        return path

    def test_question_result_is_announced_for_one_and_for_several_packets(self) -> None:  # T24
        self.new_run()
        for _ in range(4):
            self.assertEqual(self.packet()[0], 0)
        self.fill_result("W01")
        self.question_result("W02", QUESTIONS + "\n2. And files?\nProposed answer: yes")
        self.question_result("W03")
        code, out = self.validate("--packet", "W03")
        self.assertEqual((code, out), (0, f"QUESTION /temp/delegation/runs/{RUN}/W03.result.md: 1 question(s) await "
                                          "answers\nPASS: 1 result(s) valid, 1 awaiting answers\n"))
        self.question_result("W04", host="")
        code, out = self.validate("--packet", "W04")
        self.assertEqual(code, 1)
        self.assertIn(f"ERROR /temp/delegation/runs/{RUN}/W04.result.md: host must be set", out)
        self.assertNotIn("QUESTION", out)
        self.fill_result("W04")
        code, out = self.validate()
        self.assertEqual((code, out), (0, f"QUESTION /temp/delegation/runs/{RUN}/W02.result.md: 2 question(s) await "
                                          f"answers\nQUESTION /temp/delegation/runs/{RUN}/W03.result.md: 1 question(s) "
                                          "await answers\nPASS: 4 result(s) valid, 2 awaiting answers\n"))

    def test_question_result_needs_numbered_questions_with_proposed_answers(self) -> None:  # T25
        self.new_run()
        self.packet()
        display = f"/temp/delegation/runs/{RUN}/W01.result.md"
        for questions, message in (
                ("Something is unclear.", "question result has no numbered question under Open questions"),
                ("1. Does E7 apply to folders too?", "question 1 has no 'Proposed answer:' line"),
                (QUESTIONS + "\n3. Skip?\nProposed answer: no", "question numbers are not 1..2")):
            self.question_result("W01", questions)
            code, out = self.validate()
            self.assertEqual(code, 1, questions)
            self.assertIn(f"ERROR {display}: {message}", out)
            self.assertIn("FAIL: 1 error(s)", out)

    def answer(self, *answers: str, run: str = RUN) -> tuple[int, str]:
        return self.cli("answer", "--run", run, "--packet", "W01", *[a for v in answers for a in ("--answer", v)])

    def test_answer_appends_round_resets_status_keeps_body_and_prints_resume(self) -> None:  # T26
        self.new_run()
        self.packet()
        result = self.question_result("W01")
        result_body = cards.split_front_matter(result.read_text(encoding="utf-8"))[1]
        code, out = self.answer("1=yes, folders too")
        self.assertEqual(code, 0, out)
        packet = self.run_path("W01").read_text(encoding="utf-8")
        self.assertTrue(packet.endswith(f"\n## Answers\n\nRound 1, {NOW}:\n\n1. yes, folders too\n"), packet[-200:])
        meta = self.meta(result)
        self.assertEqual((meta["status"], meta["rounds"]), ("pending", "1"))
        self.assertEqual(cards.split_front_matter(result.read_text(encoding="utf-8"))[1], result_body)
        self.assertEqual(out.strip(), f"Your result at /temp/delegation/runs/{RUN}/W01.result.md asked 1 question(s); "
                                      f"the answers are in /temp/delegation/runs/{RUN}/W01.md under ## Answers. "
                                      "Continue the packet with them, decide nothing the answers settle differently, "
                                      "and overwrite the result file when done.")
        self.assertEqual(self.validate()[0], 1)  # a forgotten resume stays visible
        self.question_result("W01", "1. Files too?\nProposed answer: yes", rounds="1")
        self.assertEqual(self.answer("1=no")[0], 0)
        packet = self.run_path("W01").read_text(encoding="utf-8")
        self.assertEqual(packet.count("## Answers"), 1)
        self.assertTrue(packet.endswith(f"Round 2, {NOW}:\n\n1. no\n"))
        self.assertEqual(self.meta(result)["rounds"], "2")

    def test_answer_refuses_unanswered_or_unknown_questions(self) -> None:  # T27
        self.new_run()
        self.packet()
        two = QUESTIONS + "\n2. And files?\nProposed answer: yes"
        result = self.question_result("W01", two)
        files = [self.run_path("W01").read_bytes(), result.read_bytes()]
        cases = [
            (("1=x",), "error: question 2 has no answer; answer every question or rewrite the packet"),
            (("3=x",), "error: no question 3"),
            (("1",), "error: --answer must be N=TEXT with N a question number and TEXT not blank: 1"),
            (("x=y",), "error: --answer must be N=TEXT with N a question number and TEXT not blank: x=y"),
            (("1=  ",), "error: --answer must be N=TEXT with N a question number and TEXT not blank: 1=  "),
            (("1=a", "1=b"), "error: question 1 is answered twice"),
        ]
        for answers, message in cases:
            self.assertEqual(self.answer(*answers), (1, message), answers)
        code, out = self.cli("answer", "--run", RUN, "--packet", "W09", "--answer", "1=x")
        self.assertEqual((code, out), (1, f"error: W09 has no packet or result file in {RUN}"))
        cards.rewrite_front_matter(result, NOW, rounds="two")
        files[1] = result.read_bytes()
        self.assertEqual(self.answer("1=a", "2=b"), (1, "error: W01 result has an invalid rounds value two"))
        self.assertEqual([self.run_path("W01").read_bytes(), result.read_bytes()], files)
        self.fill_result("W01")
        self.assertEqual(self.answer("1=a"), (1, "error: W01 asks nothing (status completed)"))

    def test_third_round_is_refused_without_owner_override(self) -> None:  # T28
        self.new_run()
        self.packet()
        result = self.question_result("W01", rounds="2")
        before = result.read_bytes()
        self.assertEqual(self.answer("1=x"), (1, "error: W01 has had 2 rounds of questions; what is still open goes "
                                                 "to the owner, or the packet is rewritten (--owner-override REASON "
                                                 "continues)"))
        self.assertEqual(result.read_bytes(), before)
        code, out = self.cli("answer", "--run", RUN, "--packet", "W01", "--answer", "1=x", "--owner-override",
                             "owner said continue")
        self.assertEqual(code, 0, out)
        meta = self.meta(result)
        self.assertEqual((meta["rounds"], meta["owner_override"], meta["status"]), ("3", "owner said continue", "pending"))

    # ------------------------------------------------------------ Definition of Done and frozen hashes

    def test_dod_unticked_without_evidence_or_bad_not_applicable_fails(self) -> None:  # T29
        self.checked_card()
        self.new_run()
        self.code_packet("/x.py", "--card", CARD_REF)
        (self.root / "x.py").write_text("x\n", encoding="utf-8")
        display = f"ERROR /temp/delegation/runs/{RUN}/W01.result.md: "
        path = self.fill_result("W01", changed_paths=["/x.py"], validation=["ran"])
        self.assertEqual(self.validate()[0], 0)
        self.set_item(path, "D3", " ", "")
        self.set_item(path, "D5", "x", "")
        code, out = self.validate()
        self.assertEqual(code, 1)
        self.assertIn(display + "D3 is not ticked ([x] or [-])", out)
        self.assertIn(display + "D5 has no evidence", out)
        self.assertIn("FAIL: 2 error(s)", out)
        path = self.fill_result("W01", changed_paths=["/x.py"], validation=["ran"])
        self.set_item(path, "D2", "-", "not applicable: no tests_first")
        self.assertEqual(self.validate()[0], 0)
        self.set_item(path, "D2", "-", "skipped")
        code, out = self.validate()
        self.assertIn(display + "D2 is marked [-] but its evidence does not start with 'not applicable'", out)
        for ident in ("D1", "D3", "D4", "D5", "D6", "D7", "D8"):
            path = self.fill_result("W01", changed_paths=["/x.py"], validation=["ran"])
            self.set_item(path, ident, "-", "not applicable: whatever")
            code, out = self.validate()
            self.assertEqual(code, 1, ident)
            self.assertIn(display + f"{ident} cannot be marked not applicable", out)
        self.assertIn(display + "missing section '## Definition of Done'", self._without_dod(path))

    def _without_dod(self, path: Path) -> str:
        text = path.read_text(encoding="utf-8")
        path.write_text(text.split("## Definition of Done")[0], encoding="utf-8")
        return self.validate()[1]

    def test_not_applicable_is_refused_on_d2_with_tests_first_and_on_w_items(self) -> None:  # T29 (X4)
        self.examples_first_card()
        self.new_run()
        self.pair_tests_first()
        (self.root / "x").mkdir(exist_ok=True)
        (self.root / "x/a.py").write_text("x\n", encoding="utf-8")
        path = self.fill_result("W02", changed_paths=["/x/a.py"], validation=["ran"])
        self.set_item(path, "D2", "-", "not applicable: no tests_first")
        code, out = self.validate("--packet", "W02")
        self.assertIn(f"/W02.result.md: D2 cannot be marked not applicable", out)
        self.set_item(self.run_path("W01", result=True), "W1", "-", "not applicable: none")
        code, out = self.validate("--packet", "W01")
        self.assertIn(f"/W01.result.md: W1 cannot be marked not applicable", out)

    def test_card_or_tests_first_changed_after_the_packet_fails_validation(self) -> None:  # T30
        card = self.examples_first_card()
        self.new_run()
        self.pair_tests_first()
        (self.root / "x/a.py").write_text("x\n", encoding="utf-8")
        self.fill_result("W02", changed_paths=["/x/a.py"], validation=["ran"])
        self.assertEqual(self.validate()[0], 0, self.validate()[1])
        display = f"ERROR /temp/delegation/runs/{RUN}/W02.result.md: "
        old = self.meta(card)["checked_hash"]
        original = card.read_bytes()
        card.write_bytes(original.replace(b"Deleting widgets.", b"Deleting and renaming widgets."))
        fields, body = cards.split_front_matter(card.read_text(encoding="utf-8"))
        code, out = self.validate("--packet", "W02")
        self.assertIn(display + f"card changed after the packet was written (hash {old} vs "
                                f"{cards.spec_hash(fields, body)})", out)
        card.unlink()
        self.assertIn(display + f"card {CARD_REF} is missing", self.validate("--packet", "W02")[1])
        card.write_bytes(original)
        tests = self.run_path("W01", result=True)
        recorded = self.meta(self.run_path("W02"))["tests_first_hash"]
        saved = tests.read_bytes()
        tests.write_bytes(saved + b"\nedited later\n")
        code, out = self.validate("--packet", "W02")
        self.assertIn(display + f"test-writer result changed after the packet was written (hash {recorded} vs "
                                f"{cards.file_hash(tests)})", out)
        tests.unlink()
        code, out = self.validate("--packet", "W02")
        self.assertIn(display + f"tests_first result /temp/delegation/runs/{RUN}/W01.result.md is missing", out)

    # ------------------------------------------------------------ what must not change

    def test_delegation_py_stays_at_or_under_800_lines_and_packet_text_is_used(self) -> None:  # T31
        lines = (SCRIPTS / "delegation.py").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 800)
        self.assertFalse(hasattr(delegation, "worker_instructions"))
        self.assertFalse(hasattr(delegation, "CHECK_LEVEL_TEXT"))
        self.new_run()
        self.code_packet("/x.py", "--no-card", "fixture")
        meta, body = delegation.load(self.run_path("W01"))
        self.assertTrue(delegation.sections(body)["Worker instructions"].startswith(
            packet_text.worker_instructions(meta, f"/temp/delegation/runs/{RUN}/W01.result.md") + "\n\nResult file:"))

    def test_none_and_small_packets_are_unchanged_except_item_8(self) -> None:  # T32
        self.new_run()
        base = ("new-packet", "--context-tokens", "1000", "--run", RUN, "--objective", "Check every SKILL.md.",
                "--model-reason", "test fixture")
        self.assertEqual(self.cli(*base, "--title", "Read", "--max-tool-calls", "15")[0], 0)
        self.assertEqual(self.cli(*base, "--title", "Audit skills", "--writes", "paths", "--path", "/RULES.md",
                                  "--check-level", "small", "--test-command", "python -m unittest")[0], 0)
        for short, level, title, today in (("W01", "none", "Read", TODAY_NONE_BODY),
                                           ("W02", "small", "Audit skills", TODAY_SMALL_BODY)):
            meta, body = delegation.load(self.run_path(short))
            self.assertEqual(list(meta), TODAY_KEYS[level])
            self.assertIn(OLD_ITEM_8, today)
            self.assertEqual(body, today.replace(OLD_ITEM_8, NEW_ITEM_8))
            meta, body = delegation.load(self.run_path(short, result=True))
            self.assertEqual(list(meta), TODAY_RESULT_KEYS[level])
            self.assertEqual(body, TODAY_RESULT_BODY.replace("# Result: Read", f"# Result: {title}"))
        today_fill = today_tests.DelegationTestCase.fill_result
        today_fill(self, RUN, "W01")
        today_fill(self, RUN, "W02", changed_paths=["/RULES.md"], validation=["ran"])
        self.assertEqual(self.validate(), (0, TODAY_VALIDATE))
        self.assertEqual(self.cli("summarise", "--run", RUN), (0, TODAY_SUMMARISE))
        self.assertEqual(self.cli("close-run", "--run", RUN, "--status", "synthesised", "--host", "H", "--parallel",
                                  "no", "--context-tokens", "1000"), (0, TODAY_CLOSE))

    def result_path(self, run: str, short: str) -> Path:  # used by test_delegation's fill_result in T32
        return self.run_path(short, run, result=True)

    def test_none_packet_result_may_ask_a_question_and_be_answered(self) -> None:  # T33
        self.new_run()
        self.packet()
        self.assertEqual(self.meta(self.run_path("W01"))["check_level"], "none")
        self.question_result("W01")
        code, out = self.validate()
        self.assertEqual(code, 0, out)
        self.assertIn("PASS: 1 result(s) valid, 1 awaiting answers", out)
        code, out = self.answer("1=yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.meta(self.run_path("W01", result=True))["status"], "pending")
        self.assertTrue(self.run_path("W01").read_text(encoding="utf-8").endswith("1. yes\n"))

    def test_changing_a_steering_field_breaks_the_freeze(self) -> None:  # T34 (X1)
        edits = {"check_level": "whole-build", "examples_first": "true", "risk_areas": ["money"],
                 "design_model": "claude-sonnet-5"}
        for n, (field, value) in enumerate(edits.items(), start=1):
            card = self.checked_card()
            checked = self.meta(card)["checked_hash"]
            cards.rewrite_front_matter(card, NOW, **{field: value})
            run = self.new_run(f"RUN-T34-{n}")
            for argv in (("paper-check", "--card", CARD_REF, "--model", "opus", "--verdict", "pass", "--result",
                          REVIEW_REF),
                         ("new-packet", "--context-tokens", "1000", "--run", run, "--title", "B", "--objective", "o",
                          "--model-reason", "x", "--writes", "paths", "--path", "/x.py", "--check-level", "ordinary",
                          "--test-command", "t", "--card", CARD_REF)):
                code, out = self.cli(*argv)
                self.assertEqual(code, 1, (field, argv[0]))
                self.assertIn(f"changed since check-card (hash {checked} vs ", out, field)
            card = self.checked_card()
            self.assertEqual(self.code_packet("/x.py", "--card", CARD_REF, run=run)[0], 0, field)
            (self.root / "x.py").write_text("x\n", encoding="utf-8")
            self.fill_result("W01", run=run, changed_paths=["/x.py"], validation=["ran"])
            self.assertEqual(self.validate(run=run)[0], 0, field)
            cards.rewrite_front_matter(card, NOW, **{field: value})
            code, out = self.validate(run=run)
            self.assertEqual(code, 1, field)
            self.assertIn("card changed after the packet was written", out, field)


if __name__ == "__main__":
    unittest.main()
