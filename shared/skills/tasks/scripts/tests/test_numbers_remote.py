"""The counter on the memory's remote: what `task_remote` and `task_counter` do when Git answers, refuses,
loses an answer or says nothing.

    python -m unittest discover -s shared/skills/tasks/scripts/tests -p "test_numbers_remote.py"

Real Git against bare remotes in the test's own folder, and a small server on 127.0.0.1 for what only HTTP
shows. `task_remote.ask` is wrapped only to lose or withhold an answer, or to do something at a chosen
moment. Nothing here goes through `create` or `tasks.py`. The first part, `Case` and its helpers, is used
by test_numbers_take.py too. T numbers are those of the card's Tests table.
"""
from __future__ import annotations

import contextlib
import hashlib
import http.server
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from brainfix import Brain, git, record

import task_counter  # noqa: E402
import task_numbers  # noqa: E402
import task_remote  # noqa: E402

YEAR = 2026
NOBODY = "http://127.0.0.1:9/memory.git"      # nothing listens there
HOLD_SECONDS = 30                             # how long the server keeps a silent connection, at most
W1 = "no number could be reserved on the memory's remote: "
W2 = "the memory's remote does not let this computer reserve a number: "
W5 = "--offline was given"
AWAY = "fatal: unable to access 'https://remote.example/memory.git/': Could not resolve host: remote.example"


def tid(number: int, year: int = YEAR) -> str:
    return f"TASK-sam-{year}-{number:04d}"


def ref(year: int = YEAR) -> str:
    return f"refs/brain/task-numbers/sam/{year}"


def mirror(year: int = YEAR) -> str:
    return f"refs/brain-seen/task-numbers/sam/{year}"


def plumb(folder: Path, *args: str, stdin: str | None = None) -> str:
    """Git with bytes on standard input: a text pipe on Windows would name the file "number\\r"."""
    done = subprocess.run(["git", "-c", "user.name=other", "-c", "user.email=other@example.com", *args], cwd=folder,
                          input=None if stdin is None else stdin.encode(), capture_output=True)
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr.decode('utf-8', 'replace')}")
    return done.stdout.decode().strip()


def counter_commit(repo: Path, text: str, parent: str | None) -> str:
    """A commit as another computer makes it, whose file `number` holds `text`; no ref is moved."""
    blob = plumb(repo, "hash-object", "-w", "--stdin", stdin=text)
    tree = plumb(repo, "mktree", stdin=f"100644 blob {blob}\tnumber\n")
    return plumb(repo, "commit-tree", tree, *(["-p", parent] if parent else []), "-m", f"number {text.strip()}",
                 "-m", "token of another computer")


# ---------------------------------------------------------------- watching and steering task_remote.ask

def is_push(args: tuple) -> bool:
    return "push" in args


def is_counter_fetch(args: tuple) -> bool:
    return "fetch" in args and any("refs/brain/task-numbers/" in a for a in args)


def is_branch_fetch(args: tuple) -> bool:
    return "fetch" in args and any("refs/heads/main" in a for a in args)


@contextlib.contextmanager
def asks(act=None):
    """Every call of `task_remote.ask`, as (folder, arguments). `act(folder, args, run)` answers in its
    place; `run()` makes the real call."""
    real, calls = task_remote.ask, []

    def ask(folder, *args, **kw):
        calls.append((Path(folder), args))

        def run(**more):
            return real(folder, *args, **{**kw, **more})
        return act(Path(folder), args, run) if act else run()

    with mock.patch.object(task_remote, "ask", ask):
        yield calls


def pushed(calls: list) -> list[str]:
    """The commits that were pushed, in order."""
    return [args[-1].split(":")[0] for _folder, args in calls if is_push(args)]


def rejected(args: tuple) -> "task_remote.Answer":
    """What Git prints when the remote's ref is not what the push expected."""
    return task_remote.Answer(1, f"To remote\n!\t{args[-1]}\t[rejected] (fetch first)\nDone\n",
                              "error: failed to push some refs to 'remote'")


def no_answer() -> "task_remote.Answer":
    return task_remote.Answer(None, "", "no answer in 10 s")


