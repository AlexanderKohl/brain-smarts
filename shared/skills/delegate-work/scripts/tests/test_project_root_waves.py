"""Behavioural tests for next-wave under a card's project_root and the dry-run checks
(card CARD-20261211-030844, slice S3: T1, T3-T6, T11, T13, T14, T16, T18).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_project_root_waves.py"

Reuses the fixtures of test_next_wave.py. Every path is invented or a temporary folder.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_next_wave as nw  # noqa: E402  (the module, so its tests are not collected twice)
from test_cards import CARD_REF, REVIEW_REF  # noqa: E402

import cards  # noqa: E402
import waves  # noqa: E402

CARD_ID = nw.CARD_ID
SENTENCE = ("Paths that begin with `{}` are absolute and are used as written; only the other paths that begin "
            "with `/` are relative to the brain root.")


def project_sections(names: tuple[str, ...] = ("routes",)) -> dict:
    """One slice per name: writes /backend/src/<name>.js, tests /backend/tests/<name>.test.js, reads app.js."""
    blocks, surface = [], []
    for n, name in enumerate(names, 1):
        blocks.append(f"### S{n} Part {n}\n\n```slice\nobjective: Build {name}.\nwrites: /backend/src/{name}.js\n"
                      f"tests: /backend/tests/{name}.test.js\ntest_command: npm test -- {name}\nwaits: none\n"
                      f"provides: none\nuses: none\nrung: bounded-judgement\nreads: /backend/src/app.js\n```\n")
        surface.append(f"- changes `/backend/src/{name}.js`")
    return {"Slices": "How the work is cut.\n\n" + "\n".join(blocks), "Surface": "\n".join(surface)}


class ProjectRootWavesTestCase(unittest.TestCase):
    # test_next_wave.NextWaveTestCase's fixture and helpers, borrowed without inheriting its tests.
    cli = nw.NextWaveTestCase.cli
    code_packet = nw.NextWaveTestCase.code_packet
    packet = nw.NextWaveTestCase.packet
    run_path = nw.NextWaveTestCase.run_path
    meta = nw.NextWaveTestCase.meta
    packets = nw.NextWaveTestCase.packets
    card = nw.NextWaveTestCase.card
    open_run = nw.NextWaveTestCase.open_run
    next_wave = nw.NextWaveTestCase.next_wave

    def setUp(self) -> None:
        nw.NextWaveTestCase.setUp(self)
        self.proj_dir = Path(tempfile.mkdtemp(prefix="widget-shop-"))
        self.proj = self.make_proj(self.proj_dir)

    def tearDown(self) -> None:
        shutil.rmtree(self.proj_dir, ignore_errors=True)
        nw.NextWaveTestCase.tearDown(self)

    def make_proj(self, folder: Path) -> str:
        (folder / "backend" / "src").mkdir(parents=True)
        (folder / "backend" / "src" / "app.js").write_text("// app\n", encoding="utf-8")
        return folder.as_posix()

    def project_card(self, proj: str | None = None, names: tuple[str, ...] = ("routes",), **fields) -> Path:
        return self.card(sections=project_sections(names), project_root=proj or self.proj, **fields)

    def snapshot(self, run: str = "RUN-X") -> dict:
        folder = self.root / "temp/delegation/runs" / run
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.iterdir()}

    # ------------------------------------------------------------ C8

    def test_brain_card_packets_unchanged(self) -> None:  # T1, E1
        self.card()
        self.open_run()
        code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.packets("RUN-X"), ["W01.md", "W02.md", "W03.md"])
        for n in (1, 2, 3):
            meta = self.meta(self.run_path(f"W0{n}", "RUN-X"))
            self.assertEqual(meta["write_paths"], [f"/tools/s{n}.py", f"/tools/test_s{n}.py"])
            self.assertEqual(meta["context_refs"][0], CARD_REF)
            self.assertEqual(meta["test_command"], f"python -m unittest tools/test_s{n}.py")
            self.assertNotIn("project_root", meta)
            self.assertNotIn("are absolute and are used as written", self.run_path(f"W0{n}", "RUN-X").read_text(
                encoding="utf-8"))
        self.assertIn("written: W01 S1 (wave 1); W02 S2 (wave 1); W03 S3 (wave 1)", out)
        self.assertNotIn("are absolute and are used as written", out)

    def test_project_card_packet_paths_and_command(self) -> None:  # T3, E3
        self.project_card()
        self.open_run("RUN-X", 1)
        code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        meta = self.meta(self.run_path("W01", "RUN-X"))
        self.assertEqual(meta["write_paths"], [f"{self.proj}/backend/src/routes.js",
                                               f"{self.proj}/backend/tests/routes.test.js"])
        self.assertEqual(meta["context_refs"], [CARD_REF, f"{self.proj}/backend/src/app.js"])
        self.assertEqual(meta["test_command"], f'cd "{self.proj}" && npm test -- routes')
        self.assertIn("written: W01 S1 (wave 1)", out)
        self.assertEqual(len([line for line in out.splitlines() if line.startswith("You are a worker agent")]), 1)

    def test_examples_first_test_writer_under_root(self) -> None:  # T11, E11
        self.project_card(names=("routes", "models"), risk_areas=["stored-data"], examples_first="true")
        self.open_run("RUN-T", 1)
        code, out = self.next_wave(run="RUN-T")
        self.assertEqual(code, 0, out)
        meta = self.meta(self.run_path("W01", "RUN-T"))
        self.assertEqual(meta["card_role"], "test-writer")
        self.assertEqual(meta["write_paths"], [f"{self.proj}/backend/tests/routes.test.js",
                                               f"{self.proj}/backend/tests/models.test.js"])
        self.assertEqual(meta["context_refs"], [CARD_REF, f"{self.proj}/backend/src/app.js"])
        self.assertEqual(meta["test_command"], f'cd "{self.proj}" && npm test -- routes ; '
                                               f'cd "{self.proj}" && npm test -- models')
        self.assertEqual(meta["project_root"], self.proj)

    def test_packet_field_worker_text_and_dispatch_prompt(self) -> None:  # T16, E16
        self.project_card()
        self.open_run("RUN-X", 1)
        code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        packet = self.run_path("W01", "RUN-X")
        meta = self.meta(packet)
        self.assertEqual(meta["project_root"], self.proj)
        keys = list(meta)
        self.assertEqual(keys.index("project_root"), keys.index("card_wave") + 1)
        sentence = SENTENCE.format(self.proj)
        item = [line for line in packet.read_text(encoding="utf-8").splitlines() if line.startswith("2. ")]
        self.assertEqual(len(item), 1)
        self.assertTrue(item[0].endswith(f"Nothing else outside the run folder. {sentence}"), item[0])
        prompt = f"Paths that begin with `/` are relative to that root. {sentence} Read the work packet at"
        self.assertIn(prompt, out)
        code, again = self.cli("dispatch-prompt", "--run", "RUN-X", "--packet", "W01")
        self.assertEqual(code, 0, again)
        self.assertIn(prompt, again)

    def test_root_with_space_accepted(self) -> None:  # T18, E18
        spaced = self.make_proj(self.proj_dir / "my shop")
        self.project_card(spaced)
        code, out = self.cli("check-card", "--card", CARD_REF)
        self.assertEqual(code, 0, out)
        self.assertIn("PASS", out)
        self.open_run("RUN-X", 1)
        code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        meta = self.meta(self.run_path("W01", "RUN-X"))
        self.assertEqual(meta["test_command"], f'cd "{spaced}" && npm test -- routes')
        self.assertEqual(meta["write_paths"][0], f"{spaced}/backend/src/routes.js")

    # ------------------------------------------------------------ C9

    def test_project_card_dry_run_passes(self) -> None:  # T4, E4
        self.project_card()
        self.open_run("RUN-X", 1)
        before = self.snapshot()
        code, out = self.next_wave("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip().splitlines(), ["would write: W01 S1 (wave 1)", "dispatched: none",
                                                    "waiting: none", "done: none"])
        self.assertEqual(self.snapshot(), before)

    def test_missing_read_real_call_is_n08(self) -> None:  # T5, E5
        self.project_card()
        self.open_run("RUN-X", 1)
        (self.proj_dir / "backend" / "src" / "app.js").unlink()
        code, out = self.next_wave()
        self.assertEqual(code, 1)
        self.assertTrue(out.endswith(f"error: next-wave stopped at S1: error: context reference "
                                     f"{self.proj}/backend/src/app.js does not exist"), out)
        self.assertEqual(self.packets("RUN-X"), [])

    def test_missing_read_dry_run_is_n11(self) -> None:  # T6, E6
        self.project_card()
        self.open_run("RUN-X", 1)
        (self.proj_dir / "backend" / "src" / "app.js").unlink()
        before = self.snapshot()
        code, out = self.next_wave("--dry-run")
        self.assertEqual((code, out), (1, f"error: next-wave --dry-run would stop at S1: error: context reference "
                                          f"{self.proj}/backend/src/app.js does not exist"))
        self.assertEqual(self.snapshot(), before)

    def test_dry_run_overlap_is_n11(self) -> None:  # T13, E13
        self.project_card()
        self.open_run("RUN-X", 2)
        routes = f"{self.proj}/backend/src/routes.js"
        code, out = self.code_packet(routes, "--no-card", "hand-written", run="RUN-X")
        self.assertEqual(code, 0, out)
        code, out = self.next_wave("--dry-run")
        self.assertEqual((code, out), (1, f"error: next-wave --dry-run would stop at S1: error: {routes} overlaps "
                                          f"{routes}, already named by W01; split the work so no two packets change "
                                          "the same file, or give one worker its own worktree"))
        self.assertEqual(self.packets("RUN-X"), ["W01.md"])

    def test_dry_check_names_planned_short_of_earlier_slice(self) -> None:  # C9 step 2
        # K22 refuses two slices of one card that nest a path, so the check is driven directly here.
        self.project_card()
        self.open_run("RUN-X", 2)
        run = self.root / "temp/delegation/runs/RUN-X"
        folder, routes = f"{self.proj}/backend/src", f"{self.proj}/backend/src/routes.js"
        waves._dry_check(self.root, run, "S1", [routes], [CARD_REF], [])
        with self.assertRaises(SystemExit) as caught:
            waves._dry_check(self.root, run, "S2", [routes], [CARD_REF], [("W01", [folder])])
        self.assertEqual(caught.exception.code, f"error: next-wave --dry-run would stop at S2: error: {routes} overlaps "
                                                f"{folder}, already named by W01; split the work so no two packets "
                                                "change the same file, or give one worker its own worktree")

    # ------------------------------------------------------------ C5 through next-wave

    def test_edited_root_refused_by_prepare_before_n07(self) -> None:  # T14, E14
        path = self.project_card()
        self.open_run()
        self.assertEqual(self.next_wave()[0], 0)
        old = self.meta(self.run_path("W01", "RUN-X"))["card_hash"]
        other = self.make_proj(self.proj_dir / "other")
        cards.rewrite_front_matter(path, nw.NOW, project_root=other)
        fields, body, _ = cards.load_card(self.root, CARD_REF)
        new = cards.spec_hash(fields, body)
        self.assertNotEqual(new, fields["checked_hash"])
        code, out = self.next_wave()
        self.assertEqual((code, out), (1, f"error: card {CARD_ID} changed since check-card (hash {old} vs {new}): "
                                          "run check-card and paper-check again"))
        code, out = self.cli("check-card", "--card", CARD_REF)
        self.assertEqual(code, 0, out)
        self.assertIn("WARN paper check cleared", out)
        self.assertIn(new, out)
        code, out = self.next_wave()
        self.assertEqual((code, out), (1, f"error: card {CARD_ID} has not passed paper-check (verdict none)"))
        self.assertEqual(self.packets("RUN-X"), ["W01.md"])
        self.assertEqual(self.cli("paper-check", "--card", CARD_REF, "--model", "opus", "--verdict", "pass",
                                  "--result", REVIEW_REF)[0], 0)
        code, out = self.next_wave()
        self.assertEqual((code, out), (1, f"error: run RUN-X holds W01 for card {CARD_ID} at hash {old}; the card is "
                                          f"now at hash {new}: open a new run for it"))
        self.assertEqual(self.packets("RUN-X"), ["W01.md"])


if __name__ == "__main__":
    unittest.main()
