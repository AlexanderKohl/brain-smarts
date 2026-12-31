"""The rehearsals' own one-line message: scripts/join_line.py's text, with the starter scripts served from this checkout.

  python line.py mac|windows ORIGIN COMMIT PORT     prints the one line to paste, for the throwaway original at ORIGIN"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "shared" / "skills" / "manage-credentials"
sys.path.insert(0, str(SKILL / "scripts"))
import join_line  # noqa: E402

system, origin, commit, port = sys.argv[1:5]
ledger = json.loads((SKILL / "VERSION-LEDGER.json").read_text("utf-8"))


def digest(name):  # of the committed bytes, which the rehearsal serves: a Windows checkout has other line ends
    blob = subprocess.run(["git", "show", f"{commit}:{join_line.FOLDER}/{name}"], capture_output=True, check=True,
                          cwd=SKILL).stdout
    served = Path(sys.argv[5]) / name
    served.write_bytes(blob)
    return hashlib.sha256(blob).hexdigest()


text = join_line.message({
    "login": "rehearsal-person", "origin": origin, "origin_path": "example/brain", "commit": commit,
    "raw": f"http://127.0.0.1:{port}", "expect": f"{ledger['version']}:{ledger['fingerprint']}",
    "address": "https://github.com/example/team", "fingerprint": "a" * 64, "join": "0123456789abcdef",
    "sha_mac": digest("join.sh"), "sha_windows": digest("join.ps1")})
start = "(umask 077;" if system == "mac" else "& { $d="
print(next(line for line in text.splitlines() if line.startswith(start)))
