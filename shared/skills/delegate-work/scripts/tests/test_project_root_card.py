"""Behavioural tests for a card's project_root in cards.py and slices.py (slice S2: T2, T7-T10, T17, T19).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_project_root_card.py"

Reuses the fixtures of test_cards.py. Every path is invented or a temporary folder.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_cards  # noqa: E402  (the module, not its TestCase, so discovery does not run its tests twice)
from test_cards import CARD_REF, card_text, cli  # noqa: E402

import cards  # noqa: E402
import slices  # noqa: E402

WINDOWS = os.name == "nt"


def slice_block(n: int, writes: str, tests: str = "none", reads: str = "none") -> str:
    return (f"### S{n} Slice {n}\n\n```slice\nobjective: Build part {n}.\nwrites: {writes}\ntests: {tests}\n"
            f"test_command: npm test -- part{n}\nwaits: none\nprovides: none\nuses: none\n"
            f"rung: bounded-judgement\nreads: {reads}\n```")


class ProjectRootCardTestCase(unittest.TestCase):
    # test_cards.CardsTestCase's fixture and helpers, borrowed without inheriting its tests.
    make_card = test_cards.CardsTestCase.make_card
    check_card = test_cards.CardsTestCase.check_card

    def setUp(self) -> None:
        test_cards.CardsTestCase.setUp(self)
        self.proj_dir = Path(tempfile.mkdtemp(prefix="widget-shop-"))
        self.proj = self.proj_dir.as_posix()
        (self.proj_dir / "backend" / "src").mkdir(parents=True)
        (self.proj_dir / "backend" / "src" / "app.js").write_text("// app\n", encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.proj_dir, ignore_errors=True)
        test_cards.CardsTestCase.tearDown(self)

    def project_card(self, root_value, reads: str = "/backend/src/app.js") -> Path:
        """A valid card whose one slice works under `root_value` (None leaves the field out)."""
        fields = {} if root_value is None else {"project_root": root_value}
        sections = {"Surface": "- changes `/backend/src/routes.js`, the routes.",
                    "Slices": "One slice.\n\n" + slice_block(1, "/backend/src/routes.js",
                                                             "/backend/tests/routes.test.js", reads)}
        return self.make_card(fields=fields, sections=sections)

    def errors(self, out: str) -> list[str]:
        return [line for line in out.splitlines() if line.startswith("ERROR ")]

    # ------------------------------------------------------------ C5

    def test_spec_hash_unchanged_without_field(self) -> None:  # T2, E2
        path = self.make_card()
        fields, body = cards.split_front_matter(path.read_bytes().decode("utf-8"))
        header = ("check_level=ordinary\nexamples_first=false\nrisk_areas=\n"
                  "design_model=claude-fable-5-1\n")
        today = hashlib.sha256((header + cards._normalise(body)).encode("utf-8")).hexdigest()[:16]
        digests = []
        for value in ("absent", None, ""):
            text = card_text() if value == "absent" else card_text({"project_root": value})
            loaded, loaded_body = cards.split_front_matter(text)
            digests.append(cards.spec_hash(loaded, loaded_body))
        self.assertEqual(digests, [today, today, today])
        self.assertIn("project_root: null", card_text({"project_root": None}))
        self.assertIn('project_root: ""', card_text({"project_root": ""}))
        code, out = self.check_card()
        self.assertEqual(code, 0, out)
        self.assertIn(f"PASS: card CARD-20260915-080000-fixture complete (hash {today})", out)
        # With the field set the fifth header line enters the hash.
        with_root = cards.spec_hash({**fields, "project_root": self.proj}, body)
        self.assertNotEqual(with_root, today)
        expected = hashlib.sha256((header + f"project_root={self.proj}\n" + cards._normalise(body))
                                  .encode("utf-8")).hexdigest()[:16]
        self.assertEqual(with_root, expected)

    # ------------------------------------------------------------ C3: K31 and K32

    def test_missing_root_is_k31(self) -> None:  # T7, E7
        missing = f"{self.proj}/missing"
        path = self.project_card(missing)
        before = path.read_bytes()
        code, out = self.check_card()
        self.assertEqual(code, 1, out)
        self.assertEqual(self.errors(out), [f"ERROR project_root {missing} does not exist or is not a folder"])
        self.assertIn("FAIL", out)
        self.assertEqual(path.read_bytes(), before)

    def test_missing_read_is_k32_writes_not_checked(self) -> None:  # T8, E8
        sections = {"Surface": "- changes `/backend/src/new.js`, the new module.",
                    "Slices": "One slice.\n\n" + slice_block(1, "/backend/src/new.js", "/backend/tests/new.test.js",
                                                             "/backend/src/app.js /backend/src/absent.js")}
        path = self.make_card(fields={"project_root": self.proj}, sections=sections)
        before = path.read_bytes()
        code, out = self.check_card()
        self.assertEqual(code, 1, out)
        self.assertEqual(self.errors(out), [f"ERROR slice S1 reads /backend/src/absent.js, which does not exist "
                                            f"under project_root {self.proj}"])
        self.assertEqual(path.read_bytes(), before)
        # The same card with the read present passes: writes and tests need not exist.
        (self.proj_dir / "backend" / "src" / "absent.js").write_text("// now here\n", encoding="utf-8")
        code, out = self.check_card()
        self.assertEqual(code, 0, out)
        self.assertIn("PASS", out)

    def test_relative_or_inside_brain_root_is_k31(self) -> None:  # T9, E9
        self.project_card("backend")
        code, out = self.check_card()
        self.assertEqual(code, 1, out)
        self.assertEqual(self.errors(out), ["ERROR " + cards.K31_FORM.format("backend")])
        self.assertTrue(self.errors(out)[0].startswith("ERROR project_root backend is not in the accepted form: "))
        inside = (self.root / "temp").as_posix()
        self.project_card(inside)
        code, out = self.check_card()
        self.assertEqual(code, 1, out)
        self.assertEqual(self.errors(out), [f"ERROR project_root {inside} lies inside the brain root; leave the "
                                            "field out for brain paths"])

    def test_root_form_is_k31(self) -> None:  # T17, E17
        message = ("is not in the accepted form: an absolute folder with forward slashes and no trailing slash, "
                   "C:/code/widget-shop on Windows or /srv/code/widget-shop on Linux, without \" ' ` $ & "
                   "| ; < > or a newline")
        bad = ["C:\\code\\widget-shop", '/srv/code/widget"shop', "C:/code/widget-shop/",
               f"{self.proj}/"]
        if WINDOWS:
            bad += ["/c/code/widget-shop", "/srv/code/widget-shop"]
        else:
            bad += ["C:/code/widget-shop"]
        for value in bad:
            with self.subTest(value=value):
                path = self.project_card(value)
                before = path.read_bytes()
                code, out = self.check_card()
                self.assertEqual(code, 1, out)
                self.assertEqual(self.errors(out), [f"ERROR project_root {value} {message}"])
                self.assertIn("FAIL", out)
                self.assertEqual(path.read_bytes(), before)
        for good in ("C:/code/widget-shop", "C:/code/my shop", "/srv/code/widget-shop", "/"):
            self.assertIsNotNone(cards.PROJECT_ROOT_RE.fullmatch(good), good)
        for value in (None, "", "  ", "null"):
            self.assertIsNone(cards.project_root({"project_root": value}))
        self.assertIsNone(cards.project_root({}))
        self.assertEqual(cards.project_root({"project_root": f" {self.proj} "}), self.proj)
        # A root with a space, in the accepted form and existing, passes.
        spaced = self.proj_dir / "my shop"
        (spaced / "backend" / "src").mkdir(parents=True)
        (spaced / "backend" / "src" / "app.js").write_text("// app\n", encoding="utf-8")
        self.project_card(spaced.as_posix())
        code, out = self.check_card()
        self.assertEqual(code, 0, out)

    # ------------------------------------------------------------ C6

    def old_brief(self, which: str) -> str:
        """card-brief as it was before C6, rebuilt from the card for comparison."""
        fields, body, _ = cards.load_card(self.root, CARD_REF)
        found = cards.card_sections(body)
        lines = [f"# {fields.get('title')} ({fields.get('id')}, hash {cards.spec_hash(fields, body)})", ""]
        for name in cards.PAPER_BRIEF if which == "paper" else cards.REVIEW_BRIEF:
            lines += [f"## {name}", "", found.get(name, ""), ""]
        if which == "paper":
            lines.append(cards.PAPER_CLOSING.format(model=cards._flat(fields.get("design_model")) or "unknown"))
        else:
            lines += ["## Definition of Done", "",
                      *[f"- {i} {t}" for i, t in cards.dod_items(self.root, "build")], ""]
            lines.append(cards.REVIEW_CLOSING)
        return "\n".join(lines) + "\n"

    def test_brief_root_line(self) -> None:  # T10, E10
        self.project_card(self.proj)
        code, out = self.check_card()
        self.assertEqual(code, 0, out)
        for which in ("paper", "review"):
            code, out = cli("--root", str(self.root), "card-brief", "--card", CARD_REF, "--for", which)
            self.assertEqual(code, 0, out)
            lines = out.splitlines()
            self.assertTrue(lines[0].startswith("# Fixture card (CARD-20260915-080000-fixture, hash "))
            self.assertEqual(lines[1], f"project_root: {self.proj}")
            self.assertEqual(lines[2], "")
            self.assertEqual(out.replace(f"project_root: {self.proj}\n", "", 1), self.old_brief(which))
        self.make_card()
        for which in ("paper", "review"):
            code, out = cli("--root", str(self.root), "card-brief", "--card", CARD_REF, "--for", which)
            self.assertEqual(code, 0, out)
            self.assertEqual(out, self.old_brief(which))
            self.assertNotIn("project_root", out)

    # ------------------------------------------------------------ C7

    def case_card(self) -> Path:
        sections = {"Surface": "- changes `/backend/src/routes.js`, the routes.",
                    "Slices": "Two slices.\n\n" + slice_block(1, "/backend/src/Routes.js") + "\n\n"
                              + slice_block(2, "/backend/src/routes.js")}
        return self.make_card(sections=sections)

    def test_k22_ignores_case_where_the_file_system_does(self) -> None:  # T19, E19
        self.case_card()
        k22 = ("ERROR slices S1 and S2 share or nest a write path: /backend/src/Routes.js and "
               "/backend/src/routes.js")
        code, out = self.check_card()
        if os.path.normcase("A") == "a":
            self.assertEqual(code, 1, out)
            self.assertEqual(self.errors(out), [k22])
            self.assertIn("FAIL", out)
        else:
            self.assertEqual(code, 0, out)
        # Both file systems, whatever this computer's: a case-ignoring normcase, then a case-keeping one.
        with mock.patch.object(slices.os.path, "normcase", lambda p: p.replace("/", os.sep).lower()):
            code, out = self.check_card()
            self.assertEqual((code, self.errors(out)), (1, [k22]))
            self.assertTrue(slices._nest("/Backend", "/backend/src/x.js"))
            self.assertFalse(slices._nest("/backend/src", "/backend/srcs/x.js"))
        with mock.patch.object(slices.os.path, "normcase", lambda p: p):
            code, out = self.check_card()
            self.assertEqual(code, 0, out)
        # Nesting is judged by folders as before, whatever normcase does to the separators.
        self.assertTrue(slices._nest("/backend", "/backend/src/x.js"))
        self.assertFalse(slices._nest("/backend/src", "/backend/srcs/x.js"))

    def test_under_root(self) -> None:  # C7, used by K32 (T8)
        self.assertEqual(slices.under_root(None, "/backend/src/routes.js"), "/backend/src/routes.js")
        root = "C:/code/my shop" if WINDOWS else "/srv/code/my shop"
        self.assertEqual(slices.under_root(root, "/backend/src/routes.js"), f"{root}/backend/src/routes.js")
        self.assertEqual(slices.under_root(self.proj, "/backend/src/app.js"), f"{self.proj}/backend/src/app.js")
        self.assertTrue(Path(slices.under_root(self.proj, "/backend/src/app.js")).is_file())


if __name__ == "__main__":
    unittest.main()
