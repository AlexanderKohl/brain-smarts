"""The eval-b preflight checks: pointer files and knowledge claims."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import checks_b  # noqa: E402


class PointerTest(unittest.TestCase):
    def test_rule_id_in_a_pointer_fails(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "CLAUDE.md").write_text("Read /CONTRACT.md. SMART-RULE-0009 says commit.\n", encoding="utf-8")
            (root / "AGENTS.md").write_text("Read /CONTRACT.md.\n", encoding="utf-8")
            errors = []
            checks_b.validate_pointer_files(root, errors)
            self.assertEqual(len(errors), 1)
            self.assertIn("CLAUDE.md", errors[0])


class ProvenanceTest(unittest.TestCase):
    def test_added_line_citing_a_source_needs_a_status(self):
        with tempfile.TemporaryDirectory() as d:
            memory = Path(d) / "memory"
            node = memory / "projects" / "x"
            node.mkdir(parents=True)
            subprocess.run(["git", "init", "-q"], cwd=memory, check=True)
            (node / "KNOWLEDGE.md").write_text("# Knowledge\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=memory, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"], cwd=memory, check=True)
            (node / "KNOWLEDGE.md").write_text("# Knowledge\n- Bank account changed (/memory/sources/s-1.md)\n"
                                               "- Grout is charcoal (/memory/sources/s-2.md, verified by the owner 2026-09-20)\n",
                                               encoding="utf-8")
            errors = []
            checks_b.validate_knowledge_provenance(Path(d), errors)
            self.assertEqual(len(errors), 1)
            self.assertIn("without an evidence status", errors[0])


class CheckedWhenWrittenTest(unittest.TestCase):
    """CONTRACT 5.2: a commit that adds `unverified` to knowledge draws a warning and is not refused; the
    check of a source-citing line is the one it was; no review date is looked at."""

    OLD = ("# Knowledge\n"
           "- Price: $465,000 (as of 2026-09-20; review by 2026-09-25; unverified against the order)\n"
           "- Site manager: Rowan Ashdale (as of 2026-09-20; review by 2026-09-25)\n")
    KNOWLEDGE = "projects/x/KNOWLEDGE.md"

    def memory(self, d: str, files: dict[str, str]) -> Path:
        memory = Path(d) / "memory"
        for rel, text in files.items():
            (memory / rel).parent.mkdir(parents=True, exist_ok=True)
            (memory / rel).write_text(text, encoding="utf-8")
        git = lambda *a: subprocess.run(["git", *a], cwd=memory, check=True, capture_output=True)
        git("init", "-q")
        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "start")
        return memory

    def errors(self, d: str, subjects: bool = False) -> list[str]:
        found: list[str] = []
        checks_b.validate_knowledge_provenance(Path(d), found, subjects=subjects)
        return found

    def warnings(self, d: str, subjects: bool = False) -> list[str]:
        found: list[str] = []
        checks_b.warn_new_unverified(Path(d), found, subjects=subjects)
        return found

    def test_a_passed_review_date_refuses_nothing_and_draws_no_warning(self):
        with tempfile.TemporaryDirectory() as d:
            memory = self.memory(d, {self.KNOWLEDGE: self.OLD})
            (memory / self.KNOWLEDGE).write_text(self.OLD + "- Tiles: 40 boxes (as of 2026-09-20; review by 2026-09-25)\n",
                                                 encoding="utf-8")
            self.assertEqual(self.errors(d), [])
            self.assertEqual(self.warnings(d), [])
            self.assertFalse(hasattr(checks_b, "validate_knowledge_review_dates"))

    def test_a_new_unverified_claim_draws_a_warning_and_no_error(self):
        with tempfile.TemporaryDirectory() as d:
            memory = self.memory(d, {self.KNOWLEDGE: self.OLD})
            (memory / self.KNOWLEDGE).write_text(self.OLD + "- Grout is charcoal (unverified)\n", encoding="utf-8")
            self.assertEqual(self.errors(d), [])
            self.assertEqual(self.warnings(d), [f"/memory/{self.KNOWLEDGE}: {checks_b.NEW_UNVERIFIED}"])

    def test_the_check_of_a_source_citing_line_is_the_one_it_was(self):
        with tempfile.TemporaryDirectory() as d:
            memory = self.memory(d, {self.KNOWLEDGE: self.OLD})
            (memory / self.KNOWLEDGE).write_text(
                self.OLD + "- Bank account changed (/memory/sources/s-1.md)\n"
                           "- Sealer: two coats (/memory/sources/s-2.md, unverified)\n"
                           "- Grout is charcoal (/memory/sources/s-3.md, verified by the owner 2026-09-20)\n", encoding="utf-8")
            errors = self.errors(d)
            self.assertEqual(errors, [f"/memory/{self.KNOWLEDGE}: new knowledge cites a source without an evidence status "
                                      "(unverified, or verified by ...) (CONTRACT 11.6)"])   # the first line only, as before
            self.assertEqual(len(self.warnings(d)), 1)                                       # the second line only

    def test_an_old_unverified_claim_may_be_edited_confirmed_or_superseded(self):
        with tempfile.TemporaryDirectory() as d:
            memory = self.memory(d, {self.KNOWLEDGE: self.OLD})
            path = memory / self.KNOWLEDGE
            path.write_text(self.OLD.replace("; review by 2026-09-25", ""), encoding="utf-8")   # the migration
            self.assertEqual(self.warnings(d), [])
            path.write_text(self.OLD.replace("unverified against the order", "verified by the owner 2026-10-01"), encoding="utf-8")
            self.assertEqual(self.warnings(d), [])
            first = self.OLD.splitlines()[1]
            path.write_text(self.OLD.replace(first, f"- ~~{first[2:]}~~ (superseded 2026-10-01 by the line below)\n"
                                                    "- Price: $470,000 (as of 2026-10-01, verified by the owner 2026-10-01)"),
                            encoding="utf-8")
            self.assertEqual(self.warnings(d), [])
            self.assertEqual(self.errors(d), [])

    def test_a_claim_moved_to_another_file_is_not_new_and_one_more_is(self):
        with tempfile.TemporaryDirectory() as d:
            memory = self.memory(d, {self.KNOWLEDGE: self.OLD, "projects/y/KNOWLEDGE.md": "# Knowledge\n"})
            lines = self.OLD.splitlines(keepends=True)
            (memory / self.KNOWLEDGE).write_text(lines[0] + lines[2], encoding="utf-8")
            (memory / "projects/y/KNOWLEDGE.md").write_text("# Knowledge\n" + lines[1], encoding="utf-8")
            self.assertEqual(self.warnings(d), [])
            (memory / "projects/y/KNOWLEDGE.md").write_text("# Knowledge\n" + lines[1] + "- Grout: unverified\n", encoding="utf-8")
            warnings = self.warnings(d)
            self.assertEqual(len(warnings), 1)
            self.assertIn("/memory/projects/y/KNOWLEDGE.md", warnings[0])

    def test_a_merge_does_not_count_what_the_other_side_already_committed(self):
        with tempfile.TemporaryDirectory() as d:
            memory = self.memory(d, {self.KNOWLEDGE: self.OLD, "projects/y/KNOWLEDGE.md": "# Knowledge\n"})
            git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                                            cwd=memory, check=True, capture_output=True)
            git("checkout", "-q", "-b", "other")
            (memory / "projects/y/KNOWLEDGE.md").write_text("# Knowledge\n- Grout is charcoal (unverified)\n", encoding="utf-8")
            git("commit", "-q", "-am", "theirs")
            git("checkout", "-q", "-")
            (memory / self.KNOWLEDGE).write_text(self.OLD + "- Tiles: 40 boxes (verified by the owner 2026-10-01)\n", encoding="utf-8")
            git("commit", "-q", "-am", "ours")
            git("merge", "--no-commit", "--no-ff", "other")
            self.assertEqual(self.warnings(d), [])
            (memory / self.KNOWLEDGE).write_text(
                self.OLD + "- Tiles: 40 boxes (verified by the owner 2026-10-01)\n- Sealer: two coats (unverified)\n", encoding="utf-8")
            warnings = self.warnings(d)
            self.assertEqual(len(warnings), 1)
            self.assertIn(f"/memory/{self.KNOWLEDGE}", warnings[0])

    def test_what_the_count_does_not_see(self):
        """Two limits the skill names: the word in another sense is counted, and one confirmed claim hides one new one."""
        with tempfile.TemporaryDirectory() as d:
            memory = self.memory(d, {self.KNOWLEDGE: self.OLD})
            (memory / self.KNOWLEDGE).write_text(self.OLD + "- An unverified account cannot send.\n", encoding="utf-8")
            self.assertEqual(len(self.warnings(d)), 1)
            (memory / self.KNOWLEDGE).write_text(
                self.OLD.replace("unverified against the order", "verified by the owner 2026-10-01")
                + "- Grout is charcoal (unverified)\n", encoding="utf-8")
            self.assertEqual(self.warnings(d), [])

    def test_a_removed_line_that_looks_like_a_file_name_keeps_the_count_with_its_file(self):
        with tempfile.TemporaryDirectory() as d:
            memory = self.memory(d, {self.KNOWLEDGE: "# Knowledge\n-- a stray line\n++ another\n- Price: $465,000 (unverified)\n"})
            (memory / self.KNOWLEDGE).write_text("# Knowledge\n++ a third\n- Grout is charcoal (unverified)\n", encoding="utf-8")
            self.assertEqual(self.warnings(d), [])   # one removed, one added
            (memory / self.KNOWLEDGE).write_text(
                "# Knowledge\n++ a third\n- Grout is charcoal (unverified)\n- Sealer: two coats (unverified)\n", encoding="utf-8")
            self.assertEqual(self.warnings(d), [f"/memory/{self.KNOWLEDGE}: {checks_b.NEW_UNVERIFIED}"])

    def test_no_memory_repository_no_warning(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "memory").mkdir()
            self.assertEqual(self.warnings(d), [])


class SubjectFilesTest(unittest.TestCase):
    def test_a_subject_file_is_counted_only_when_asked_and_only_beside_a_knowledge_file(self):
        with tempfile.TemporaryDirectory() as d:
            memory = Path(d) / "memory"
            node = memory / "projects" / "example"
            (node / "knowledge").mkdir(parents=True)
            (node / "KNOWLEDGE.md").write_text("- Subject files: `knowledge/pricing.md`.\n", encoding="utf-8")
            (node / "knowledge" / "pricing.md").write_text("- Start.\n", encoding="utf-8")
            stray = memory / "skills" / "example-access" / "knowledge"
            stray.mkdir(parents=True)
            (stray / "quirk.md").write_text("- Start.\n", encoding="utf-8")
            git = lambda *a: subprocess.run(["git", *a], cwd=memory, check=True, capture_output=True)
            git("init", "-q")
            git("add", "-A")
            git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "start")
            (node / "knowledge" / "pricing.md").write_text("- Start.\n- The price is 5 (unverified)\n", encoding="utf-8")
            (stray / "quirk.md").write_text("- Start.\n- The limit is 8,000 characters (unverified)\n", encoding="utf-8")
            warnings: list[str] = []
            checks_b.warn_new_unverified(Path(d), warnings)
            self.assertEqual(warnings, [])
            checks_b.warn_new_unverified(Path(d), warnings, subjects=True)
            self.assertEqual(warnings, [f"/memory/projects/example/knowledge/pricing.md: {checks_b.NEW_UNVERIFIED}"])

    def test_a_line_added_to_a_subject_file_needs_its_evidence_status(self):
        with tempfile.TemporaryDirectory() as d:
            memory = Path(d) / "memory"
            node = memory / "projects" / "example"
            (node / "knowledge").mkdir(parents=True)
            (node / "KNOWLEDGE.md").write_text("- Index.\n", encoding="utf-8")
            (node / "knowledge" / "pricing.md").write_text("- Start.\n", encoding="utf-8")
            git = lambda *a: subprocess.run(["git", *a], cwd=memory, check=True, capture_output=True)
            git("init", "-q")
            git("add", "-A")
            git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "start")
            (node / "knowledge" / "pricing.md").write_text("- Start.\n- From the quote (/memory/sources/quote-1.md).\n", encoding="utf-8")
            errors = []
            checks_b.validate_knowledge_provenance(Path(d), errors)
            self.assertEqual(errors, [])
            checks_b.validate_knowledge_provenance(Path(d), errors, subjects=True)
            self.assertEqual(len(errors), 1)
            self.assertIn("projects/example/knowledge/pricing.md: new knowledge cites a source", errors[0])

if __name__ == "__main__":
    unittest.main()
