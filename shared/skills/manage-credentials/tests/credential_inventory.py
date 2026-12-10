"""The reviewed tables of CREDENTIAL-PATHS.md, section "Inside the store" (follow-up plan R11, rule 6).
tests/test_credential_paths.py compares them with the source (credential_scan.py) and
tests/test_credential_paths_runtime.py with what the running code does (credential_recorder.py).
A table here is a person's review of the code; a test fails when the code and a table disagree.
Change a table only after reading the code it describes, and change CREDENTIAL-PATHS.md with it.

Module names are scripts-relative ("secret_store/envelope.py"). A scope is "Class.method" or
"function" or "outer.inner" for a nested function, or "<module>"."""
from __future__ import annotations

# -- (a) external modules, closed ---------------------------------------------------------------
# Every external top-level module any script imports. An import of another one fails the test.
EXTERNAL_MODULES = frozenset({
    "PIL", "__future__", "argparse", "atexit", "base64", "binascii", "contextlib", "copy", "cryptography",
    "ctypes", "dataclasses", "datetime", "errno", "fcntl", "functools", "getpass", "hashlib", "hmac", "http",
    "importlib", "json", "keyring", "math", "msvcrt", "multiprocessing", "os", "pathlib", "pystray", "re", "secrets", "shutil",
    "signal",
    "pwd", "socket", "ssl", "stat", "struct", "subprocess", "sys", "tempfile", "threading", "time", "tkinter", "types",
    "typing", "urllib", "warnings", "webbrowser",
    # the credential admin page (design credential-admin-page.md): standard library
    "queue", "shlex", "traceback",
    # admin_page/launch.py run as a file (python launch.py): its two sibling modules, imported by name
    # when the package import fails; the same files as admin_page/gitconfig.py and admin_page/proof.py
    "gitconfig", "proof",
    # secret_store/request.py names builtins.list, because its interface defines list (design
    # credential-admin-stage-2.md, P, packet 2B): standard library
    "builtins",
})
# The modules that can carry data into or out of the process. For each, the skill modules allowed
# to import it and the exact symbols taken (an alias, a re-export, a bound name and getattr with a
# literal all count). An import anywhere else, or another symbol, fails.
DATA_CARRYING = ("cryptography", "keyring", "getpass", "tkinter", "socket", "ssl", "http", "urllib", "subprocess",
                 "multiprocessing", "ctypes", "msvcrt", "fcntl", "tempfile", "shutil")
