"""The move run lock across two real processes (design credential-move-fix.md, SMART-RULE-0022), kept as a
script that can be run again:

  python move_lock_real_run.py

Process A starts a move in a throwaway folder and holds the operations lock inside its first publication
(the team put waits until the parent releases it). Process B, a second OS process, resumes the same move by
its operation id while A holds the lock and must be refused with the existing message ("another process
holds the move operations; try again") after the lock's 30 seconds, having published nothing. A is then
released and finishes with the source unchanged. The stores and the relay are the stand-ins of
test_stage3_move_unit.py; the lock, operations.json and the processes are real. The run works only in a
new folder under the system's temporary folder, refuses to start otherwise, and proves its clean-up.
Exit 0 when every check passed. Every value is fictional."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _homes(folder: Path):
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(HERE.parent / "scripts"))
    from unittest import mock

    from test_stage3_move_unit import FakeStore, StubRelay  # noqa: E402

    from secret_store import delete_ops, move  # noqa: E402
    mock.patch.object(delete_ops, "_is_admin", side_effect=lambda store: store.admin).start()
    personal, team = FakeStore(folder), FakeStore(folder / "team", team=True)
    relay = StubRelay({})
    homes = move.Homes(personal=personal, team=team, admin=relay.admin, records={})
    return move, homes, personal, team


def hold(folder: Path) -> int:
    """Process A: start a move whose team put waits, under the lock, until the parent releases it."""
    move, homes, personal, team = _homes(folder)
    source = personal.add("api-demo", {"api_key": "fictional-key-1"})
    put = team.put_entry

    def waiting_put(*args, **kwargs):
        (folder / "held").write_text("1", "utf-8")
        deadline = time.monotonic() + 120
        while not (folder / "release").exists():
            if time.monotonic() > deadline:
                raise SystemExit("never released")
            time.sleep(0.1)
        return put(*args, **kwargs)
    team.put_entry = waiting_put
    result = move.to_team(homes, "api-demo")
    print(json.dumps({"stage": result.stage, "source_live": delete_ops_live(personal, source),
                      "team_writes": team.writes}))
    return 0


def delete_ops_live(store, oid) -> bool:
    from secret_store import delete_ops
    return delete_ops.live(store.policy, oid)


def resume(folder: Path) -> int:
    """Process B: resume the same move by id while A holds the lock."""
    move, homes, _personal, team = _homes(folder)
    operation = next(iter(json.loads((folder / "operations.json").read_text("utf-8"))["operations"]))
    started = time.monotonic()
    try:
        move.resume(operation, homes)
        outcome = "ran"
    except move.SecretStoreError as error:
        outcome = str(error)
    print(json.dumps({"outcome": outcome, "seconds": round(time.monotonic() - started, 1),
                      "team_writes": team.writes}))
    return 0


def main() -> int:
    temp_root = Path(tempfile.gettempdir()).resolve()
    folder = Path(tempfile.mkdtemp(prefix="move-lock-run-")).resolve()
    if temp_root not in folder.parents or any(folder.iterdir()):
        print(f"refused: {folder} is not a new folder under {temp_root}")
        return 2
    checks: list[tuple[str, bool]] = []
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    try:
        a = subprocess.Popen([sys.executable, str(Path(__file__)), "--hold", str(folder)], cwd=HERE, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = time.monotonic() + 60
        while not (folder / "held").exists() and time.monotonic() < deadline and a.poll() is None:
            time.sleep(0.1)
        checks.append(("process A holds the lock inside its first publication", (folder / "held").exists()))
        b = subprocess.run([sys.executable, str(Path(__file__)), "--resume", str(folder)], cwd=HERE, env=env,
                           capture_output=True, text=True, timeout=120)
        said_b = json.loads(b.stdout.strip().splitlines()[-1]) if b.stdout.strip() else {"outcome": b.stderr[-400:]}
        checks.append(("process B is refused with the existing message",
                       said_b.get("outcome") == "another process holds the move operations; try again"))
        checks.append(("process B waited the lock's 30 seconds", said_b.get("seconds", 0) >= 29))
        checks.append(("process B published nothing", said_b.get("team_writes") == 0))
        (folder / "release").write_text("1", "utf-8")
        out, err = a.communicate(timeout=120)
        said_a = json.loads(out.strip().splitlines()[-1]) if out.strip() else {"error": err[-400:]}
        checks.append(("process A finishes", said_a.get("stage") == "finished"))
        checks.append(("the source is unchanged", said_a.get("source_live") is True))
        checks.append(("the copy was written once", said_a.get("team_writes") == 1))
        record = next(iter(json.loads((folder / "operations.json").read_text("utf-8"))["operations"].values()))
        checks.append(("operations.json holds the move finished", record["stage"] == "finished"))
        print("process B:", json.dumps(said_b))
        print("process A:", json.dumps(said_a))
    finally:
        import shutil
        shutil.rmtree(folder, ignore_errors=True)
    checks.append(("clean-up: the throwaway folder is gone", not folder.exists()))
    for name, ok in checks:
        print(f"{'ok' if ok else 'FAILED'}  {name}")
    return 0 if all(ok for _n, ok in checks) else 1


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("--hold", "--resume"):
        raise SystemExit((hold if sys.argv[1] == "--hold" else resume)(Path(sys.argv[2])))
    raise SystemExit(main())
