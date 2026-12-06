"""The bare mirror the installed copy reads every accepted commit from (design credential-admin-stage-4.md
2 step 1, round 2 finding 1).

create(root, git_env) makes root\\mirror\\brain.git with git init --bare and an empty template (no hook,
no info file) and proves its config with the bare-aware gitconfig.check_clone. fetch(root, url,
refspec, git_env) runs

  git --no-replace-objects --git-dir=<mirror> -c transfer.fsckObjects=true -c fetch.fsckObjects=true
      -c protocol.ext.allow=never -c gc.auto=0 -c maintenance.auto=false
      fetch --no-tags --prune --no-recurse-submodules --no-write-fetch-head <url> <refspec>

with GIT_NO_REPLACE_OBJECTS=1 in the environment too, after check_clone(bare=True) on the mirror. URL
and refspec are arguments, never read from the mirror's config (which has no remote); the refspec must
be layout.REFSPEC, and once layout.json exists the URL must be the pinned one. git is the admitted tool
when child_process has admitted one, else the git on git_env's PATH (the proved tool folders); never a
bare name, never the checkout as its repository. Refused names the step and its row of the recovery table
(install/recovery.py; review round 5, X9): tools-failing, mirror-bad, mirror-fetch-refused, origin-unreachable.
A mirror that is gone is made again by the next install (rollback.install_locked calls create before fetch, as
first.py does; review round 7, Z2), so mirror-bad's step ends with start.py install, unless the caller gives the
`ending` of its own step (round 8, AA2): first.py, on a root with no copy, passes FIRST_AGAIN, since no start.py is
there to run; a caller that passes none (start.py install, the tray's watcher, the page's offer) gets the table's
default, "<root>\\start.py install".
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from install import layout  # noqa: E402

FETCH_TIMEOUT = 900
GIT_TIMEOUT = 120
SAFE_CONFIG = ("-c", "transfer.fsckObjects=true", "-c", "fetch.fsckObjects=true", "-c", "protocol.ext.allow=never",
               "-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "core.fsmonitor=false")
FIRST_AGAIN = "run first.py again"  # mirror-bad's ending from first.py (round 8, AA2): no start.py is there yet


class Refused(Exception):
    """The mirror cannot be made, checked or fetched; the message names the step and its row."""


def _repair(key: str, **values: object) -> str:
    """A row of the recovery table (install/recovery.py with start.RECOVERY)."""
    from install import recovery

    return recovery.repair(key, **values)


def _bad(mirror: Path, root: Path, ending: str | None) -> str:
    """The mirror-bad row; its ending the caller's when given, else the table's default (round 8, AA2)."""
    return _repair("mirror-bad", mirror=mirror, root=root, **({"ending": ending} if ending else {}))


def path(root: str | os.PathLike) -> Path:
    return Path(root) / layout.MIRROR


def git_path(git_env: Mapping[str, str]) -> str:
    """The proved git: the admitted one, else the one on git_env's PATH; absolute, or Refused."""
    import child_process

    admitted = child_process.admitted().get("git")
    if admitted:
        return admitted
    found = shutil.which("git", path=git_env.get("PATH", ""))
    if not found:
        raise Refused(f"git is not on the proved PATH. {_repair('tools-failing')}")
    return os.path.abspath(found)


def environment(git_env: Mapping[str, str]) -> dict[str, str]:
    return {**{str(k): str(v) for k, v in git_env.items()}, "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_TERMINAL_PROMPT": "0"}


def run(repository: str | os.PathLike, args: Sequence[str], git_env: Mapping[str, str], *,
        timeout: float = GIT_TIMEOUT, text: bool = True) -> tuple[int, str | bytes, str]:
    """git with --no-replace-objects --git-dir=<repository> and the safe -c settings; (code, stdout, stderr)."""
    import child_process

    git = git_path(git_env)
    argv = [git, "--no-replace-objects", f"--git-dir={repository}", *SAFE_CONFIG, *args]
    done = child_process.run(argv, env=environment(git_env), cwd=str(repository), capture_output=True,
                             stdin=child_process.DEVNULL, timeout=timeout)
    out = done.stdout.decode("utf-8", "replace") if text else done.stdout
    return done.returncode, out, done.stderr.decode("utf-8", "replace")


def check(root: str | os.PathLike, git_env: Mapping[str, str], *, ending: str | None = None) -> Path:
    """The mirror, proved by the bare-aware check_clone; Refused naming the key (mirror-bad's step ends with ending
    when given; round 8, AA2)."""
    from admin_page import gitconfig

    mirror = path(root)
    if not (mirror / "HEAD").is_file() or not (mirror / "config").is_file():
        raise Refused(f"{mirror} is not a bare repository. {_bad(mirror, Path(root), ending)}")
    try:
        gitconfig.check_clone(mirror, git_path(git_env), environment(git_env), bare=True)
    except gitconfig.Refused as exc:  # gitconfig's own line: the configuration refused, as tools.py reports it
        raise Refused(f"{exc}. {_repair('tools-failing')}") from None
    return mirror


def create(root: str | os.PathLike, git_env: Mapping[str, str], *, ending: str | None = None) -> Path:
    """git init --bare root\\mirror\\brain.git (nothing when it exists); then the bare check."""
    import child_process

    mirror = path(root)
    if not mirror.exists():
        mirror.parent.mkdir(parents=True, exist_ok=True)
        done = child_process.run([git_path(git_env), "-c", "init.defaultBranch=main", "init", "--bare", "--quiet",
                                  "--template=", str(mirror)], env=environment(git_env), cwd=str(mirror.parent),
                                 capture_output=True, stdin=child_process.DEVNULL, timeout=GIT_TIMEOUT)
        if done.returncode != 0:
            raise Refused(f"git init --bare {mirror} failed: {done.stderr.decode('utf-8', 'replace').strip()}. "
                          f"{_bad(mirror, Path(root), ending)}")
    return check(root, git_env, ending=ending)


def fetch(root: str | os.PathLike, url: str, refspec: str, git_env: Mapping[str, str], *,
          ending: str | None = None) -> str | None:
    """Fetch origin's branches into refs/remotes/origin/* of the mirror; the commit at
    refs/remotes/origin/main afterwards, or None when origin has no main. A failed fetch is one line with the
    origin-unreachable row (review round 5, X9); ending is mirror-bad's, for check (round 8, AA2)."""
    if refspec != layout.REFSPEC:
        raise Refused(f"the refspec {refspec} is not {layout.REFSPEC}. {_repair('mirror-fetch-refused')}")
    try:
        layout.check_url(url)
        pinned = layout.paths(root).origin_url
    except layout.NotInstalled:
        pinned = url  # the first install: first.py shows the URL and the owner types it back
    except layout.LayoutError as exc:
        raise Refused(str(exc)) from None
    if url != pinned:
        raise Refused(f"{url} is not the pinned origin {pinned}. {_repair('mirror-fetch-refused')}")
    mirror = check(root, git_env, ending=ending)
    code, _, err = run(mirror, ["fetch", "--no-tags", "--prune", "--no-recurse-submodules", "--no-write-fetch-head",
                                url, refspec], git_env, timeout=FETCH_TIMEOUT)
    if code != 0:
        raise Refused(f"the fetch from {url} failed: {err.strip()[-400:]}. {_repair('origin-unreachable')}")
    return head(root, git_env)


def head(root: str | os.PathLike, git_env: Mapping[str, str], ref: str = "refs/remotes/origin/main") -> str | None:
    """The commit a ref of the mirror names, or None."""
    code, out, _ = run(path(root), ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], git_env)
    return out.strip() if code == 0 and out.strip() else None
