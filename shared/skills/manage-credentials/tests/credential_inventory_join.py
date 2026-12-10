"""Stage 1 of the one-command join (plan credential-one-command-join-stage1-plan.md): its rows of the credential
inventory, kept apart from credential_inventory.py so that each file stays under 800 lines (SMART-RULE-0041).
credential_inventory.py imports this module and merges every table below into its own, so the tests read one set
of tables. Data only: no import, no value."""

# The console check moved out of vault_credentials.py into console_check.py with its ctypes and msvcrt symbols.
JOIN_EXTERNAL_MODULES = frozenset({"winreg"})  # brain_vault_check.py: the user's Path in HKCU\Environment
JOIN_EXTERNAL_SYMBOLS = {
    ("subprocess", "brain_vault.py"): ("run",),  # the installed start.py run in this console: an argument list
    ("shutil", "brain_vault_check.py"): ("which",),  # a Python on the PATH: an information line only, never used
    ("tempfile", "brain_vault_check.py"): ("TemporaryDirectory",),  # the lock restricted to the missing names
}
JOIN_NO_CREDENTIAL_EXTERNAL = {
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
    },
    "input": {("own_computer.py", "main")},  # the typed login and the computer's number: input is confirm's default
    "file-write": {
        ("install/launcher.py", "write"),  # brain-vault.cmd: two absolute paths, through .partial and os.replace
        ("brain_vault_check.py", "_install"),  # a temporary copy of the lock's lines for the missing names: hashes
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
    "own_computer.py": "brain-vault add-computer: the personal and team stores opened (keychain) to enrol the "
                       "person's new computer, its team request approved by key (with the words window too when "
                       "rerun without a record) and its relay key admitted; prints names and the public fingerprints, never a value",
}
JOIN_NO_CREDENTIAL = {
    "console_check.py": "whether standard input is a console, and the refusal sentence",
    "install/launcher.py": "brain-vault.cmd naming the current interpreter and start.py by absolute path: paths only",
}
