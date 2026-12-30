"""The offer and the export (design credential-admin-stage-4.md 2 steps 1, 3 and 4).

offer(root, git_env) reads the mirror's refs/remotes/origin/main, never the checkout: SKILL.md's
metadata.version and VERSION-LEDGER.json at that commit, and the skill's fingerprint computed from the
commit's own blobs (the algorithm of skill_version.fingerprint). A version newer than the installed
one, recorded in the ledger under the same version and with the fingerprint the commit's files give,
is an Offer (version, commit, author, date, changed files); anything else is None. commit= (keyword)
offers a commit for a development install (start.py install --commit): it must be reachable from a
branch of origin in the mirror.

export(offer, dest, git_env) runs git archive <commit> -- shared/skills/manage-credentials from the
mirror (the commit's objects, never a working tree), extracts it into dest\\skill refusing every link,
absolute path or path that leaves the folder, then checks the exported tree: its fingerprint equals
the ledger in the same commit and its SKILL.md names the offered version; else ExportRefused ("not an
accepted commit") and dest\\skill is removed.

A commit holding a compiled file (a name ending .pyc or .pyo, or a __pycache__ or .pytest_cache folder,
in any case) is refused with CompiledRefused (code compiled-file): by commit_fingerprint, so no such
commit is offered or typed, and by _extract before anything is written (review round 1, finding 9).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Mapping

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import skill_version  # noqa: E402
from install import layout, mirror  # noqa: E402

SKILL_PATH = "shared/skills/manage-credentials"
LEDGER_NAME = "VERSION-LEDGER.json"
MAIN = "refs/remotes/origin/main"
CHANGED_SHOWN = 20
_VERSION = re.compile(r"^\s+version:\s*([0-9]+\.[0-9]+\.[0-9]+)\s*$", re.MULTILINE)
_SKIPPED_PARTS = {"__pycache__", ".pytest_cache"}
_COMPILED_PARTS = {"__pycache__", ".pytest_cache"}
_COMPILED_SUFFIXES = (".pyc", ".pyo")
_NAME = re.compile(r"^(\d+\.\d+\.\d+)-([0-9a-f]{12})$")


class Refused(Exception):
    """No offer or no export; the message names the step and the repair."""


class ExportRefused(Refused):
    """The exported tree is not an accepted commit (fingerprint or version mismatch)."""


class CompiledRefused(Refused):
    """The commit holds a compiled file, which the fingerprint would not cover: not an accepted commit."""

    code = "compiled-file"


@dataclass(frozen=True)
class Offer:
    version: str
    commit: str
    author: str
    date: str
    changed_files: tuple[str, ...]
    fingerprint: str = ""
    mirror: Path = field(default=Path(), compare=False)

    @property
    def name(self) -> str:
        """The version folder's name, <version>-<commit12>."""
        return f"{self.version}-{self.commit[:12]}"


def version_of(skill_md: str) -> str | None:
    front = skill_md.split("---", 2)[1] if skill_md.startswith("---") else ""
    found = _VERSION.search(front)
    return found.group(1) if found else None


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _skipped(relative: str) -> bool:
    parts = PurePosixPath(relative).parts
    return relative == LEDGER_NAME or bool(_SKIPPED_PARTS & set(parts)) or relative.endswith(".pyc")


def compiled(relative: str) -> bool:
    """True for a compiled file or a cache folder: a name ending .pyc or .pyo, or a path part
    __pycache__ or .pytest_cache, compared without regard to case."""
    parts = [part.lower() for part in PurePosixPath(relative).parts]
    return bool(_COMPILED_PARTS & set(parts)) or relative.rstrip("/").lower().endswith(_COMPILED_SUFFIXES)


def _refuse_compiled(name: str, commit: str | None = None) -> None:
    where = f" in {commit}" if commit else ""
    raise CompiledRefused(f"[{CompiledRefused.code}] {name}{where} is a compiled file or a cache folder, which the "
                          "fingerprint does not cover. Repair: not an accepted commit; remove it from the commit")


