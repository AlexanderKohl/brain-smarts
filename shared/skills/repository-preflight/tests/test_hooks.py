"""Hooks from one list: generated host settings match the list, and a swept foreign file is refused."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "scripts"))
import hooks  # noqa: E402


class HooksTest(unittest.TestCase):
    def test_committed_settings_are_generated_from_the_list(self):
        settings = hooks.ROOT / ".claude" / "settings.json"
        if settings.is_file():
            self.assertEqual(json.loads(settings.read_text(encoding="utf-8"))["hooks"], hooks.host_settings()["hooks"])
        else:
            # Only the events the list gives a Claude Code name reach the host: the compaction hooks,
            # the session-start sync and the per-prompt context check, each silent when all is well.
            listed = {e["claude_code"] for e in hooks.brain_events() if e.get("claude_code")}
            self.assertEqual(set(hooks.host_settings()["hooks"]), listed)
            self.assertEqual(listed, {"PreCompact", "SessionStart", "UserPromptSubmit"})
        self.assertEqual(hooks.host_settings(), hooks.host_settings())

    def test_the_context_check_is_wired_once_with_an_absolute_script_path(self):
        prompt = hooks.host_settings()["hooks"]["UserPromptSubmit"]
        script = (hooks.ROOT / "shared/skills/repository-preflight/scripts/hooks.py").as_posix()
        self.assertEqual(prompt, [{"hooks": [{"type": "command",
                                              "command": hooks.host_command(Path(script), "context-check")}]}])
        self.assertIn(f'"{script}" context-check', prompt[0]["hooks"][0]["command"])
        self.assertTrue(Path(script).is_absolute())
        # Once the event list carries its own UserPromptSubmit event, the built-in one is not added again.
        listed = [dict(hooks.CONTEXT_CHECK_EVENT, command="example/hooks.py context-check")]
        original = hooks.EVENTS
        with tempfile.TemporaryDirectory() as d:
            hooks.EVENTS = Path(d) / "events.json"
            hooks.EVENTS.write_text(json.dumps({"events": listed}), encoding="utf-8")
            try:
                self.assertEqual(hooks.brain_events(), listed)
            finally:
                hooks.EVENTS = original

    def test_a_file_untracked_at_session_start_cannot_be_committed(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            (repo / "theirs.md").write_text("another session\n", encoding="utf-8")
            (repo / "mine.md").write_text("this session\n", encoding="utf-8")
            (hooks.git_dir(repo) / hooks.UNTRACKED).write_text("theirs.md", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
            self.assertEqual(hooks.pre_commit(repo), 1)


class FailOpenHostCommandTest(unittest.TestCase):
    """The generated host command, run for real through the shells a host may use: a missing script is
    skipped with a warning and exit 0 (Python alone exits 2, which a host reads as a block); a present
    script runs with its arguments, its sibling modules importable, and keeps its own exit code."""

    def shells(self) -> list[list[str]]:
        found = [[]]                                      # the platform shell (cmd on Windows, sh elsewhere)
        bash = shutil.which("bash")
        if bash and sys.platform == "win32":
            found.append([bash, "-c"])                    # Git Bash, as Claude Code runs hooks on Windows
        return found

    def run_hook(self, shell: list[str], command: str) -> subprocess.CompletedProcess:
        if shell:
            return subprocess.run(shell + [command], capture_output=True, text=True, timeout=60)
        return subprocess.run(command, shell=True, capture_output=True, text=True, timeout=60)

    def setUp(self):
        if not shutil.which("python"):
            self.skipTest("no `python` on PATH, which the generated command names")

    def test_a_missing_script_exits_0_with_a_warning(self):
        with tempfile.TemporaryDirectory() as d:
            command = hooks.host_command(Path(d) / "gone" / "hooks.py", "pre-compact")
            for shell in self.shells():
                result = self.run_hook(shell, command)
                self.assertEqual(result.returncode, 0, (shell, result.stdout, result.stderr))
                self.assertIn("brain hook skipped", result.stdout)
                self.assertIn("hooks.py was not found", result.stdout)

    def test_a_present_script_runs_with_its_arguments_and_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "scripts"
            folder.mkdir()
            (folder / "sibling.py").write_text("WORD = 'example'\n", encoding="utf-8")
            (folder / "hooks.py").write_text(
                "import sys\nimport sibling\nprint(sibling.WORD, sys.argv[1:])\nsys.exit(3)\n", encoding="utf-8")
            command = hooks.host_command(folder / "hooks.py", "post-compact")
            self.assertIn('hooks.py" post-compact', command)          # host_wiring_merge._runs recognises it
            for shell in self.shells():
                result = self.run_hook(shell, command)
                self.assertEqual(result.returncode, 3, (shell, result.stdout, result.stderr))
                self.assertIn("example ['post-compact']", result.stdout)


if __name__ == "__main__":
    unittest.main()