def away() -> "task_remote.Answer":
    return task_remote.Answer(128, "", AWAY)


# ---------------------------------------------------------------- a server that fails in a chosen way

class Server:
    """`git http-backend` for the bare repositories in `base`, behind URLs /<how>/<repository>:

    ok        answers                         deny, denypush   403, for everything or for a push only
    auth      401                             missing          404
    lost      a push lands, its answer never leaves
    silent, silentpush                        the connection is taken and nothing is said

    `held` has one entry for each silent connection: its seconds, and whether the client closed it."""

    def __init__(self, base: Path) -> None:
        self.paths: list[str] = []
        self.held: list[tuple[float, bool]] = []
        self.stopped = threading.Event()
        outer, backend = self, [shutil.which("git"), "http-backend"]

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *_args) -> None:
                pass

            def plain(self, code: int, *headers: tuple[str, str]) -> None:
                self.send_response(code)
                for name, value in headers:
                    self.send_header(name, value)
                self.end_headers()

            def answer(self) -> None:
                outer.paths.append(self.path)
                _, how, rest = self.path.split("/", 2)
                path, _, query = rest.partition("?")
                writing = "receive-pack" in self.path
                if how == "silent" or (how == "silentpush" and writing):
                    return outer.hold(self.connection)
                if how == "deny" or (how == "denypush" and writing):
                    return self.plain(403)
                if how == "auth":
                    return self.plain(401, ("WWW-Authenticate", 'Basic realm="x"'))
                if how == "missing":
                    return self.plain(404)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.startswith("GIT_CONFIG")}
                env.update(GIT_PROJECT_ROOT=str(base), GIT_HTTP_EXPORT_ALL="1", PATH_INFO="/" + path,
                           QUERY_STRING=query, REQUEST_METHOD=self.command, REMOTE_USER="x", REMOTE_ADDR="127.0.0.1",
                           CONTENT_TYPE=self.headers.get("Content-Type") or "", CONTENT_LENGTH=str(len(body)),
                           HTTP_CONTENT_ENCODING=self.headers.get("Content-Encoding") or "",
                           GIT_PROTOCOL=self.headers.get("Git-Protocol") or "")
                out = subprocess.run(backend, input=body, capture_output=True, env=env).stdout
                if how == "lost" and writing and self.command == "POST":
                    return None
                head, _, rest_of_it = out.partition(b"\r\n\r\n")
                headers = [tuple(h.decode().split(": ", 1)) for h in head.split(b"\r\n") if h]
                status = next((int(v.split()[0]) for k, v in headers if k.lower() == "status"), 200)
                self.plain(status, *[(k, v) for k, v in headers if k.lower() != "status"])
                self.wfile.write(rest_of_it)
                return None

            do_GET = do_POST = answer

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def hold(self, connection) -> None:
        """Say nothing until the client goes away, or the server's own patience ends."""
        began = time.monotonic()
        connection.settimeout(0.1)
        by_client = False
        while not by_client and not self.stopped.is_set() and time.monotonic() - began < HOLD_SECONDS:
            try:
                by_client = connection.recv(4096) == b""
            except TimeoutError:
                continue
            except OSError:            # reset: the process at the other end was ended
                by_client = True
        self.held.append((time.monotonic() - began, by_client))

    def close(self) -> None:
        self.stopped.set()
        self.server.shutdown()
        self.server.server_close()


# ---------------------------------------------------------------- one published brain for each test

