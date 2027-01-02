"""Compaction hooks: the host settings carry PreCompact and SessionStart[compact] in Claude Code's shape,
pre-compact leaves a marker and closes dispatching, post-compact says what to reload and lists the markers."""
import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "scripts"))
import hooks  # noqa: E402

# Fictional events (SMART-RULE-0008): the shape is what is under test, not the brain's own list.
EVENTS = [
    {"event": "before compaction", "claude_code": "PreCompact", "command": "example/hooks.py pre-compact"},
    {"event": "after compaction", "claude_code": "SessionStart", "matcher": "compact",
     "command": "example/hooks.py post-compact"},
    {"event": "held back", "claude_code": None, "command": "example/hooks.py never"},
]
OFFSET = re.compile(r"[+-]\d\d:\d\d$|Z$")


class HostSettingsShapeTest(unittest.TestCase):
    def test_entries_take_claude_code_shape_and_a_matcher_only_when_the_event_has_one(self):
        self.assertEqual(hooks.host_settings(EVENTS), {"hooks": {
            "PreCompact": [{"hooks": [{"type": "command", "command": hooks.host_command(hooks.ROOT / "example/hooks.py", "pre-compact")}]}],
            "SessionStart": [{"matcher": "compact",
                              "hooks": [{"type": "command", "command": hooks.host_command(hooks.ROOT / "example/hooks.py", "post-compact")}]}],
        }})

    def test_the_brain_list_has_both_compaction_events(self):
        generated = hooks.host_settings()["hooks"]
        self.assertEqual(generated["PreCompact"], [{"hooks": [{"type": "command",
                         "command": hooks.host_command(hooks.ROOT / "shared/skills/repository-preflight/scripts/hooks.py", "pre-compact")}]}])
        self.assertIn({"matcher": "compact", "hooks": [{"type": "command",
                       "command": hooks.host_command(hooks.ROOT / "shared/skills/repository-preflight/scripts/hooks.py", "post-compact")}]},
                      generated["SessionStart"])


