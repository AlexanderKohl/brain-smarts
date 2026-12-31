"""The one line an administrator sends (design credential-one-line-join.md, 4.1): what it names, proved before it is written.

facts(root, team_url, team_fingerprint, login, join_id) -> dict of names, an address, ids and hashes; nothing in it is secret.
The line installs exactly what this computer runs: the commit this computer's installed vault was built from. That commit must
be on the original's main, and both starter scripts must come from the public address byte for byte as this computer's own
verified mirror holds them; else LineRefused says why and no line is written.
message(facts) -> the text to send, from admin_page/static/explain.json, the one place the page reads it from too."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
FOLDER = "shared/skills/manage-credentials/scripts/install/bootstrap"
SCRIPTS = {"sha_mac": "join.sh", "sha_windows": "join.ps1"}
ORIGIN = re.compile(r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?")
KIND = "one-line"


class LineRefused(Exception):
    """No line can be written; the message says why and what to do."""


def _public(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "portable-ai-brain"})
    with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310 - an https address built below
        return answer.read(1 << 20)


def raw_address(origin: str, commit: str) -> str:
    found = ORIGIN.fullmatch(origin)
    if not found:
        raise LineRefused(f"this vault is installed from {origin}, which is not a GitHub address a new person can read; use "
                          "invite instead")
    return f"https://raw.githubusercontent.com/{found.group(1)}/{found.group(2)}/{commit}/{FOLDER}"


def facts(root: Path, team_url: str, team_fingerprint: str, login: str, join_id: str, *,
          public: Callable[[str], bytes] = _public) -> dict:
    import skill_version
    from install import layout, mirror, source, start
    places = layout.paths(root)
    env = start.admit_tools(root)["git_environment"]
    commit = (source.installed(root) or ("", ""))[1]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise LineRefused("this computer's vault does not record the version it was built from; install the offered update first")
    raw = raw_address(places.origin_url, commit)
    repo = mirror.check(root, env)
    code, _out, _err = mirror.run(repo, ["merge-base", "--is-ancestor", commit, source.MAIN], env)
    if code != 0:
        raise LineRefused("this computer runs a vault version that is not published on main; install the published one first")
    ledger = skill_version.recorded()
    found = {"login": login, "origin": places.origin_url.rstrip("/").removesuffix(".git"), "commit": commit, "raw": raw,
             "expect": f"{ledger['version']}:{ledger['fingerprint']}", "address": team_url.removesuffix(".git"),
             "fingerprint": team_fingerprint, "join": join_id,
             "origin_path": "/".join(ORIGIN.fullmatch(places.origin_url).groups())}
    for name, script in SCRIPTS.items():
        code, blob, _err = mirror.run(repo, ["cat-file", "blob", f"{commit}:{FOLDER}/{script}"], env, text=False)
        if code != 0:
            raise LineRefused("this computer's vault version has no one-line join yet; install the offered update first")
        try:
            held = public(f"{raw}/{script}")
        except Exception as error:  # noqa: BLE001 - whatever stops the download, a new person would meet it too
            raise LineRefused(f"the starter script cannot be read from the public address ({type(error).__name__}); the original "
                              "must be public for a one-line join") from None
        if held != blob:
            raise LineRefused("the public address answers another starter script than this computer's; nothing was written")
        found[name] = hashlib.sha256(blob).hexdigest()
    return found


def texts() -> dict:
    return json.loads((HERE / "admin_page" / "static" / "explain.json").read_text("utf-8"))["events"][KIND]


def message(params: dict) -> str:
    text = "\n".join(texts()["lines"])
    for name, value in params.items():
        text = text.replace("{" + name + "}", str(value))
    return text
