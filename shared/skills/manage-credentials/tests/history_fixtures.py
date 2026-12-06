"""Fixtures of the Activity history tests (credential skill 1.2.0): a throwaway Git configuration, a
policy chain signed with fresh keys, and local clones that hold policy.json or relay.json versions.
Every key, login, computer and address here is fictional; no network."""
import base64
import copy
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from secret_store import canonical, keys, policy  # noqa: E402

_ENV_KEYS = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")
_saved: dict = {}
_folder = None
TIMES = tuple(1_755_501_000 + 600 * i for i in range(5))  # five commit times, ten minutes apart


def git_setup() -> None:
    global _folder
    _folder = tempfile.TemporaryDirectory()
    cfg = Path(_folder.name) / "gitconfig"
    cfg.write_text("[user]\n\tname = Test Person\n\temail = person@example.com\n"
                   "[init]\n\tdefaultBranch = main\n", "utf-8")
    for key in _ENV_KEYS:
        _saved[key] = os.environ.get(key)
    os.environ["GIT_CONFIG_GLOBAL"] = str(cfg)
    os.environ["GIT_CONFIG_NOSYSTEM"] = "1"


def git_teardown() -> None:
    for key, value in _saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    _folder.cleanup()


def git(path: Path, *args: str, env: dict | None = None) -> str:
    done = subprocess.run(["git", *args], cwd=str(path), capture_output=True, check=True,
                          env={**os.environ, **(env or {})})
    return done.stdout.decode("utf-8").strip()


def new_clone(root: Path, name: str = "clone") -> Path:
    path = root / name
    path.mkdir()
    git(path, "init", "--quiet", "--initial-branch=main")
    return path


def commit(path: Path, files: dict, message: str, when: int) -> str:
    """One commit of files (name -> document, written canonically) at the given time."""
    for name, doc in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(canonical.dumps(doc))
        git(path, "add", "--", name)
    stamp = f"{when} +1000"
    git(path, "commit", "--quiet", "-m", message, env={"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
    return git(path, "rev-parse", "HEAD")


class Team:
    """A schema-1 team policy chain: alice (administrator, laptop) creates it; later versions are made
    with next(change), signed by alice's key unless another is given."""

    def __init__(self) -> None:
        self.x, self.e = keys.generate_key_pairs()
        rx, re_ = keys.generate_key_pairs()
        people = {"alice": {"computers": {"laptop": policy.public_entry(self.x.public_key(), self.e.public_key())},
                            "disabled_refresher": []}}
        self.root = policy.create_trust_root(people, policy.public_entry(rx.public_key(), re_.public_key()),
                                             {"ops": ["alice"]}, ["alice"], self.e)
        self.versions = [self.root]

    @staticmethod
    def entry() -> dict:
        x, e = keys.generate_key_pairs()
        return policy.public_entry(x.public_key(), e.public_key())

    def next(self, change, signer=None, after: dict | None = None) -> dict:
        current = after or self.versions[-1]
        body = copy.deepcopy({k: v for k, v in current.items() if k not in ("signature", "writer", "endorsement")})
        change(body)
        body["epoch"], body["previous"] = current["epoch"] + 1, policy.object_hash(current)
        signed = policy.sign_policy(body, signer or self.e)
        self.versions.append(signed)
        return signed


def admit_bob(doc: dict) -> None:
    doc["people"]["bob"] = {"computers": {"desk": Team.entry()}, "disabled_refresher": []}
    doc["groups"]["ops"].append("bob")


def add_group(doc: dict) -> None:
    doc["groups"]["sales"] = ["alice"]


def relay_public() -> str:
    x, _e = keys.generate_key_pairs()
    return base64.b64encode(keys.raw_public(x.public_key())).decode("ascii")