def _digest(items: list[tuple[str, bytes]]) -> str:
    """skill_version.fingerprint's algorithm over (relative posix path, bytes): sorted by its file_order, the
    same on every system, line endings made LF."""
    digest = hashlib.sha256()
    for relative, data in sorted(items, key=lambda item: skill_version.file_order(item[0])):
        digest.update(relative.encode("utf-8") + b"\0")
        digest.update(data.replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def fingerprint(tree: str | os.PathLike) -> str:
    """The skill fingerprint of a folder (an exported skill); links are not followed."""
    base = Path(tree)
    items = []
    for path in base.rglob("*"):
        relative = path.relative_to(base).as_posix()
        if path.is_file() and not path.is_symlink() and not _skipped(relative):
            items.append((relative, path.read_bytes()))
    return _digest(items)


def _blob(repo: Path, commit: str, relative: str, git_env: Mapping[str, str]) -> bytes | None:
    code, out, _ = mirror.run(repo, ["cat-file", "blob", f"{commit}:{relative}"], git_env, text=False)
    return out if code == 0 else None


def commit_fingerprint(repo: Path, commit: str, git_env: Mapping[str, str]) -> str:
    """The skill fingerprint computed from the commit's blobs, without a working tree."""
    code, out, err = mirror.run(repo, ["ls-tree", "-r", "-z", "--full-tree", commit, "--", SKILL_PATH + "/"],
                                git_env, text=False)
    if code != 0:
        raise Refused(f"the tree of {commit} cannot be listed ({err.strip()}). Repair: fetch again")
    entries, prefix = [], SKILL_PATH + "/"
    for record in out.split(b"\0"):
        if not record:
            continue
        meta, _, name = record.partition(b"\t")
        mode, kind, sha = meta.decode().split()
        relative = name.decode("utf-8")[len(prefix):]
        if compiled(relative):
            _refuse_compiled(name.decode("utf-8"), commit)
        if kind != "blob" or mode == "120000":
            if kind == "commit":
                raise Refused(f"{name.decode()} in {commit} is a submodule. Repair: not an accepted commit")
            if mode == "120000":
                raise Refused(f"{name.decode()} in {commit} is a link. Repair: not an accepted commit")
            continue
        if not _skipped(relative):
            entries.append((relative, sha))
    if not entries:
        return _digest([])
    request = "".join(f"{sha}\n" for _, sha in entries).encode()
    import child_process

    done = child_process.run([mirror.git_path(git_env), "--no-replace-objects", f"--git-dir={repo}",
                              *mirror.SAFE_CONFIG, "cat-file", "--batch"], input=request, capture_output=True,
                             env=mirror.environment(git_env), cwd=str(repo), timeout=mirror.GIT_TIMEOUT)
    if done.returncode != 0:
        raise Refused(f"the blobs of {commit} cannot be read. Repair: fetch again")
    data, position, items = done.stdout, 0, []
    for relative, sha in entries:
        end = data.index(b"\n", position)
        header = data[position:end].split()
        if len(header) != 3 or header[0].decode() != sha or header[1] != b"blob":
            raise Refused(f"{relative} in {commit} cannot be read. Repair: fetch again")
        size = int(header[2])
        items.append((relative, data[end + 1:end + 1 + size]))
        position = end + 1 + size + 1
    return _digest(items)


def installed(root: str | os.PathLike) -> tuple[str, str] | None:
    """(version, commit or commit12) of the current installed copy, or None before an install."""
    try:
        current = json.loads((Path(root) / layout.CURRENT).read_text("utf-8")).get("current")
    except (OSError, ValueError, AttributeError):
        return None
    found = _NAME.match(current or "")
    if not found:
        return None
    commit = found.group(2)
    try:
        recorded = json.loads((Path(root) / "versions" / current / "MANIFEST.json").read_text("utf-8")).get("commit")
        if isinstance(recorded, str) and recorded.startswith(commit):
            commit = recorded
    except (OSError, ValueError, AttributeError):
        pass
    return found.group(1), commit


def expected(found: Offer | None, pins: str | None) -> Offer | None:
    """found, or Refused unless found is exactly the version and fingerprint of pins ("2.4.5:<64 hex>", first.py --expect): the
    line an administrator's computer wrote names what may be installed, so nobody types the address or version back."""
    if found is not None and pins and pins != f"{found.version}:{found.fingerprint}":
        raise Refused(f"your repository holds credential skill {found.version} ({found.fingerprint[:12]}), and this line "
                      f"is for {pins.partition(':')[0]} ({pins.partition(':')[2][:12]}). Repair: bring your brain up to "
                      "date and push it to your own GitHub, or ask for a new line when yours is the newer one")
    return found


def offer(root: str | os.PathLike, git_env: Mapping[str, str], *, commit: str | None = None,
          repair: bool = False) -> Offer | None:
    """The offer at the mirror's origin/main (or at commit, reachable from a branch of origin); None
    when there is nothing newer, recorded and fingerprint-correct there. repair (first.py's repair install,
    review round 3 T1): the installed version and commit itself may be offered again, since origin/main
    normally holds the very version whose copy fails."""
    repo = mirror.check(root, git_env)
    if commit is None:
        chosen = mirror.head(root, git_env, MAIN)
        if chosen is None:
            return None
    else:
        if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
            raise Refused(f"{commit} is not a commit id. Repair: give the full commit id")
        chosen = mirror.head(root, git_env, commit)
        if chosen is None:
            raise Refused(f"{commit} is not in the mirror. Repair: push it to a branch of origin, then fetch")
        code, out, _ = mirror.run(repo, ["for-each-ref", "--format=%(refname)", "--contains", chosen,
                                         "refs/remotes/origin/"], git_env)
        if code != 0 or not out.strip():
            raise Refused(f"{commit} is on no branch of origin. Repair: push it to a branch of origin, then fetch")
    skill_md, ledger_bytes = (_blob(repo, chosen, f"{SKILL_PATH}/SKILL.md", git_env),
                              _blob(repo, chosen, f"{SKILL_PATH}/{LEDGER_NAME}", git_env))
    if skill_md is None or ledger_bytes is None:
        return None
    version = version_of(skill_md.decode("utf-8", "replace"))
    try:
        ledger = json.loads(ledger_bytes.decode("utf-8"))
    except ValueError:
        return None
    if not version or not isinstance(ledger, dict) or ledger.get("version") != version:
        return None
    now = installed(root)
    if now and not repair and _key(version) <= _key(now[0]):
        return None
    if now and repair and _key(version) < _key(now[0]):
        return None  # a repair takes the installed version again or a newer one, never an older one
    digest = commit_fingerprint(repo, chosen, git_env)
    if ledger.get("fingerprint") != digest:
        return None
    code, out, _ = mirror.run(repo, ["log", "-1", "--no-show-signature", "--no-mailmap", "--format=%an%x00%aI",
                                     chosen], git_env)
    author, _, date = out.strip().partition("\0") if code == 0 else ("", "", "")
    changed: list[str] = []
    base = mirror.head(root, git_env, now[1]) if now else None
    if base:
        code, out, _ = mirror.run(repo, ["diff", "--no-ext-diff", "--no-textconv", "--name-only", "-z", base, chosen,
                                         "--", SKILL_PATH], git_env)
        changed = [name for name in out.split("\0") if name] if code == 0 else []
    if not base or code != 0:
        code, out, _ = mirror.run(repo, ["ls-tree", "-r", "-z", "--name-only", "--full-tree", chosen, "--",
                                         SKILL_PATH + "/"], git_env)
        changed = [name for name in out.split("\0") if name]
    prefix = SKILL_PATH + "/"
    changed = sorted(name[len(prefix):] if name.startswith(prefix) else name for name in changed)
    return Offer(version=version, commit=chosen, author=author, date=date, changed_files=tuple(changed),
                 fingerprint=digest, mirror=repo)


def _extract(archive: bytes, dest: Path) -> None:
    prefix = SKILL_PATH + "/"
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
        members = tar.getmembers()
        for member in members:  # before anything is written
            if member.type != tarfile.XGLTYPE and compiled(member.name):
                _refuse_compiled(member.name)
        for member in members:
            if member.name in ("pax_global_header",) or member.type == tarfile.XGLTYPE:
                continue
            name = member.name.rstrip("/")
            if name in ("shared", "shared/skills", SKILL_PATH):
                continue
            if not name.startswith(prefix):
                raise Refused(f"the archive holds {member.name}, outside the skill. Repair: not an accepted commit")
            relative = PurePosixPath(name[len(prefix):])
            if relative.is_absolute() or ".." in relative.parts or ":" in name or "\\" in name:
                raise Refused(f"the archive holds the path {member.name}. Repair: not an accepted commit")
            target = dest.joinpath(*relative.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isreg():
                target.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                target.write_bytes(source.read() if source else b"")
            else:
                raise Refused(f"the archive holds {member.name}, which is a link or a special file. Repair: not "
                              "an accepted commit")


def export(offer: Offer, dest: str | os.PathLike, git_env: Mapping[str, str]) -> Path:
    """Export the skill at offer.commit from the mirror into dest\\skill and check it; dest\\skill."""
    repo = Path(offer.mirror)
    root = repo.parent.parent
    mirror.check(root, git_env)
    skill = Path(dest) / "skill"
    if skill.exists():
        raise Refused(f"{skill} exists. Repair: remove the partial folder and install again")
    code, out, err = mirror.run(repo, ["archive", "--format=tar", offer.commit, "--", SKILL_PATH], git_env,
                                text=False)
    if code != 0:
        raise Refused(f"git archive {offer.commit} failed: {err.strip()}. Repair: fetch again")
    skill.mkdir(parents=True)
    try:
        _extract(out, skill)
        try:
            ledger = json.loads((skill / LEDGER_NAME).read_text("utf-8"))
            exported_version = version_of((skill / "SKILL.md").read_text("utf-8"))
        except (OSError, ValueError) as exc:
            raise ExportRefused(f"the export has no readable ledger or SKILL.md ({exc}). Repair: not an accepted "
                                "commit") from None
        if exported_version != offer.version or not isinstance(ledger, dict) or ledger.get("version") != offer.version:
            raise ExportRefused(f"the export names version {exported_version}, not {offer.version}. Repair: not an "
                                "accepted commit")
        if fingerprint(skill) != ledger.get("fingerprint"):
            raise ExportRefused("the exported files do not match the ledger of their commit. Repair: not an "
                                "accepted commit")
    except BaseException:
        shutil.rmtree(skill, ignore_errors=True)
        raise
    return skill