@unittest.skipUnless(shutil.which("git"), "git is not installed")
class Case(unittest.TestCase):
    """Computer A (`self.root`, the shared checkout), its record 0007 on origin. Git runs without this
    computer's settings, so no credential helper and no identity takes part."""

    def setUp(self) -> None:
        self.brain = Brain()
        self.addCleanup(self.brain.close)
        empty = self.brain.tmp / "empty.gitconfig"
        empty.write_text("", encoding="utf-8")
        self.patch(mock.patch.dict(os.environ, GIT_CONFIG_GLOBAL=str(empty), GIT_CONFIG_NOSYSTEM="1"))
        self.brain.add("open", "TASK-sam-2026-0007-water-the-ferns", record(tid(7), "Water the ferns", "ready"))
        self.brain.publish()
        self.root, self.memory = self.brain.root, self.brain.root / "memory"
        self.remote = self.brain.tmp / "memory.git"

    def patch(self, patcher) -> None:
        patcher.start()
        self.addCleanup(patcher.stop)

    def limits(self, **values: float) -> None:
        """Shorten limits of C12, each in the module that holds it."""
        for name, value in values.items():
            home = next(m for m in (task_remote, task_counter, task_numbers) if name in vars(m))
            self.patch(mock.patch.object(home, name, value))

    def serve(self) -> Server:
        server = Server(self.brain.tmp)
        self.addCleanup(server.close)
        return server

    def origin(self, url: str, repo: Path | None = None) -> None:
        git(repo or self.memory, "remote", "set-url", "origin", url)

    def stand(self, *numbers: int, year: int = YEAR) -> str:
        """Put the counter on the remote at these numbers, oldest first; its tip."""
        tip = None
        for number in numbers:
            tip = counter_commit(self.remote, f"{number}\n", tip)
        plumb(self.remote, "update-ref", ref(year), tip)
        return tip

    def tip(self, year: int = YEAR) -> str:
        return plumb(self.remote, "rev-parse", ref(year))

    def see(self, memory: Path) -> None:
        """The mirror of this clone shows the counter as it stands now."""
        git(memory, "fetch", "-q", "origin", f"+{ref()}:{mirror()}")

    def claims(self, root: Path | None = None) -> list[str]:
        folder = (root or self.root) / "memory" / "tasks" / ".claims"
        return sorted(p.name for p in folder.iterdir() if p.name.startswith("TASK-")) if folder.is_dir() else []

    def take(self, root: Path | None = None, year: int = YEAR, **kw) -> "task_numbers.Taken":
        return task_numbers.take(root or self.root, "sam", year, **kw)

    def reserve(self, memory: Path, year: int, floor: int = 0) -> "task_counter.Reserved":
        return task_counter.reserve(memory, "sam", year, floor, lambda: 0, time.monotonic() + 60)

    def assert_reserved(self, taken, number: int, notes: list[str] | None = None, lost: int = 0,
                        year: int = YEAR) -> None:
        self.assertEqual((taken.id, taken.reserved, taken.notes, taken.lost),
                         (tid(number, year), True, notes or [], lost))

    def assert_local(self, taken, number: int, why: str, others: list[str] | None = None, short: bool = False) -> None:
        """Claimed on this computer only: M01 once, its reason beginning with `why`, and the `others`."""
        self.assertEqual((taken.id, taken.reserved), (tid(number), False), taken.notes)
        head = f"number: {taken.id} is claimed on this computer only ("
        own = [n for n in taken.notes if n.startswith(head)]
        self.assertEqual(len(own), 1, taken.notes)
        end = ")." if short else (
            "). Another computer may take the same number; a finish that stops on it is repaired with: "
            f"python shared/skills/tasks/scripts/tasks.py renumber {taken.id}")
        self.assertTrue(own[0].startswith(head + why), own[0])
        self.assertTrue(own[0].endswith(end), own[0])
        self.assertEqual(sorted(n for n in taken.notes if n not in own), sorted(others or []))


def untouched(repo: Path) -> dict:
    """What a session could notice in a checkout: HEAD, branch, its branches, index and open work."""
    status = git(repo, "status", "--porcelain=v2", "--untracked-files=all")      # first: it may refresh the index
    return {"head": git(repo, "rev-parse", "HEAD"), "branch": git(repo, "symbolic-ref", "HEAD"), "status": status,
            "branches": git(repo, "for-each-ref", "refs/heads"),
            "index": hashlib.sha256((repo / ".git" / "index").read_bytes()).hexdigest()}


# ---------------------------------------------------------------- the tests

