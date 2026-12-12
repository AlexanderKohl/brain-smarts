"""brain-vault add-computer: let your own other computer in (plan credential-one-command-join-stage1-plan.md 1, 8).

Run on a computer that is already in your personal store. It prints the one command for the new computer, then
waits: it enrols the new computer in your personal store (the one words window), then, when a team store is
configured and this computer is one of its administrators, in the team store without a second window (the team
request is checked by key: it must carry the computer and the keys just enrolled and the team's trust root), then
adds its relay key to relay.json when the relay document is checked out here.

A continuation record (login, computer, both public keys, the team fingerprint, the steps done; no secret) is kept
in the store's own state folder, beside the open enrolments, so that a rerun after a stop resumes where it stopped.
Without a record, when the personal store already names a computer of this login that the team store does
not, the personal step is skipped and the team step is checked by key (that computer's keys in the signed personal
policy and the team pin) and by the words window in addition (stage 1 review, finding 1). Before the last sentence
says the computer is in every store, the team policy and the signed relay.json are read again (finding 4): the
record's step list alone never says it. Nothing here prints a key, a challenge or a value; the fingerprints it prints
name trust roots and are not secrets.

The team step opens no window only inside the same call in which this skill's own words window (display None),
with the team reach (reach_line) in its body, returned True for these keys: informed is a local of that call,
passed once to enrol_expected and never stored (card CARD-20261211-054345, C8); every resume, rerun and supplied
display shows the Allow window instead (allow, card CARD-20261212-090217, C6). ask is only the choice by number among
several waiting computers. On a computer that is not a team administrator the team step is an administrator's
invitation (TEAM_BY_INVITE): a later run finds the new computer in the team policy with the record's keys, drops the
record and says so (DONE_BY_INVITE). brain-vault add-computer --forget COMPUTER gives up a new computer that waits
for the team store: after one Allow window it is removed from the personal store (C6a)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

JOIN = "brain-vault join"
TEAM_BY_INVITE = ("Missing here: administrator of the team store. The team step for {login}/{computer} is an "
                  "administrator's invitation: they run brain-vault invite --login {login} with your groups, send you "
                  "its line, and you paste it on the new computer once this personal step is done; its Allow window "
                  "shows them the words your new computer shows you.")
DONE_BY_INVITE = ("Done: {login}/{computer} is in your personal store and, through the administrator's invitation, "
                  "in the team store. Nothing more to do here.")  # relay.json is not read here (review 1, L7)
OTHER_KEYS_IN_TEAM = ("The team store holds a {login}/{computer} with other keys than your personal store's; an "
                      "administrator removes that one (brain_secrets.py team-remove --login {login} --computer "
                      "{computer}) before the new one is invited.")
TEAM_BY_INVITE_RESUME = ("Resuming {login}/{computer}: it is in your personal store and waits for the administrator's "
                         "invitation. To give it up and add another computer instead, remove it from your personal "
                         "store ({remove_command}); the next add-computer then starts fresh.")
FORGET_COMMAND = "brain-vault add-computer --forget {computer}"
USAGE = "Usage: brain-vault add-computer [--forget COMPUTER]"
FORGET_TEAM = ("{login}/{computer} is in the team store; an administrator removes it with brain_secrets.py "
               "team-remove --login {login} --computer {computer} (or from the admin page), which re-keys what it "
               "could read.")
FORGET_ONLY_WAITING = ("--forget gives up only a new computer of yours that is in your personal store and not yet in "
                       "the team store ({waiting} now); it does not remove another of your computers. For that there "
                       "is no command in this version; a computer you still use stays, and one that is also in the "
                       "team store is removed from there by an administrator (brain_secrets.py team-remove "
                       "--computer).")
FORGET_NOTE = ("What it already read stays readable to whoever holds it. If the computer is lost, change those "
               "secrets at their providers.")
FORGET_REFUSED = "Nothing was forgotten."
FORGET_OTHER_KEYS = ("{login}/{computer} is no longer in your personal store with the keys the window showed; nothing "
                     "was forgotten. Run brain-vault add-computer --forget {computer} again to see it as it is now.")
FORGET_NOW_IN_TEAM = ("{login}/{computer} is no longer only in your personal store: the team store now holds it, so "
                      "nothing was forgotten. ") + FORGET_TEAM
FORGET_REFRESHER = "{login}/{computer} refreshes grant {grant}; move its refresher first, then forget it."
FORGOTTEN = ("{login}/{computer} is no longer in your personal store: from now on it cannot read what changes. What it "
             "could read before stays readable to whoever holds it; if the computer is lost, change these secrets at "
             "their providers: {exposed}. brain-vault add-computer now starts fresh.")
NOT_RELAY_ADMIN = ("Missing here: administrator of the relay. relay.json does not name {login} as one of its "
                   "administrators, so it is not signed here; an administrator of the relay runs "
                   "brain_secrets.py relay-admit --waiting {login}/{computer}.")
NO_RELAY = ("No relay document is checked out on this computer, so relay.json is not signed here. When the team has "
            "a relay, an administrator with it runs brain_secrets.py relay-admit --waiting {login}/{computer}.")
TEAM_REACH = ('Pressing "They match" also enrols this computer in the team store {repository}, with everything '
              '{login} can read there{admin}.')
ADMIN_CLAUSE = " ({login} is an administrator of it)"
NO_QUESTION = ("No question: you approved these keys, and this reach, with the words in your personal store a moment "
               "ago.")
STEPS = ("personal", "team", "relay")
NOT_CONFIRMED = ("The continuation record says these steps are done, but the stores do not show it: {missing}. The "
                 "record now keeps only what they show; run brain-vault add-computer again.")


# ---------------------------------------------------------------- the continuation record (finding 2)

def _record_path(store: Any) -> Path:
    return Path(store.config["checkpoint_dir"]) / "enrolment" / f"own-computer-{store.config['person']}.json"


def _load_record(store: Any) -> dict | None:
    path = _record_path(store)
    if not path.exists():
        return None
    try:
        record = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    wanted = {"login", "computer", "keys", "team_fingerprint", "steps"}
    return record if isinstance(record, dict) and set(record) == wanted and isinstance(record["steps"], list) else None


def _save_record(store: Any, record: dict) -> None:
    """Written as enrol._save_pending writes the open enrolments, in the same folder: the state folder's own
    protection; the record holds names, public keys, a fingerprint and step names, no secret."""
    path = _record_path(store)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record), "utf-8")


def _drop_record(store: Any) -> None:
    _record_path(store).unlink(missing_ok=True)


# ---------------------------------------------------------------- the approver's command

def _is_admin(team: Any) -> bool:
    from secret_store import SecretStoreError
    from secret_store import team as team_ops
    try:
        team_ops._require_admin(team)
    except SecretStoreError:
        return False
    return True


def team_name(team_opened: Any) -> str:
    """The team store as a person knows it: owner/name from this computer's own team_repo_url (set by its owner,
    never by the new computer), else the signed policy's repository id. Display only: what is granted is still read
    from the signed policy alone."""
    url = str((getattr(team_opened, "config", None) or {}).get("team_repo_url") or "").strip().rstrip("/\\")
    parts = [part for part in url.replace("\\", "/").replace(":", "/").split("/") if part]
    if len(parts) >= 2:
        name = parts[-1][:-4] if parts[-1].endswith(".git") else parts[-1]
        if name:
            return f"{parts[-2]}/{name}"
    return team_opened.policy.repository


def reach_line(team_opened: Any, person: str) -> str | None:
    """What the team step will grant, for our own words window's body (C8): None without a team store or when this
    computer administers none. Reads the signed team policy only (verified by team.open())."""
    if team_opened is None or not _is_admin(team_opened):
        return None
    policy = team_opened.policy
    admin = ADMIN_CLAUSE.format(login=person) if person in policy.doc["administrators"] else ""
    text = TEAM_REACH.format(repository=team_name(team_opened), login=person, admin=admin)
    if "{" in text or "}" in text:  # a brace left in the window's text: no reach, so the team step asks as before
        return None
    return text


def _team_of(store: Any):
    from secret_store import team as team_ops
    if not store.config.get("team_repo_url"):
        return None
    return team_ops.TeamStore(brain_root=None)


def _relay_admin(clone: Path, login: str) -> bool:
    """Relay authority (plan 8, finding 5): relay.json names login among its administrators. Its signature is
    checked again by document.change when relay.json is signed; an unreadable document gives no authority."""
    from secret_store import SecretStoreError
    from team_relay import document as relay_document
    try:
        doc = relay_document.read(clone)
    except SecretStoreError:
        return False
    return isinstance(doc, dict) and login in (doc.get("administrators") or [])


def _relay_here(clone: Path | None) -> Path | None:
    """The relay document checked out on this computer, or None (the team has no relay here)."""
    from team_relay import document as relay_document
    try:
        clone = clone if clone is not None else relay_document.clone_path()
    except Exception:  # noqa: BLE001 - no brain root, no layout: no relay here
        return None
    return clone if (clone / ".git").is_dir() else None


def _personal_not_team(opened: Any, team_opened: Any) -> list[str]:
    """The person's computers the personal policy names and the team policy does not, this computer apart: a new
    computer enrolled in the personal store by an earlier run that left no continuation record."""
    if team_opened is None:
        return []
    person, here = opened.config["person"], opened.config["computer"]
    computers = opened.policy.doc["people"].get(person, {}).get("computers", {})
    return sorted(name for name in computers
                  if name != here and (person, name) not in team_opened.policy.computers)


def _relay_admitted(clone: Path | None, person: str, computer: str, policy: Any) -> bool:
    """relay.json, verified against the team policy by team_relay.join.admitted, names a relay key for this
    computer (the key it names is the one checked; this computer never holds the other computer's relay key)."""
    from secret_store import SecretStoreError
    from team_relay import document as relay_document, join as relay_join
    if clone is None:
        return False
    try:
        doc = relay_document.read(clone)
    except SecretStoreError:
        return False
    public = (doc or {}).get("computers", {}).get(person, {}).get(computer) if isinstance(doc, dict) else None
    return isinstance(public, str) and relay_join.admitted(clone, person, computer, public, policy)


def _confirmed(team: Any, record: dict, relay_clone: Path | None) -> list[str]:
    """The steps the stores themselves show (finding 4): the team policy holds the record's keys for its computer,
    and relay.json, signed by a team administrator, names its relay key."""
    person, computer = record["login"], record["computer"]
    policy = team.open().policy
    steps = ["personal"]
    if policy.doc["people"].get(person, {}).get("computers", {}).get(computer) == record["keys"]:
        steps.append("team")
        if _relay_admitted(_relay_here(relay_clone), person, computer, policy):
            steps.append("relay")
    return steps


def _pick(computers: list[str], person: str, ask: Callable | None, say: Callable[[str], None]) -> str:
    """The one computer, or the one the person chooses by number when there are several."""
    from secret_store import SecretStoreError
    if len(computers) == 1:
        return computers[0]
    say("Several of your computers are in your personal store but not yet in the team store:")
    for number, name in enumerate(computers, 1):
        say(f"  {number}. {person}/{name}")
    answer = ask("Which one joins the team store now? Type its number: ").strip() if ask is not None else ""
    if not answer.isdigit() or not 1 <= int(answer) <= len(computers):
        raise SecretStoreError("no computer was chosen by its number; nothing was done")
    return computers[int(answer) - 1]


def add_computer(store: Any, display: Callable | None, wait: float | None = None, ask: Callable | None = None,
                 say: Callable[[str], None] = print, *, allow: Callable | None = None, team: Any = None,
                 relay_clone: Path | None = None, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep) -> int:
    """One of the person's computers: print the command for the new computer, enrol it in the personal store
    (words window), then in the team store by key (the one informed press: no window; a resume or a rerun: the
    Allow window, allow; not an administrator here: the administrator's invitation), then admit its relay key. Returns 0 when every step that
    applies is done, 1 when a step was left to someone else (not an administrator; no relay document here)."""
    from secret_store import invite, enrol
    from secret_store.store_ops import GROUP
    from team_relay import join as relay_join
    waiting: dict = {"clock": clock, "sleep": sleep, **({"wait": wait} if wait is not None else {})}
    opened = store.open()
    person = opened.config["person"]
    team = team if team is not None else _team_of(opened)
    team_opened, team_admin = None, False
    if team is not None:
        team_opened = team.open()
        team_admin = _is_admin(team_opened)
    # C8: locals of this call only; nothing on disk carries them and nothing else reads or writes them.
    own_window = display is None
    reach = reach_line(team_opened, person)
    informed = False
    record = _load_record(opened)
    if record is not None and (record["login"] != person or team_opened is None
                               or record["team_fingerprint"] != team_opened._pinned):
        say("The continuation record names another login or team store; it is set aside and the enrolment "
            "starts again.")
        _drop_record(opened)
        record = None
    stale = False
    if record is not None:
        enrolled = opened.policy.doc["people"].get(person, {}).get("computers", {}).get(record["computer"])
        if enrolled != record["keys"]:  # the record no longer describes the personal store: start over
            _drop_record(opened)
            record, stale = None, True
    if record is not None and team_opened is not None and not team_admin:  # C6: did the invitation go through?
        held = team_opened.policy.doc["people"].get(person, {}).get("computers", {}).get(record["computer"])
        if held == record["keys"]:
            _drop_record(opened)
            say(DONE_BY_INVITE.format(login=person, computer=record["computer"]))
            return 0
        if held is not None:
            say(OTHER_KEYS_IN_TEAM.format(login=person, computer=record["computer"]))
    waiting_here = _personal_not_team(opened, team_opened) if record is None else []
    # Each fingerprint as one word (enrol.root_of), so the line pastes into PowerShell 5.1 and zsh as it is printed.
    command = f"{JOIN} --personal-fingerprint {enrol.root_of(opened._pinned)}"
    if team_opened is not None and team_admin:
        command += f" --team {team_opened._remote_url()} --team-fingerprint {enrol.root_of(team_opened._pinned)}"
        if waiting_here:  # checked by key and by words: the new computer shows the words too (review finding 1)
            command += " --team-words"
    say("On your new computer, in a terminal, run:")
    say("  " + command)
    say("(the fingerprints name your trust roots; they are not secrets). This window waits for the new computer; "
        "leave it open.")
    by_invite = team_opened is not None and not team_admin
    told = by_invite and record is not None
    if told:  # said here when the computer is known; else once it is (below)
        say(TEAM_BY_INVITE.format(login=person, computer=record["computer"]))
    if stale:
        say("The record no longer matches your personal store; starting again.")
    elif record is not None and team_opened is not None and not team_admin:
        say(TEAM_BY_INVITE_RESUME.format(login=person, computer=record["computer"],
                                         remove_command=FORGET_COMMAND.format(computer=record["computer"])))
    elif record is not None:
        say(f"Resuming the enrolment of {person}/{record['computer']} (done: {', '.join(record['steps'])}).")
    ordinary = False
    if record is None and waiting_here:
        computer = _pick(waiting_here, person, ask, say)
        say(f"{person}/{computer} is already in your personal store, so that step is skipped; the team step takes "
            "only a request carrying its keys from your personal store and the team's trust root, and shows the "
            "words window too.")
        keys = opened.policy.doc["people"][person]["computers"][computer]
        record = {"login": person, "computer": computer, "keys": keys,
                  "team_fingerprint": team_opened._pinned, "steps": ["personal"]}
        ordinary = True  # saved only once the team step is done: a rerun before that takes this branch again
    if record is None:
        if own_window and reach is not None:  # our own window, the reach in its body: the one informed press
            say(reach)
            named = set(opened.policy.doc["people"].get(person, {}).get("computers", {}))
            computer = invite.invite_member(opened, person, [GROUP], None, allow=allow, say=say,
                                            intro=invite.CHECK_WORDS + " " + reach, source=invite.OWN_SOURCE,
                                            **waiting)
            # Only a computer this call added is informed: approve adds one only after our window returned True.
            # invite_member's early return (a computer already named, in no group) shows no window (review finding 1).
            informed = computer not in named
        else:
            computer = invite.invite_member(opened, person, [GROUP], display, allow=allow, say=say,
                                            source=invite.OWN_SOURCE, **waiting)
        keys = store.open().policy.doc["people"][person]["computers"][computer]
        say(f"Done: {person}/{computer} is enrolled in your personal store.")
        if team_opened is None:
            return 0
        record = {"login": person, "computer": computer, "keys": keys,
                  "team_fingerprint": team_opened._pinned, "steps": ["personal"]}
        _save_record(opened, record)
    computer = record["computer"]
    if by_invite and not told:
        say(TEAM_BY_INVITE.format(login=person, computer=computer))
    if team_opened is None:
        _drop_record(opened)
        return 0
    left_to_others = False
    if "team" not in record["steps"]:
        team_opened = team.open()
        if not team_admin:  # finding 5: no team step without an administrator here (TEAM_BY_INVITE said above)
            left_to_others = True
        elif (person, computer) in team_opened.policy.computers:
            say(f"{person}/{computer} is already in the team store.")
        elif ordinary:  # no record (review finding 1): the key filter, and the words window in addition to it
            expected = enrol.Expected(computer, record["keys"], team_opened._pinned)
            say(invite.OWN_TEAM_CHECK)
            invite.enrol_expected(team_opened, person, expected, display=display or invite._show(
                invite.OWN_TEAM_CHECK, True), allow=allow, say=say, **waiting)
        else:
            expected = enrol.Expected(computer, record["keys"], team_opened._pinned)
            if informed:
                say(NO_QUESTION)
            invite.enrol_expected(team_opened, person, expected, allow=allow, say=say, informed=informed,
                                  **waiting)
        if not left_to_others:
            record["steps"].append("team")
            _save_record(opened, record)
    if "team" in record["steps"] and "relay" not in record["steps"]:
        clone = _relay_here(relay_clone)
        if clone is None:
            say(NO_RELAY.format(login=person, computer=computer))
            left_to_others = True
        elif not team_admin or not _relay_admin(clone, person):
            say(NOT_RELAY_ADMIN.format(login=person, computer=computer))
            left_to_others = True
        else:
            say(f"Waiting for {person}/{computer}'s relay key (its join leaves it by itself).")
            relay_join.admit_waiting(team.open(), person, computer, say=say, **waiting)
            record["steps"].append("relay")
            _save_record(opened, record)
    if left_to_others:
        say("The steps done are recorded; run brain-vault add-computer again to finish the rest, or leave them to "
            "the administrator named above.")
        return 1
    shown = _confirmed(team, record, relay_clone)
    if shown != list(STEPS):  # finding 4: the record's own step list is never enough for the sentence below
        say(NOT_CONFIRMED.format(missing=", ".join(step for step in STEPS if step not in shown)))
        record["steps"] = shown
        _save_record(opened, record)
        return 1
    _drop_record(opened)
    say(f"Done: {person}/{computer} is in your personal store, the team store and the relay.")
    return 0


def forget_computer(store: Any, computer: str, say: Callable[[str], None] = print,
                    refuse: Callable[[str], None] = print) -> int:
    """C6a: give up a new computer of yours that is in your personal store and not in the team store, after one
    Allow window: one personal policy commit removes it (re-keying what it could read), and the record is dropped."""
    from secret_store import SecretStoreError
    from secret_store import team as team_ops
    import secret_window
    opened = store.open()
    person, here = opened.config["person"], opened.config["computer"]
    team = _team_of(opened)
    team_opened = team.open() if team is not None else None
    record = _load_record(opened)
    if record is not None and record["login"] != person:
        record = None
    mine = opened.policy.doc["people"].get(person, {}).get("computers", {})
    in_team = team_opened is not None and (person, computer) in team_opened.policy.computers
    if record is not None:
        candidate = record["computer"]
        held = team_opened is not None and (person, candidate) in team_opened.policy.computers
        waiting = [candidate] if candidate != here and mine.get(candidate) == record["keys"] and not held else []
    else:
        waiting = _personal_not_team(opened, team_opened)
    only = FORGET_ONLY_WAITING.format(waiting=", ".join(waiting) or "none")
    if computer == here or computer not in mine:
        refuse(only)
        return 1
    if in_team and (record is None and team_opened is not None or record is not None and computer == record["computer"]):
        refuse(FORGET_TEAM.format(login=person, computer=computer))
        return 1
    if computer not in waiting:
        refuse(only)
        return 1
    for grant, refresher in sorted(opened.policy.doc.get("refreshers", {}).items()):
        if refresher.get("person") == person and refresher.get("computer") == computer:
            refuse(FORGET_REFRESHER.format(login=person, computer=computer, grant=grant))
            return 1
    shown_keys = mine[computer]  # the keys the window below stands for (review 1, L3)
    enc = opened.policy.computers[(person, computer)][0]
    names = team_ops.entry_names(opened)
    exposed = sorted({names[oid] for oid in opened.checkpoint.objects
                      if oid in names and enc in set(opened.policy.readers_for(oid))})
    body = [f"Person: {person}", f"Computer to forget: {computer}", "Not in the team store.",
            "From the next change it will no longer read your personal store.",
            f"It could read: {', '.join(exposed) or 'no entry'}"]
    if secret_window.show_allow(body, None, FORGET_NOTE) is not True:
        refuse(FORGET_REFUSED)
        return 1

    def change(doc: dict) -> None:
        for grant, refresher in doc["refreshers"].items():
            if refresher["person"] == person and refresher["computer"] == computer:
                raise SecretStoreError(FORGET_REFRESHER.format(login=person, computer=computer, grant=grant))
        entry = doc["people"][person]
        if computer not in entry["computers"]:
            raise SecretStoreError(f"{person}/{computer} is no longer in your personal store")
        # Review 1, L3: at commit, what the window said still holds: the same keys, and not in the team store (the
        # team policy read again here, inside the commit, so a retry after a conflict reads it again too).
        if entry["computers"][computer] != shown_keys:
            raise SecretStoreError(FORGET_OTHER_KEYS.format(login=person, computer=computer))
        if team is not None and (person, computer) in team.open().policy.computers:
            raise SecretStoreError(FORGET_NOW_IN_TEAM.format(login=person, computer=computer))
        del entry["computers"][computer]
        if computer in entry.get("disabled_refresher", []):
            entry["disabled_refresher"].remove(computer)

    team_ops._transact(opened, change)
    _drop_record(opened)
    say(FORGOTTEN.format(login=person, computer=computer, exposed=", ".join(exposed) or "none"))
    return 0


def main(words: list[str] | None = None) -> int:
    words = list(sys.argv[1:] if words is None else words)
    forget = None
    if words:
        from secret_store.policy import NAME
        if len(words) != 2 or words[0] != "--forget" or not NAME.fullmatch(words[1]):
            print(USAGE, file=sys.stderr)
            return 2
        forget = words[1]
    import console_check
    if not console_check.console_stdin():  # before any store opens
        print(console_check.NOT_A_CONSOLE, file=sys.stderr)
        return 2
    import portable_vault
    try:
        portable_vault.guard_checkout("own_computer.py", words)
    except portable_vault.CredentialError as error:
        print(error, file=sys.stderr)
        return 2
    from secret_store import SecretStoreError
    from secret_store.store import SecretStore
    try:
        if forget is not None:
            return forget_computer(SecretStore(), forget, refuse=lambda line: print(line, file=sys.stderr))
        return add_computer(SecretStore(), None, ask=input)
    except (SecretStoreError, portable_vault.CredentialError) as error:
        print(f"Secrets store: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