_AEAD = "cryptography.hazmat.primitives.ciphers.aead"
_ED = "cryptography.hazmat.primitives.asymmetric.ed25519"
_X = "cryptography.hazmat.primitives.asymmetric.x25519"
_SER = "cryptography.hazmat.primitives.serialization"
_EXC = "cryptography.exceptions"
_LOCK_F = ("LOCK_EX", "LOCK_NB", "LOCK_UN", "flock")
_LOCK_M = ("LK_NBLCK", "LK_UNLCK", "locking")
EXTERNAL_SYMBOLS: dict[tuple[str, str], tuple[str, ...]] = {
    (_EXC, "portable_vault.py"): ("InvalidTag",),
    (_EXC, "secret_store/envelope.py"): ("InvalidTag",),
    (_EXC, "secret_store/hpke.py"): ("InvalidTag",),
    (_EXC, "secret_store/policy.py"): ("InvalidSignature",),
    (_EXC, "secret_store/recovery_package.py"): ("InvalidTag",),
    (_EXC, "secret_store/signing.py"): ("InvalidSignature",),
    (_EXC, "token_relay_backend.py"): ("InvalidTag",),
    ("cryptography.hazmat.primitives", "secret_store/recovery.py"): ("hashes", "hashes.SHA256"),
    (_ED, "secret_store/checkpoint.py"): ("Ed25519PrivateKey", "Ed25519PublicKey"),
    (_ED, "secret_store/keys.py"): ("Ed25519PrivateKey", "Ed25519PrivateKey.from_private_bytes",
                                    "Ed25519PrivateKey.generate", "Ed25519PublicKey"),
    (_ED, "secret_store/policy.py"): ("Ed25519PrivateKey", "Ed25519PublicKey", "Ed25519PublicKey.from_public_bytes"),
    (_ED, "secret_store/recovery.py"): ("Ed25519PrivateKey", "Ed25519PrivateKey.from_private_bytes"),
    (_ED, "secret_store/recovery_package.py"): ("Ed25519PublicKey",),
    (_ED, "secret_store/signing.py"): ("Ed25519PrivateKey", "Ed25519PublicKey"),
    (_ED, "secret_store/store.py"): ("Ed25519PrivateKey",),
    (_ED, "secret_store/store_ops.py"): ("Ed25519PrivateKey",),
    (_X, "secret_store/envelope.py"): ("X25519PrivateKey", "X25519PublicKey"),
    (_X, "secret_store/hpke.py"): ("X25519PrivateKey", "X25519PrivateKey.from_private_bytes", "X25519PrivateKey.generate",
                                   "X25519PublicKey", "X25519PublicKey.from_public_bytes"),
    (_X, "secret_store/keys.py"): ("X25519PrivateKey", "X25519PrivateKey.from_private_bytes", "X25519PrivateKey.generate",
                                   "X25519PublicKey"),
    (_X, "secret_store/policy.py"): ("X25519PublicKey", "X25519PublicKey.from_public_bytes"),
    (_X, "secret_store/recovery.py"): ("X25519PrivateKey", "X25519PrivateKey.from_private_bytes"),
    (_X, "secret_store/recovery_package.py"): ("X25519PrivateKey", "X25519PublicKey"),
    (_X, "secret_store/store.py"): ("X25519PrivateKey",),
    (_AEAD, "portable_vault.py"): ("AESGCM",),
    (_AEAD, "secret_store/envelope.py"): ("AESGCM", "AESGCM.generate_key"),
    (_AEAD, "secret_store/hpke.py"): ("AESGCM",),
    (_AEAD, "secret_store/recovery_package.py"): ("AESGCM", "AESGCM.generate_key"),
    (_AEAD, "token_relay_backend.py"): ("AESGCM",),
    ("cryptography.hazmat.primitives.kdf.hkdf", "secret_store/recovery.py"): ("HKDF",),
    (_SER, "secret_store/hpke.py"): ("Encoding", "Encoding.Raw", "PublicFormat", "PublicFormat.Raw"),
    (_SER, "secret_store/keys.py"): ("Encoding", "Encoding.Raw", "NoEncryption", "PrivateFormat", "PrivateFormat.Raw",
                                     "PublicFormat", "PublicFormat.Raw"),
    ("ctypes", "secret_store/fileio.py"): ("WinDLL", "WinError", "get_last_error", "wintypes", "wintypes.BOOL",
                                           "wintypes.DWORD", "wintypes.LPCWSTR"),
    ("ctypes", "vault_agent_runtime.py"): ("CDLL", "POINTER", "Structure", "WinDLL", "byref", "c_int", "c_long", "c_long.from_buffer", "c_ubyte",
                                           "c_ushort", "c_void_p", "c_void_p.from_buffer", "cast",
                                           "c_size_t", "c_ssize_t", "create_string_buffer", "get_errno", "get_last_error", "set_errno", "sizeof", "windll", "windll.kernel32", "windll.kernel32.CloseHandle",
                                           "windll.kernel32.OpenProcess", "wintypes", "wintypes.BOOL",
                                           "wintypes.DWORD", "wintypes.HANDLE", "wintypes.LPCWSTR", "wintypes.LPWSTR",
                                           "wintypes.ULONG", "wintypes.WORD"),
    ("ctypes", "console_check.py"): ("byref", "c_ulong", "c_void_p", "windll", "windll.kernel32",
                                         "windll.kernel32.GetConsoleMode"),
    ("ctypes", "vault_tray.py"): (
        "Structure", "WINFUNCTYPE", "byref", "c_int", "c_ssize_t", "c_void_p", "create_unicode_buffer", "windll",
        "windll.kernel32", "windll.kernel32.GetModuleHandleW", "windll.user32", "windll.user32.AdjustWindowRectEx",
        "windll.user32.CreateWindowExW", "windll.user32.DefWindowProcW", "windll.user32.DefWindowProcW.argtypes",
        "windll.user32.DefWindowProcW.restype", "windll.user32.DestroyWindow", "windll.user32.DispatchMessageW",
        "windll.user32.GetMessageW", "windll.user32.GetWindowTextLengthW", "windll.user32.GetWindowTextW",
        "windll.user32.IsDialogMessageW", "windll.user32.LoadCursorW", "windll.user32.PostMessageW", "windll.user32.PostMessageW.argtypes", "windll.user32.PostMessageW.restype",
        "windll.user32.PostQuitMessage", "windll.user32.RegisterClassW", "windll.user32.SendMessageW",
        "windll.user32.SendMessageW.argtypes", "windll.user32.SendMessageW.restype", "windll.user32.SetFocus",
        "windll.user32.SetForegroundWindow", "windll.user32.SetWindowPos", "windll.user32.ShowWindow",
        "windll.user32.SystemParametersInfoW", "windll.user32.TranslateMessage", "windll.user32.UpdateWindow",
        "wintypes", "wintypes.BOOL", "wintypes.HANDLE", "wintypes.HBRUSH", "wintypes.HICON", "wintypes.HINSTANCE", "wintypes.HWND",
        "wintypes.LONG", "wintypes.LPARAM", "wintypes.LPCWSTR", "wintypes.MSG", "wintypes.UINT", "wintypes.WPARAM"),
    ("ctypes", "vault_tray_message.py"): ("windll", "windll.user32", "windll.user32.MessageBoxW"),
    ("fcntl", "secret_store/fileio.py"): _LOCK_F,
    ("fcntl", "secret_store/repo.py"): _LOCK_F,
    ("fcntl", "vault_agent_singleton.py"): _LOCK_F,
    ("getpass", "token_relay.py"): ("GetPassWarning", "getpass"),
    ("getpass", "vault_credentials.py"): ("GetPassWarning", "getpass"),
    ("getpass", "vaultctl.py"): ("GetPassWarning", "getpass"),
    ("http.client", "token_endpoint.py"): ("HTTPSConnection",),
    ("keyring", "secret_store/keys.py"): ("get_keyring",),
    ("msvcrt", "secret_store/fileio.py"): _LOCK_M,
    ("msvcrt", "secret_store/repo.py"): _LOCK_M,
    ("msvcrt", "vault_agent_singleton.py"): _LOCK_M,
    ("msvcrt", "console_check.py"): ("get_osfhandle",),
    ("multiprocessing", "vault_agent.py"): ("AuthenticationError",),
    ("multiprocessing", "vault_agent_pipe.py"): ("AuthenticationError",),
    ("multiprocessing.connection", "vault_agent.py"): ("Client", "Listener"),
    ("multiprocessing.connection", "vault_broker_client.py"): ("Client",),
    ("shutil", "migrate_to_store.py"): ("copyfile",),
    ("shutil", "secret_store/recovery_package.py"): ("rmtree",),
    ("shutil", "secret_store/team.py"): ("rmtree",),
    ("socket", "secret_store/store_ops.py"): ("gethostname",),
    ("socket", "token_relay_store.py"): ("gethostname",),
    ("ssl", "token_endpoint.py"): ("create_default_context",),
    ("subprocess", "child_process.py"): ("CREATE_NEW_PROCESS_GROUP", "CREATE_NO_WINDOW", "DETACHED_PROCESS", "DEVNULL",
                                         "Popen", "STDOUT", "run"),
    ("subprocess", "secret_store/repo.py"): ("CompletedProcess", "PIPE"),
    ("subprocess", "secret_store/store.py"): (),  # annotations only: its git and gh go through child_process.py
    ("subprocess", "secret_store/team.py"): (),  # annotations only: its git and gh go through child_process.py
    ("subprocess", "token_relay_backend.py"): ("TimeoutExpired",),
    ("subprocess", "vault_credentials.py"): ("run",),
    ("subprocess", "vaultctl.py"): ("run",),
    ("tempfile", "portable_vault.py"): ("gettempdir", "mkstemp"),
    ("tempfile", "secret_store/recovery_package.py"): ("TemporaryDirectory", "mkstemp"),
    ("tempfile", "vault_agent_runtime.py"): ("mkstemp",),
    ("tkinter", "secret_window.py"): ("BooleanVar", "Button", "Checkbutton", "Entry", "Frame", "Label", "TclError", "Tk"),
    ("urllib.parse", "token_endpoint.py"): ("urlencode", "urlsplit"),
    ("urllib.parse", "token_relay_backend.py"): ("quote",),
    ("urllib.request", "token_endpoint.py"): ("getproxies", "proxy_bypass"),
    # the team credential relay's side in the brain (team_relay/)
    (_ED, "team_relay/client.py"): ("Ed25519PrivateKey",),
    (_ED, "team_relay/document.py"): ("Ed25519PrivateKey",),
    (_ED, "team_relay/keys.py"): ("Ed25519PrivateKey", "Ed25519PrivateKey.from_private_bytes", "Ed25519PrivateKey.generate",
                                  "Ed25519PublicKey", "Ed25519PublicKey.from_public_bytes"),
    (_X, "team_relay/document.py"): ("X25519PublicKey",),
    (_X, "team_relay/envelope.py"): ("X25519PrivateKey", "X25519PublicKey"),
    (_X, "team_relay/keygen.py"): ("X25519PrivateKey", "X25519PrivateKey.from_private_bytes", "X25519PrivateKey.generate"),
    ("subprocess", "team_relay/document.py"): (),  # annotations only: its git goes through child_process.py
    ("urllib.error", "team_relay/client.py"): ("HTTPError", "URLError"),
    ("urllib.error", "team_relay/keygen.py"): ("HTTPError", "URLError"),
    ("urllib.error", "team_relay/revoke.py"): ("HTTPError", "URLError"),
    ("urllib.parse", "team_relay/revoke.py"): ("urlencode",),
    ("urllib.request", "team_relay/client.py"): ("Request", "urlopen"),
    ("urllib.request", "team_relay/keygen.py"): ("Request", "urlopen"),
    ("urllib.request", "team_relay/revoke.py"): ("urlopen",),
    # the credential admin page (design credential-admin-page.md 1.5)
    ("ctypes", "admin_page/proof.py"): ("POINTER", "Structure", "WinDLL", "byref", "c_int", "c_ubyte", "c_ushort",
                                        "c_void_p", "c_void_p.from_buffer", "cast", "create_string_buffer",
                                        "create_unicode_buffer", "get_last_error", "sizeof", "wintypes",
                                        "wintypes.BOOL", "wintypes.DWORD", "wintypes.HANDLE", "wintypes.LPCWSTR",
                                        "wintypes.LPWSTR", "wintypes.WORD"),
    ("shutil", "admin_page/gitconfig.py"): ("which",),
    ("tkinter", "admin_page/windows.py"): ("Tk",),  # the window host's root; its other widgets through self.tk
    ("http.server", "admin_page/server.py"): ("BaseHTTPRequestHandler", "ThreadingHTTPServer"),  # 127.0.0.1 only
    ("urllib.parse", "admin_page/server.py"): ("parse_qs", "urlsplit"),
}
# Why a no-credential module may hold a data-carrying import: one line per row above whose module
# is in NO_CREDENTIAL. The test requires a line for each.
NO_CREDENTIAL_EXTERNAL: dict[tuple[str, str], str] = {
    ("subprocess", "child_process.py"): "starts git and gh with CREATE_NO_WINDOW, and the tray restarting itself "
                                        "detached; their arguments and input pass through unread: names, paths and "
                                        "sealed bytes",
    (_EXC, "secret_store/policy.py"): "InvalidSignature: a signature check, no key material",
    (_EXC, "secret_store/signing.py"): "InvalidSignature: a signature check",
    (_ED, "secret_store/checkpoint.py"): "key types for annotations; the signing key object is used, never its bytes",
    (_ED, "secret_store/policy.py"): "public keys are parsed; the signing key object is used, never its bytes",
    (_ED, "secret_store/signing.py"): "the signing key object signs; its bytes are never read",
    (_X, "secret_store/policy.py"): "public keys are parsed and validated",
    ("ctypes", "secret_store/fileio.py"): "MoveFileExW with write-through for a file of ciphertext or state",
    ("fcntl", "secret_store/fileio.py"): "the per-entry and vault locks",
    ("msvcrt", "secret_store/fileio.py"): "the per-entry and vault locks",
    ("ctypes", "admin_page/proof.py"): "reads the owner and access list of each path the launch proves "
                                       "(advapi32, kernel32): security descriptors and SIDs, no file content",
    ("shutil", "admin_page/gitconfig.py"): "which: the path of git, gh and ssh on PATH, to be proved",
}