class GitsWordsTest(unittest.TestCase):
    def test_t05_which_words_mean_not_allowed(self):
        """T5: `refused` on Git's words, without regard to case."""
        for words, expected in (
                ("fatal: unable to access 'x': The requested URL returned error: 403", True),
                ("git@example.com: Permission denied (publickey).", True),
                ("fatal: could not read Username for 'https://remote.example': terminal prompts disabled", True),
                ("fatal: Authentication failed for 'https://remote.example/'", True),
                ("Host key verification failed.", True),
                ("remote: Repository not found.", True),
                ("fatal: 'gone.git' does not appear to be a git repository", True),
                (AWAY, False), ("fatal: unable to access 'x': The requested URL returned error: 500", False),
                ("no answer in 10 s", False)):
            with self.subTest(words):
                self.assertIs(bool(task_remote.refused(task_remote.Answer(128, "", words))), expected)

    def test_t24_the_line_a_person_reads(self):
        """T24, C2: the last line that Git marks as its reason, else the last one, else `no message`."""
        for err, expected in (("error: one\nfatal: two\nhint: three\n", "fatal: two"), ("one\ntwo\n\n", "two"),
                              ("", "no message")):
            with self.subTest(err):
                self.assertEqual(task_remote.line(task_remote.Answer(1, "", err)), expected)


class RefusedTest(Case):
    def test_t05_a_rule_refuses_the_push_three_times(self):
        """T5, E5: the same commit three times, then a claim here with W2; the counter stands."""
        self.stand(7)
        self.brain.hook("echo 'a rule says no' >&2\nexit 1")
        with asks() as calls:
            taken = self.take()
        self.assert_local(taken, 8, W2)
        self.assertIn("pre-receive hook declined", taken.notes[0])
        self.assertEqual((len(pushed(calls)), len(set(pushed(calls)))), (3, 1))
        self.assertEqual(self.brain.counter("sam", YEAR), [7])
        self.assertEqual(self.claims(), [tid(8)])

    def test_t05_401_403_and_404_are_not_allowed(self):
        """T5, E5: what the remote says by HTTP is W2; a 403 for the push alone is not tried again."""
        self.stand(7)
        server = self.serve()
        for how, pushes in (("auth", 0), ("deny", 0), ("missing", 0), ("denypush", 1)):
            with self.subTest(how):
                self.origin(f"{server.url}/{how}/memory.git")
                with asks() as calls, self.assertRaises(task_counter.NoReservation) as caught:
                    self.reserve(self.memory, YEAR, 7)
                self.assertTrue(caught.exception.why.startswith(W2), caught.exception.why)
                self.assertEqual(len(pushed(calls)), pushes)
        self.assertEqual(self.brain.counter("sam", YEAR), [7])


