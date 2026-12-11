"""brain-vault join: this computer joins your store, the team's and the relay (plan credential-one-command-join-
stage1-plan.md 1, 8).

  brain-vault join [--personal-fingerprint P] [--team URL --team-fingerprint F] [--team-words]

Run on the new computer, with the line brain-vault add-computer printed on your other computer. Composed from
setup_store.py's steps, each skipped when the stores show it done, so the command can be run again after a stop:
requirements, the GitHub login, the store switched on, this computer in your personal store (one words window),
in the team store (with --team, no window: your other computer checks the request by key; with --team and
--team-words, checked by key and compared by words; without --team, the ordinary words window), and in the relay. The relay enrolment is left before the team wait
(finding 5: it grants nothing until an administrator signs relay.json). No secret value is printed."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import setup_store  # noqa: E402

USAGE = "Usage: brain-vault join [--personal-fingerprint P] [--team URL --team-fingerprint F] [--team-words]"
FLAGS = ("--personal-fingerprint", "--team", "--team-fingerprint")
# A 2.1.x approver refuses a request that carries the trust root (plan 8, finding 1) and cannot be changed, so the
# joining side says it when its request is ended unanswered or its wait runs out with no answer ever seen: on the
# silent path only, the one request a 2.1.x approver could be asked to answer with the root in it (stage 1 review,
# finding 3). An answer means the other computer is not an older version (card CARD-20261211-054345, C5).
OLDER_VERSION = ("If the other computer runs an older Vault version, update it there first (the tray offers the "
                 "update), then run this again.")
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
    """The three valued flags and --team-words; None when the words are not that. A fingerprint takes every word up
    to the next flag, so one pasted with spaces is the same fingerprint."""
    found: dict = {"--team-words": False}
    rest = list(words)
    while rest:
        word = rest.pop(0)
        if word == "--team-words":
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
    return found


def main(words: list[str] | None = None, setup: setup_store.Setup | None = None, platform: str = sys.platform) -> int:
    words = list(sys.argv[1:] if words is None else words)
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
    silent = "--team" in args and not args["--team-words"]
    said = {"older": False, "answered": False}
    plain_say = setup.say

    def say(text: str) -> None:
        plain_say(text)
        if any(mark in text for mark in ANSWERED_MARKS):
            said["answered"] = True
        if silent and ENDED in text and not said["older"]:  # the first request ended unanswered: once, after its sentence
            said["older"] = True
            plain_say("    " + OLDER_VERSION)
    setup.say = say
    try:
        if setup.tray:
            setup.tray_command()  # Windows: refuses, with its sentence, without an installed copy
        setup.requirements()
        from portable_vault import CredentialError
        from secret_store import SecretStoreError
        errors = (*errors, SecretStoreError, CredentialError)
        person = setup.person()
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
        older = silent and TIMED_OUT in str(error) and not said["answered"]
        print(f"Join stopped: {error}" + (f" {OLDER_VERSION}" if older else ""), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
