"""The recovery table, the part reachable after a boot (review round 3, packet T; design
credential-admin-stage-4.md "Recovery table").

One list of the root's failure states, each with the one step that gets out of it, who runs that step
(which copy's start.py, the checkout's first.py, or the owner by hand) and with which Python. Every
refusal on the recovery paths of start.py, rollback.py, first.py, switch.py, manifest.py, layout.py,
tools.py, prune.py and agent_update.py, and of migrate.py where the repair install reaches it (begin,
stop_tray, start_tray), takes its repair text from this table through repair(); none writes its own
(tests/test_r3_t_recovery.py, tests/test_r4_v_recovery.py and tests/test_r4_w_migrate.py check that the
literal "Repair:" appears in those files and functions only inside the table). A state no step gets out of
is a final row: its text says the step is done by hand, and its test carries the printed step out literally
(review round 4).

The rows a start can meet before any boot (the current copy fails its boot, nothing boots, the lock, not
Windows) are data in start.py itself, start.RECOVERY, chosen before any boot, because this file sits
inside a version folder and cannot be imported when nothing boots. rows(start) merges them with ROWS;
start is the module of the running start.py, passed in as rollback.py passes it, or found as
start_module() finds it. Every step a row names re-reads the state under install.lock when it acts.
Standard library only: this is one of start.BOOT_MODULES and is imported before anything else is verified.

Off Windows (stage 3, card C11) repair() and markdown() render each row through posix(row): the row's own `posix`
text where its command differs (POSIX_PRE_BOOT holds those of start.RECOVERY's rows, which live in start.py), else
the Windows text with the path separators, python.exe, del and rmdir /s /q turned into their POSIX forms. On Windows
both return the Windows text byte for byte (tests/data/recovery-table-windows.md).
"""
from __future__ import annotations

import sys
from types import ModuleType

# Who runs the step, and which Python: the four kinds of hands a step can be in.
OWNER = "the owner, by hand"
NONE = "none"
# The PowerShell line that removes a user-level variable (closing a terminal does not; review round 5, X5).
REMOVE_VAULT_VARIABLE = '[Environment]::SetEnvironmentVariable("PORTABLE_VAULT_PATH", $null, "User")'
REMOVE_VAULT_VARIABLE_POSIX = "remove PORTABLE_VAULT_PATH from ~/.zprofile and ~/.zshrc, then open a new terminal"
PREVIOUS_START, PREVIOUS_PYTHON = "previous's own start.py", "previous's own python.exe"
ROOT_START, CURRENT_PYTHON = "the root's start.py", "the current copy's python.exe"
FIRST, CHECKOUT_PYTHON = "the checkout's first.py", "the Python the checkout runs on"
FIRST_PY = "scripts\\install\\first.py"
FIRST_PY_POSIX = "scripts/install/first.py"
# Off Windows (C11): the Windows text of a row without a `posix` key, with these turned into their POSIX forms.
POSIX_WORDS = (("rmdir /s /q \"", "rm -rf \""), ("del \"", "rm \""), ("pythonw.exe", "python3.13"),
               ("python.exe", "python3.13"), ("\\", "/"))