# -- (a) forms that need no import: the functions allowed each -------------------------------------
FORMS: dict[str, frozenset[tuple[str, str]]] = {
    # print, or a reference to sys.stdout or sys.stderr: names, presence and fingerprints, except the
    # two sinks below (vaultctl.py main prints an access token; token_relay.py main the relay key)
    "terminal": frozenset({
        ("brain_secrets.py", "_delete"), ("brain_secrets.py", "_recovery_package"), ("brain_secrets.py", "_restore"),
        ("brain_secrets.py", "_unfinished"), ("brain_secrets.py", "main"), ("migrate_to_store.py", "_say"),
        ("migrate_to_store.py", "main"), ("token_relay.py", "_seed"), ("token_relay.py", "_status"),
        ("token_relay.py", "main"), ("token_relay_store.py", "RelayedStore._warn"),
        ("vault_agent.py", "VaultAgent._serve_with_listener"), ("vault_agent.py", "_diagnose.write"),
        ("vault_agent.py", "main"), ("vault_credentials.py", "_cancelled"),
        ("vault_credentials.py", "_put_entry_window"), ("vault_credentials.py", "main"), ("vaultctl.py", "main"),
        # the invitation's message (the team fingerprint, a public name of the trust root) and progress lines
        ("brain_secrets.py", "_add_computer"), ("brain_secrets.py", "_invite"), ("secret_store/invite.py", "invite_member"),
        ("secret_store/invite.py", "join_team"), ("setup_store.py", "Setup.__init__"), ("setup_store.py", "main"),
        ("skill_version.py", "main"),  # the skill's version, commit and branch
        # share and the relay commands: entry, credential, field, state, person and computer names, never a value
        ("brain_secrets.py", "_share"), ("team_relay/commands.py", "main"), ("team_relay/commands.py", "relay_admit"),
        # the three typed events' terminal text (design credential-admin-page.md 1.1): names and fingerprints
        ("brain_secrets.py", "print_event"), ("team_relay/commands.py", "print_event"),
        # the credential admin page: the launcher's refusal with each path and repair; tracebacks and
        # progress to this terminal only (never to the browser); the page's address, whose one-time token
        # is shown once, only when no browser opens
        ("admin_page/jobs.py", "Runner._event"), ("admin_page/jobs.py", "Runner._run"),
        ("admin_page/launch.py", "main"), ("admin_page/server.py", "App.assign"), ("admin_page/server.py", "App.state"),
        ("admin_page/server.py", "App.history"),  # 1.2.0: the history's traceback, to this terminal only
        ("admin_page/sources.py", "Sources._relay"), ("admin_page/sources.py", "Sources._stores"),
        ("admin_page/server.py", "_open_browser"), ("admin_page/server.py", "main"),
        ("admin_page/server.py", "serve"),
        ("team_relay/commands.py", "relay_connect"), ("team_relay/commands.py", "relay_delete"),
        ("team_relay/commands.py", "relay_enrol"), ("team_relay/commands.py", "relay_init"),
        ("team_relay/commands.py", "relay_log"), ("team_relay/commands.py", "relay_put"),
        ("team_relay/commands.py", "relay_record"), ("team_relay/commands.py", "relay_revoke"),
        ("team_relay/commands.py", "relay_serve"), ("team_relay/commands.py", "relay_status"),
        ("team_relay/commands.py", "relay_switch"), ("team_relay/commands.py", "relay_test"),
        ("team_relay/join.py", "admit_waiting"), ("team_relay/join.py", "join_relay"),
        ("team_relay/keygen.py", "relay_keygen"),
        # per-person grants (design 16): outcomes and names; relay_signin prints its one-time sign-in address
        # once, to the member's own terminal, only when no browser opens
        ("team_relay/commands.py", "_said_revoked"), ("team_relay/commands.py", "relay_account"),
        ("team_relay/commands.py", "relay_revoke_grant"), ("team_relay/commands.py", "relay_signin"),
        # Stage 2 (credential-admin-stage-2.md, 2D and 2E): templates, requests and their previews, suspension,
        # revocation and the migration print names, logins, ids, template names and states, never a value;
        # the page's actions and its register job write tracebacks, gate words and names to this terminal only
        ("brain_secrets_relay.py", "_migrate"), ("brain_secrets_relay.py", "_request"),
        ("brain_secrets_relay.py", "_request_make"), ("brain_secrets_relay.py", "_revoke"),
        ("brain_secrets_relay.py", "_suspend"), ("brain_secrets_relay.py", "_template"),
        ("admin_page/server.py", "App.act"), ("admin_page/operations.py", "Operations._applied"),
        ("admin_page/operations.py", "Operations.run"),  # 2.0.0: the other-copy warning of relay-delete, names only
        ("admin_page/operations.py", "Operations._migration"), ("admin_page/operations.py", "Operations.relay"),
        ("admin_page/server.py", "register_main"),
        # Stage 3 (credential-admin-stage-3.md, 3D and 3E): a move's or a handover's message (entries, credentials,
        # stages, states, operation ids and codes, never a value); an operation put's stage and outcome; the page's
        # tracebacks and step messages to this terminal only (the page gets the stage and the operation id)
        ("brain_secrets_relay.py", "_said"), ("brain_secrets_relay.py", "handover_start"),
        ("brain_secrets_relay.py", "handover_step"), ("brain_secrets_relay.py", "move_step"),
        ("team_relay/commands.py", "_put_operation"),
        ("admin_page/moves.py", "Moves._progressed"), ("admin_page/moves.py", "Moves.check"),
        ("admin_page/moves.py", "Moves.store"), ("admin_page/moves.py", "move_main"),
        ("admin_page/moves.py", "stage3_state"), ("admin_page/server.py", "App._stage3")}),
    # input(): a typed confirmation (an entry name, a write id), never a value; setup_store.py takes the
    # pasted team fingerprint, which is public
    "input": frozenset({("brain_secrets.py", "_delete"), ("brain_secrets.py", "_unfinished"), ("vault_credentials.py", "main"),
                        ("brain_secrets.py", "main"),  # enrol-approve, invite, add-computer: input is confirm's default
                        ("setup_store.py", "Setup.__init__"),
                        # a credential's name typed again before a revocation or a removal at the relay
                        ("team_relay/commands.py", "relay_delete"),
                        ("team_relay/commands.py", "relay_revoke"), ("team_relay/commands.py", "relay_revoke_grant"),
                        ("team_relay/commands.py", "relay_signin"),  # a login typed again; yes to the notice
                        # Stage 2: a request id typed again before Approve; "migrate" typed before publish
                        ("brain_secrets_relay.py", "_migrate"), ("brain_secrets_relay.py", "_request"),
                        # Stage 3: the relay credential's name before a handover, the operation id before a
                        # recovery, the entry's name before a move, and the name again once a call through the
                        # new home worked (a move off the relay)
                        ("brain_secrets_relay.py", "_typed_test.test"), ("brain_secrets_relay.py", "handover_start"),
                        ("brain_secrets_relay.py", "handover_step"), ("brain_secrets_relay.py", "move_step")}),
    # sys.stdin.read: a value piped in (vault_credentials.py put --stdin)
    "stdin-read": frozenset({("vault_credentials.py", "_secret_value")}),
    # os.environ[...] =, del, update, pop, setdefault, clear, os.putenv, os.unsetenv
    "environment-write": frozenset({("token_relay.py", "main")}),  # PORTABLE_VAULT_PATH, a path
    # open or Path.open in a writing mode, os.fdopen, write_text, write_bytes, os.replace, os.rename,
    # tempfile.mkstemp, NamedTemporaryFile, shutil.copyfile, copy, copy2, copytree, move
    "file-write": frozenset({
        ("migrate_to_store.py", "_backup"), ("migrate_to_store.py", "_migrate"), ("migration_lock.py", "MigrationLock._create"),
        ("portable_vault.py", "PortableVault._write_unlocked"), ("migration_marker.py", "write_migration_marker"),
        ("secret_store/checkpoint.py", "save"), ("secret_store/enrol.py", "_save_pending"),
        ("secret_store/fileio.py", "locked"), ("secret_store/fileio.py", "write_durable"),
        ("secret_store/recovery_package.py", "_write_atomic"), ("secret_store/recovery_package.py", "restore"),
        ("secret_store/repo.py", "SecretRepo._set_state"), ("secret_store/repo.py", "SecretRepo._stage"),
        ("secret_store/repo.py", "SecretRepo.clone_or_open"), ("secret_store/repo.py", "repo_lock"),
        ("secret_store/store.py", "SecretStore._save_pin"), ("secret_store/store_ops.py", "write_marker"),
        ("setup_store.py", "Setup.mark_vault_left"),  # a record that a joined computer's old vault stays
        ("setup_store.py", "Setup.login_item"),  # macOS: the launchd item that starts the agent at login
        ("setup_store.py", "Setup.set_config"),  # the store's configuration: a switch, a login and an address
        ("setup_store.py", "Setup.start_agent"),  # macOS and Linux: the agent's output, appended to the tray log
        ("skill_version.py", "record"),  # VERSION-LEDGER.json: a version and a hash of the skill's files
        ("secret_store/store_ops.py", "write_upkeep_error"), ("token_relay_store.py", "holder_name"),
        ("vault_agent_singleton.py", "SingletonMixin._acquire_singleton"), ("vault_agent_runtime.py", "log_tray"),
        ("vault_agent_runtime.py", "write_state"),
        ("team_relay/commands.py", "relay_enrol"),  # a relay enrolment: a public key, signed
        ("team_relay/document.py", "write"),  # relay.json: public keys, records and signatures
        ("team_relay/keygen.py", "relay_keygen"),  # the relay key's recovery file, sealed to the recovery key
        ("admin_page/gitconfig.py", "write"),  # the admitted gitconfig and ssh_config: paths and a name
        ("admin_page/server.py", "App._spool"),  # a pasted relay record (no value), read by relay-record --file
        ("admin_page/server.py", "_open_browser")}),  # macOS and Linux: the launcher file with the address
    # eval, exec, __import__, compile, globals, locals, vars; getattr, setattr or delattr with a name that
    # is not a literal
    "reflection": frozenset({("secret_store/store_ops.py", "store_status"),  # getattr over a tuple of two literals
                             ("admin_page/inventory.py", "_configured"),  # getattr over two literal path names
                             # getattr(record, name): an access field (owner, people, templates...) of a policy
                             # assignment or relay record given as an object; names only
                             ("secret_store/access.py", "_field")}),
    # the string PORTABLE_VAULT_PASSPHRASE: read from the environment, or removed from a child's
    "passphrase-variable": frozenset({
        ("portable_vault.py", "PortableVaultJsonStore.__init__"), ("vault_credentials.py", "_passphrase"),
        ("vault_credentials.py", "_credential_environment"), ("vaultctl.py", "_mapped_environment")}),
}

