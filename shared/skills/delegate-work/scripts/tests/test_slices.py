"""Behavioural tests for slices.py, the Slices grammar of development cards (card slice S1:
T1 to T9 and T35, proving E1 to E6, E29, E30 and E32).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_slices.py"

slices.py imports nothing from the skill, so these tests build card bodies as text. All data is
invented.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import slices  # noqa: E402

FENCE = "```"


def block(n: int, title: str = "", **keys: str) -> str:
    """One slice: heading and block; keys default to the fixture's, a value of None drops the line."""
    base = {"objective": f"Build part {n}.", "writes": f"/tools/s{n}.py", "tests": f"/tools/tests/test_s{n}.py",
            "test_command": f'python -m unittest discover -s tools/tests -p "test_s{n}.py"', "waits": "none",
            "provides": "none", "uses": "none", "rung": "bounded-judgement"}
    base.update(keys)
    lines = "".join(f"{key}: {value}\n" for key, value in base.items() if value is not None)
    return f"### S{n} {title or f'Part {n}'}\n\n{FENCE}slice\n{lines}{FENCE}\n"


def fixture_slices(**overrides: dict) -> list[str]:
    """The card's fixture: S1, S2, S3 wait for nothing, S4 waits for S1 and S3; S1 provides C2, S4 uses it."""
    keys = {1: {"provides": "C2"}, 2: {}, 3: {}, 4: {"waits": "S1 S3", "uses": "C2"}}
    for name, extra in overrides.items():
        keys[int(name[1:])].update(extra)
    return [block(n, **keys[n]) for n in sorted(keys)]


def body(slice_blocks: list[str] | str, surface: str = "`/tools/` the widget tool.",
         contract: str = "C2 is the widget record: one line per widget.") -> str:
    text = slice_blocks if isinstance(slice_blocks, str) else \
        "Cut by write path; S4 needs the record of S1.\n\n" + "\n".join(slice_blocks)
    return (f"\n# Fixture card\n\n## Intent\n\nWidgets.\n\n## Surface\n\n{surface}\n\n## Contract\n\n{contract}\n\n"
            f"## Slices\n\n{text}\n\n## Risk\n\nNone.\n")


FIELDS = {"examples_first": "false"}