# The rows reachable only after a boot; alphabetical by key. state: the failure state; step: the one step
# out of it (a format string); run_by and python: whose hands; final: True when no command works and the
# step is the owner's, by hand.
ROWS: dict[str, dict] = {
    "autostart-pending": {
        "state": "autostart-pending exists: a switch could not rewrite the Startup shortcut and the logon task",
        "step": "start the installed copy ({root}\\start.py agent) or the Vault tray, which retries it and removes "
                "the marker", "run_by": ROOT_START, "python": CURRENT_PYTHON, "final": False,
        "posix": {"state": "autostart-pending exists: a switch could not rewrite the LaunchAgent plist",
                  "step": "start the installed copy ({root}/start.py agent) or the Vault tray, which retries it and "
                          "removes the marker"}},
    "changed-under-lock": {
        "state": "current.json changed between the verification and the lock: an install finished meanwhile",
        "step": "start again; the copy now current is verified then", "run_by": ROOT_START, "python": CURRENT_PYTHON,
        "final": False},
    "checkout-not-a-brain": {
        "state": "first.py runs from a folder with no CONTRACT.md above it",
        "step": "run first.py from a brain checkout", "run_by": FIRST, "python": CHECKOUT_PYTHON, "final": False},
    "checkout-not-proving": {
        "state": "the checkout, its clones or the owner files fail the proof of rights (and its configuration "
                 "is retired once installed)",
        "step": "put the access lists on the checkout right (Users read only on C:\\dev and below) with "
                "scripts\\folder_rights.ps1 of this skill: from the checkout, run powershell -NoProfile "
                "-ExecutionPolicy Bypass -File shared\\skills\\manage-credentials\\scripts\\folder_rights.ps1 "
                "to list what it would change, then the same line with -EnsureUsersRead -Apply in a PowerShell "
                "run as administrator; then run first.py again", "run_by": OWNER, "python": NONE, "final": True,
        "posix": {"step": "make each folder the lines above name not writable by group or others (your own "
                          "folders: no administrator needed): chmod go-w {path}, then run first.py again",
                  "defaults": {"path": "<the folder the line above names>"}}},
    "cli-usage": {
        "state": "start.py cli was given no command of its list",
        "step": "{root}\\start.py cli vaultctl status", "run_by": ROOT_START, "python": CURRENT_PYTHON,
        "final": False},
    "clone-ahead": {
        "state": "an old clone holds commits no branch of its origin holds",
        "step": "git -C \"{clone}\" push by hand, then run first.py again", "run_by": OWNER, "python": NONE,
        "final": True},
    "clone-compare-failed": {
        "state": "an old clone's commits cannot be compared with its origin",
        "step": "fetch in the clone, then run first.py again", "run_by": OWNER, "python": NONE, "final": True},
    "clone-absent": {
        "state": "a clone the move built into clones\\ is gone, while migration.json records the step and the old place "
                 "still holds a clone: the store would clone it again from origin, and commits not pushed would be lost",
        "step": "copy the old clone {old} whole to {path} by hand (or git clone its origin there once the old one is "
                "gone), then start again", "run_by": OWNER, "python": NONE, "final": True},
    "clone-dirty": {
        "state": "an old clone has changes not committed",
        "step": "commit or remove them by hand (git -C \"{clone}\" status shows them), then run first.py again",
        "run_by": OWNER, "python": NONE, "final": True},
    "clone-status-failed": {
        "state": "git status fails in an old clone",
        "step": "open the clone and repair it, then run first.py again", "run_by": OWNER, "python": NONE,
        "final": True},
    "config-absent": {
        "state": "config\\ is gone whole, config\\secret-store.json with config\\layout.json, while migration.json records "
                 "the configuration copied: the checkout's own file is retired and holds only enabled, so no rebuild "
                 "writes the store's configuration again",
        "step": "write {path} again by hand (from a backup, or with the values of the old configuration: person, "
                "personal_repo_url, team_repo_url, computer and the rest), then run first.py from the checkout, which "
                "asks for the origin URL and writes config\\layout.json again", "run_by": OWNER, "python": NONE,
        "final": True},
    "config-unreadable": {
        "state": "the checkout's secret-store.json cannot be read as a JSON object",
        "step": "correct the file, then run first.py again", "run_by": OWNER, "python": NONE, "final": True},
    "copy-installed": {
        "state": "first.py runs although the installed copy verifies and its migration is finished",
        "step": "update it with {root}\\start.py install", "run_by": ROOT_START, "python": CURRENT_PYTHON,
        "final": False},
    "current-json-absent": {
        "state": "current.json is absent while versions\\ holds a whole copy (not .partial, not aside): first.py "
                 "does not install over it",
        "step": "write {root}\\current.json by hand with this content: {content}, then start again",
        "run_by": OWNER, "python": NONE, "final": True},
    "current-json-no-copy": {
        "state": "current.json is present but cannot be read (not JSON, or current is not a version name), and versions\\ "
                 "holds no whole copy: there is no content to write into it",
        "step": "delete it (del \"{root}\\current.json\"), then run first.py from the checkout, which installs again",
        "run_by": OWNER, "python": NONE, "final": True},
    "data-absent": {
        "state": "data\\ (the vault data folder config\\layout.json names) is gone while migration.json records vault data "
                 "copied into it: the agent would make a new, empty vault",
        "step": "copy the vault data back into {path} by hand, from the old place {old} (kept after the move) or a "
                "backup, then start again", "run_by": OWNER, "python": NONE, "final": True},
    "journal-left": {
        "state": "switch.json exists: a switch was left unfinished",
        "step": "start the installed copy ({root}\\start.py agent), which completes or reverts it first",
        "run_by": ROOT_START, "python": CURRENT_PYTHON, "final": False},
    "journal-places-bad": {
        "state": "migration.json records no old places, or one that is not an absolute path",
        "step": "compare it with the old places by hand and correct it, then run first.py again",
        "run_by": OWNER, "python": NONE, "final": True},
    "journal-refused": {
        "state": "switch.json is not one the switch wrote, cannot be read, or the root, the journal or the "
                 "backup fail the proof: recover will not act on it",
        "step": "compare current.json with switch-backup\\ and the journal, put the root right by hand, then "
                "remove switch.json and switch-backup\\", "run_by": OWNER, "python": NONE, "final": True},
    "keyring": {
        "state": "the keyring backend is not Windows Credential Manager",
        "step": "this computer's keychain must be Windows Credential Manager", "run_by": OWNER, "python": NONE,
        "final": True,
        "posix": {"state": "the keyring backend is not the macOS login keychain",
                  "step": "this computer's keychain must be the macOS login keychain"}},
    "layout-before-data": {
        "state": "config\\layout.json exists in a root not yet switched to, while migration.json does not record the vault "
                 "data copied (data), or migration.json does not exist at all while data\\ holds files or clones\\ holds "
                 "a clone: readers may follow the layout already, but the clones or the data may be incomplete, so "
                 "nothing is dropped, built or copied; what a rerun would overwrite is named first. Variants (round 8): "
                 "no-layout when config\\layout.json does not exist either (nothing to remove); finished when the Vault "
                 "already ran from this root (the checkout's secret-store.json is retired to enabled alone while "
                 "config\\secret-store.json holds the configuration): copying out would lose nothing, but the first "
                 "install would copy the retired file over the live one, so the journal is written again instead",
        "step": "{kept}remove {path} by hand (del \"{path}\"), then run first.py again, which builds the clones and "
                "copies the data again{back}",
        "variants": {"no-layout": "{kept}run first.py again, which builds the clones and copies the data again{back}",
                     "finished": "write {journal} by hand with this content: {content}, then run first.py again, which "
                                 "installs again and runs nothing of the move"},
        "run_by": OWNER, "python": NONE, "final": True},
    "layout-unproven": {
        "state": "config\\layout.json is missing, unreadable or not the file ROOT-MANIFEST.json records (or that "
                 "manifest cannot be read): the pinned origin cannot be trusted and is never read from it",
        "step": "run {first} from the checkout, which shows the origin URL to type back as the first install did "
                "and writes config\\layout.json again", "run_by": FIRST, "python": CHECKOUT_PYTHON, "final": False},
    "mirror-bad": {
        "state": "mirror\\brain.git is not a bare repository, or git init --bare failed there (an install makes the mirror "
                 "again when it is gone; while no copy is installed yet, first.py from the checkout does)",
        "step": "remove it (rmdir /s /q \"{mirror}\"), then {ending}",
        "defaults": {"ending": "{root}\\start.py install"},  # first.py passes "run first.py again" (round 8, AA2)
        "run_by": OWNER, "python": NONE, "final": True},
    "mirror-fetch-refused": {
        "state": "a fetch was asked for with a refspec other than the layout's, or from a URL other than the pinned "
                 "origin: nothing is fetched",
        "step": "run {first} from the checkout, which fetches the pinned origin with the one refspec", "run_by": FIRST,
        "python": CHECKOUT_PYTHON, "final": False},
    "move-places-differ": {
        "state": "migration.json records config\\layout.json as written, and a clone or the vault folder configured "
                 "now is not the one it recorded: the recorded places are live in the root, so nothing is dropped, "
                 "copied or removed",
        "step": "set the configured places back to the recorded ones ({places}) in secret-store.json (the store "
                "clones), OWNER.md's project_repos_root (the relay clone) and PORTABLE_VAULT_PATH or OWNER.md's "
                "brain_root (the vault folder), then run first.py again", "run_by": OWNER, "python": NONE,
        "final": True},
    "no-offer": {
        "state": "origin/main holds no recorded version whose files match its ledger",
        "step": "push a recorded version (skill_version.py record), then run first.py again", "run_by": OWNER,
        "python": NONE, "final": True},
    "no-python-named": {
        "state": "versions\\{name}\\MANIFEST.json names no Python folder",
        "step": "run {first} from the checkout, which builds the copy again", "run_by": FIRST,
        "python": CHECKOUT_PYTHON, "final": False},
    "no-sign-in-folder": {
        "state": "USERPROFILE names no absolute folder, so the installed root of this sign-in cannot be found",
        "step": "sign in to Windows normally (USERPROFILE set to your profile folder), then start again",
        "run_by": OWNER, "python": NONE, "final": True,
        "posix": {"state": "HOME names no absolute folder, so the installed root of this sign-in cannot be found",
                  "step": "sign in normally (HOME set to your home folder), then start again"}},
    "not-a-version": {
        "state": "a name is not a version name, the version folder is missing, or it lacks its own start.py",
        "step": "install the version again ({root}\\start.py install; when no copy starts, {first} from the "
                "checkout)", "run_by": ROOT_START, "python": CURRENT_PYTHON, "final": False},
    "not-the-root": {
        "state": "the start.py started is not the one in the installed root of this sign-in",
        "step": "start {expected} instead", "run_by": ROOT_START, "python": CURRENT_PYTHON, "final": False},
    "old-agent-holds-lock": {
        "state": "the owner was asked to quit the old tray; its Vault Agent no longer answers, but a process still "
                 "holds its singleton lock at the end of the wait",
        "step": "end {holder} (Task Manager, Details), then run first.py again", "run_by": OWNER, "python": NONE,
        "final": False,
        "posix": {"step": "end {holder} (kill <its pid>), then run first.py again"}},
    "old-tray-answering": {
        "state": "the owner was asked to quit the old tray, and its Vault Agent still answers at the end of the wait",
        "step": "quit the Vault tray from its icon (right-click, Quit; it quits once the agent is idle), then run "
                "first.py again", "run_by": OWNER, "python": NONE, "final": False,
        "posix": {"step": "quit the Vault tray from its menu-bar icon (Quit; it quits once the agent is idle), then run "
                          "first.py again"}},
    "origin-unreachable": {
        "state": "origin cannot be fetched into the mirror",
        "step": "the last fetched origin/main stands; check the network and the pinned URL in "
                "config\\layout.json, then try again", "run_by": OWNER, "python": NONE, "final": False},
    "origin-url-bad": {
        "state": "the origin URL typed or given with --origin is empty, holds a control character, names a "
                 "transport helper or an option, or is not https, ssh or file",
        "step": "run first.py again with --origin <the https address of the brain's repository>", "run_by": FIRST,
        "python": CHECKOUT_PYTHON, "final": False},
    "owner-no-account": {
        "state": "OWNER.md names no github_account and no --repository or --origin was given",
        "step": "run first.py --repository <the brain's repository name>, or --origin <url>", "run_by": FIRST,
        "python": CHECKOUT_PYTHON, "final": False},
    "partial-left": {
        "state": "versions\\<name>.partial exists: an unfinished install",
        "step": "nothing: an install of that name builds it again; the tray removes it after a day",
        "run_by": ROOT_START, "python": CURRENT_PYTHON, "final": False},
    "previous-never-ran": {
        "state": "the copy gone back to is not the version the old tray ran: it never ran on this computer",
        "step": "its start is watched; when no state file appears, the row for the copy then current follows",
        "run_by": ROOT_START, "python": CURRENT_PYTHON, "final": False},
    "python-folder-bad": {
        "state": "a private Python folder fails its manifest, is missing or has no python.exe",
        "step": "run {first} from the checkout, which moves the folder aside and copies the Python again",
        "run_by": FIRST, "python": CHECKOUT_PYTHON, "final": False},
    "rebuilt-copy-fails": {
        "state": "the copy first.py built again from origin does not verify on this root, or its check raised, for a "
                 "reason inside its own folder: the switch was undone, and a rerun builds the same copy again",
        "step": "read the lines above, push a corrected version to origin, then run first.py again", "run_by": OWNER,
        "python": NONE, "final": True},
    "rights-link": {
        "state": "a path outside the version folder and the private Python folder is a link or junction: no rebuild "
                 "replaces it",
        "step": "remove the link at {path} ({command}), put a real folder or file there (copy what it pointed to), then "
                "start again", "run_by": OWNER, "python": NONE, "final": True,
        "posix": {"state": "a path outside the version folder and the private Python folder is a symbolic link: no rebuild "
                           "replaces it",
                  "step": "remove the link at {path} ({command}), put a real folder or file there (copy what it pointed "
                          "to), then start again"}},
    "rights-outside": {
        "state": "a path outside the version folder and the private Python folder fails the proof of rights (its "
                 "owner, or an account other than you, SYSTEM and Administrators, may change it): no rebuild "
                 "repairs it; an entry it inherits names the folder it comes from, for information",
        "step": "give {path} to you, SYSTEM and Administrators alone{source}: {command}, then start again",
        "run_by": OWNER, "python": NONE, "final": True,
        "posix": {"state": "a path outside the version folder and the private Python folder fails the proof of rights (its "
                           "owner is another account, or its group or other users may write to it): no rebuild "
                           "repairs it",
                  "step": "make {path} writable by you alone{source}: {command}, then start again"}},
    "rights-owner": {
        "state": "a path outside the version folder and the private Python folder is owned by an account other than you, "
                 "SYSTEM and Administrators, or has no owner, so that account may change its access list: no rebuild "
                 "repairs it",
        "step": "take {path} over from an elevated prompt (run as administrator): {command}, then start again",
        "run_by": OWNER, "python": NONE, "final": True,
        "posix": {"state": "a path outside the version folder and the private Python folder is owned by an account other than "
                           "you or root, so that account may change its mode: no rebuild repairs it",
                  "step": "give {path} back to your account: {command}, then start again"}},
    "root-acl-failed": {
        "state": "the installed root's access list cannot be set: the folder is missing, or you do not own it",
        "step": "take {root} over from an elevated prompt (run as administrator): {command}, then run first.py again, "
                "which sets its list", "run_by": OWNER, "python": NONE, "final": True,
        "posix": {"state": "the installed root's mode cannot be set: the folder is missing, or you do not own it",
                  "step": "{command}, then chmod 700 \"{root}\", then run first.py again, which sets its list"}},
    "start-absent": {
        "state": "the root's start.py is gone while current.json names a copy and no previous copy verifies: nothing "
                 "starts from the root",
        "step": "run {first} from the checkout, which builds the copy again and writes start.py", "run_by": FIRST,
        "python": CHECKOUT_PYTHON, "final": False},
    "switch-backup-alone": {
        "state": "switch-backup\\ exists without switch.json: a finished switch",
        "step": "nothing: the next start removes it", "run_by": ROOT_START, "python": CURRENT_PYTHON,
        "final": False},
    "switch-undo-failed": {
        "state": "a switch failed and could not be undone; the journal stays",
        "step": "start the installed copy ({root}\\start.py agent), which reverts it", "run_by": ROOT_START,
        "python": CURRENT_PYTHON, "final": False},
    "tools-failing": {
        "state": "git, gh or ssh, their folders or Git's exec path fail the proof, or the mirror's or a clone's "
                 "configuration is refused",
        "step": "put the tool's installation and its folders' access lists right (reinstall Git when it names "
                "no exec path), then start again", "run_by": OWNER, "python": NONE, "final": True,
        "posix": {"state": "git, gh or ssh, their folders or Git's exec path fail the proof (writable by others, or owned by "
                           "another account), or the mirror's or a clone's configuration is refused",
                  "step": "the path the line above names is writable by others or owned by another account; the Vault "
                          "changes nothing outside its root: this Mac's administrator puts it right, then run "
                          "brain-vault check --fix"}},
    "tools-not-admitted": {
        "state": "a process asks for git before start.py admitted the tools",
        "step": "start the Vault tray through the installed start.py", "run_by": ROOT_START,
        "python": CURRENT_PYTHON, "final": False},
    "tray-not-answering": {
        "state": "the installed copy's tray was started to finish the move, but its Vault Agent wrote no state file "
                 "within the wait, or start.py cli vaultctl.py status failed",
        "step": "read {log} for the reason ({why}), then run first.py again, which starts the tray again and "
                "finishes the move", "run_by": FIRST, "python": CHECKOUT_PYTHON, "final": False},
    "tray-running": {
        "state": "a tray or agent of the failing copy still runs, so its folder cannot be moved aside",
        "step": "quit the Vault tray (right-click its icon, Quit) and end any vault_agent process, then run "
                "first.py again", "run_by": OWNER, "python": NONE, "final": False,
        "posix": {"step": "quit the Vault tray from its menu-bar icon (Quit) and end any vault_agent process, then run "
                          "first.py again"}},
    "vault-variable-other-file": {
        "state": "PORTABLE_VAULT_PATH names a file that is not credentials.vault ({name}): only a file of that name is "
                 "moved, so the move would say it moved a vault it did not",
        "step": "set PORTABLE_VAULT_PATH to the credentials.vault to move, or remove it ({command}), then run first.py "
                "again", "run_by": OWNER, "python": NONE, "final": True},
    "verifies-not-starting": {
        "state": "the copy now current verifies, but its tray wrote no state file or its status check failed (the "
                 "copy the hand-over went back to did not start either, or never ran on this computer, or the tray "
                 "the repair install started did not answer): no rebuild repairs a copy that verifies",
        "step": "read {log} for the reason, push a corrected version, then install it with {root}\\start.py install",
        "run_by": OWNER, "python": NONE, "final": True},
    "version-exists": {
        "state": "versions\\{name} exists already while an install of that name is made, and it is neither the "
                 "current nor the previous copy",
        "step": "remove it (rmdir /s /q \"{root}\\versions\\{name}\"), then install again", "run_by": OWNER,
        "python": NONE, "final": True},
    "version-exists-previous": {
        "state": "versions\\{name} exists already while an install of that name is made, and it is the previous "
                 "copy (installed, gone back from, installed again)",
        "step": "go back to it instead with: {command}", "run_by": PREVIOUS_START, "python": PREVIOUS_PYTHON,
        "final": False},
    "wrong-interpreter": {
        "state": "this process is not the version's own Python with -I and -B, or not the version's own start.py",
        "step": "start with {python} -I -B {script}{args}", "run_by": "the named start.py", "python": "the named one",
        "final": False,
        "posix": {"state": "this process is not the version's own Python with -I, -S and -B, or not the version's own "
                           "start.py",
                  "step": "start with {python} -I -S -B {script}{args}"}},
}