class PreCompactTest(unittest.TestCase):
    def test_writes_the_marker_and_names_the_checkpoint_done_command(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            before = datetime.now().astimezone()
            text = hooks.pre_compact({"session_id": "s-0001", "cwd": "/example/copy", "trigger": "auto"}, root=root)
            marker = root / "temp" / "conductor" / "compacted" / "s-0001.json"
            self.assertTrue(marker.is_file())
            record = json.loads(marker.read_text(encoding="utf-8"))
            self.assertEqual(set(record), {"session_id", "at", "cwd", "trigger"})
            self.assertEqual((record["session_id"], record["cwd"], record["trigger"]), ("s-0001", "/example/copy", "auto"))
            self.assertRegex(record["at"], OFFSET)
            self.assertGreaterEqual(datetime.fromisoformat(record["at"]), before.replace(microsecond=0))
            self.assertIn("write the handover now", text)
            self.assertIn(str(marker), text)
            self.assertIn("python shared/skills/delegate-work/scripts/delegation.py checkpoint-done --session s-0001", text)

    def test_empty_stdin_is_said_and_the_message_still_prints(self):
        self.assertEqual(hooks.hook_input(io.StringIO("")), ({}, "no hook input on stdin"))
        self.assertEqual(hooks.hook_input(io.StringIO("not json")), ({}, "the hook input on stdin is not JSON"))
        self.assertEqual(hooks.hook_input(io.StringIO('{"session_id": "s-0002"}')), ({"session_id": "s-0002"}, None))
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            original = (sys.stdin, hooks.marker_root)
            sys.stdin, hooks.marker_root = io.StringIO(""), lambda root=root: root
            raw = io.BytesIO()
            out = io.TextIOWrapper(raw, encoding="utf-8")  # main() reconfigures stdout, which StringIO cannot
            try:
                with contextlib.redirect_stdout(out):
                    code = hooks.main(["pre-compact"])
                out.flush()
            finally:
                sys.stdin, hooks.marker_root = original
            printed = raw.getvalue().decode("utf-8")
            self.assertEqual(code, 0)
            self.assertIn("no hook input on stdin", printed)
            self.assertIn("write the handover now", printed)
            self.assertIn("checkpoint-done --session unknown", printed)
            self.assertTrue((root / "temp" / "conductor" / "compacted" / "unknown.json").is_file())

    def test_markers_go_to_the_brain_root_the_owner_profile_names(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertEqual(hooks.marker_root(root), root)
            (root / "memory").mkdir()
            (root / "memory" / "OWNER.md").write_text("---\nid: owner-profile\nbrain_root: /example/brain\n---\n",
                                                      encoding="utf-8")
            self.assertEqual(hooks.marker_root(root), Path("/example/brain"))


class PostCompactTest(unittest.TestCase):
    def test_says_what_to_reload_and_lists_the_markers_oldest_first(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "temp" / "conductor" / "compacted"
            folder.mkdir(parents=True)
            (folder / "s-0009.json").write_text(json.dumps({"session_id": "s-0009", "at": "2026-01-02T10:00:00+10:00"}),
                                                encoding="utf-8")
            (folder / "s-0003.json").write_text(json.dumps({"session_id": "s-0003", "at": "2026-01-01T09:00:00+10:00"}),
                                                encoding="utf-8")
            text = hooks.post_compact({"session_id": "s-0009", "source": "compact"}, root=root)
            self.assertRegex(text, r"compacted at \S+ \(session s-0009\); its summary was prepared at "
                                   r"2026-01-02T10:00:00\+10:00\.")
            self.assertIn("missed checkpoint under SMART-RULE-0019", text)
            for item in ("/CONTRACT-CORE.md", "/RULES-CORE.md", "/memory/RULES.md", "`## Handover`", "STATE.md",
                         "write the handover checkpoint and commit", "Start no new worker",
                         "python shared/skills/delegate-work/scripts/delegation.py checkpoint-done --session s-0009"):
                self.assertIn(item, text)
            self.assertLess(text.index(str(folder / "s-0003.json")), text.index(str(folder / "s-0009.json")))
            self.assertIn("2026-01-01T09:00:00+10:00", text)

    def test_without_a_marker_the_time_comes_from_the_clock_and_the_list_says_none(self):
        with tempfile.TemporaryDirectory() as d:
            text = hooks.post_compact({}, note="no hook input on stdin", root=Path(d))
            self.assertRegex(text.splitlines()[2], r"^This thread was compacted at \d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:[+-]\d\d:\d\d|Z) \(session unknown\)\.$")
            self.assertIn("Hook input: no hook input on stdin", text)
            self.assertIn("markers present (oldest first): none", text)

    def test_the_first_two_instructions_tell_the_owner_and_give_the_handover_prompt(self):
        with tempfile.TemporaryDirectory() as d:
            first, second, third = hooks.post_compact({"session_id": "s-0004"}, root=Path(d)).splitlines()[:3]
        self.assertRegex(first, r"^Tell the owner first: open your next reply to the owner by saying that this thread "
                                r"was compacted at \d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:[+-]\d\d:\d\d|Z)\.$")
        for item in ("End that reply with the handover prompt (SMART-RULE-0019)", "`## Handover prompt`",
                     "STATE.md", "offer to continue in a new thread"):
            self.assertIn(item, second)
        self.assertEqual(first.split(" at ")[-1].rstrip("."), third.split(" at ")[1].split(" (")[0])  # one time


def assistant(tokens: int, sidechain: bool = False) -> dict:
    """A fictional assistant record whose usage adds up to `tokens`."""
    return {"type": "assistant", "isSidechain": sidechain, "message": {"usage": {
        "input_tokens": 10, "cache_read_input_tokens": tokens - 40, "cache_creation_input_tokens": 20,
        "output_tokens": 10}}}


def boundary(pre: int) -> dict:
    return {"type": "system", "subtype": "compact_boundary", "compactMetadata": {"trigger": "auto", "preTokens": pre}}


class ContextCheckTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        self.transcript = self.root / "session.jsonl"

    def write(self, *records, junk: str = "") -> dict:
        self.transcript.write_text(junk + "".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        return {"session_id": "s-0100", "transcript_path": str(self.transcript)}

    def check(self, payload: dict) -> str:
        return hooks.context_check(payload, root=self.root, state_root=self.root)

    def config(self, value) -> None:
        folder = self.root / hooks.CONTEXT_CONFIG.parent
        folder.mkdir(parents=True, exist_ok=True)
        (self.root / hooks.CONTEXT_CONFIG).write_text(json.dumps({"context_warn_tokens": value}), encoding="utf-8")

    def test_below_the_threshold_prints_nothing(self):
        self.assertEqual(self.check(self.write(assistant(599_999))), "")

    def test_at_the_default_threshold_warns_with_the_size_and_the_handover_prompt(self):
        text = self.check(self.write(assistant(1_000), assistant(600_000)))
        self.assertEqual(len(text.splitlines()), 1)
        for item in ("600,000 tokens", "threshold of 600,000 (the default)", "This warning comes once",
                     "Finish what only this thread can finish", "write the checkpoint",
                     "give the one handover prompt with the context size", "no question, no options"):
            self.assertIn(item, text)

    def test_the_last_assistant_record_of_the_thread_counts_not_a_sidechain(self):
        self.assertEqual(self.check(self.write(assistant(700_000), assistant(900_000, sidechain=True),
                                               {"type": "user"})).count("700,000 tokens"), 2)

    def test_the_config_threshold_wins(self):
        self.config(100_000)
        self.assertIn("threshold of 100,000 (context_warn_tokens in", self.check(self.write(assistant(150_000))))

    def test_without_config_70_percent_of_an_earlier_compaction(self):
        payload = self.write(boundary(500_000), assistant(30_000), assistant(349_999))
        self.assertEqual(self.check(payload), "")
        self.write(boundary(500_000), assistant(350_000))
        self.assertIn("threshold of 350,000 (70 % of 500,000", self.check(payload))

    def test_once_per_crossing_and_again_after_a_compaction(self):
        self.config(100_000)
        payload = self.write(assistant(120_000))
        self.assertNotEqual(self.check(payload), "")
        for later in (170_000, 400_000, 900_000):                          # no second prompt, however far it grows
            self.write(assistant(later))
            self.assertEqual(self.check(payload), "")
        self.write(boundary(400_000), assistant(30_000))                  # compacted: below, the warning resets
        self.assertEqual(self.check(payload), "")
        self.write(assistant(100_000))
        self.assertIn("100,000 tokens", self.check(payload))

    def test_the_largest_earlier_compaction_is_remembered_past_the_tail(self):
        payload = self.write(boundary(800_000), assistant(30_000))
        self.assertEqual(self.check(payload), "")
        self.write(assistant(560_000))                                     # the boundary is no longer in view
        self.assertIn("70 % of 800,000", self.check(payload))

    def test_only_the_tail_is_read(self):
        junk = "x" * (hooks.TAIL_BYTES * 2) + "\n"
        records = hooks.transcript_tail(Path(self.write(assistant(5), junk=junk)["transcript_path"]))
        self.assertEqual(len(records), 1)

    def test_a_bad_config_is_named_and_the_fallback_still_warns(self):
        self.config("lots")
        lines = self.check(self.write(assistant(650_000))).splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("threshold of 600,000 (the default)", lines[0])
        self.assertIn("context-check: the threshold config could not be read", lines[1])


class HookFailuresExitZeroTest(unittest.TestCase):
    """A hook that exits non-zero can block a compaction and end the thread (27 October 2026)."""

    def run_hook(self, command: str, stdin: str, **patches) -> tuple[int, str]:
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="utf-8")
        original_stdin = sys.stdin
        saved = {name: getattr(hooks, name) for name in patches}
        sys.stdin = io.StringIO(stdin)
        for name, value in patches.items():
            setattr(hooks, name, value)
        try:
            with contextlib.redirect_stdout(out):
                code = hooks.main([command])
            out.flush()
        finally:
            sys.stdin = original_stdin
            for name, value in saved.items():
                setattr(hooks, name, value)
        return code, raw.getvalue().decode("utf-8")

    def test_a_missing_transcript_is_a_first_prompt_and_says_nothing(self):
        """At a thread's first prompt the host has not written the transcript yet: that is not an error."""
        self.assertEqual(hooks.context_check({"session_id": "s-1", "transcript_path": "/no/such.jsonl"}), "")
        with tempfile.TemporaryDirectory() as d:
            code, printed = self.run_hook("context-check", json.dumps({"session_id": "s-1", "transcript_path": "/no/such.jsonl"}),
                                          marker_root=lambda *_a, root=Path(d): root)
            self.assertEqual((code, printed), (0, ""))
            self.assertFalse((Path(d) / "temp" / "hook-errors").exists())      # nothing failed, nothing counted

    def test_no_hook_input_and_an_unreadable_line_exit_0_silently(self):
        self.assertEqual(self.run_hook("context-check", ""), (0, ""))
        with tempfile.TemporaryDirectory() as d:
            transcript = Path(d) / "t.jsonl"
            transcript.write_bytes(b"\xff\xfe not json {\n[1, 2]\n")
            code, printed = self.run_hook("context-check", json.dumps({"transcript_path": str(transcript)}))
        self.assertEqual((code, printed), (0, ""))

    def test_a_missing_config_falls_back_and_exits_0(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            transcript = root / "t.jsonl"
            transcript.write_text(json.dumps(assistant(610_000)) + "\n", encoding="utf-8")
            code, printed = self.run_hook("context-check", json.dumps({"session_id": "s-2", "transcript_path": str(transcript)}),
                                          ROOT=root, marker_root=lambda *_a, root=root: root)
        self.assertEqual(code, 0)
        self.assertIn("threshold of 600,000 (the default)", printed)

    def test_a_read_only_state_folder_still_warns_and_exits_0(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            transcript = root / "t.jsonl"
            transcript.write_text(json.dumps(assistant(610_000)) + "\n", encoding="utf-8")
            (root / "temp").write_text("a file where the state folder would go", encoding="utf-8")
            code, printed = self.run_hook("context-check", json.dumps({"session_id": "s-3", "transcript_path": str(transcript)}),
                                          ROOT=root, marker_root=lambda *_a, root=root: root)
        self.assertEqual(code, 0)
        self.assertIn("Finish what only this thread can finish", printed)
        self.assertIn("context-check: the state file could not be written", printed)

    def test_compaction_hooks_exit_0_when_the_marker_folder_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "temp").write_text("not a folder", encoding="utf-8")
            code, printed = self.run_hook("pre-compact", '{"session_id": "s-4"}', marker_root=lambda *_a, root=root: root)
            self.assertEqual(code, 0)
            self.assertIn("write the handover now", printed)
            self.assertIn("Compaction marker not written", printed)
            code, printed = self.run_hook("post-compact", '{"session_id": "s-4"}', marker_root=lambda *_a, root=root: root)
            self.assertEqual(code, 0)
            self.assertIn("Tell the owner first", printed)

    def test_any_exception_in_a_hook_becomes_one_line_and_exit_0(self):
        def broken(*_args, **_kwargs):
            raise RuntimeError("example failure")
        for command, name in (("post-compact", "post_compact"), ("pre-compact", "pre_compact"),
                              ("context-check", "context_check"), ("session-start", "session_start_hook")):
            with tempfile.TemporaryDirectory() as d:
                code, printed = self.run_hook(command, "{}", marker_root=lambda *_a, root=Path(d): root, **{name: broken})
            self.assertEqual(code, 0, command)
            self.assertEqual(printed.strip(), f"{command}: could not run (RuntimeError: example failure)")

    def test_a_repeated_failure_of_the_context_check_is_printed_once_a_day_and_counted_after_that(self):
        def broken(*_args, **_kwargs):
            raise RuntimeError("example failure")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            said = [self.run_hook("context-check", "{}", marker_root=lambda *_a: root, context_check=broken) for _ in range(3)]
            self.assertEqual([code for code, _ in said], [0, 0, 0])
            self.assertEqual([printed.strip() for _, printed in said],
                             ["context-check: could not run (RuntimeError: example failure)", "", ""])
            record = json.loads(next((root / "temp" / "hook-errors").glob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual(record["context-check: RuntimeError"]["count"], 3)
            self.assertEqual(record["context-check: RuntimeError"]["example"], "example failure")
            # another kind of failure of the same hook is a line of its own
            def other(*_args, **_kwargs):
                raise ValueError("another")
            self.assertIn("ValueError", self.run_hook("context-check", "{}", marker_root=lambda *_a: root, context_check=other)[1])

    def test_a_failure_that_leaves_something_undone_is_printed_every_time_and_counted(self):
        """The background report, the compaction hooks and the session start: a thread that is not
        told would not know that a failed job, a marker or a sync is missing."""
        import background
        import hook_errors

        def broken(*_args, **_kwargs):
            raise RuntimeError("example failure")
        for command, patch in (("pre-compact", {"pre_compact": broken}), ("post-compact", {"post_compact": broken}),
                               ("session-start", {"session_start_hook": broken})):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                said = [self.run_hook(command, "{}", marker_root=lambda *_a: root, **patch)[1].strip() for _ in range(3)]
                self.assertEqual(said, [f"{command}: could not run (RuntimeError: example failure)"] * 3)
                self.assertEqual(hook_errors.repeated(root)[0]["count"], 3)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(background, "report", broken):
            root = Path(d)
            said = [self.run_hook("context-check", "{}", marker_root=lambda *_a: root)[1].strip() for _ in range(5)]
            self.assertEqual(said[:4], ["background-report: could not run (RuntimeError: example failure)"] * 4)
            self.assertIn("counted 5 time(s) on 1 day(s)", said[4])          # the fifth asks for a task
            self.assertIn("open one task for its repair unless one is open", said[4])

    def test_a_session_start_that_could_not_run_is_counted_and_said_every_time(self):
        def broken(*_args, **_kwargs):
            raise RuntimeError("example failure")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "CONTRACT.md").write_text("fictional contract\n", encoding="utf-8")
            original = (hooks.session_start, hooks.hook_input)
            hooks.session_start, hooks.hook_input = broken, (lambda: ({}, None))
            try:
                said = [json.loads(hooks.session_start_hook(["--root", str(root)]))["hookSpecificOutput"]["additionalContext"]
                        for _ in range(2)]
            finally:
                hooks.session_start, hooks.hook_input = original
            for message in said:
                self.assertIn("The sync and upstream check could not run: RuntimeError: example failure", message)
            import hook_errors
            self.assertEqual([(row["kind"], row["count"]) for row in hook_errors.repeated(root)],
                             [("session-start: RuntimeError", 2)])

    def test_a_failure_that_repeats_over_days_asks_for_one_task(self):
        import hook_errors
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            today = hook_errors.now().date()
            (root / hook_errors.FOLDER).mkdir(parents=True)
            for back, count in ((1, 4), (3, 2), (9, 50)):                       # nine days ago no longer counts
                day = today.fromordinal(today.toordinal() - back)
                (root / hook_errors.FOLDER / f"{day:%Y-%m-%d}.json").write_text(json.dumps(
                    {"context-check: OSError": {"count": count, "last": f"{day}T09:00:00+10:00", "example": "older"}}),
                    encoding="utf-8")
            line = hook_errors.shown(root, "context-check", OSError("example"), "context-check: could not run")
            self.assertIn("counted 7 time(s) on 3 day(s) of the last 7", line)
            self.assertIn("open one task for its repair unless one is open", line)
            self.assertEqual(hook_errors.shown(root, "context-check", OSError("example"), "the line"), "")
            self.assertEqual(hook_errors.repeated(root)[0]["count"], 8)
            listed = io.StringIO()
            with contextlib.redirect_stdout(listed):
                self.assertEqual(hook_errors.main(["list", "--root", str(root)]), 1)
            self.assertIn("context-check: OSError – 8 time(s) on 3 day(s)", listed.getvalue())
            first = hook_errors.shown(root, "pre-compact", OSError("example"), "pre-compact: could not run")
            self.assertEqual(first, "pre-compact: could not run")                # once is not a repeat

    def test_a_record_that_cannot_be_kept_never_hides_the_failure(self):
        import hook_errors
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "temp").write_text("a file where the folder would go", encoding="utf-8")
            for _ in range(2):
                self.assertEqual(hook_errors.shown(Path(d), "context-check", OSError("x"), "the line"), "the line")
            missing = Path(d) / "no-such-brain"
            self.assertEqual(hook_errors.shown(missing, "context-check", OSError("x"), "the line"), "the line")
            self.assertFalse(missing.exists())                                    # a root is never made


class SessionStartRemindersTest(unittest.TestCase):
    def fake_brain(self, body: str | None) -> Path:
        root = Path(self.dir.name)
        if body is not None:
            script = root / "shared" / "skills" / "tasks" / "scripts" / "tasks.py"
            script.parent.mkdir(parents=True)
            script.write_text(body, encoding="utf-8")
        return root

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def test_the_reminders_output_is_printed_unchanged(self):
        line = "reminder: Example review – TASK-0000-0001, due 2026-01-05; when done: python x done TASK-0000-0001"
        root = self.fake_brain(f"print({line!r})\n")
        self.assertEqual(hooks.reminder_lines(root), line)

    def test_a_missing_or_failing_command_prints_nothing(self):
        self.assertEqual(hooks.reminder_lines(self.fake_brain(None)), "")
        self.assertEqual(hooks.reminder_lines(self.fake_brain("import sys\nprint('partial')\nsys.exit(3)\n")), "")

    def test_reminders_follow_the_session_start_text(self):
        original = (hooks.session_start, hooks.reminder_lines, hooks.hook_input, hooks.profile_lines)
        hooks.hook_input = lambda: ({}, None)
        hooks.reminder_lines = lambda root: "reminder: Example – TASK-0000-0002, due 2026-01-06"
        hooks.profile_lines = lambda root: ""
        try:
            hooks.session_start = lambda *a, **k: ""
            quiet = json.loads(hooks.session_start_hook([]))["hookSpecificOutput"]["additionalContext"]
            hooks.session_start = lambda *a, **k: hooks.HEADER + "\nmechanics: behind"
            busy = json.loads(hooks.session_start_hook([]))["hookSpecificOutput"]["additionalContext"]
        finally:
            hooks.session_start, hooks.reminder_lines, hooks.hook_input, hooks.profile_lines = original
        self.assertEqual(quiet, hooks.HEADER + "\nreminder: Example – TASK-0000-0002, due 2026-01-06")
        self.assertEqual(busy.splitlines(), [hooks.HEADER, "mechanics: behind", "reminder: Example – TASK-0000-0002, due 2026-01-06"])

    def test_a_profile_date_that_has_passed_follows_the_reminders(self):
        """A fictional owner profile (SMART-RULE-0008): the field was due to be cleared and was not."""
        root = self.fake_brain("print('reminder: Example – TASK-0000-0003, due 2026-01-07')\n")
        (root / "CONTRACT.md").write_text("fictional contract\n", encoding="utf-8")
        (root / "memory").mkdir()
        (root / "memory" / "OWNER.md").write_text(
            "---\nowner_name: Example Owner\naway_zone: Example/Zone\naway_until: 2020-02-03\nhold_until:\n"
            "lease_until: 2999-01-01\n---\n\naway_until: 2001-01-01 in the text is not a field\n", encoding="utf-8")
        original = (hooks.session_start, hooks.hook_input)
        hooks.hook_input, hooks.session_start = (lambda: ({}, None)), (lambda *a, **k: "")
        try:
            said = json.loads(hooks.session_start_hook(["--root", str(root)]))["hookSpecificOutput"]["additionalContext"]
        finally:
            hooks.session_start, hooks.hook_input = original
        self.assertEqual(said.splitlines(), [
            hooks.HEADER, "reminder: Example – TASK-0000-0003, due 2026-01-07",
            "reminder: `away_until` in /memory/OWNER.md was 2020-02-03 and has passed; clear or renew it and the "
            "fields it bounds, as the rule that defines it says"])
        (root / "memory" / "OWNER.md").write_text("---\nowner_name: Example Owner\naway_until:\n---\n", encoding="utf-8")
        self.assertEqual(hooks.profile_lines(root), "")                           # cleared: nothing to say


if __name__ == "__main__":
    unittest.main()