# -- (b) primitives and sinks -------------------------------------------------------------------
# id -> (module, scope, kind, what). kind: P a primitive (a credential first exists in the clear in
# the process), S a sink (cleartext written or sent), PS both in one function.
ENDPOINTS: dict[str, tuple[str, str, str, str]] = {
    "open": ("secret_store/envelope.py", "open_", "P", "the payload of a store object: static values and kinds, a "
             "sign-in record, a grant, an index, a journal, pending-write or hand-over record"),
    "hpke-open": ("secret_store/hpke.py", "open_", "P", "the data key of an object or package; the enrolment challenge"),
    "package-open": ("secret_store/recovery_package.py", "_open", "P", "the package plaintext: the signed checkpoint "
                     "and the Git bundle of sealed objects (listed because it calls the cipher's decryption)"),
    "vault-load": ("portable_vault.py", "PortableVault._load_unlocked", "P", "the whole old vault"),
    "relay-decrypt": ("token_relay_backend.py", "decrypt_token", "P", "the relayed token record"),
    "keychain-read": ("secret_store/keys.py", "load_private_keys", "P", "this computer's private keys from the keychain"),
    "token-endpoint": ("token_endpoint.py", "post_token", "PS", "sends the refresh token or code; receives the token"),
    "window": ("secret_window.py", "_dialog", "P", "values typed into the masked window: secrets, passphrases, words"),
    "prompt-passphrase": ("vault_credentials.py", "_passphrase", "P", "the vault passphrase from the hidden prompt or "
                          "PORTABLE_VAULT_PASSPHRASE"),
    "prompt-value": ("vault_credentials.py", "_secret_value", "P", "a value from the hidden prompt or standard input"),
    "vaultctl-prompt": ("vaultctl.py", "_hidden_passphrase", "P", "the passphrase or a value from the hidden prompt"),
    "relay-prompt": ("token_relay.py", "_hidden_input", "P", "the relay key from the hidden prompt"),
    "tray-dialog": ("vault_tray.py", "_win_password_dialog", "P", "the passphrase from the Win32 dialog"),
    "session-passphrase": ("portable_vault.py", "PortableVaultJsonStore", "P", "PORTABLE_VAULT_PASSPHRASE from the "
                           "environment (its __init__)"),
    "agent-client": ("vault_broker_client.py", "broker_request", "PS", "sends a request (a value, the unlock "
                     "passphrase, and the authentication token in every request) and receives the agent's answer "
                     "(values, records, access tokens)"),
    "agent-pipe": ("vault_agent.py", "VaultAgent._serve_connection", "PS", "receives a request from the pipe (handle "
                   "compares its token) and sends the reply"),
    "agent-auth-make": ("vault_agent.py", "VaultAgent", "P", "the agent's authentication token and pipe key, made "
                        "fresh at each start (its __init__); serve_forever gives the key to the Listener"),
    "agent-state-write": ("vault_agent_runtime.py", "write_state", "S", "the token and key in the clear, written only "
                          "into the published file proved private in place (Windows; Linux on the ext family and "
                          "tmpfs; every other system refused), through a kept handle that empties it on any failure "
                          "after the first byte, inside a folder proved private the same way; the agent does not "
                          "start, or stops, when that cannot be proved"),
    "agent-state-read": ("vault_agent_runtime.py", "read_state", "P", "the token and key first in the client process"),
    "agent-connect": ("vault_broker_client.py", "_connect", "PS", "spends the key in the pipe's handshake and returns "
                      "the token to broker_request"),
    "keygen": ("secret_store/keys.py", "generate_key_pairs", "P", "new private keys"),
    "words": ("secret_store/recovery.py", "generate_mnemonic", "P", "new recovery words"),
    "recovery-keys": ("secret_store/recovery.py", "derive_recovery_keys", "P", "the recovery keys from typed words"),
    "relay-key": ("token_relay_backend.py", "new_key_text", "P", "a new relay key"),
    "seal": ("secret_store/envelope.py", "seal", "S", "encryption into a store object, a journal, pending-write or "
             "hand-over record"),
    "hpke-seal": ("secret_store/hpke.py", "seal", "S", "a data key wrapped to a reader; the sealed challenge"),
    "package": ("secret_store/recovery_package.py", "build", "S", "the recovery package"),
    "keychain-write": ("secret_store/keys.py", "store_private_keys", "S", "the keychain"),
    "vault-write": ("portable_vault.py", "PortableVault._write_unlocked", "S", "the old vault file"),
    "relay-encrypt": ("token_relay_backend.py", "encrypt_token", "S", "the relay record"),
    "vaultctl-main": ("vaultctl.py", "main", "S", "the terminal (access-token prints the token) and a child's "
                      "environment (run)"),
    "relay-main": ("token_relay.py", "main", "S", "the terminal (key-export prints the relay key, to a terminal only)"),
    "credentials-main": ("vault_credentials.py", "main", "S", "a child's environment (run, session)"),
    "words-window": ("secret_window.py", "show_recovery_words", "S", "the screen: the recovery words, once"),
    "relay-keychain-read": ("team_relay/keys.py", "load", "P", "this computer's relay signing key from the keychain"),
    "relay-keychain-write": ("team_relay/keys.py", "create_relay_key", "PS", "a new relay signing key, made and stored in the "
                             "keychain"),
    "relay-seal": ("team_relay/envelope.py", "seal", "S", "a credential's fields sealed to the relay's public key"),
    "relay-open": ("team_relay/envelope.py", "open_", "P", "a credential's fields opened with the relay's private key: "
                   "only the relay calls it; the brain's copy keeps the file identical to the relay's"),
    "relay-key-make": ("team_relay/keygen.py", "relay_keygen", "PS", "the relay's new private key, sealed into its "
                       "recovery file and handed to set_railway_variable"),
    "relay-railway": ("team_relay/keygen.py", "set_railway_variable", "S", "the relay's private key sent to Railway's "
                      "API as the service variable RELAY_PRIVATE_KEY"),
    "relay-recovery-open": ("team_relay/keygen.py", "open_recovery", "P", "the relay's private key from its recovery "
                            "file (relay-restore, not built yet)"),
    "revoke-probe": ("team_relay/revoke.py", "http_status", "S", "an old access token sent to Google's token "
                     "information endpoint, to show it dead"),
    "page-window": ("admin_page/windows.py", "TkBackend._ask", "P", "values typed into the admin page's masked "
                    "window, handed to the waiting job's command only"),
}
# Attribute names that reach a primitive or sink through another receiver (self._load_unlocked,
# store._broker_request): each is unique in the skill and stands for one endpoint.
METHOD_NAMES: dict[str, tuple[str, str]] = {
    "_load_unlocked": ("portable_vault.py", "PortableVault._load_unlocked"),
    "_write_unlocked": ("portable_vault.py", "PortableVault._write_unlocked"),
    "_serve_connection": ("vault_agent.py", "VaultAgent._serve_connection"),
    "_broker_request": ("vault_broker_client.py", "broker_request"),
}
# The library symbols beneath the primitives and sinks (attribute names), and the functions allowed
# to use each. A use anywhere else, including through getattr with a literal, fails.
LIBRARY_SYMBOLS: dict[str, frozenset[tuple[str, str]]] = {
    "decrypt": frozenset({("secret_store/envelope.py", "open_"), ("secret_store/hpke.py", "open_"),
                          ("secret_store/recovery_package.py", "_open"), ("portable_vault.py", "PortableVault._load_unlocked"),
                          ("token_relay_backend.py", "decrypt_token")}),
    "encrypt": frozenset({("secret_store/envelope.py", "seal"), ("secret_store/hpke.py", "seal"),
                          ("secret_store/recovery_package.py", "build"), ("portable_vault.py", "PortableVault._write_unlocked"),
                          ("token_relay_backend.py", "encrypt_token")}),
    "generate_key": frozenset({("secret_store/envelope.py", "seal"), ("secret_store/recovery_package.py", "build")}),
    "get_password": frozenset({("secret_store/keys.py", "load_private_keys"), ("secret_store/keys.py", "store_private_keys"),
                               ("team_relay/keys.py", "_read")}),
    "set_password": frozenset({("secret_store/keys.py", "store_private_keys"), ("team_relay/keys.py", "create_relay_key")}),
    "getpass": frozenset({("token_relay.py", "_hidden_input"), ("vault_credentials.py", "_passphrase"),
                          ("vault_credentials.py", "_secret_value"), ("vaultctl.py", "_hidden_passphrase")}),
    "scrypt": frozenset({("portable_vault.py", "_derive_key"), ("portable_vault.py", "PortableVault._write_unlocked")}),
    "derive": frozenset({("secret_store/recovery.py", "_hkdf")}),
    "from_private_bytes": frozenset({("secret_store/keys.py", "load_private_keys"),
                                     ("secret_store/recovery.py", "derive_recovery_keys"),
                                     ("secret_store/hpke.py", "derive_key_pair"),  # RFC test vectors; no caller
                                     ("team_relay/keygen.py", "open_recovery"), ("team_relay/keys.py", "load")}),
    "private_bytes": frozenset({("secret_store/keys.py", "raw_private")}),
    "generate": frozenset({("secret_store/keys.py", "generate_key_pairs"), ("secret_store/hpke.py", "load_public_key"),
                           ("secret_store/hpke.py", "encap"),  # these two: ephemeral keys
                           ("team_relay/keygen.py", "relay_keygen"), ("team_relay/keys.py", "create_relay_key")}),
    "exchange": frozenset({("secret_store/hpke.py", "_dh")}),
    "Entry": frozenset({("secret_window.py", "_dialog"), ("admin_page/windows.py", "TkBackend._ask")}),
    "GetWindowTextW": frozenset({("vault_tray.py", "_win_password_dialog.wndproc")}),
    "recv": frozenset({("vault_agent.py", "VaultAgent._serve_connection"), ("vault_broker_client.py", "broker_request")}),
    "send": frozenset({("vault_agent.py", "VaultAgent._serve_connection"), ("vault_broker_client.py", "broker_request")}),
    "token_bytes": frozenset({("vault_agent.py", "VaultAgent.__init__")}),  # the pipe key (token_hex also names ids)
}
# The reviewed direct callers of each endpoint: every function that calls it or names it (passes,
# stores, aliases). endpoint id -> {(module, scope): why}.
DIRECT_CALLERS: dict[str, dict[tuple[str, str], str]] = {
    "open": {("secret_store/accept.py", "_content"): "opens every object this computer reads when a commit is judged",
             ("secret_store/journal.py", "Journal.read"): "a journal record, this computer's key only",
             ("secret_store/pending.py", "PendingWrites.read"): "a pending-write record, this computer's key only",
             ("secret_store/replace_ops.py", "_open"): "a hand-over file", ("secret_store/replace_ops.py", "discard_retired"):
             "the entry name of each journal record, to find a retired grant's",
             ("secret_store/store.py", "SecretStore._open_object"): "the store's one reader of an object",
             ("secret_store/share.py", "accept"): "a login shared with this person, opened with this computer's key",
             ("team_relay/keygen.py", "open_recovery"): "the relay key's recovery file, with the recovery key",
             ("secret_store/handover_record.py", "HandoverRecord._open"): "a sign-in handover record (Stage 3, H1), "
             "this computer's key only"},
    "hpke-open": {("secret_store/enrol.py", "prove"): "the challenge sealed to this computer",
                  ("team_relay/envelope.py", "open_"): "a relay envelope (the relay's own use of the copied file)",
                  ("secret_store/envelope.py", "open_"): "the object's data key",
                  ("secret_store/recovery_package.py", "_open"): "the package's data key"},
    "package-open": {("secret_store/recovery_package.py", "restore"): "restore from a package"},
    "vault-load": {("portable_vault.py", f"PortableVault.{m}"): "the vault's own read-modify-write" for m in
                   ("load", "change_passphrase", "set_fields", "delete_entry", "delete_field")},
    "relay-decrypt": {("token_relay_store.py", "RelayedStore._verified"): "the remote record after its checks"},
    "keychain-read": {("secret_store/store.py", "SecretStore._identity"): "this computer's keys, once per store"},
    "token-endpoint": {("team_relay/revoke.py", "google_revoke"): "the old refresh token, once, to Google's "
                       "revocation endpoint before the relay serves its new grant (design 10.1)"},
    "window": {("secret_window.py", "ask_new_passphrase"): "a new passphrase twice",
               ("secret_window.py", "ask_secrets"): "secret fields, and the passphrase when the agent is locked"},
    "prompt-passphrase": {("vault_credentials.py", "_new_passphrase"): "a new passphrase twice",
                          ("vault_credentials.py", "main"): "every command that opens the vault itself"},
    "prompt-value": {("vault_credentials.py", "main"): "put and put-entry"},
    "vaultctl-prompt": {("vaultctl.py", "main"): "unlock and secret-put"},
    "relay-prompt": {("token_relay.py", "main"): "key-import"},
    "tray-dialog": {("vault_tray.py", "_prompt_passphrase.ui"): "on its own thread, with a time limit"},
    "session-passphrase": {("token_relay.py", "_seed"): "the local token to seed", ("token_relay.py", "_status"):
                           "the local version only"},
    "agent-client": {
        ("migrate_to_store.py", "main"): "passed to migrate and rollback", ("portable_vault.py", "BrokerOAuthStore.__init__"):
        "ping and status; the function is kept", ("portable_vault.py", "BrokerOAuthStore.clear"): "clear_signin",
        ("portable_vault.py", "BrokerOAuthStore.load"): "get_json", ("portable_vault.py", "BrokerOAuthStore.save"): "set_json",
        ("portable_vault.py", "BrokerOAuthStore.store_mode"): "status", ("portable_vault.py", "BrokerOAuthStore.sync_store"):
        "sync_store", ("token_relay.py", "_store_key"): "set_text of the relay key", ("token_relay.py", "read_relay_key"):
        "get_fields of the relay key", ("vault_broker_client.py", "_wait_for_refresher"): "poll_refresh",
        ("vault_broker_client.py", "broker_status"): "status", ("vault_broker_client.py", "store_refresh"): "begin_refresh",
        ("vault_broker_client.py", "store_refresh.end"): "abort_refresh or release_refresh",
        ("vault_credentials.py", "_put_entry_window"): "set_text and set_json", ("vault_credentials.py", "_try_broker_fields"):
        "status and get_fields", ("vault_credentials.py", "main"): "set_text (put)", ("vaultctl.py", "_mapped_environment"):
        "get_fields", ("vaultctl.py", "main"): "unlock, lock, get_access_token, set_text",
        # the whole entry (design credential-xero-relay-per-person.md, 4), mixed into BrokerOAuthStore
        ("vault_entry.py", "BrokerEntryOps.entry_fields"): "entry_fields: names only",
        ("vault_entry.py", "BrokerEntryOps.delete_entry"): "delete_entry: the whole entry, or a member's request",
        ("vault_entry.py", "BrokerEntryOps.client_id"): "get_fields of client_id alone"},
    "agent-pipe": {("vault_agent.py", "VaultAgent._accept_loop"): "one thread per admitted connection"},
    "agent-auth-make": {("vault_agent.py", "build_agent"): "the one way serve and the tray build the agent",
                        ("vault_tray.py", "VaultTrayApp._start_broker"): "reads LOCK_WAIT_SECONDS only"},
    "agent-state-write": {("vault_agent.py", "VaultAgent._serve_with_listener"): "once the listener is up",
                          ("vault_agent.py", "VaultAgent._keep_state"): "again when the file went missing"},
    "agent-state-read": {("vault_broker_client.py", "_connect"): "the client's one read",
                         ("vault_agent.py", "VaultAgent._keep_state"): "compares the file with its own payload",
                         ("setup_store.py", "Setup.stop_agent"): "the pid only, to stop the agent without a tray",
                         ("vault_agent_runtime.py", "clear_state"): "the pid only, to remove its own file",
                         ("vault_tray.py", "VaultTrayApp._start_broker"): "the pid only, to see its agent started"},
    "agent-connect": {("vault_broker_client.py", "broker_request"): "every request"},
    "keygen": {("secret_store/enrol.py", "request"): "a new computer", ("secret_store/store.py", "SecretStore.init_personal"):
               "the first computer", ("secret_store/team.py", "TeamStore.init_team"): "the first administrator"},
    "words": {("secret_store/store.py", "SecretStore.init_personal"): "shown once in the window",
              ("secret_store/team.py", "TeamStore.init_team"): "shown once in the window"},
    "recovery-keys": {("secret_store/store.py", "SecretStore.init_personal"): "to endorse the trust root",
                      ("secret_store/store.py", "SecretStore.restore_from_package"): "to open the package",
                      ("secret_store/team.py", "TeamStore.init_team"): "to endorse the trust root"},
    "relay-key": {("token_relay.py", "main"): "key-new"},
    "seal": {("secret_store/journal.py", "Journal.write"): "a journal record", ("secret_store/oauth_ops.py", "seal_revision"):
             "a sign-in, grant or static revision with an operation id", ("secret_store/pending.py", "PendingWrites.write"):
             "a pending-write record", ("secret_store/replace_ops.py", "_write"): "a hand-over file",
             ("secret_store/store_ops.py", "seal_object"): "a store object",
             ("secret_store/share.py", "share.build"): "a shared login, to the other member's computers",
             ("team_relay/keygen.py", "seal_recovery"): "the relay key, to the personal recovery key",
             ("secret_store/handover_record.py", "HandoverRecord.write"): "a sign-in handover record (Stage 3, H1), "
             "to this computer's key only"},
    "hpke-seal": {("secret_store/enrol.py", "answer"): "the challenge", ("secret_store/envelope.py", "seal"): "the data key",
                  ("team_relay/envelope.py", "seal"): "a credential's fields, to the relay's key",
                  ("secret_store/recovery_package.py", "build"): "the package's data key"},
    "package": {("secret_store/store.py", "SecretStore.refresh_recovery_package"): "weekly, or after a policy change"},
    "keychain-write": {("secret_store/enrol.py", "request"): "a new computer", ("secret_store/store.py", "SecretStore.init_personal"):
                       "the first computer", ("secret_store/team.py", "TeamStore.init_team"): "the first administrator"},
    "vault-write": {("portable_vault.py", f"PortableVault.{m}"): "the vault's own writes" for m in
                    ("initialize", "save", "change_passphrase", "set_fields", "delete_entry", "delete_field")},
    "relay-encrypt": {("token_relay_backend.py", "build_record"): "every record written"},
    "vaultctl-main": {("vaultctl.py", "<module>"): "the command line"},
    "relay-main": {("token_relay.py", "<module>"): "the command line"},
    "credentials-main": {("vault_credentials.py", "<module>"): "the command line"},
    "words-window": {("secret_store/store.py", "_default_words_window"): "init and team-init"},
    "relay-keychain-read": {("team_relay/client.py", "for_this_computer"): "the transport's signing key",
                            ("team_relay/join.py", "join_relay"): "this computer's public key, to see it admitted",
                            ("team_relay/join.py", "leave_enrolment"): "this computer's key, for its enrolment",
                            ("team_relay/commands.py", "relay_admit"): "this computer's key, to admit it",
                            ("team_relay/commands.py", "relay_enrol"): "this computer's key, for its enrolment"},
    "relay-keychain-write": {("team_relay/commands.py", "relay_admit"): "made when this computer has none",
                             ("team_relay/join.py", "leave_enrolment"): "made at a team join when it has none",
                             ("team_relay/commands.py", "relay_enrol"): "made when this computer has none"},
    "relay-seal": {("team_relay/commands.py", "relay_put"): "typed fields, sealed before they leave this computer",
                   # Stage 3: relay_move is an alias of handover start and seals nothing itself
                   ("team_relay/commands.py", "_put_operation"): "typed fields of a rotating sign-in, put as an "
                   "operation with its cid and digest (H4)",
                   ("team_relay/handover.py", "_seal"): "the handover payload of the latest grant, under the "
                   "journal's lock, after the source is fenced (H3 step 2)",
                   ("team_relay/handover.py", "recover"): "the client material only, never the token, when the "
                   "relay holds no row (H3, R)",
                   ("secret_store/move.py", "_copy_relay"): "a static credential's values from its source vault, "
                   "sealed to the relay under the record's cid (V)"},
    "relay-open": {},  # the relay opens envelopes; nothing in the brain does
    "relay-key-make": {("team_relay/commands.py", "main"): "relay-keygen"},
    "relay-railway": {("team_relay/keygen.py", "relay_keygen"): "the new key, once"},
    "relay-recovery-open": {},  # relay-restore is not built yet
    "revoke-probe": {("team_relay/commands.py", "relay_revoke"): "passes it to google_probe for an uncertain revocation"},
    "page-window": {("admin_page/windows.py", "TkBackend.open"): "the one window of an ask request, on the main "
                                                                  "thread; the answer goes to the waiting job"},
}
# A string constant equal to an endpoint's name, where it is not that endpoint.
STRING_EXEMPT: dict[tuple[str, str, str], str] = {
    ("secret_store/repo.py", "<module>", "main"): "the branch name",
    ("skill_version.py", "identity", "main"): "the branch name, left out of the build identity",
    ("secret_store/store.py", "SecretStore._write", "build"): "a phase name of a typed write",
    ("secret_store/typed_write.py", "_isolated", "build"): "a phase name of a typed write",
    ("vault_agent.py", "build_agent", "VaultAgent"): "its return annotation",
}