# The posix text of start.RECOVERY's rows whose command differs off Windows (those rows live in start.py, data read
# before any boot; rows() adds these to them). The rest read as POSIX_WORDS make them.
POSIX_PRE_BOOT: dict[str, dict] = {
    "current-json-unreadable": {
        "step": "write {root}/current.json by hand, {{\"current\": <a folder name of versions/ that verifies>, "
                "\"previous\": null}}, taking switch-backup/current.json when it is there, then start again"},
    "not-isolated": {
        "state": "a boot module was imported from outside the version folder: the start lacks -I, -S or -B",
        "step": "start again with -I -S -B (the LaunchAgent and the brain-vault launcher start {root}/start.py that "
                "way)"},
}


def start_module(start: ModuleType | None = None) -> ModuleType | None:
    """The module of the running start.py: the one passed in, else __main__ when the root's start.py runs,
    else install.start (the version's own copy, byte for byte the root's once verified); None before a boot
    makes that importable."""
    if start is not None:
        return start
    main = sys.modules.get("__main__")
    if getattr(main, "RECOVERY", None) is not None:
        return main
    try:
        from install import start as module
    except ImportError:
        return None
    return module


def rows(start: ModuleType | None = None) -> dict[str, dict]:
    """The whole table: the pre-boot rows of start.py, then these; alphabetical by key."""
    start = start_module(start)
    pre_boot = {key: ({**row, "posix": POSIX_PRE_BOOT[key]} if key in POSIX_PRE_BOOT and "posix" not in row else row)
                for key, row in (getattr(start, "RECOVERY", None) or {}).items()}
    merged = {**pre_boot, **ROWS}
    return dict(sorted(merged.items()))


