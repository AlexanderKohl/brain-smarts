"""A fictional brain for the tasks tests: owner profile, stores, nodes, pointers and Git checkouts.

Every name, title and value here is invented (SMART-RULE-0008). The two brains are `sam` and `bob`.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
SESSION = Path(__file__).resolve().parents[3] / "repository-preflight" / "scripts" / "session.py"
CLOSE_SECONDS = 5      # how long close() waits for a process that is just ending to let its files go

STAMP = "2026-03-01T09:00:00+10:00"
NOW = "2026-03-10T09:00:00+10:00"
LATER = "2026-03-10T10:30:00+10:00"
TEMPLATE = ("---\nid: template-TASK-YYYY-NNNN\ntitle: Clear action or outcome\ntype: task\nschema_version: 0.2\n"
            "contract: /CONTRACT.md\nstatus: inbox\nowner: OWNER_SHORT_NAME\npriority: normal\n"
            "created: YYYY-MM-DDTHH:mm:ss+HH:MM\nupdated: YYYY-MM-DDTHH:mm:ss+HH:MM\ndue: null\nnext_review: null\n"
            "waiting_on: null\nproject_refs: []\nskill_refs: []\ndepends_on: []\nteam: null\nclaimed_by: null\n"
            "claimed_at: null\n---\n\n# Clear action or outcome\n\n## Outcome\n\n## Current position\n\n"
            "## Next action\n\n## Completion criteria\n\n## History\n")

CARD_ID, EVENT_ID = "sam-20260107T090000Z", "sam-20260104T090000Z"
CARD = ("---\nid: {id}\ntitle: show me the frost dates\ntype: board_card\nschema_version: 0.2\n"
        "contract: /CONTRACT.md\nparent: {parent}\ncreated: {stamp}\nupdated: {stamp}\nowner: Sam\n"
        "track: beds\nstate: queued\nversion: null\nbranch: null\nasked: 2026-01-07\nauthor: sam\n---\n\n"
        "# show me the frost dates\n\n## To check\n\nOpen Beds and look at the dates.\n")


def record(tid: str, title: str, status: str, author: str | None = "sam", refs: list[str] | None = None,
           history: str | None = None, body: str = "", **fields: str) -> str:
    meta = {"id": tid, "title": title, "type": "task", "schema_version": "0.2", "contract": "/CONTRACT.md",
            "status": status, "owner": "Sam", "author": author, "priority": "normal", "created": STAMP,
            "updated": STAMP, "due": "null", "next_review": "null", "waiting_on": "null"}
    if author is None:
        del meta["author"]
    meta.update(fields)
    lines = [f"{k}: {v}" for k, v in meta.items()]
    lines += ["project_refs:" if refs else "project_refs: []"] + [f"  - {r}" for r in refs or []]
    entry = history if history is not None else f"- {STAMP} – {author or 'sam'}: captured"
    return "---\n" + "\n".join(lines) + f"\n---\n\n# {title}\n\n{body}## History\n\n{entry}\n"


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "user.name=sam", "-c", "user.email=sam@example.com",
                           "-c", "init.defaultBranch=main", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr}")
    return done.stdout


def _writable_again(remove, path, _error) -> None:
    """For shutil.rmtree: clear the read-only bit (Git's object files) and try once more. What still
    cannot be removed is left to `Brain.close`, which looks whether the folder is gone."""
    try:
        os.chmod(path, os.stat(path).st_mode | stat.S_IWRITE)
        if remove in (os.unlink, os.remove, os.rmdir):
            remove(path)
    except OSError:
        pass


class Brain:
    """A temporary brain: <tmp>/brain (CONTRACT.md, memory/) and <tmp>/repos for checkouts.

    After `publish` it has bare remotes, <tmp>/mechanics.git and <tmp>/memory.git, and can have session
    copies (<tmp>/sessions/<name>) and a second computer (<tmp>/second/brain)."""

    def __init__(self, author: str = "Sam") -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="brain-tasks-"))
        self.root = self.tmp / "brain"
        self.repos = self.tmp / "repos"
        self.repos.mkdir(parents=True)
        (self.root / "memory").mkdir(parents=True)
        (self.root / "CONTRACT.md").write_text("---\nid: contract\n---\n", encoding="utf-8")
        self.profile(author)
        self.store = self.root / "memory" / "tasks"
        for folder in ("inbox", "open", "completed", "templates"):
            (self.store / folder).mkdir(parents=True)
        (self.store / "templates" / "TASK_TEMPLATE.md").write_text(TEMPLATE, encoding="utf-8")

    def profile(self, author: str | None) -> None:
        name = f"owner_short_name: {author}\n" if author else ""
        (self.root / "memory" / "OWNER.md").write_text(
            f"---\nid: owner-profile\n{name}timezone: UTC (+00:00)\nproject_repos_root: {self.repos.as_posix()}\n---\n",
            encoding="utf-8")

    def close(self) -> None:
        """Remove the whole folder. One that is still there after CLOSE_SECONDS is an error: a process
        the test started still holds a file in it."""
        handler = {"onexc" if sys.version_info >= (3, 12) else "onerror": _writable_again}
        deadline = time.monotonic() + CLOSE_SECONDS
        while self.tmp.exists():
            shutil.rmtree(self.tmp, **handler)
            if not self.tmp.exists():
                return
            if time.monotonic() >= deadline:
                raise RuntimeError(f"the test folder {self.tmp} is still there")
            time.sleep(0.1)

    def publish(self) -> None:
        """Make the brain and its memory Git repositories on `main`, each pushed to a bare remote of its own."""
        (self.root / ".gitignore").write_text("memory/\nlibrary/\n", encoding="utf-8")
        for name, repo in (("mechanics", self.root), ("memory", self.root / "memory")):
            origin = self.tmp / f"{name}.git"
            git(self.tmp, "init", "-q", "--bare", str(origin))
            git(repo, "init", "-q")
            git(repo, "config", "credential.helper", "")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", "start")
            git(repo, "remote", "add", "origin", str(origin))
            git(repo, "push", "-q", "-u", "origin", "main")

    def session_copy(self, name: str) -> Path:
        """A session copy of the published brain, as session.py makes it; its root."""
        folder = self.tmp / "sessions"
        done = subprocess.run([sys.executable, str(SESSION), "--root", str(self.root), "start", name,
                               "--sessions", str(folder)], capture_output=True, text=True, encoding="utf-8")
        if done.returncode:
            raise RuntimeError(done.stdout + done.stderr)
        return folder / name

    def second_computer(self) -> Path:
        """Another clone of both remotes, as a second computer has them; its brain root. Its OWNER.md is
        the same file, so it names the same folder for project checkouts."""
        root = self.tmp / "second" / "brain"
        root.parent.mkdir()
        for name, repo in (("mechanics", root), ("memory", root / "memory")):
            git(self.tmp, "clone", "-q", str(self.tmp / f"{name}.git"), str(repo))
            git(repo, "config", "credential.helper", "")
        return root

    def counter(self, author: str, year: int) -> list[int]:
        """The numbers on the counter's chain in the bare memory remote, newest first; empty without one."""
        remote, ref = self.tmp / "memory.git", f"refs/brain/task-numbers/{author}/{year}"
        if not git(remote, "for-each-ref", ref):
            return []
        return [int(git(remote, "cat-file", "blob", f"{commit}:number"))
                for commit in git(remote, "rev-list", ref).split()]

    def hook(self, text: str, name: str = "pre-receive") -> None:
        """A hook of the bare memory remote. Executable, because Git on Linux passes over one that is not."""
        path = self.tmp / "memory.git" / "hooks" / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(f"#!/bin/sh\n{text.rstrip()}\n".replace("\r\n", "\n").encode("utf-8"))
        path.chmod(0o755)

    def board(self, node: str, board_id: str) -> None:
        """Register a board for a memory node ("/memory/projects/garden"), beside those registered before.
        It has one card and one event, so that Git keeps both folders."""
        rel = node.strip("/").removeprefix("memory/")
        config = self.root / "memory" / "skills" / "owner-board" / "config" / "boards.json"
        entries = json.loads(config.read_text(encoding="utf-8"))["boards"] if config.is_file() else []
        label = board_id.replace("-", " ").capitalize()
        entries.append({"id": board_id, "label": label, "status": f"{rel}/status", "blurb": f"A fictional {board_id}"})
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps({"boards": entries}, indent=2), encoding="utf-8")
        status = self.root / "memory" / rel / "status"
        for folder in ("cards", "events"):
            (status / folder).mkdir(parents=True)
        (status / "board.json").write_text(json.dumps(
            {"id": board_id, "label": label, "tracks": {"beds": {"label": "Beds", "done": 0, "of": 3}}}, indent=2),
            encoding="utf-8")
        (status / "cards" / f"{CARD_ID}.md").write_text(
            CARD.format(id=CARD_ID, parent=f"/memory/{rel}", stamp=STAMP), encoding="utf-8")
        (status / "events" / f"{EVENT_ID}.json").write_text(json.dumps(
            {"id": EVENT_ID, "schema": "owner-board/events/v1", "kind": "accept", "by": "sam",
             "saved_at": "2026-01-04T09:00:00Z", "card": None, "version": "1.0.0", "title": "first release"}, indent=2),
            encoding="utf-8")

    def add(self, folder: str, stem: str, text: str, store: Path | None = None) -> Path:
        path = (store or self.store) / folder / f"{stem}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def node(self, rel: str, title: str, node_type: str = "project", **fields: str) -> Path:
        folder = self.root / rel.strip("/")
        folder.mkdir(parents=True, exist_ok=True)
        extra = "".join(f"{k}: {v}\n" for k, v in fields.items())
        (folder / "README.md").write_text(
            f"---\nid: {folder.name}-readme\ntitle: {title}\ntype: node_readme\nnode_type: {node_type}\n"
            f"created: {STAMP}\n{extra}---\n\n# {title}\n", encoding="utf-8")
        return folder

    def checkout(self, name: str, branch: str = "main", joining_branch: str | None = None) -> Path:
        """A clone of a fresh bare origin, with brain/ committed and pushed on `branch`."""
        origin = self.tmp / "origins" / f"{name}.git"
        origin.mkdir(parents=True)
        git(origin, "init", "--bare", "-q")
        clone = self.repos / name
        git(self.repos, "clone", "-q", str(origin), name)
        git(clone, "checkout", "-q", "-b", branch)
        (clone / "brain").mkdir()
        (clone / "brain" / "README.md").write_text("---\nid: brain\n---\n", encoding="utf-8")
        if joining_branch:
            (clone / "brain" / "JOINING.md").write_text(
                f"---\nid: joining\ntitle: Joining\njoining:\n  repository: {name}\n  working_branch: {joining_branch}\n---\n",
                encoding="utf-8")
        git(clone, "add", ".")
        git(clone, "commit", "-q", "-m", "start")
        git(clone, "push", "-q", "-u", "origin", branch)
        return clone

    def text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")
