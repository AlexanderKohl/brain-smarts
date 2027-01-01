"""One bounded, silent Git call, and what a repository's `origin` holds.

    ask(folder, ...)                  run Git with a time limit; never a prompt, never an exception for its outcome
    line(answer), refused(answer)     the reason in one line; whether the remote does not let us in
    fetch, fetch_branch               one ref of `origin` into a local ref
    task_files, origin_text           what a branch of `origin` held when it was last fetched
    record_number(path, ...)          the task number in a record's file name

**Files, not pipes.** Git's helper process for the network inherits the output handles. With pipes, a
call that is ended at its limit still waits for that helper (12 s for a limit of 3 s on Windows). So the
output goes to temporary files, and a call past its limit has its whole process tree ended.

**Silent.** No prompt on the terminal, no window of a credential helper, no askpass program, and ssh in
batch mode. The access the repository already has is used; where there is none, the call fails.

**The caller's Git settings.** Git sets GIT_DIR and others for a hook, and they win over `git -C`, so they
are left out. The names of author and committer are left out too: a commit made through `ask` carries the
identity given with `-c user.name`, never that of the person at the computer.
"""

from __future__ import annotations

import os
import random
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

CALL_LIMIT = 10       # seconds: one push, or one fetch of the counter before a push
REREAD_LIMIT = 5      # the fetch after a push that did not answer at all
LOCAL_LIMIT = 10      # a Git call that uses no network
END_LIMIT = 5         # ending a process tree

LEFT_OUT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_ASKPASS", "SSH_ASKPASS",
            "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL")
NETWORK = ("fetch", "push")
NO_REF = "couldn't find remote ref"
REFUSED_RE = re.compile(
    r"returned error: 40[13]|permission .*denied|could not read (Username|Password)|authentication failed|"
    r"invalid username or|user interactivity has been disabled|host key verification failed|"
    r"repository .*not found|does not appear to be a git repository", re.I)
LOCKED_RE = re.compile(r"cannot lock ref|unable to update local ref|\.lock")
LOCKED_TRIES = 8
RECORD_RE = re.compile(r"(^|/)tasks/(inbox|open|recurring|completed)/TASK-[^/]*\.md$")


class Answer(NamedTuple):
    code: int | None          # None: no answer within the limit, the process tree was ended
    out: str                  # not stripped: a push line may begin with a blank flag
    err: str                  # with code None: "no answer in <limit> s"


def _environment() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() not in LEFT_OUT}
    env.update(LC_ALL="C", GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    return env


def _end(process: subprocess.Popen) -> None:
    """End the process and everything it started."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=END_LIMIT,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        process.kill()                 # when the tree could not be ended, at least its root
        process.wait(END_LIMIT)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _run(command: list[str], env: dict[str, str], stdin: str | None, limit: float) -> Answer:
    own_group = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True})
    with tempfile.TemporaryFile() as given, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        given.write((stdin or "").encode("utf-8"))
        given.seek(0)
        try:
            process = subprocess.Popen(command, stdin=given, stdout=out, stderr=err, env=env, **own_group)
        except FileNotFoundError:
            return Answer(127, "", "git is not installed")
        except OSError as failed:
            return Answer(127, "", f"git could not be started: {failed}")
        try:
            code = process.wait(limit)
        except subprocess.TimeoutExpired:
            _end(process)
            code = None
        except BaseException:          # Ctrl-C: nothing that was started here goes on alone
            _end(process)
            raise
        texts = []
        for file in (out, err):
            file.seek(0)
            texts.append(file.read().decode("utf-8", "replace").replace("\r\n", "\n"))
    return Answer(code, *texts)


def ask(folder: Path, *args: str, stdin: str | None = None, limit: float | None = None) -> Answer:
    """Run `git -C <folder> <args>` for at most `limit` seconds (None: LOCAL_LIMIT)."""
    limit = LOCAL_LIMIT if limit is None else limit
    end = time.monotonic() + limit
    git, env = ["git", "-C", str(folder), "-c", "core.askPass="], _environment()
    if "GIT_SSH_COMMAND" not in env and any(a in NETWORK for a in args):
        if _run([*git, "config", "--get", "core.sshCommand"], env, None, limit).code == 1:      # 1: not set
            env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    left = end - time.monotonic()
    answer = _run([*git, *args], env, stdin, left) if left > 0 else Answer(None, "", "")
    return answer if answer.code is not None else answer._replace(err=f"no answer in {round(limit, 1):g} s")


def line(answer: Answer) -> str:
    """Git's reason in one line, for a person. An address may hold a token, so what stands between
    `://` and `@` is removed first."""
    lines = [text.strip() for text in re.sub(r"://[^\n]*@", "://", answer.err).splitlines() if text.strip()]
    marked = [text for text in lines if text.startswith(("fatal:", "error:", "remote:"))]
    return (marked or lines or ["no message"])[-1]


def refused(answer: Answer) -> bool:
    """No sign-in, no right, or no such repository: trying again does not help."""
    return bool(REFUSED_RE.search(answer.err))


def no_such_ref(answer: Answer) -> bool:
    """The remote answered, and the ref that was asked for is not there."""
    return answer.code not in (0, None) and NO_REF in answer.err


def fetch(folder: Path, source: str, target: str, limit: float) -> Answer:
    """Fetch one ref of `origin` into a local ref. When another process of this computer is moving the
    same local ref, it is tried again. The `+` is on the local ref only."""
    end, left = time.monotonic() + limit, limit
    for attempt in range(1, LOCKED_TRIES + 1):
        answer = ask(folder, "fetch", "-q", "--no-tags", "--no-write-fetch-head", "--no-auto-maintenance",
                     "--recurse-submodules=no", "origin", f"+{source}:{target}", limit=left)
        if answer.code in (0, None) or not LOCKED_RE.search(answer.err) or attempt == LOCKED_TRIES:
            return answer
        time.sleep(random.uniform(0.02, 0.1))
        left = end - time.monotonic()
        if left <= 0:
            return answer
    return answer


def fetch_branch(checkout: Path, branch: str, limit: float) -> Answer:
    return fetch(checkout, f"refs/heads/{branch}", f"refs/remotes/origin/{branch}", limit)


def task_files(checkout: Path, branch: str, under: str = "") -> list[str]:
    """The paths of the task records on `origin`'s branch as last fetched; empty when it never was."""
    answer = ask(checkout, "ls-tree", "-r", "--name-only", "-z", f"refs/remotes/origin/{branch}",
                 *([under] if under else []))
    return [path for path in answer.out.split("\0") if RECORD_RE.search(path)] if answer.code == 0 else []


def origin_text(checkout: Path, branch: str, path: str) -> str | None:
    """A file's text on `origin`'s branch as last fetched, or None."""
    answer = ask(checkout, "cat-file", "blob", f"refs/remotes/origin/{branch}:{path}")
    return answer.out if answer.code == 0 else None


def record_number(path: str, author: str, year: int) -> int:
    """The number in a record's file name when it is this author's and year's, or a legacy one of that
    year; else 0. Anchored, because a slug may hold years of its own."""
    name = path.rsplit("/", 1)[-1]
    found = re.match(rf"TASK-(?:{re.escape(author)}-)?{re.escape(str(year))}-(\d{{4}})(?=-|\.md$)", name, re.ASCII)
    return int(found[1]) if found else 0
