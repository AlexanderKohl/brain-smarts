"""Session start hook: syncs origin without merging, hears upstream on the skill-exchange cadence
(SMART-RULE-0034, SMART-RULE-0032), speaks in the host's SessionStart shape and never fails a session.

Without `--background-sync` the sync runs inside the hook, as on a host that has no per-prompt hook
(Codex today). With it the sync is a background job (shared_sync.py), a real process of its own
here, and the per-prompt hook's report passes on what it finds (BackgroundSyncTest).

Fictional repositories in temporary folders only (SMART-RULE-0008)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "scripts"))
sys.path.insert(0, str(HERE / "tests"))
import background  # noqa: E402
import hooks  # noqa: E402
import shared_sync  # noqa: E402
from test_background import wait_for_end  # noqa: E402  (the function only: its test classes run once)

IDENTITY = ["-c", "user.name=Example Writer", "-c", "user.email=writer@example.com"]
NOW = "2026-01-20T09:00:00+10:00"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *IDENTITY, *args], cwd=repo, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout.strip()


def commit(repo: Path, name: str, text: str = "x\n") -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change " + name)


class Brain:
    """A brain root with an origin, a second clone that pushes to it, and an upstream."""

    def __init__(self, base: Path):
        self.root, self.origin, self.other, self.upstream = (base / n for n in ("brain", "origin.git", "other", "up.git"))
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        (self.root / "shared").mkdir()
        (self.root / ".gitignore").write_text("memory/\n.claude/\n", encoding="utf-8")
        commit(self.root, "CONTRACT.md", "fictional contract\n")
        git(base, "clone", "-q", "--bare", str(self.root), str(self.origin))
        git(base, "clone", "-q", "--bare", str(self.root), str(self.upstream))
        git(self.root, "remote", "add", "origin", str(self.origin))
        git(self.root, "fetch", "-q", "origin")
        git(self.root, "branch", "-q", "--set-upstream-to=origin/main")
        git(base, "clone", "-q", str(self.origin), str(self.other))

    def push_from_other(self, name: str) -> None:
        commit(self.other, name)
        git(self.other, "push", "-q", "origin", "main")

    def head(self) -> str:
        return git(self.root, "rev-parse", "HEAD")

    def state(self) -> Path:
        return self.root / "memory" / "skills" / "skill-exchange" / "state.json"


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Brain(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_all_current_says_nothing(self):
        self.assertEqual(hooks.session_start(self.brain.root, now=NOW), "")
        self.assertEqual(hooks.session_start_output(""), "")

    def test_untracked_files_keep_the_message_silent(self):
        (self.brain.root / "scratch.txt").write_text("someone else", encoding="utf-8")
        self.assertEqual(hooks.session_start(self.brain.root, now=NOW), "")
        record = Path(git(self.brain.root, "rev-parse", "--absolute-git-dir")) / hooks.UNTRACKED
        self.assertEqual(record.read_text(encoding="utf-8"), "scratch.txt")

    def test_resume_keeps_the_sessions_own_snapshot(self):
        hooks.session_start(self.brain.root, now=NOW)
        (self.brain.root / "mine.txt").write_text("made in the session", encoding="utf-8")
        hooks.session_start(self.brain.root, now=NOW, source="resume")
        record = Path(git(self.brain.root, "rev-parse", "--absolute-git-dir")) / hooks.UNTRACKED
        self.assertNotIn("mine.txt", record.read_text(encoding="utf-8"))

    def test_behind_only_is_fast_forwarded(self):
        self.brain.push_from_other("notes.md")
        message = hooks.session_start(self.brain.root, now=NOW)
        self.assertEqual(self.brain.head(), git(self.brain.origin, "rev-parse", "main"))
        self.assertIn("fast-forwarded 1 commit(s)", message)

    def test_diverged_is_reported_and_left_unchanged(self):
        self.brain.push_from_other("theirs.md")
        commit(self.brain.root, "mine.md")
        before = self.brain.head()
        message = hooks.session_start(self.brain.root, now=NOW)
        self.assertEqual(self.brain.head(), before)
        self.assertIn("diverged", message)
        self.assertIn("first reply", message)

    def test_unreachable_origin_is_one_line_and_the_hook_exits_0(self):
        """The hook as a host without a per-prompt hook runs it: the line is in the start's own output."""
        git(self.brain.root, "remote", "set-url", "origin", str(Path(self.tmp.name) / "missing.git"))
        run = subprocess.run([sys.executable, str(HERE / "scripts" / "hooks.py"), "session-start",
                              "--root", str(self.brain.root)], capture_output=True, text=True,
                             encoding="utf-8", stdin=subprocess.DEVNULL)
        self.assertEqual(run.returncode, 0, run.stderr)
        output = json.loads(run.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "SessionStart")
        self.assertIn("unreachable", output["additionalContext"])

    def test_an_error_becomes_a_line_and_exit_0(self):
        run = subprocess.run([sys.executable, str(HERE / "scripts" / "hooks.py"), "session-start",
                              "--root", str(Path(self.tmp.name) / "no-such-brain")], capture_output=True,
                             text=True, encoding="utf-8", stdin=subprocess.DEVNULL)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("could not", json.loads(run.stdout)["hookSpecificOutput"]["additionalContext"])