class JudgedByTheRefTest(Case):
    def test_t06_the_push_landed_and_its_answer_was_lost(self):
        """T6, E6: our commit is the tip, so the number is ours, and it stands on the chain once."""
        self.stand(7)
        done = []

        def lose(_folder, args, run):
            answer = run()
            if is_push(args) and not done:
                done.append(args)
                return no_answer()
            return answer
        with asks(lose) as calls:
            self.assert_reserved(self.take(), 8)
        self.assertEqual(len(pushed(calls)), 1)
        self.assertEqual(self.brain.counter("sam", YEAR), [8, 7])

    def test_t06_a_server_that_drops_every_answer_to_a_push(self):
        """T6, E6: the same, with a real connection that ends before the answer."""
        self.stand(7)
        self.origin(f"{self.serve().url}/lost/memory.git")
        self.assert_reserved(self.take(), 8)
        self.assertEqual(self.brain.counter("sam", YEAR), [8, 7])

    def test_t08_the_number_is_taken_during_the_push(self):
        """T8, E8: the ref moves inside the remote's hook; the loser takes the next, on top of the winner."""
        other = counter_commit(self.remote, "8\n", self.stand(7))
        self.brain.hook(f"unset GIT_QUARANTINE_PATH\ngit update-ref {ref()} {other}")
        self.assert_reserved(self.take(), 9, lost=1)
        self.assertEqual(self.brain.counter("sam", YEAR), [9, 8, 7])
        self.assertEqual(plumb(self.remote, "rev-parse", f"{ref()}^"), other)
        self.assertEqual(self.claims(), [tid(9)])

    def test_t09_two_computers_in_the_same_second_make_two_commits(self):
        """T9, E9: fixed dates, one number, one identity: only the token keeps the commits apart."""
        second = self.brain.second_computer()
        moment = "2026-03-01T09:00:00 +1000"
        self.patch(mock.patch.dict(os.environ, GIT_AUTHOR_DATE=moment, GIT_COMMITTER_DATE=moment))
        first = []

        def a_lands_first(_folder, args, run):
            if is_push(args) and not first:
                first.append(None)                    # B has read a remote without a counter; now A reserves
                first[0] = (self.reserve(self.memory, 2027), self.tip(2027))
            return run()
        with asks(a_lands_first) as calls:
            b = self.reserve(second / "memory", 2027)
        (a, a_commit), b_first = first[0], pushed(calls)[0]
        self.assertEqual((a.number, a.lost, b.number, b.lost), (1, 0, 2, 1))
        self.assertNotEqual(b_first, a_commit)
        self.assertEqual(self.brain.counter("sam", 2027), [2, 1])
        # What C1 fixes of the commit: one file, a token, no one's name.
        self.assertRegex(plumb(self.remote, "ls-tree", "-r", a_commit), r"\A100644 blob [0-9a-f]+\tnumber\Z")
        head, _, message = plumb(self.remote, "cat-file", "commit", a_commit).partition("\n\n")
        self.assertRegex(message, r"\Anumber 1\n\ntoken [0-9a-f]{32}\Z")
        for who in ("author", "committer"):
            self.assertRegex(head, rf"(?m)^{who} brain task numbers <task-numbers@invalid> ")


class SilentRemoteTest(Case):
    def test_t23_a_server_that_says_nothing(self):
        """T23, E24: the call ends at its limit, and so does Git's helper, which holds the connection."""
        self.stand(7)
        self.see(self.memory)
        server = self.serve()
        self.origin(f"{server.url}/silent/memory.git")
        began = time.monotonic()
        answer = task_remote.ask(self.memory, "fetch", "-q", "origin", limit=2)
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual((answer.code, answer.err), (None, "no answer in 2 s"))

        self.limits(CALL_LIMIT=2)
        began = time.monotonic()
        taken = self.take()
        self.assertLess(time.monotonic() - began, 15)
        self.assert_local(taken, 8, W1 + "no answer in 2 s)")
        deadline = time.monotonic() + 10
        while len(server.held) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(len(server.held), 2)         # both connections have ended
        for seconds, by_client in server.held:
            self.assertTrue(by_client)
            self.assertLess(seconds, 10)

    def test_t47_pushes_without_an_answer_while_reading_works(self):
        """T47, E47: the same number, claimed here, with W1; never M21, because nobody took it."""
        self.stand(7)
        self.limits(CALL_LIMIT=2)
        self.origin(f"{self.serve().url}/silentpush/memory.git")
        with asks() as calls:
            taken = self.take()
        self.assert_local(taken, 8, W1 + "no answer in 2 s)")
        self.assertEqual((len(pushed(calls)), len(set(pushed(calls)))), (3, 1))
        self.assertEqual(self.brain.counter("sam", YEAR), [7])

    def test_t47_room_for_one_push_only(self):
        """T47, E47: the time runs out after the first push; the reason is that push's, not M21."""
        self.stand(7)
        self.limits(CALL_LIMIT=2, TAKE_LIMIT=12, PUSH_ROOM=5)
        self.origin(f"{self.serve().url}/silentpush/memory.git")
        began = time.monotonic()

        def slow(_folder, args, run):
            answer = run()
            if is_push(args):                         # 4 s are left: enough to look, too little to push
                time.sleep(max(0.0, began + 8 - time.monotonic()))
            return answer
        with asks(slow) as calls:
            taken = self.take()
        self.assertEqual(len(pushed(calls)), 1)
        self.assert_local(taken, 8, W1 + "no answer in 2 s)")


