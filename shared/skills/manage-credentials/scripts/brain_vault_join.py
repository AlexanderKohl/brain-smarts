"""brain-vault join: this computer joins your store, the team's and the relay (plan credential-one-command-join-
stage1-plan.md 1, 8).

  brain-vault join [--personal-fingerprint P] [--team URL --team-fingerprint F] [--team-words]
  brain-vault join --login L --team URL --team-fingerprint F --join ID [--personal-fingerprint P] [--one-line]

The second form is a colleague's one join (card CARD-20261212-090217, C8): the line an administrator's invite prints.
It asks nothing, checks the GitHub login against L first, and keeps a join record (checkpoint_dir/enrolment/
join-<ID>.json: names, a fingerprint, its state and step names, no secret) so the same line resumes after a stop; a
stop says what was granted so far, read from the stores. --one-line (the join that starts from one pasted line, design
credential-one-line-join.md) waits for no template, and after the relay step connects the person's own accounts and reads once
through each login (join_finish.py); while one is not connected the record stays open, so the same line takes it up again.

Run on the new computer, with the line brain-vault add-computer printed on your other computer. Composed from
setup_store.py's steps, each skipped when the stores show it done, so the command can be run again after a stop:
requirements, the GitHub login, the store switched on, this computer in your personal store (one words window),
in the team store (with --team, no window: your other computer checks the request by key; with --team and
--team-words, checked by key and compared by words; without --team, the ordinary words window), and in the relay. The relay enrolment is left before the team wait
(finding 5: it grants nothing until an administrator signs relay.json). No secret value is printed."""

from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import setup_store  # noqa: E402

USAGE = ("Usage: brain-vault join [--personal-fingerprint P] [--team URL --team-fingerprint F] [--team-words]\n"
         "       brain-vault join --login L --team URL --team-fingerprint F --join ID [--personal-fingerprint P] [--one-line]")
FLAGS = ("--personal-fingerprint", "--team", "--team-fingerprint", "--login", "--join")
# A 2.1.x approver refuses a request that carries the trust root (plan 8, finding 1), and a 2.2.x one a request that
# carries a join id (card CARD-20261212-090217, C10); neither can be changed, so the joining side says it once when
# a request carrying either is ended unanswered or its wait runs out with no answer ever seen. An answer means the
# other computer is not an older version (card CARD-20261211-054345, C5).
OLDER_VERSION = ("If the approving computer runs an older Vault version, update it there first (the tray offers the "
                 "update), then run this again.")
# The colleague's one join (card CARD-20261212-090217, C8 and C12).
PROTOCOL = 1  # raised when the one-line join needs something an older installed vault cannot do; bootstrap/join.* carry it
JOIN_ID = re.compile(r"[0-9a-f]{16}")
JOIN_STEPS = ("login", "personal", "team", "relay", "agent")
STATES = ("open", "consumed", "cancelled")
WRONG_LOGIN = ("This computer is signed in to GitHub as {person}; this line is for {login}. Sign gh in as {login} "
               "(gh auth login) and paste the line again.")
CANCELLED = "The earlier join {old} for this team is cancelled; this line's join {id} continues from what is done."
ALREADY = ("Join {id} was completed on this computer. Held now: personal store {personal}; team store {team}; relay "
           "{relay}. If something is missing, brain-vault check says what to do.")  # read from the stores (L7)
REPLACED = "Join {id} was replaced by a later invitation; paste the newest line."  # a cancelled line (review 1, M1)
NEED_PERSONAL = ("Your personal store exists on another computer: run brain-vault add-computer there, paste its line "
                 "here first, then paste this one again.")
GRANTED = ("Granted so far: personal store {personal}; team store {team}; relay {relay}. Paste the same line again "
           "to continue.")
NOT_WRITTEN = "the join record could not be written ({error}); paste the line again"
ENDED = "ended before any computer answered it"  # invite.ENDED_UNANSWERED: a request ended or expired unanswered
TIMED_OUT = "did not finish within"  # invite._tick's sentence when the wait runs out
# Parts of invite.ANSWERED and invite.ENDED_ANSWERED, matched as text: secret_store is imported only after
# setup.requirements() has checked its dependencies.
ANSWERED_MARKS = ("answered the request by key", "ended after it was answered")


FINGERPRINTS = ("--personal-fingerprint", "--team-fingerprint")


def _fingerprint(parts: list[str]) -> str | None:
    """A fingerprint as given: one word, or several (pasted with its spaces), with or without quotes; normalised as
    enrol.root_of compares it (no spaces, lower case). None when nothing is left."""
    from secret_store.enrol import root_of
    found = root_of(" ".join(parts).replace('"', " ").replace("'", " "))
    return found or None