# -- (d) every module in exactly one table ---------------------------------------------------------
CREDENTIAL: dict[str, str] = {  # module -> what passes through it in the clear
    "brain_secrets_relay.py": "the Stage 2 commands of brain_secrets.py (template, request, suspend, revoke, "
                              "migrate-templates), split out of it and listed with it: names, logins and ids "
                              "printed, a request id or \"migrate\" typed again; it drives the relay's signed "
                              "edits (the stricter class)",
    "brain_secrets.py": "typed values from the window (put) and the recovery words (restore); prints names only",
    "migrate_to_store.py": "every old-vault value read through the agent and copied into the store; the store's "
                           "static values sent back to the agent at rollback",
    "portable_vault.py": "the whole old vault (decrypt, encrypt); sign-in records through the agent (BrokerOAuthStore); "
                         "the session passphrase (PortableVaultJsonStore)",
    "secret_window.py": "typed secrets and passphrases; the recovery words shown",
    "vault_entry.py": "no value of its own: one entry's field names and its delete outcome, and the one field "
                      "client_id (not a secret), through the agent or the old vault; listed here because its delete "
                      "reaches the old vault's load and write and its requests the agent (the stricter class)",
    "setup_store.py": "no value of its own: it writes the store's configuration and starts the steps; listed here "
                      "because it drives init (the recovery words in their window), the migration and the team "
                      "enrolment (the stricter class)",
    "token_endpoint.py": "the refresh token or code sent; the token answer",
    "token_relay.py": "the relay key (read, stored, printed by key-export); the token seeded",
    "token_relay_backend.py": "the token record encrypted and decrypted",
    "token_relay_store.py": "the token held, synced, pushed and adopted",
    "vault_agent.py": "every request's value and every answer; the unlock passphrase held in memory",
    "vault_agent_pipe.py": "the pipe's security descriptor and its listener; the challenge answered over each connection (the key is not held here)",
    "vault_agent_singleton.py": "no value of its own: the one-agent lock file, which holds the process id",
    "vault_agent_runtime.py": "the agent's IPC key and token, written to and read from the state file (written only "
                              "into a file and a folder proved private to the user and the system account)",
    "vault_broker_client.py": "every request and answer; the IPC key read from the state file",
    "vault_credentials.py": "the passphrase and typed values; vault reads; a child's environment",
    "vault_tray.py": "the passphrase from the Win32 dialog to the agent",
    "vaultctl.py": "the passphrase and a typed value; the access token printed; a child's environment",
    "secret_store/accept.py": "the payload of every object this computer reads, opened to judge a commit",
    "secret_store/accept_rules.py": "an oauth payload and its baseline, compared field by field",
    "secret_store/broker_backend.py": "every value the agent serves or saves; the old vault's values for the migration",
    "secret_store/canonical.py": "the canonical bytes of every payload before encryption and after decryption",
    "secret_store/delete_ops.py": "no value: the tombstones it seals carry the empty payload {}; listed here because "
                                  "build_delete and build_signin_delete reach envelope.seal through _tombstone_commit and "
                                  "seal_object (the stricter class)",
    "secret_store/enrol.py": "new private keys; every object re-keyed at approval; the challenge",
    "secret_store/envelope.py": "the payload sealed and opened",
    "secret_store/handover.py": "the grant re-sealed to the new refresher; every object re-keyed",
    "secret_store/invite.py": "no value of its own: it reads enrolment files (public keys and hashes) and waits; listed "
                              "here because invite_member and join_team reach enrol's answer, prove and approve (every "
                              "object re-keyed) and team.admit (the stricter class)",
    "secret_store/hpke.py": "data keys and the challenge: the cipher's seal and open",
    "secret_store/journal.py": "refresh records with the provider's answer",
    "secret_store/keys.py": "this computer's private keys, generated, stored and loaded",
    "secret_store/oauth_ops.py": "sign-in records, grants and static payloads read, merged, split and sealed",
    "secret_store/pending.py": "pending-write records with the typed values",
    "secret_store/recovery.py": "the recovery words and the keys derived from them",
    "secret_store/recovery_package.py": "the package: the data key, and the checkpoint and bundle it encrypts",
    "secret_store/replace_ops.py": "the kept shared settings of a replaced sign-in; journal records opened",
    "secret_store/repo.py": "no value of its own: git over sealed objects and the policy; listed here because pull "
                            "runs the store's verify callback inside its frames, which opens every object this "
                            "computer reads, so SecretRepo.pull is on every recorded chain to open (the stricter class)",
    "secret_store/static_fields.py": "every static payload: its values and kinds, read, copied and rewritten",
    "secret_store/store.py": "every payload read (get_record, get_typed, get_fields, static_payload) and written; the "
                             "recovery words at init and restore",
    "secret_store/store_ops.py": "payloads sealed (build_put, seal_object) and re-keyed (build_policy_change)",
    "secret_store/team.py": "the team recovery words and keys; every object re-keyed at a policy change",
    "secret_store/typed_write.py": "the typed plain and grant values of one write, and its record",
    "secret_store/share.py": "a shared login's values and kinds, read from the sharer's store, sealed to the other "
                             "member and opened by them",
    # Stage 2 (design credential-admin-stage-2.md)
    "secret_store/migrate_templates.py": "no value of its own: it converts the policy and relay.json from groups to "
                                         "templates; listed here because publish reaches build_policy_change and "
                                         "seal_object (person indexes written, objects re-keyed when readers change) "
                                         "and compare opens what the store reads (the stricter class)",
    "secret_store/request.py": "a member's register request: the typed static values sealed into the staged object "
                               "(seal_object); approval re-keys objects and writes person indexes through "
                               "build_policy_change; every other request names logins and ids only",
    "team_relay/assign.py": "no value: names, groups and states; listed here because its ticks sign policy and "
                            "relay.json changes with the store key object (the stricter class)",
    "team_relay/join.py": "this computer's relay key at a team join, made and stored; the enrolment it signs",
    "team_relay/page.py": "no value: the tick check and dispatch the admin page reuses; listed here because its "
                          "assigner signs every tick with the store key object (the stricter class)",
    # the credential admin page (design credential-admin-page.md)
    "admin_page/health.py": "a journal record opened for its state only (it carries the provider's answer)",
    "admin_page/inventory.py": "a static entry's record opened for its field names only; pending-write records "
                               "(typed values) read for id, entry and time only",
    "admin_page/inventory_relay.py": "no value of its own: the relay part of the inventory, split out of "
                                     "admin_page/inventory.py and listed with it: names, states, epochs and codes",
    "admin_page/jobs.py": "the masked window's answer handed from the window host to the waiting command",
    "admin_page/operations.py": "no value of its own: the commands behind the page's actions (/api/act), split out "
                                "of admin_page/server.py and listed with it: they run the commands and the ticks "
                                "signed with the store key (the stricter class)",
    "admin_page/moves.py": "no value of its own: the Move screen's steps (moves and the sign-in handover), split "
                           "out of admin_page/operations.py and listed with it: names, stages and codes",
    "admin_page/update.py": "no value of its own: the update offer and the Install update job, split out of "
                            "admin_page/operations.py and listed with it: versions, commits and file names",
    "admin_page/server.py": "no value of its own: names, states and codes on 127.0.0.1; listed here because it runs "
                            "the commands, the window host and the ticks signed with the store key (the stricter "
                            "class)",
    "admin_page/sources.py": "no value of its own: where the page's data comes from, split out of "
                             "admin_page/server.py and listed with it: it opens the stores and the relay client",
    "admin_page/activity.py": "no value of its own: the activity history and publication status (1.2.0): names, "
                              "logins, epochs, commits and times; listed here because it opens the team store, the "
                              "stricter class; it reads no team object and decrypts no index (names from relay.json)",
    "team_relay/history.py": "no value of its own: the versions of relay.json checked again and described by name; "
                             "listed with team_relay/document.py, whose git it uses",
    "admin_page/windows.py": "values typed into the masked window, handed to the waiting job only",
    "team_relay/client.py": "the relay signing key and the store key as objects that sign; requests and answers of "
                            "provider calls (business data, never a credential of the provider)",
    "team_relay/commands.py": "typed values from the window (relay-put), sealed before they leave; an old sign-in's "
                              "refresh and access token read for the revocation (relay-revoke); prints names only",
    "team_relay/document.py": "no value of its own: public keys, records and signatures; listed here because it signs "
                              "with the store key object (the stricter class)",
    "team_relay/envelope.py": "a credential's fields sealed to the relay's key, and opened by the relay",
    "team_relay/keygen.py": "the relay's private key: made, sealed into its recovery file and sent to Railway",
    "team_relay/keys.py": "this computer's relay signing key, made, stored and loaded",
    "team_relay/revoke.py": "an old refresh token sent once to the revocation endpoint; an old access token to the "
                            "probe",
    # Stage 3 (design credential-admin-stage-3.md, H and V)
    "secret_store/handover_record.py": "a handover record: the source's ids and revisions and the envelope sealed "
                                       "to the relay (its payload holds the refresh token), sealed to this "
                                       "computer's key and opened by it",
    "secret_store/move.py": "a static credential's values read from its source home and written to its "
                            "destination (a vault put, or sealed to the relay); a register request for a member, "
                            "and the removal of the move's own copy by a drop (a delete request for a member)",
    "secret_store/move_warning.py": "a moved copy's value opened to check that it serves before an ordinary "
                                    "delete of the other copy (skill 2.0.0); never returned or shown",
    "team_relay/handover.py": "the handover payload of a rotating sign-in (its refresh token) sealed to the relay; "
                              "an answered journal record published before the seal",
    "team_relay/payload.py": "the handover payload built from the sign-in's shared settings, grant and static "
                             "record: client secret and refresh token; checked by name, digested, never printed",
}
NO_CREDENTIAL: dict[str, str] = {  # module -> why none does
    "agent_update.py": "the mirror's offer (versions, a commit, file names) and start.py install, rollback and tray "
                       "through child_process.py, with arguments only; the agent state file looked at by its times "
                       "only; the agent's in-flight count and begun refreshes looked at, never read",
    "child_process.py": "starts git and gh without a console window; reads nothing that passes through",
    "migration_lock.py": "a lock file with a process id, a time and a command name",
    "migration_marker.py": "the migration marker beside the old vault: entry and field names",
    "secret_store/__init__.py": "re-exports the error class",
    "secret_store/checkpoint.py": "object ids, revisions and hashes, signed with the key object",
    "secret_store/errors.py": "the error classes",
    "secret_store/fileio.py": "locks, and bytes already sealed (the journal, pending and hand-over files)",
    "secret_store/policy.py": "public keys, assignments, groups and signatures",
    "secret_store/provider_profiles.py": "field names per provider",
    "secret_store/signing.py": "signatures over documents and sealed objects, with the key object",
    "skill_version.py": "the skill's version and a hash of its own files; git for the commit and branch",
    "team_github.py": "gh calls with a repository and a login name; gh keeps its own sign-in",
    "team_relay/__init__.py": "the package's description",
    "admin_page/__init__.py": "the package's description",
    "admin_page/codes.py": "registered codes and event patterns",
    "admin_page/forms.py": "the argv of today's commands: names, ids and flags; no field for a value",
    "admin_page/gitconfig.py": "the admitted Git and SSH configuration: tool paths, a name and an e-mail address",
    "admin_page/launch.py": "proves paths and admits the tools before any key is loaded; loads none",
    "admin_page/proof.py": "owners and access lists of paths",
    # Stage 2 (design credential-admin-stage-2.md)
    "admin_page/preview.py": "the approval preview: names, logins, template ids and account addresses from the "
                             "verified snapshot; it never opens an object",
    "secret_store/request_check.py": "the vocabulary of an assignment request and the checks of its shape, "
                                     "split out of secret_store/request.py: actions, homes, field names, "
                                     "hashes, logins and account addresses; it opens no object",
    "secret_store/history.py": "the versions of policy.json read through SecretRepo.commits and read_at, checked "
                               "again and described by name: logins, computers, template names and ids; no object",
    "secret_store/access.py": "readers, callers, managers and account requirements computed from policy and "
                              "relay.json documents: logins and ids only",
}
# What a no-credential module may import from a credential module: (importer, imported) -> names.
# A whole-module import ("from . import canonical") is allowed only with the attributes it uses.
EXEMPT_IMPORTS: dict[tuple[str, str], tuple[tuple[str, ...], str]] = {
    ("migration_lock.py", "portable_vault.py"): (("CredentialError",), "the error class"),
    ("migration_marker.py", "portable_vault.py"): (("CredentialError",), "the error class, imported when one is raised"),
    ("migration_lock.py", "vault_agent_runtime.py"): (("_pid_is_running",), "a process-id check; reads no state file"),
    ("secret_store/checkpoint.py", "secret_store/canonical.py"): (("dumps", "loads"), "the signed checkpoint document"),
    ("secret_store/checkpoint.py", "secret_store/keys.py"): (("key_id",), "the hash of a public key"),
    ("secret_store/policy.py", "secret_store/canonical.py"): (("dumps",), "hashes and endorsement bytes of documents"),
    ("secret_store/policy.py", "secret_store/hpke.py"): (("load_public_key",), "validates a public key"),
    ("secret_store/policy.py", "secret_store/keys.py"): (("key_id", "raw_public"), "public keys"),
    ("secret_store/signing.py", "secret_store/canonical.py"): (("dumps",), "the bytes signed or verified"),
    ("admin_page/launch.py", "admin_page/server.py"): (("main",), "the page, started only after the proof"),
    # Stage 2: the preview runs approval's own checks and change function over the verified snapshot,
    # which hold hashes, ids and access fields; none opens an object
    ("admin_page/preview.py", "secret_store/request.py"): (("changed_access", "check_request", "credential_indexes",
                                                            "stale"), "the request's checks and access change"),
    ("admin_page/preview.py", "secret_store/store_ops.py"): (("new_assignment",), "the access fields of a new "
                                                             "static credential, for its readers"),
}