class AddressTest(Case):
    def test_t24_an_address_that_holds_a_password(self):
        """T24, E25: the reason names the address without what stands before its @."""
        word = "example-word"
        address = f"https://sam:{word}@127.0.0.1:9/memory.git"
        failed = f"fatal: unable to access '{address}/': Failed to connect\n"
        shown = task_remote.line(task_remote.Answer(128, "", failed))
        self.assertNotIn(word, shown)
        self.assertNotIn("sam:", shown)
        self.assertIn("127.0.0.1:9/memory.git", shown)
        self.stand(7)
        self.origin(address)
        taken = self.take()
        self.assert_local(taken, 8, W1)
        self.assertNotIn(word, " ".join(taken.notes))


class BrokenCounterTest(Case):
    def test_t26_a_counter_that_holds_no_number_stops_until_it_is_mended(self):
        """T26, E27: M24 and nothing taken, neither there nor here; `offline` still claims; then mended."""
        seven = self.stand(7)
        for text, what in (("", "nothing"), ("0\n", "0"), ("10000\n", "10000"), ("eight\n", "eight")):
            with self.subTest(what):
                broken = counter_commit(self.remote, text, seven)
                plumb(self.remote, "update-ref", ref(), broken)
                with asks() as calls, self.assertRaises(task_counter.CounterError) as caught:
                    self.take()
                self.assertEqual(str(caught.exception), f'the counter {ref()} cannot be read: its file "number" holds '
                                                        f"{what}; no record was written")
                self.assertEqual((self.tip(), pushed(calls), self.claims()), (broken, [], []))
        self.assert_local(self.take(offline=True), 8, W5 + ")")
        plumb(self.remote, "update-ref", ref(), counter_commit(self.remote, "12\n", broken))
        self.assert_reserved(self.take(), 13)

    def test_t26_the_settings_of_a_hook_do_not_change_the_answer(self):
        """T26: Git sets these for a hook, and they win over `git -C`; the counter stays the memory's."""
        self.stand(7)
        index = self.brain.tmp / "index-of-a-hook"
        with mock.patch.dict(os.environ, GIT_DIR=str(self.root / ".git"), GIT_WORK_TREE=str(self.root),
                             GIT_INDEX_FILE=str(index)):
            where = task_remote.ask(self.memory, "rev-parse", "--absolute-git-dir")
            taken = self.take()
        self.assertEqual(Path(where.out.strip()).resolve(), (self.memory / ".git").resolve())
        self.assert_reserved(taken, 8)
        self.assertEqual(self.brain.counter("sam", YEAR), [8, 7])
        self.assertEqual(git(self.brain.tmp / "mechanics.git", "for-each-ref", "refs/brain"), "")
        self.assertFalse(index.exists())


class LimitsTest(unittest.TestCase):
    def test_t55_a_push_always_begins_in_time(self):
        """T55, E46: the worst cases of C12, added up from the constants themselves."""
        turn, total, start = task_numbers.TURN_WAIT, task_numbers.TAKE_LIMIT, task_numbers.START_LIMIT
        local, call, room = task_numbers.LOCAL_ROOM, task_remote.CALL_LIMIT, task_counter.PUSH_ROOM
        self.assertGreaterEqual(room, call + task_remote.REREAD_LIMIT)       # one push and the look after it

        def left(waited: float, first_counter: bool) -> float:
            after_reading = total - waited - call
            reading_origin = min(start, after_reading - room - local) if first_counter else 0
            return after_reading - reading_origin - local
        cases = {"the turn waited for": left(turn, False), "a first counter": left(0, True), "both": left(turn, True)}
        self.assertEqual(cases, {"the turn waited for": 25, "a first counter": 20, "both": 15})
        for name, seconds in cases.items():
            self.assertGreaterEqual(seconds, room, name)
        self.assertGreaterEqual(total - turn - call - room - local, call)    # the memory's own branch can be read
        self.assertEqual((task_remote.LOCAL_LIMIT, task_counter.UNMOVED_TRIES), (10, 3))


if __name__ == "__main__":
    unittest.main()