def parse(words: list[str]) -> dict | None:
    """The valued flags, --team-words and --one-line; None when the words are not that. A fingerprint takes every word up
    to the next flag, so one pasted with spaces is the same fingerprint."""
    found: dict = {"--team-words": False, "--one-line": False}
    rest = list(words)
    while rest:
        word = rest.pop(0)
        if word in ("--team-words", "--one-line"):
            found[word] = True
        elif word in FINGERPRINTS:
            parts = []
            while rest and not rest[0].startswith("--"):
                parts.append(rest.pop(0))
            found[word] = _fingerprint(parts)
            if found[word] is None:
                return None
        elif word in FLAGS and rest and not rest[0].startswith("--"):
            found[word] = rest.pop(0)
        else:
            return None
    if ("--team" in found) != ("--team-fingerprint" in found):
        return None
    if ("--login" in found) != ("--join" in found):  # the colleague's line carries both, never one alone
        return None
    if found["--one-line"] and "--join" not in found:
        return None
    if "--join" in found and not (JOIN_ID.fullmatch(found["--join"]) and "--team" in found
                                  and not found["--team-words"]):
        return None
    return found


class JoinRecord:
    """checkpoint_dir/enrolment/join-<ID>.json on the joining computer: the line's names and fingerprint, its state
    (open, consumed, cancelled) and the steps done in this run. Never the source of what was granted (GRANTED reads
    the stores); a record of another shape is ignored and rewritten."""

    def __init__(self, folder: Path, join_id: str, login: str, team: str, fingerprint: str) -> None:
        self.folder, self.id = Path(folder) / "enrolment", join_id
        self.path = self.folder / f"join-{join_id}.json"
        self.data = {"id": join_id, "login": login, "team": team, "team_fingerprint": fingerprint, "state": "open",
                     "done": [], "started": _now(), "updated": _now()}

    @staticmethod
    def _read(path: Path) -> dict | None:
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        fields = {"id", "login", "team", "team_fingerprint", "state", "done", "started", "updated"}
        if not (isinstance(data, dict) and set(data) == fields and data["state"] in STATES
                and all(isinstance(data[k], str) for k in fields - {"done"}) and isinstance(data["done"], list)
                and all(step in JOIN_STEPS for step in data["done"]) and JOIN_ID.fullmatch(data["id"])
                and path.name == f"join-{data['id']}.json"):
            return None
        return data

    def _write(self, path: Path, data: dict) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2) + "\n", "utf-8")
        except OSError as error:
            raise setup_store.SetupError(NOT_WRITTEN.format(error=error)) from None

    def begin(self, say) -> bool:
        """Cancels another open join for this team, then opens this one (done: login). False when this id is
        consumed here already (the caller says ALREADY). A cancelled id is refused before anything is written, so
        the join that replaced it stays open (review 1, M1)."""
        mine = self._read(self.path)
        if mine is not None and mine["state"] == "cancelled":
            raise setup_store.SetupError(REPLACED.format(id=self.id))
        if mine is not None and mine["state"] == "consumed":
            return False
        if self.folder.is_dir():
            for path in sorted(self.folder.glob("join-*.json")):
                other = self._read(path)
                if path == self.path or other is None or other["state"] != "open" or other["team"] != self.data["team"]:
                    continue
                other.update(state="cancelled", updated=_now())
                self._write(path, other)
                say(CANCELLED.format(old=other["id"], id=self.id))
        if mine is not None:
            self.data["started"] = mine["started"]
        self.step("login")
        return True

    def step(self, name: str, state: str = "open") -> None:
        if name not in self.data["done"]:
            self.data["done"].append(name)
        self.data.update(state=state, updated=_now())
        self._write(self.path, self.data)


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _granted(setup) -> dict:
    """What this computer holds, read from the stores (never from the join record): its personal store, the team
    store with its templates, and the relay. Anything that cannot be read counts as not granted."""
    personal = team = relay = "no"
    try:
        personal = "yes" if setup.own_store_ready() else "no"
    except Exception:  # noqa: BLE001 - a store that cannot be read is reported as not granted
        pass
    try:
        _personal, store = setup.stores(force_on=True)  # review 2, N3: also while a stopped run has it off
        opened = store.open()
        me = (opened.config["person"], opened.config["computer"])
        if me in opened.policy.computers:
            from secret_store import invite
            team = f"yes (templates: {', '.join(invite.groups_of(opened, me[0])) or 'none'})"
            from team_relay import join as relay_join
            from team_relay import keys
            public = keys.public_text(keys.load(*me))
            relay = "yes" if relay_join.admitted(setup.relay_clone(), *me, public, opened.policy) else "no"
    except Exception:  # noqa: BLE001 - as above
        pass
    return {"personal": personal, "team": team, "relay": relay}


