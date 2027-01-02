"""recall.py: one command finds a fact wherever the brain keeps it, ignore files or not.

Each test builds a throwaway brain in a temporary folder: a mechanics root with CONTRACT.md, a
memory and a library inside it, and a project repository beside it that a pointer node names.
Every name and value is invented.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import recall  # noqa: E402

DOC = "---\nid: {id}\ntitle: {id}\ncontract: /CONTRACT.md\n---\n\n# {id}\n\n"


class RecallTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "brain"
        self.repos = self.base / "repos"
        self.put("CONTRACT.md", "# Contract\n")
        self.put(".gitignore", "memory/\nlibrary/\ntemp/\n")
        self.put("memory/OWNER.md", f"---\nowner_name: Example Owner\nproject_repos_root: {self.repos.as_posix()}\n---\n")

    def put(self, rel: str, text: str, base: Path | None = None) -> Path:
        path = (base or self.root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    def recall(self, *argv: str) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = recall.main([*argv, "--root", str(self.root)])
            except SystemExit as exc:  # argparse's usage error
                code = exc.code
        return code, out.getvalue() + err.getvalue()

    def test_history_and_handover_files_are_searched(self) -> None:
        self.put("memory/projects/orchard/STATE-HISTORY.md", DOC.format(id="h") + "## Moved\n\nThe zephyrine relay is reachable.\n")
        self.put("memory/projects/orchard/HANDOVER-north.md", DOC.format(id="n") + "Zephyrine notes live here.\n")
        code, out = self.recall("zephyrine")
        self.assertEqual(code, 0, out)
        self.assertIn("/memory/projects/orchard/STATE-HISTORY.md", out)
        self.assertIn("/memory/projects/orchard/HANDOVER-north.md", out)

    def test_memory_and_library_are_searched_though_gitignore_lists_them(self) -> None:
        self.put("memory/KNOWLEDGE.md", DOC.format(id="k") + "- the quillfeather account\n")
        self.put("library/skills/kite/SKILL.md", DOC.format(id="s") + "Use quillfeather for this.\n")
        code, out = self.recall("quillfeather")
        self.assertEqual(code, 0, out)
        self.assertIn("/memory/KNOWLEDGE.md", out)
        self.assertIn("/library/skills/kite/SKILL.md", out)

    def test_every_term_on_one_line_unless_any(self) -> None:
        self.put("notes.md", "alpha and beta together\nalpha alone\nbeta alone\n")
        code, out = self.recall("alpha", "beta")
        self.assertEqual(code, 0, out)
        self.assertIn("alpha and beta together", out)
        self.assertNotIn("alpha alone", out)
        code, out = self.recall("alpha", "beta", "--any")
        self.assertEqual(code, 0, out)
        for line in ("alpha and beta together", "alpha alone", "beta alone"):
            self.assertIn(line, out)

    def test_case_does_not_matter(self) -> None:
        self.put("notes.txt", "The MARBLEWOOD key is filed.\n")
        code, out = self.recall("marbleWood")
        self.assertEqual(code, 0, out)
        self.assertIn("MARBLEWOOD", out)

    def test_the_cap_and_its_last_line(self) -> None:
        self.put("notes.md", "".join(f"cobalt line {i}\n" for i in range(1, 51)))
        code, out = self.recall("cobalt")
        self.assertEqual(code, 0, out)
        last = out.strip().splitlines()[-1]
        self.assertEqual(out.count("cobalt line"), 40)
        self.assertIn("40 of 50 hits shown", last)
        self.assertIn("add a term", last)
        code, out = self.recall("cobalt", "--max", "5")
        self.assertEqual(out.count("cobalt line"), 5)
        self.assertIn("5 of 50 hits shown", out.strip().splitlines()[-1])

    def test_kinds_come_in_order_of_authority_then_by_path(self) -> None:
        files = {
            "zz/other.md": "other", "b/tasks/open/T-1.md": "task", "b/LOG.md": "log",
            "b/STATE-HISTORY.md": "history", "b/HANDOVER-x.md": "handover", "b/STATE.md": "state",
            "b/RULES.md": "rules", "shared/skills/kite/SKILL.md": "skill", "b/knowledge/zeta.md": "knowledge zeta",
            "a/KNOWLEDGE.md": "knowledge a",
        }
        for rel, word in files.items():
            self.put(rel, f"umberlight {word}\n")
        code, out = self.recall("umberlight")
        self.assertEqual(code, 0, out)
        order = ["/a/KNOWLEDGE.md", "/b/knowledge/zeta.md", "/shared/skills/kite/SKILL.md", "/b/RULES.md",
                 "/b/STATE.md", "/b/HANDOVER-x.md", "/b/STATE-HISTORY.md", "/b/LOG.md", "/b/tasks/open/T-1.md",
                 "/zz/other.md"]
        positions = [out.index(path + "\n") for path in order]
        self.assertEqual(positions, sorted(positions), out)

    def test_each_hit_names_its_line_and_nearest_heading(self) -> None:
        self.put("memory/KNOWLEDGE.md", "# Top\n\n## Access\n\nplain\n\n```\n## not a heading\n```\n\nthe saffronite login\n")
        code, out = self.recall("saffronite")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"\n\s*11\s+\[## Access\]\s+the saffronite login")

    def test_an_unverified_claim_in_a_knowledge_file_is_marked(self) -> None:
        self.put("memory/projects/orchard/KNOWLEDGE.md",
                 "## Prices\n\n- larkspur price 5 (as of 2026-09-20, unverified against the order)\n"
                 "- larkspur supplier is named (verified by the owner 2026-09-20)\n"
                 "- ~~larkspur price 4 (unverified)~~ (superseded 2026-09-20)\n\n"
                 "## Audit (unverified analysis)\n\n- larkspur margin is 12 %\n")
        self.put("memory/projects/orchard/LOG.md", "larkspur figures still unverified\n")
        code, out = self.recall("larkspur")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"\]  UNVERIFIED  - larkspur price 5")
        self.assertRegex(out, r"\]  UNVERIFIED  - larkspur margin")
        self.assertRegex(out, r"\]  - larkspur supplier")
        self.assertRegex(out, r"\]  - ~~larkspur price 4")
        self.assertRegex(out, r"\]  larkspur figures still unverified")      # a log is not a knowledge file
        self.assertIn("2 marked UNVERIFIED", out.strip().splitlines()[-1])
        self.put("notes.md", "plain saffronwood\n")
        self.assertNotIn("UNVERIFIED", self.recall("saffronwood")[1])

    def test_a_long_line_is_cut_around_the_term(self) -> None:
        self.put("notes.md", "x" * 1000 + " verdigris " + "y" * 1000 + "\n")
        code, out = self.recall("verdigris")
        hit = next(line for line in out.splitlines() if "verdigris" in line)
        excerpt = hit.split("]", 1)[1].strip()
        self.assertLessEqual(len(excerpt), 240)

    def test_skipped_folders_and_raw(self) -> None:
        for rel in ("node_modules/pkg/README.md", "temp/scratch.md", "memory/raw/2026/01/s/file.md",
                    "boards/index.json", ".git/notes.txt", "sessions/copy/CONTRACT.md", "sessions/copy/notes.md"):
            self.put(rel, "obsidianfern\n")
        code, out = self.recall("obsidianfern")
        self.assertEqual(code, 1, out)
        self.assertTrue(out.strip().splitlines()[-1].startswith("no match in "), out)
        code, out = self.recall("obsidianfern", "--raw")
        self.assertEqual(code, 0, out)
        self.assertIn("/memory/raw/2026/01/s/file.md", out)
        self.assertNotIn("node_modules", out)
        self.assertNotIn("sessions/copy", out)

    def test_a_project_repository_is_found_through_the_pointer(self) -> None:
        self.put("memory/projects/lantern/README.md",
                 "---\nid: lantern\ntype: node_readme\nrepo_url: https://example.com/team/lantern-app.git\n---\n")
        self.put("memory/projects/absent/README.md",
                 "---\nid: absent\ntype: node_readme\nrepo_url: https://example.com/team/absent-app.git\n---\n")
        self.put("lantern-app/brain/KNOWLEDGE.md", DOC.format(id="p") + "The tamarisk endpoint is documented.\n", self.repos)
        self.put("lantern-app/src/notes.md", "tamarisk outside brain\n", self.repos)
        code, out = self.recall("tamarisk")
        self.assertEqual(code, 0, out)
        self.assertIn("lantern-app:brain/KNOWLEDGE.md", out)
        self.assertNotIn("outside brain", out)
        self.assertIn("absent-app", out)  # named as not searched

    def test_unreadable_and_oversized_files_are_counted_not_fatal(self) -> None:
        self.put("notes.md", "ambergris here\n")
        big = self.put("big.json", "ambergris\n")
        with big.open("ab") as handle:
            handle.write(b" " * (recall.MAX_BYTES + 1))
        unreadable = self.put("locked.md", "ambergris\n")
        real_read = recall.read_bytes

        def fake_read(path: Path) -> bytes:
            if path.name == unreadable.name:
                raise PermissionError("denied")
            return real_read(path)

        recall.read_bytes = fake_read
        self.addCleanup(setattr, recall, "read_bytes", real_read)
        code, out = self.recall("ambergris")
        self.assertEqual(code, 0, out)
        self.assertIn("/notes.md", out)
        self.assertIn("2 files not searched", out)
        self.assertIn("/big.json", out)
        self.assertIn("/locked.md", out)

    def test_exit_codes(self) -> None:
        self.put("notes.md", "heliotrope\n")
        self.assertEqual(self.recall("heliotrope")[0], 0)
        code, out = self.recall("nothingmatchesthis")
        self.assertEqual(code, 1)
        self.assertRegex(out.strip().splitlines()[-1], r"^no match in \d+ files$")
        self.assertEqual(self.recall()[0], 2)
        self.assertEqual(self.recall("  ")[0], 2)
        self.assertEqual(self.recall("heliotrope", "--max", "0")[0], 2)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            recall.main(["heliotrope", "--root", str(self.base / "nowhere")])  # no CONTRACT.md there
        self.assertEqual(raised.exception.code, 2)

    def test_an_absent_memory_is_said_and_the_rest_searched(self) -> None:
        import shutil
        shutil.rmtree(self.root / "memory")
        self.put("shared/notes.md", "periwinkle\n")
        code, out = self.recall("periwinkle")
        self.assertEqual(code, 0, out)
        self.assertIn("memory", out.lower())
        self.assertIn("not checked out", out)


if __name__ == "__main__":
    unittest.main()