def posix(row: dict) -> dict:
    """The row as it reads off Windows (C11): its own `posix` text (step, and state, defaults or variants where they
    differ) over the Windows row, else the Windows text with POSIX_WORDS applied to every text of the row."""
    def plain(text: str) -> str:
        for windows, other in POSIX_WORDS:
            text = text.replace(windows, other)
        return text
    rendered: dict = {}
    for name, value in row.items():
        if name == "posix":
            continue
        if isinstance(value, str):
            rendered[name] = plain(value)
        elif isinstance(value, dict):
            rendered[name] = {inner: plain(text) for inner, text in value.items()}
        else:
            rendered[name] = value
    rendered.update(row.get("posix", {}))
    return rendered


def _rendered(row: dict) -> dict:
    return row if sys.platform == "win32" else posix(row)


def repair(key: str, start: ModuleType | None = None, /, variant: str | None = None, **values: object) -> str:
    """The repair line of row key: 'Repair: ' and the step, 'by hand: ' before it for a final row. Round 8 (AA2,
    AA4): a row may hold `defaults`, placeholder -> text (itself formatted with the values), used for a value the caller
    does not give; and `variants`, name -> another step of the same row, chosen by variant. Both live in the table."""
    table = rows(start)
    if key not in table:
        raise KeyError(f"{key} is not a row of the recovery table")
    row = _rendered(table[key])
    values.setdefault("first", FIRST_PY if sys.platform == "win32" else FIRST_PY_POSIX)
    for name, default in sorted(row.get("defaults", {}).items()):
        if name not in values:
            values[name] = default.format(**values)
    step = row["variants"][variant] if variant is not None else row["step"]
    return "Repair: " + ("by hand: " if row["final"] else "") + step.format(**values)


def markdown(start: ModuleType | None = None) -> str:
    """The table as Markdown (for the design): key, state, step (with its defaults and variants), run by, Python,
    final."""
    lines = ["| Key | State | Step | Run by | Python | Final |", "|---|---|---|---|---|---|"]
    for key, row in rows(start).items():
        row = _rendered(row)
        step = row["step"]
        step += "".join(f" ({name} unless given: {text})" for name, text in sorted(row.get("defaults", {}).items()))
        step += "".join(f" (variant {name}: {text})" for name, text in sorted(row.get("variants", {}).items()))
        cells = [f"`{key}`", row["state"], step.replace("{{", "{").replace("}}", "}"), row["run_by"],
                 row["python"], "yes" if row["final"] else "no"]
        lines.append("| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |")
    return "\n".join(lines)