class SliceTests(unittest.TestCase):
    def test_parse_fixture_card_slices(self):  # T1, E1
        parsed = slices.parse_slices(body(fixture_slices()))
        self.assertEqual([s["id"] for s in parsed], [1, 2, 3, 4])
        s1, s4 = parsed[0], parsed[3]
        self.assertEqual(s1["title"], "Part 1")
        self.assertEqual(s1["writes"], ["/tools/s1.py"])
        self.assertEqual(s1["tests"], ["/tools/tests/test_s1.py"])
        self.assertEqual(s1["test_command"], 'python -m unittest discover -s tools/tests -p "test_s1.py"')
        self.assertEqual(s1["provides"], ["C2"])
        self.assertEqual(s1["reads"], [])
        self.assertEqual(s1["tool_calls"], slices.DEFAULT_TOOL_CALLS)
        self.assertEqual(s1["errors"], [])
        self.assertEqual(s1["bad_ids"], [])
        self.assertEqual(s4["waits"], [1, 3])
        self.assertEqual(s4["uses"], ["C2"])
        self.assertEqual(slices.write_paths(s1), ["/tools/s1.py", "/tools/tests/test_s1.py"])
        self.assertEqual(slices.write_paths({"writes": ["/a", "/b"], "tests": ["/b", "/c"]}), ["/a", "/b", "/c"])
        self.assertEqual(slices.check_slices(FIELDS, body(fixture_slices())), [])
        self.assertEqual((slices.DEFAULT_TOOL_CALLS, slices.ORDINARY_RUN, slices.PLAN_RUN), (35, 4, 8))
        self.assertEqual(slices.REQUIRED_SLICE_KEYS, ("objective", "writes", "test_command", "waits", "rung"))
        self.assertEqual(len(slices.SLICE_KEYS), 10)

    def test_waves_and_waves_line(self):  # T2, E1
        parsed = slices.parse_slices(body(fixture_slices()))
        self.assertEqual(slices.waves(parsed), [[1, 2, 3], [4]])
        self.assertEqual(slices.waves_line(parsed), "waves: 1: S1 S2 S3 | 2: S4 | widest: 3")
        self.assertEqual(slices.waves_line([]), "waves: none")
        shape = slices.plan_shape(FIELDS, body(fixture_slices()))
        self.assertEqual(shape, {"findings": [], "slices": 4, "single_wave": False})
        flat = [block(n) for n in range(1, 7)]
        self.assertEqual(slices.plan_shape(FIELDS, body(flat)), {"findings": [], "slices": 6, "single_wave": True})
        self.assertEqual(slices.waves_line(slices.parse_slices(body(flat))), "waves: 1: S1 S2 S3 S4 S5 S6 | widest: 6")

    def test_prose_slices_is_k16(self):  # T3, E2
        text = body("One slice: /tools/widget.py and its tests.")
        self.assertEqual(slices.parse_slices(text), [])
        self.assertEqual(slices.check_slices(FIELDS, text), [
            "Slices has no slice: write each as a heading '### S<n> <title>' followed by a ```slice block with "
            "objective, writes, tests, test_command, waits, provides, uses, rung (see "
            "/shared/skills/delegate-work/references/slices.md)"])
        shape = slices.plan_shape(FIELDS, text)
        self.assertEqual((shape["slices"], shape["single_wave"]), (0, True))
        self.assertTrue(shape["findings"][0].startswith("Slices has no slice: "))

    def test_nested_paths_is_k22_all_pairs(self):  # T4, E3
        text = body(fixture_slices(S2={"writes": "/tools/pkg"}, S3={"writes": "/tools/pkg/sub.py"}))
        findings = slices.check_slices(FIELDS, text)
        self.assertIn("slices S2 and S3 share or nest a write path: /tools/pkg and /tools/pkg/sub.py", findings)
        # every pair, not only slices of one wave: S4 (wave 2) sharing S1's (wave 1) path is a finding too
        text = body(fixture_slices(S4={"writes": "/tools/s1.py"}))
        self.assertIn("slices S1 and S4 share or nest a write path: /tools/s1.py and /tools/s1.py",
                      slices.check_slices(FIELDS, text))
        # a sibling with a shared prefix does not nest
        text = body(fixture_slices(S2={"writes": "/tools/pkg"}, S3={"writes": "/tools/pkg2.py"}))
        self.assertEqual(slices.check_slices(FIELDS, text), [])

    def test_cycle_and_unknown_wait(self):  # T5, E4
        text = body(fixture_slices(S1={"waits": "S4"}, S2={"waits": "S9"}))
        findings = slices.check_slices(FIELDS, text)
        self.assertIn("slice S2 waits for S9, which is not a slice", findings)
        self.assertIn("slices wait in a cycle: S1 -> S4 -> S1", findings)
        self.assertEqual(slices.waves(slices.parse_slices(text)), [])
        self.assertEqual(slices.waves_line(slices.parse_slices(text)), "waves: none")
        self_wait = slices.parse_slices(body(fixture_slices(S2={"waits": "S2"})))
        self.assertIn("slice S2 waits for S2, which is not a slice",
                      slices.check_slices(FIELDS, body(fixture_slices(S2={"waits": "S2"}))))
        self.assertEqual(slices.waves(self_wait), [])

    def test_uses_without_wait_or_contract_is_k23(self):  # T6, E5
        text = body(fixture_slices(S2={"uses": "C77"}, S3={"provides": "C77"}))
        self.assertIn("slice S2 uses C77, which the Contract does not name and no slice it waits for provides "
                      "(wait for S3, or fix C77 in the Contract)", slices.check_slices(FIELDS, text))
        text = body(fixture_slices(S2={"uses": "C77"}))
        self.assertIn("slice S2 uses C77, which the Contract does not name and no slice it waits for provides "
                      "(no slice provides it)", slices.check_slices(FIELDS, text))
        # named in the Contract, or provided through a chain of waits: no finding
        named = body(fixture_slices(S2={"uses": "C77"}), contract="C2 and C77 are fixed here.")
        self.assertEqual(slices.check_slices(FIELDS, named), [])
        chain = body(fixture_slices(S1={"provides": "C2 C77"}, S2={"waits": "S4", "uses": "C77"}))
        self.assertEqual(slices.check_slices(FIELDS, chain), [])
        # C7 is not C77: the Contract id is matched whole
        whole = body(fixture_slices(S2={"uses": "C7"}), contract="C2 and C77 are fixed here.")
        self.assertIn("slice S2 uses C7, which the Contract does not name and no slice it waits for provides "
                      "(no slice provides it)", slices.check_slices(FIELDS, whole))

    def test_slice_providing_what_it_uses_is_still_k23(self):  # review r1 finding 1
        text = body(fixture_slices(S2={"provides": "C77", "uses": "C77"}))
        self.assertIn("slice S2 uses C77, which the Contract does not name and no slice it waits for provides "
                      "(no slice it waits for provides it)", slices.check_slices(FIELDS, text))
        # another slice provides it too: the existing hint names that slice
        text = body(fixture_slices(S2={"provides": "C77", "uses": "C77"}, S3={"provides": "C77"}))
        self.assertIn("slice S2 uses C77, which the Contract does not name and no slice it waits for provides "
                      "(wait for S3, or fix C77 in the Contract)", slices.check_slices(FIELDS, text))
        # named in the Contract: no finding, whoever provides it
        named = body(fixture_slices(S2={"provides": "C77", "uses": "C77"}), contract="C2 and C77 are fixed here.")
        self.assertEqual(slices.check_slices(FIELDS, named), [])

    def test_surface_changes_outside_slices_is_k24(self):  # T7, E6
        surface = ("Files:\n\n- changes /tools/orphan.py\n"
                   "- changes `/shared/skills/delegate-work/scripts/cards.py` (K24)\n"
                   "- changes `/shared/skills/delegate-work/scripts/waves.py`: the command\n")
        s1 = {"writes": "/tools/widget.py /shared/skills/delegate-work/scripts/waves.py"}
        text = body(fixture_slices(S1=s1), surface=surface)
        self.assertEqual(slices.changed_surface_paths(text), [
            "/tools/orphan.py", "/shared/skills/delegate-work/scripts/cards.py",
            "/shared/skills/delegate-work/scripts/waves.py"])
        self.assertEqual(slices.check_slices(FIELDS, text), [
            "Surface changes /tools/orphan.py, which no slice writes",
            "Surface changes /shared/skills/delegate-work/scripts/cards.py, which no slice writes"])
        reads = body(fixture_slices(S1=s1), surface="- reads /tools/orphan.py\n")
        self.assertEqual(slices.changed_surface_paths(reads), [])
        self.assertEqual(slices.check_slices(FIELDS, reads), [])
        whole_dir = body(fixture_slices(S1={"writes": "/tools"}, S2={"writes": "/lib/s2.py",
                                                                     "tests": "/lib/test_s2.py"},
                                        S3={"writes": "/lib/s3.py", "tests": "/lib/test_s3.py"},
                                        S4={"writes": "/lib/s4.py", "tests": "/lib/test_s4.py"}),
                         surface="- changes /tools/orphan.py\n")
        self.assertEqual(slices.check_slices(FIELDS, whole_dir), [])

    def test_examples_first_without_tests_is_k27(self):  # T8, E29
        message = ("examples-first card whose slices name no tests path: the test-writer packet would have "
                   "nothing to write")
        none = body(fixture_slices(**{f"S{n}": {"tests": "none"} for n in range(1, 5)}))
        self.assertIn(message, slices.check_slices({"examples_first": "true"}, none))
        self.assertNotIn(message, slices.check_slices({"examples_first": "false"}, none))
        self.assertNotIn(message, slices.check_slices({"examples_first": "true"}, body(fixture_slices())))

    def test_block_faults_rung_tool_calls_and_bad_ids(self):  # T9, E30
        s2 = block(2, test_command=None) .replace("rung:", "colour: blue\nrung:")
        s3 = block(3, rung="expert", waits="Sx S1", uses="none C2") .replace(f"{FENCE}\n", f"tool_calls: many\n{FENCE}\n")
        parts = fixture_slices()
        text = body([parts[0], s2, s3, parts[3]])
        findings = slices.check_slices(FIELDS, text)
        for expected in ("slice S2 lacks test_command", "slice S2 has an unknown key 'colour'",
                         "slice S3 has rung 'expert', not one of no-judgement, bounded-judgement, open-judgement",
                         "slice S3 has tool_calls 'many', not a positive integer",
                         "slice S3 has an invalid id 'Sx' in waits (ids are S<n>)",
                         "slice S3 has an invalid id 'none' in uses (ids are C<n>)"):
            self.assertIn(expected, findings)
        parsed = slices.parse_slices(text)
        self.assertEqual(parsed[2]["waits"], [1])
        self.assertEqual(parsed[2]["uses"], ["C2"])
        self.assertEqual(parsed[2]["bad_ids"], [("waits", "Sx"), ("uses", "none")])
        self.assertEqual(parsed[2]["tool_calls"], "many")
        self.assertEqual(slices.waves(parsed), [])
        self.assertFalse(slices.plan_shape(FIELDS, text)["single_wave"])
        # the other K18 faults, and K17, K19
        odd = ["### S1 No block\n\nJust words.\n",
               f"### S2 Open\n\n{FENCE}slice\nobjective: x\n",
               f"### S3 Odd\n\n{FENCE}slice\nobjective: x\nobjective: y\nwrites: none\nbare line\n"
               f"test_command: t\nwaits: none\nrung: no-judgement\ntool_calls: 0\n{FENCE}\n"]
        findings = slices.check_slices(FIELDS, body(odd))
        for expected in ("slice S1 has no slice block", "slice S2 has an unclosed slice block",
                         "slice S3 repeats the key 'objective'", "slice S3 has a line without 'key: value': bare line",
                         "slice S3 has no write path", "slice S3 has tool_calls '0', not a positive integer"):
            self.assertIn(expected, findings)
        self.assertIn("slice ids are not S1..S<n> in order",
                      slices.check_slices(FIELDS, body([block(1), block(3)])))

    def test_too_many_slices_k28_k29(self):  # T35, E32
        five = [block(n) for n in range(1, 5)] + [block(5, waits="S1")]
        self.assertIn("card has 5 slices and S5 waits for another: a run holds four packets, eight only when no "
                      "slice waits (SMART-RULE-0024); cut it into two cards or remove the waits",
                      slices.check_slices(FIELDS, body(five)))
        nine = [block(n) for n in range(1, 10)]
        self.assertEqual(slices.check_slices(FIELDS, body(nine)),
                         ["card has 9 slices; a run holds at most eight (SMART-RULE-0024): cut it into two cards"])
        self.assertEqual(slices.check_slices(FIELDS, body([block(n) for n in range(1, 9)])), [])
        self.assertEqual(slices.check_slices(FIELDS, body(fixture_slices())), [])

    def test_parsing_never_raises(self):
        for text in ("", "## Slices\n", body("### S1 x\n\n```slice\n: :\n```\n"), body(["### S1\n"])):
            slices.parse_slices(text)
            slices.check_slices({}, text)
            slices.plan_shape({}, text)


if __name__ == "__main__":
    unittest.main()