# -- (c) public operations: credential_inventory_operations.py ------------------------------------
from credential_inventory_operations import (  # noqa: E402,F401
    _PULL,
    _STORE_READ,
    _STORE_WRITE,
    _POLICY_WRITE,
    _NONE,
    _AGENT,
    OPERATIONS,
    EXTRA_OPERATIONS,
)
# -- Stage 4 rows (design credential-admin-stage-4.md), kept in credential_inventory_operations.py ----------
import credential_inventory_operations as _stage4  # noqa: E402

EXTERNAL_MODULES = EXTERNAL_MODULES | _stage4.STAGE4_EXTERNAL_MODULES
EXTERNAL_SYMBOLS.update(_stage4.STAGE4_EXTERNAL_SYMBOLS)
for _key, _more in _stage4.STAGE4_MORE_SYMBOLS.items():
    EXTERNAL_SYMBOLS[_key] = tuple(sorted(set(EXTERNAL_SYMBOLS[_key]) | set(_more)))
NO_CREDENTIAL_EXTERNAL.update(_stage4.STAGE4_NO_CREDENTIAL_EXTERNAL)
for _form, _rows in _stage4.STAGE4_FORMS.items():
    FORMS[_form] = FORMS[_form] | _rows
for _form, _module, _scope in _stage4.STAGE4_FORMS_GONE:
    FORMS[_form] = FORMS[_form] - {(_module, _scope)}
