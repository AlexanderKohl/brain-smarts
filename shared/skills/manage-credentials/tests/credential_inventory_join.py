"""Stage 1 of the one-command join (plan credential-one-command-join-stage1-plan.md): its rows of the credential
inventory, kept apart from credential_inventory.py so that each file stays under 800 lines (SMART-RULE-0041).
credential_inventory.py imports this module and merges every table below into its own, so the tests read one set
of tables. Data only: no import, no value."""

# The console check moved out of vault_credentials.py into console_check.py with its ctypes and msvcrt symbols.
JOIN_EXTERNAL_MODULES = frozenset({"winreg"})  # brain_vault_check.py: the user's Path in HKCU\Environment
JOIN_EXTERNAL_SYMBOLS = {
    ("urllib.request", "join_line.py"): ("Request", "urlopen"),
    ("subprocess", "brain_vault.py"): ("run",),  # the installed start.py run in this console: an argument list
}
JOIN_NO_CREDENTIAL_EXTERNAL = {
    ("urllib.request", "join_line.py"): "the two public starter scripts, read back and compared with this computer's own",
    ("ctypes", "console_check.py"): "GetConsoleMode on the standard input handle: whether it is a console; no data read",
    ("msvcrt", "console_check.py"): "get_osfhandle of standard input, for GetConsoleMode; nothing read from it",
}
JOIN_FORMS = {
    "terminal": {
        ("brain_vault.py", "main"), ("brain_vault.py", "_forward"),  # usage, refusals and the version: no value
        ("brain_vault_check.py", "main"),  # item names, paths, versions, logins and yes or no: never a value
        # Packet C: an own second computer (brain-vault add-computer, brain-vault join).
        ("brain_vault_join.py", "main"),  # usage, the console refusal and "Join stopped: ...": no value
        ("own_computer.py", "main"),  # usage, the console refusal and the store's error sentence: no value
        # say=print by default: the join line (public fingerprints and the team URL), names and steps; no value
        ("own_computer.py", "add_computer"), ("secret_store/invite.py", "enrol_expected"),
        # the one-line join: names, states, an address and the sign-in's one-time address when no browser opens; no value
        ("brain_secrets_invite.py", "invitation"), ("join_finish.py", "finish"), ("secret_store/invitation.py", "cancel"),
        ("secret_store/invitation.py", "run"), ("secret_store/invitation.py", "take_back"),
        ("secret_store/invitation.py", "tidy"),
        ("team_relay/commands.py", "signin_with"), ("team_relay/join.py", "waiting_key"),
    },
    "input": {("own_computer.py", "main")},  # the typed login and the computer's number: input is confirm's default
    "file-write": {
        ("install/launcher.py", "write"),  # brain-vault.cmd: two absolute paths, through .partial and os.replace
        # the continuation record beside the open enrolments: login, computer, public keys, a fingerprint, steps
        ("own_computer.py", "_save_record"),
    },
}
JOIN_DIRECT_CALLERS = {
    "relay-keychain-read": {
        ("brain_vault_check.py", "_relay_public"): (
            "this computer's relay key, only to compute its public text and compare it with relay.json; the private "
            "key never leaves the function and only the public text is returned (the keychain holds no public key "
            "alone)"),
    },
}
JOIN_CREDENTIAL = {
    "brain_vault.py": "no value of its own: the brain-vault command; it forwards from a checkout to the installed "
                      "start.py and inside the installed copy dispatches to brain_vault_check.py, start.py's cli "
                      "commands and the later verbs, which open keys in its process (the stricter class)",
    "brain_vault_check.py": "brain-vault check: the personal and team stores opened (keychain) to see this computer "
                            "in their policy; the relay key loaded only for its public text; prints names and yes "
                            "or no, never a value",
    "brain_vault_join.py": "brain-vault join: this computer enrolled in the personal and team stores and the relay "
                           "through setup_store.py's steps, its keys made in the keychain; prints step lines, never "
                           "a value",
    "brain_secrets_invite.py": "the administrator's side of the one-line join: names, ids and addresses; it drives the "
                               "enrolment that re-keys every object (the stricter class)",
    "secret_store/invitation.py": "the kept invitation: names, ids, public keys and hashes in its record; its approval "
                                  "re-keys every object through enrol.approve (the stricter class)",
    "own_computer.py": "brain-vault add-computer: the personal and team stores opened (keychain) to enrol the "
                       "person's new computer, its team request approved by key (with the words window too when "
                       "rerun without a record) and its relay key admitted; prints names and the public fingerprints, never a value",
}
JOIN_NO_CREDENTIAL = {
    "install/fresh.py": "the install of a person with no vault: arguments, places that do not exist, a commit on main",
    "join_finish.py": "whether each login of the person answers once through the relay: the answer itself is dropped",
    "join_line.py": "the parts of the one line: names, public addresses, a commit and hashes of public files",
    "console_check.py": "whether standard input is a console, and the refusal sentence",
    "install/launcher.py": "brain-vault.cmd naming the current interpreter and start.py by absolute path: paths only",
}
JOIN_EXEMPT_IMPORTS = {  # the one-line join: what its no-credential modules may take from credential modules
    ("install/fresh.py", "install/migrate.py"): (("JOURNAL", "VAULT_PATH_VARIABLE", "done", "journal", "restart_tray"),
                                                 "the move's journal (paths and step names), a variable's name, the tray's start"),
    ("join_finish.py", "team_relay/client.py"): (("RelayRefused", "RelayUnreachable"), "the error classes"),
    ("join_finish.py", "team_relay/commands.py"): (("signin_with",), "the relay's own browser sign-in: a state comes back"),
    ("join_line.py", "install/start.py"): (("admit_tools",), "the proof of git, before the mirror is read"),
}