def main(words: list[str] | None = None, setup: setup_store.Setup | None = None, platform: str = sys.platform) -> int:
    words = list(sys.argv[1:] if words is None else words)
    if words == ["--protocol"]:
        print(PROTOCOL)
        return 0
    args = parse(words)
    if args is None:
        print(USAGE, file=sys.stderr)
        return 2
    import console_check
    if not console_check.console_stdin():  # before any store opens
        print(console_check.NOT_A_CONSOLE, file=sys.stderr)
        return 2
    import team_github
    if setup is None:
        installed = setup_store._installed_root(platform)
        setup = setup_store.Setup(installed if setup_store._from_copy(installed) else setup_store._brain_root(),
                                  installed=installed, platform=platform)
    errors: tuple = (setup_store.SetupError, team_github.GitHubError)
    colleague = "--login" in args
    # The request names the trust root on every --team line (by key, with or without words) and carries the join id
    # on the colleague's line: an older approver never answers either (C10).
    carried = "--team" in args
    said = {"older": False, "answered": False}
    plain_say = setup.say

    def say(text: str) -> None:
        plain_say(text)
        if any(mark in text for mark in ANSWERED_MARKS):
            said["answered"] = True
        if carried and ENDED in text and not said["older"]:  # the first request ended unanswered: once, after it
            said["older"] = True
            plain_say("    " + OLDER_VERSION)
    setup.say = say
    record = None
    try:
        if setup.tray:
            setup.tray_command()  # Windows: refuses, with its sentence, without an installed copy
        setup.requirements()
        from portable_vault import CredentialError
        from secret_store import SecretStoreError
        errors = (*errors, SecretStoreError, CredentialError)
        person = setup.person()
        if colleague:
            if person.casefold() != args["--login"].casefold():  # X21: nothing written, no record; L5: GitHub
                # logins ignore case, and person (GitHub's own spelling) is the one used from here on
                raise setup_store.SetupError(WRONG_LOGIN.format(person=person, login=args["--login"]))
            opening = JoinRecord(setup.checkpoint_dir, args["--join"], args["--login"], args["--team"],
                                 args["--team-fingerprint"])
            if not opening.begin(say):  # NOT_WRITTEN before anything else when the record cannot be written
                say(ALREADY.format(id=args["--join"], **_granted(setup)))  # L7: what the stores hold now
                return 0
            record = opening
            return _colleague(setup, person, args, record)
        setup.switch_on(person)
        if setup.own_store_ready():
            setup.skip("Your personal store")
        else:
            setup.add_this_computer(f"{person}/brain-secrets", fingerprint=args.get("--personal-fingerprint"))
        url = args.get("--team") or setup.config().get("team_repo_url")
        # Silent only for the explicit continuation: the --team line add-computer prints when it can approve by
        # key (plan 8, finding 5). A team store known only from the configuration, or --team-words, shows words.
        # With --team and --team-words your other computer checks by key and by words (stage 1 review, finding 1).
        words = args["--team-words"] or "--team" not in args
        groups = (setup.join_own(url, args.get("--team-fingerprint"), words=words, by_key="--team" in args)
                  if url else [])
        setup.restart_agent(team=bool(url))
        setup.entries(groups)
    except Exception as error:  # noqa: BLE001 - only the expected kinds are reported plainly
        if not isinstance(error, errors):
            raise
        older = (carried and TIMED_OUT in str(error) and not said["answered"] and not said["older"])  # once (T25)
        print(f"Join stopped: {error}" + (f" {OLDER_VERSION}" if older else ""), file=sys.stderr)
        if record is not None:
            print(GRANTED.format(**_granted(setup)), file=sys.stderr)  # X12, X13: what this computer holds, from the stores
        return 1
    return 0


def _colleague(setup, person: str, args: dict, record: JoinRecord) -> int:
    """The colleague's line after the login check (C8 steps 3 and 4): every step skipped when the stores show it
    done, so the same line resumes; the record names the steps of this run and ends consumed."""
    setup.switch_on(person)
    if setup.own_store_ready():  # a second computer that pasted its own add-computer line first (C6)
        setup.skip("Your personal store")
    elif setup.joins_existing_store(person):
        fingerprint = args.get("--personal-fingerprint")
        if not fingerprint:
            raise setup_store.SetupError(NEED_PERSONAL)  # X22: the record stays open with ["login"]
        setup.add_this_computer(f"{person}/brain-secrets", fingerprint=fingerprint)
    else:
        setup.personal_store(person, joining=False)  # the recovery words window, as today
    record.step("personal")
    groups = setup.join(args["--team"], args["--team-fingerprint"], join_id=args["--join"],
                        after_team=lambda: record.step("team"), first_group=not args.get("--one-line"))
    record.step("team")
    record.step("relay")
    setup.restart_agent(team=True)
    if args.get("--one-line"):
        record.step("agent")
        if _finish(setup, person):
            setup.say(OPEN_LOGINS)
            return 0
        record.step("agent", state="consumed")
        setup.say(ALL_DONE)
        return 0
    setup.entries(groups)
    record.step("agent", state="consumed")
    return 0


OPEN_LOGINS = "You are in the team. The lines above say what is still open; the same line, pasted again, takes it up."
ALL_DONE = "Everything is set up. You can close this window."


def _finish(setup, person: str) -> list[str]:
    """join_finish.finish with this computer's relay client and the Connect window; the logins still open."""
    import join_finish
    from secret_window import show_connect
    from team_relay import document
    from team_relay.client import for_this_computer
    from team_relay.commands import DISCLOSURE
    if document.read(setup.relay_clone()) is None:
        return []  # a team without a relay: nothing to connect
    client, (store, view, _clone) = for_this_computer()
    return join_finish.finish(client, view, store.policy, person, say=setup.say,
                              connect=lambda name, account: show_connect(name, account, DISCLOSURE))


if __name__ == "__main__":
    raise SystemExit(main())