for _symbol, _rows in _stage4.STAGE4_LIBRARY_SYMBOLS.items():
    LIBRARY_SYMBOLS[_symbol] = LIBRARY_SYMBOLS[_symbol] | _rows
for _endpoint, _callers in _stage4.STAGE4_DIRECT_CALLERS.items():
    DIRECT_CALLERS[_endpoint].update(_callers)
CREDENTIAL.update(_stage4.STAGE4_CREDENTIAL)
NO_CREDENTIAL.update(_stage4.STAGE4_NO_CREDENTIAL)
EXEMPT_IMPORTS.update(_stage4.STAGE4_EXEMPT_IMPORTS)

# -- Stage 1 of the one-command join (plan credential-one-command-join-stage1-plan.md) ----------------------------
# The console check moved out of vault_credentials.py into console_check.py with its ctypes and msvcrt symbols (above).
EXTERNAL_MODULES = EXTERNAL_MODULES | {"winreg"}  # brain_vault_check.py: the user's Path in HKCU\Environment
EXTERNAL_SYMBOLS.update({
    ("subprocess", "brain_vault.py"): ("run",),  # the installed start.py run in this console: an argument list
    ("shutil", "brain_vault_check.py"): ("which",),  # the connectors' Python on the PATH, resolved by the child
    ("tempfile", "brain_vault_check.py"): ("TemporaryDirectory",),  # the lock restricted to the missing names
})
NO_CREDENTIAL_EXTERNAL.update({
    ("ctypes", "console_check.py"): "GetConsoleMode on the standard input handle: whether it is a console; no data read",
    ("msvcrt", "console_check.py"): "get_osfhandle of standard input, for GetConsoleMode; nothing read from it",
})
FORMS["terminal"] = FORMS["terminal"] | {
    ("brain_vault.py", "main"), ("brain_vault.py", "_forward"),  # usage, refusals and the version: no value
    ("brain_vault_check.py", "main"),  # item names, paths, versions, logins and yes or no: never a value
}
FORMS["file-write"] = FORMS["file-write"] | {
    ("install/launcher.py", "write"),  # brain-vault.cmd: two absolute paths, through .partial and os.replace
    ("brain_vault_check.py", "_install"),  # a temporary copy of the lock's lines for the missing names: hashes
}
DIRECT_CALLERS["relay-keychain-read"][("brain_vault_check.py", "_relay_public")] = (
    "this computer's relay key, only to compute its public text and compare it with relay.json; the private key "
    "never leaves the function and only the public text is returned (the keychain holds no public key alone)")
CREDENTIAL.update({
    "brain_vault.py": "no value of its own: the brain-vault command; it forwards from a checkout to the installed "
                      "start.py and inside the installed copy dispatches to brain_vault_check.py, start.py's cli "
                      "commands and the later verbs, which open keys in its process (the stricter class)",
    "brain_vault_check.py": "brain-vault check: the personal and team stores opened (keychain) to see this computer "
                            "in their policy; the relay key loaded only for its public text; prints names and yes "
                            "or no, never a value",
})
NO_CREDENTIAL.update({
    "console_check.py": "whether standard input is a console, and the refusal sentence",
    "install/launcher.py": "brain-vault.cmd naming the current interpreter and start.py by absolute path: paths only",
})