class BackgroundSyncTest(unittest.TestCase):
    """`--background-sync`: the start does not wait, and a later prompt hears what the job found."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Brain(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, thread: str = "thread-a") -> str:
        return hooks.session_start(self.brain.root, now=NOW, background_sync=thread)

    def test_the_start_does_not_wait_and_the_thread_that_started_it_hears_of_the_fast_forward_once(self):
        self.brain.push_from_other("notes.md")
        before = self.brain.head()
        with mock.patch.object(shared_sync.sync, "sync_one", side_effect=AssertionError("the start synced itself")):
            self.assertEqual(self.start(), "")                                      # nothing to say, nothing fetched here
        with mock.patch.object(background, "running", return_value=True):           # a second thread starts meanwhile
            self.assertEqual(shared_sync.in_background(self.brain.root), [])
        record = wait_for_end(self.brain.root, *shared_sync.JOB)
        self.assertEqual((record["exit"], record["thread"]), (shared_sync.NEWS, "thread-a"),
                         Path(record["log"]).read_text(encoding="utf-8"))
        self.assertNotEqual(self.brain.head(), before)
        self.assertEqual(self.brain.head(), git(self.brain.origin, "rev-parse", "main"))
        self.assertEqual(background.report(self.brain.root, "thread-b"), "")        # not another thread's news
        told = background.report(self.brain.root, "thread-a")
        self.assertIn("re-read any brain file you read before this prompt", told)
        self.assertIn("mechanics: updated – fast-forwarded 1 commit(s)", told)
        self.assertEqual(background.report(self.brain.root, "thread-a"), "")        # once

    def test_all_current_ends_quietly(self):
        self.assertEqual(self.start(), "")
        record = wait_for_end(self.brain.root, *shared_sync.JOB)
        self.assertEqual((record["state"], record["exit"]), ("done", 0))
        self.assertEqual(background.report(self.brain.root, "thread-a"), "")

    def test_while_the_job_runs_nothing_is_said_not_even_to_the_thread_that_started_it(self):
        self.assertEqual(self.start(), "")
        with mock.patch.object(background, "state", return_value="running"):      # the first prompt comes at once
            self.assertEqual(background.report(self.brain.root, "thread-a"), "")
            self.assertEqual(background.report(self.brain.root), "")             # nor to a thread nobody names
        wait_for_end(self.brain.root, *shared_sync.JOB)

    def test_a_fast_forward_its_thread_has_not_heard_of_survives_the_start_of_another_thread(self):
        self.brain.push_from_other("notes.md")
        self.assertEqual(self.start("thread-a"), "")
        self.assertEqual(wait_for_end(self.brain.root, *shared_sync.JOB)["exit"], shared_sync.NEWS)
        self.assertEqual(self.start("thread-b"), "")                               # before thread-a prompts again
        record = wait_for_end(self.brain.root, *shared_sync.JOB)
        self.assertEqual((record["state"], record["thread"]), ("done", "thread-b"))
        self.assertEqual(background.report(self.brain.root, "thread-b"), "")        # thread-b started up to date
        told = background.report(self.brain.root, "thread-a")
        self.assertIn("re-read any brain file you read before this prompt", told)
        self.assertIn("mechanics: updated – fast-forwarded 1 commit(s)", told)
        self.assertEqual(background.report(self.brain.root, "thread-a"), "")        # once
        kept = lambda: sorted(p.name for p in (self.brain.root / background.FOLDER).glob("sync-shared-checkout-*"))
        self.assertEqual(len(kept()), 2, kept())                                    # its record and its log, told
        self.assertEqual(self.start("thread-c"), "")
        wait_for_end(self.brain.root, *shared_sync.JOB)
        self.assertEqual(kept(), [])                                                # a told one goes at the next start

    def test_a_repository_that_needs_attention_is_reported_at_the_next_prompt_of_any_thread(self):
        self.brain.push_from_other("theirs.md")
        commit(self.brain.root, "mine.md")
        before = self.brain.head()
        self.assertEqual(self.start(), "")
        record = wait_for_end(self.brain.root, *shared_sync.JOB)
        self.assertEqual((record["state"], record["exit"]), ("ended", shared_sync.ATTENTION))   # not a failed job
        self.assertEqual(self.brain.head(), before)
        told = background.report(self.brain.root, "any-thread")
        self.assertIn("needs attention (SMART-RULE-0034)", told)
        self.assertIn("mechanics: diverged", told)
        for wrong in ("FAILED", "fix the cause", "shared_sync.py", "committed locally"):
            self.assertNotIn(wrong, told)
        self.assertEqual(background.report(self.brain.root, "any-thread"), "")      # once

    def test_commits_not_pushed_are_news_and_not_a_failure(self):
        commit(self.brain.root, "mine.md")
        self.assertEqual(self.start(), "")
        self.assertEqual(wait_for_end(self.brain.root, *shared_sync.JOB)["exit"], shared_sync.NEWS)
        self.assertIn("mechanics: ahead", background.report(self.brain.root, "thread-a"))

    def test_with_the_flag_an_unreachable_origin_never_fails_the_hook_and_is_reported_at_the_next_prompt(self):
        git(self.brain.root, "remote", "set-url", "origin", str(Path(self.tmp.name) / "missing.git"))
        run = subprocess.run([sys.executable, str(HERE / "scripts" / "hooks.py"), "session-start",
                              "--root", str(self.brain.root), hooks.BACKGROUND_SYNC], capture_output=True, text=True,
                             encoding="utf-8", input=json.dumps({"session_id": "thread-h", "source": "startup"}))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("unreachable", run.stdout)                                 # the start did not wait for it
        record = wait_for_end(self.brain.root, *shared_sync.JOB)
        self.assertEqual(record["thread"], "thread-h")                              # the thread the hook input names
        told = background.report(self.brain.root)
        self.assertIn("mechanics: unreachable", told)
        self.assertIn("work on only after the owner agrees", told)

    def test_an_owner_who_follows_upstream_is_synced_inside_the_hook_all_the_same(self):
        import upstream_merge
        self.brain.push_from_other("theirs.md")
        commit(self.brain.root, "mine.md")
        with mock.patch.object(upstream_merge, "following", return_value=True), \
                mock.patch.object(upstream_merge, "merge_all", return_value=[]), \
                mock.patch.object(shared_sync, "in_background", side_effect=AssertionError("started a job")):
            self.assertIn("mechanics: diverged", self.start())


class UpstreamTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Brain(Path(self.tmp.name))
        git(self.brain.root, "remote", "add", "upstream", str(self.brain.upstream))
        (self.brain.root / "memory").mkdir()
        # The owner answered SETUP B4 "no": the report, not the merge (test_upstream_merge.py covers the rest)
        settings = self.brain.root / "memory" / "skills" / "skill-exchange" / "config" / "settings.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"follow_upstream": False}), encoding="utf-8")
        work =Path(self.tmp.name) / "up-work"
        git(Path(self.tmp.name), "clone", "-q", str(self.brain.upstream), str(work))
        commit(work, "CONTRACT.md", "a governance change\n")
        commit(work, "shared/skills/example/SKILL.md", "a skill change\n")
        git(work, "push", "-q", "origin", "main")

    def tearDown(self):
        self.tmp.cleanup()

    def test_upstream_ahead_is_counted_never_merged_and_the_check_is_recorded(self):
        before = self.brain.head()
        message = hooks.session_start(self.brain.root, now=NOW)
        self.assertEqual(self.brain.head(), before)
        self.assertIn("2 upstream commit(s) not in HEAD", message)
        self.assertIn("1 touch protected governance paths", message)
        self.assertIn("git -C", message)
        self.assertEqual(json.loads(self.brain.state().read_text(encoding="utf-8"))["last_checked"], NOW)

    def test_cadence_not_due_means_no_fetch(self):
        self.brain.state().parent.mkdir(parents=True, exist_ok=True)
        self.brain.state().write_text(json.dumps({"last_checked": "2026-01-18T09:00:00+10:00"}), encoding="utf-8")
        self.assertEqual(hooks.session_start(self.brain.root, now=NOW), "")
        refs = git(self.brain.root, "for-each-ref", "--format=%(refname)", "refs/remotes/upstream")
        self.assertEqual(refs, "")


class EventsTest(unittest.TestCase):
    def test_host_settings_hold_startup_resume_and_compact(self):
        start = hooks.host_settings()["hooks"]["SessionStart"]
        self.assertEqual({entry["matcher"] for entry in start}, {"startup", "resume", "compact"})
        commands = {entry["matcher"]: entry["hooks"][0]["command"] for entry in start}
        # A host whose settings hold the per-prompt hook starts the sync as a job: that hook reports it.
        self.assertTrue(commands["startup"].endswith("hooks.py\" session-start --background-sync"))
        self.assertEqual(commands["startup"], commands["resume"])
        self.assertTrue(commands["compact"].endswith("hooks.py\" post-compact"))

    def test_a_host_without_the_per_prompt_hook_keeps_the_sync_inside_the_session_start(self):
        """Codex runs the session-start and compaction hooks and no per-prompt hook (host_wiring_files.py):
        nothing there would pass on a background job's result, so its command carries no flag."""
        import host_wiring_files
        starts = [command for event, _m, command, sub in host_wiring_files.codex_hooks(hooks.ROOT) if sub == "session-start"]
        self.assertEqual(len(starts), 2)
        for command in starts:
            self.assertTrue(command.endswith("hooks.py\" session-start"), command)
        listed = [e for e in hooks.brain_events() if e.get("claude_code") != "UserPromptSubmit"]
        alone = hooks.host_settings(listed)["hooks"]["SessionStart"]
        self.assertTrue(all(hooks.BACKGROUND_SYNC not in entry["hooks"][0]["command"] for entry in alone))

    def test_install_writes_the_host_settings_and_keeps_other_keys(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".claude").mkdir()
            (root / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": []}}),
                                                            encoding="utf-8")
            hooks.install(root)
            written = json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(written["permissions"], {"allow": []})
            self.assertIn("SessionStart", written["hooks"])


if __name__ == "__main__":
    unittest.main()
