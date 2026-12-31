"""Section (c) of the reviewed tables of CREDENTIAL-PATHS.md: the public operations; and, at the end, the
Stage 4 rows of sections (a), (b) and (d) (design credential-admin-stage-4.md: the installed copy), which
credential_inventory.py merges into its own tables. Split out of credential_inventory.py (SMART-RULE-0041,
the 800-line limit), which re-exports every name here; the same review rules apply: change a table only
after reading the code it describes."""
from __future__ import annotations

# -- (c) public operations ------------------------------------------------------------------------
# parser (a module with an argparse parser, or "agent" for the names VaultAgent.handle dispatches on)
# -> operation -> (uses: the endpoint ids the scenario must produce; may: ids other branches add, each
# explained in the note; the scenario of test_credential_paths_runtime.py, or None with the reason no
# test can run it; the note). A person's review of the code, corroborated by the recorder, never derived.
_PULL = ("open", "hpke-open")  # a pull with new commits opens every object this computer reads
_STORE_READ = ("keychain-read", "open", "hpke-open")
_STORE_WRITE = _STORE_READ + ("seal", "hpke-seal")
_POLICY_WRITE = _STORE_WRITE + ("package",)
_NONE: tuple[str, ...] = ()
# the agent client: it reads the state file (agent-state-read) and spends the key (agent-connect) before every
# request; the scenarios' stand-in answers in-process without a state file, so those two pairs are excused
# there (the scenario "agent-state" records them on their own); agent-pipe is the in-process agent's handler
_AGENT = ("agent-client", "agent-state-read", "agent-connect", "agent-pipe")
OPERATIONS: dict[str, dict[str, tuple[tuple[str, ...], tuple[str, ...], str | None, str]]] = {
    "brain_secrets.py": {
        "init": (("words", "recovery-keys", "keygen", "keychain-write", "package", "hpke-seal"), _NONE, "cli-init",
                 "the words window (words-window) needs a display: the callback is injected"),
        "status": (("keychain-read",), _PULL, "cli-status", "names, state and pending-write ids only; a hand-over "
                   "file or a pending-write record, when one exists, is opened to name it"),
        "list": (_STORE_READ, _NONE, "cli-list", "the index: entry names"),
        "put": (_POLICY_WRITE + ("window",), _NONE, "cli-put", "the window needs a display: the typed values are "
                "injected; the record, the object, the index and the package follow"),
        "get-check": (_STORE_READ, _NONE, "cli-get-check", "field names printed"),
        "delete": (_POLICY_WRITE, _NONE, "cli-delete", "tombstones and the index, of the whole entry or with --field of "
                   "exactly one sign-in's oauth and grant objects; the typed name is a confirmation"),
        "recovery-package": (("keychain-read", "package", "hpke-seal"), _PULL, "cli-recovery-package",
                             "a pull with new commits opens every object this computer reads"),
        "restore": (("recovery-keys", "package-open", "hpke-open", "open", "window"), _NONE, "cli-restore",
                    "the words window needs a display: the words are injected"),
        "replace-signin": (_POLICY_WRITE, _NONE, "cli-replace-signin", "the hand-over file, the tombstones and the index"),
        "enrol-request": (("keychain-read", "keygen", "keychain-write", "hpke-open", "package", "hpke-seal"), _NONE,
                          "cli-enrol", "--fingerprint makes keys, a signed request and the computer's first package; "
                          "--request opens the challenge"),
        "enrol-approve": (_POLICY_WRITE, _NONE, "cli-enrol", "the challenge sealed, then every object re-keyed"),
        "team-init": (("keychain-read", "words", "recovery-keys", "keygen", "keychain-write", "package", "hpke-seal"),
                      _NONE, "cli-team", "as init, for the team repository"),
        "add-computer": (_POLICY_WRITE, _NONE, None, "waits for the person's new computer (setup_store.py) through the "
                         "personal repository; its writes are enrol-approve's, run by the scenario cli-enrol, and "
                         "tests/test_secret_store_invite.py runs both ends on a personal store"),
        "invite": (_POLICY_WRITE, _NONE, None, "needs gh and a second computer answering through the team repository; "
                   "its writes are enrol-approve's (the challenge sealed, every object re-keyed) and team-admit's, run "
                   "by the scenarios cli-enrol and cli-team, and tests/test_secret_store_invite.py runs both ends"),
        "invitation": (_POLICY_WRITE + ("relay-keychain-read",), _NONE, None, "needs gh, the relay and a second computer; its "
                       "writes are enrol-approve's in one commit and one relay.json; tests/test_invitation.py runs both ends"),
        **{step: (_NONE, _NONE, None, "a step of invitation: see there") for step in ("new", "continue", "cancel")},
        "team-admit": (_POLICY_WRITE, _NONE, "cli-team", "objects whose readers change are re-keyed"),
        "team-remove": (_POLICY_WRITE, _NONE, "cli-team", "every object the removed computer could read is re-keyed"),
        "handover-release": (_STORE_WRITE, _NONE, "cli-handover", "the grant re-sealed to the new refresher"),
        "handover-accept": (_STORE_READ + ("package", "hpke-seal"), _NONE, "cli-handover", "the policy change and the "
                            "prepared revision, then the package; no object is re-keyed (the moved grant is the prepared "
                            "revision)"),
        "supersede": (_STORE_READ + ("package", "hpke-seal"), _NONE, "cli-supersede", "no object is re-keyed (a disabled "
                      "refresher changes no readers); needs a verified provider profile: none is, so the scenario patches "
                      "the refusal away, and a restore of that history is refused by the real profiles"),
        "grant-scan": (_STORE_READ, _NONE, "cli-grant-scan", "static payloads opened; names printed"),
        "unfinished": (_STORE_WRITE, ("package",), "cli-unfinished", "list and --discard read records; --apply writes "
                       "through the normal path, and a record that adds an entry changes the policy (package)"),
        # Stage 2 (credential-admin-stage-2.md, P, 2E): the migration, templates, requests, suspension and
        # revocation; scenario cli-stage2 runs each on a team without a relay (the relay side is a stand-in that
        # reports a version and holds no relay.json), so a relay-home request is never made there
        "migrate-templates": (_POLICY_WRITE, _NONE, "cli-stage2", "gate, compare and publish: compare opens what "
                              "it compares, publish writes policy epoch n+1 with the person indexes and retires the "
                              "group indexes; finish needs a relay clone"),
        "template": (_STORE_READ + ("package", "hpke-seal"), ("seal",), "cli-stage2", "list, create, rename, people, "
                     "retire: a policy change and the package; seal when the template is on a credential whose "
                     "readers change (objects re-keyed, person indexes rewritten), which the scenario's new "
                     "template is not"),
        "request": (_POLICY_WRITE, _NONE, "cli-stage2", "make (an administrator's own change applied at once, a "
                    "member's signed request file), list, show, approve (the policy, re-keyed objects and indexes in "
                    "one commit) and cleanup"),
        "suspend": (_POLICY_WRITE, _NONE, "cli-stage2", "a policy change: the suspended person's readers are "
                    "removed, objects re-keyed, person indexes rewritten; --clear restores them"),
        "revoke": (_POLICY_WRITE, _NONE, "cli-stage2", "every source of one person on one credential removed and "
                   "the person suspended there; objects re-keyed"),
        # the steps and choices of the Stage 2 commands, which the scanner reads as operation names: each runs
        # only as part of its command above, which records it
        **{step: (_NONE, _NONE, None, f"a step of {command}, recorded under {command}, whose scenario "
                  "cli-stage2 runs it") for step, command in (
            ("cleanup", "request"), ("compare", "migrate-templates"), ("create", "template"),
            ("finish", "migrate-templates"), ("gate", "migrate-templates"), ("make", "request"),
            ("people", "template"), ("publish", "migrate-templates"), ("rename", "template"),
            ("retire", "template"))},
        "register": (_NONE, _NONE, None, "a step of request: a member's static credential typed into the masked "
                     "window (a display) and staged as a sealed object; tests/test_stage2_requests_unit.py runs "
                     "it on real team stores with the values injected"),
        "relay": (_NONE, _NONE, None, "not an operation: the --home choice of request make, naming where the "
                  "credential lives"),
        "team": (_NONE, _NONE, None, "not an operation: the --home choice of request make, naming where the "
                 "credential lives"),
        # design team-credential-relay.md 8.6: a member's own login; tests/test_secret_store_share.py runs both with
        # two members' throwaway stores, which the scenarios' single-person world does not have
        "share": (_STORE_WRITE, ("package",), None, "needs a second member enrolled in a team store and both members' "
                  "personal stores; tests/test_secret_store_share.py runs it end to end with throwaway stores"),
        "share-accept": (_STORE_WRITE, ("package",), None, "needs a share file from a second member in a team store; "
                         "tests/test_secret_store_share.py runs it end to end with throwaway stores"),
        # Stage 3 (credential-admin-stage-3.md, H, V, K packet 3E): each talks to the deployed relay (relay 0.8.0
        # operation rows) or a second home, which no scenario has; tests/test_handover_states.py,
        # test_handover_crashes.py and test_move.py run their logic against stand-in relays and stores
        "handover": (_STORE_WRITE + ("relay-seal",), ("package",), None, "needs the deployed relay at 0.8.0 or "
                     "later: start, resume, recover; the sign-in read and its answered journal record published "
                     "(seal), the handover record sealed and opened, the payload sealed to the relay (relay-seal); "
                     "step 7's retire is a store write and may write the package; tests/test_handover_states.py and "
                     "test_handover_crashes.py run every step and crash boundary with a stand-in relay"),
        "move": (_POLICY_WRITE + ("relay-seal",), ("window",), None, "needs a second home (the team store, or the "
                 "deployed relay at 0.8.0 or later): start, resume and drop; values read from the source vault and "
                 "written to the destination or sealed to the relay, the source never retired (2.0.0); a drop "
                 "removes only this move's own copy; a move off the relay "
                 "types the values afresh in the masked window (a display); tests/test_move.py and "
                 "test_stage3_move_unit.py run it with stand-in homes"),
        **{step: (_NONE, _NONE, None, f"a step of handover and move, recorded under them: {why}")
           for step, why in (("resume", "continue an operation from its record"),
                             ("drop", "end a move before its switch, removing only its own copy"),
                             ("start", "a new operation"))},
        "personal": (_NONE, _NONE, None, "not an operation: a --to and --from choice of move, naming a home; "
                     "relay and team, the other two, are listed above"),
    },
    # the team credential relay's commands (team_relay/commands.py): every one talks to the deployed relay or
    # pushes brain-team-relay, which no scenario has; the stand-in tests are in tests/test_team_relay.py
    "team_relay/commands.py": {
        "relay-account": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay or a GitHub remote for "
                          "brain-team-relay; tests/test_team_relay_grants.py drives its logic; names the one account a "
                          "person may connect (design 16, D1), checked at the relay and pushed; no value"),
        "relay-admit": (("keychain-read", "relay-keychain-read") + _PULL, ("relay-keychain-write",), None,
                        "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; reads an enrolment or this computer's relay key, signs relay.json and pushes it"),
        "relay-connect": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; opens the browser at a one-time address; "
                          "the grant goes from Google to the relay and never to this computer"),
        "relay-delete": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; a signed administrator request, no value"),
        "relay-disable": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; a signed administrator request, no value"),
        "relay-enable": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; a signed administrator request, no value"),
        "relay-enrol": (("keychain-read", "relay-keychain-read") + _PULL, ("relay-keychain-write",), None,
                        "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; makes this computer's relay key when it has none and writes its signed enrolment"),
        "relay-init": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; the first relay.json: public keys only"),
        "relay-keygen": (("relay-key-make", "relay-railway", "keychain-read", "seal", "hpke-seal") + _PULL, _NONE, None,
                         "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; Railway's API takes the relay's private key; the recovery file is sealed to the "
                         "personal recovery key"),
        "relay-log": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; rows of the use log, never a value"),
        "relay-move": (("keychain-read", "open", "hpke-open", "seal", "hpke-seal", "relay-seal") + _PULL, ("package",),
                       None, "NETWORK; Stage 3: an alias of brain_secrets.py handover start (team_relay/handover.py): "
                       "the sign-in is fenced under the journal's lock, its payload sealed to the relay and put as "
                       "an operation, advanced only on the relay's record of the rotation; tests/test_team_relay.py "
                       "and test_handover_states.py run it with a stand-in relay"),
        "relay-put": (("keychain-read", "window", "relay-seal", "hpke-seal") + _PULL, _NONE, None,
                      "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; typed values sealed to the relay's key before they leave; a rotating sign-in's refresh token goes as an operation with its cid and digest (H4)"),
        "relay-record": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; a credential's record, checked at the relay "
                         "and pushed; no value"),
        "relay-revoke": (("keychain-read", "token-endpoint") + _PULL, ("revoke-probe",), None,
                         "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; the old refresh token sent once to Google's revocation endpoint; an uncertain "
                         "answer is probed with the old access token while it is unexpired"),
        "relay-revoke-grant": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay; a signed "
                               "administrator request: the relay sends the person's refresh token to the provider's "
                               "revocation endpoint; no value reaches this computer; tests/test_team_relay_grants.py"),
        "relay-signin": (("relay-keychain-read",) + _PULL, _NONE, None, "needs the deployed relay; a member's request "
                         "signed with the relay key; the browser opens a one-time address and the grant goes from the "
                         "provider to the relay, never to this computer; tests/test_team_relay_grants.py"),
        "relay-signout": (("relay-keychain-read",) + _PULL, _NONE, None, "needs the deployed relay; a member's request "
                          "signed with the relay key; the relay revokes the member's own grant; no value here; "
                          "tests/test_team_relay_grants.py"),
        "relay-serve": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; a signed administrator request, no value"),
        "relay-status": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay or a GitHub remote for brain-team-relay; tests/test_team_relay.py drives its logic with the relay replaced by a stand-in; names, states and flags, never a value"),
        "relay-page": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay and brain-team-relay; "
                       "serves names, groups and states on 127.0.0.1 and signs each tick; tests/test_team_relay_page.py "
                       "drives its logic and its access checks"),
        "relay-test": (("keychain-read",) + _PULL, _NONE, None, "needs the deployed relay; the relay tests a "
                       "credential it holds and no value leaves the relay; tests/test_team_relay.py drives the rest"),
    },
    # agent-pipe below the command lines: the scenarios' stand-in for the agent client answers through
    # the in-process agent's pipe handler, so the agent's own pairs are recorded under the command too
    "migrate_to_store.py": {
        "migrate": (_AGENT + ("vault-load", "vault-write") + _POLICY_WRITE, _NONE, "migrate",
                    "the old vault through the agent; every entry into the store; the scrub"),
        "rollback": (_AGENT + ("vault-load", "vault-write") + _STORE_READ, _NONE, "rollback",
                     "static values read from the store and restored through the agent"),
    },
    # Stage 4 (credential-admin-stage-4.md 5): the migration, run once per computer from the checkout
    "install/first.py": {
        "(the command)": (_NONE, _NONE, None, "needs this computer's real keychain, the real clones and their "
                          "remote: it proves the checkout, builds the installed copy (no credential) and moves the "
                          "clones, whose store open reads the keychain (migrate.open_store); the copy and every refusal "
                          "run in tests/test_install_4b_unit.py and test_install_migrate_unit.py with a stub opener"),
    },
    "setup_store.py": {
        "(the command)": (("words", "recovery-keys", "keygen", "keychain-write", "keychain-read", "package", "hpke-seal",
                         "hpke-open", "open", "seal", "vault-load", "vault-write") + _AGENT, _NONE, None,
                        "needs gh, a desktop for the tray and the words windows, and a live Vault Agent; its credential "
                        "steps are other operations' code: init (cli-init), migrate_to_store.py main (migrate) and the "
                        "enrolment request and proof (cli-enrol); tests/test_setup_store.py checks the order and the skips "
                        "with fakes"),
    },
    "skill_version.py": {
        "(the command)": (_NONE, _NONE, None, "no credential: the version, the commit and branch, or the ledger "
                          "recorded; tests/test_skill_version.py runs it"),
    },
    "vaultctl.py": {
        # the store-backed agent's own pairs come with each command; it loads its keys at its first one
        "status": (_AGENT + ("vaultctl-main", "keychain-read"), _PULL, "vaultctl", "status only; main is the sink "
                   "function; a hand-over file or pending-write record is opened to name it"),
        "unlock": (("vaultctl-prompt",) + _AGENT + ("vaultctl-main", "vault-load"), _NONE, "vaultctl",
                   "the passphrase, checked by the agent against the vault"),
        "lock": (_AGENT + ("vaultctl-main",), _NONE, "vaultctl", "no credential: the agent drops its held passphrase"),
        "access-token": (_AGENT + ("vaultctl-main", "open", "hpke-open"), ("keychain-read",), "vaultctl",
                         "the sign-in record opened; the access token printed, for piping"),
        "secret-put": (("vaultctl-prompt",) + _AGENT + ("vaultctl-main", "open", "hpke-open", "seal", "hpke-seal"),
                       ("keychain-read", "package"), "vaultctl", "a typed value to the agent: its record and object; the "
                       "package when the entry is new"),
        "run": (_AGENT + ("vaultctl-main", "open", "hpke-open"), ("keychain-read",), "vaultctl",
                "mapped fields read and put into the child's environment"),
    },
    "vault_credentials.py": {
        "init": (("prompt-passphrase", "vault-write", "credentials-main"), ("window",), "vault-credentials",
                 "--window asks in the masked window, which needs a display"),
        "check": (("prompt-passphrase", "vault-load", "credentials-main"), _NONE, "vault-credentials", ""),
        "list": (("prompt-passphrase", "vault-load", "credentials-main"), _NONE, "vault-credentials", "entry names printed"),
        "change-passphrase": (("prompt-passphrase", "vault-load", "vault-write", "credentials-main"), _NONE,
                              "vault-credentials", ""),
        "delete-entry": (("prompt-passphrase", "vault-load", "vault-write", "credentials-main"), _NONE, "vault-credentials",
                         "the typed name is a confirmation"),
        "delete-field": (("prompt-passphrase", "vault-load", "vault-write", "credentials-main"), _NONE, "vault-credentials",
                         "the typed name is a confirmation"),
        "put": (_AGENT + ("prompt-passphrase", "prompt-value", "vault-load", "vault-write", "credentials-main"),
                _NONE, "vault-credentials", "through the unlocked agent, else the vault"),
        "put-entry": (("prompt-passphrase", "prompt-value", "vault-load", "vault-write", "credentials-main"),
                      ("window",) + _AGENT, "vault-credentials", "--window asks in the masked window, which needs "
                      "a display, and with the agent unlocked writes through it"),
        "init-json": (("prompt-passphrase", "vault-load", "vault-write", "credentials-main"), _NONE, "vault-credentials", ""),
        "run": (_AGENT + ("prompt-passphrase", "vault-load", "credentials-main"), _NONE, "vault-credentials",
                "mapped fields into the child's environment"),
        "session": (("prompt-passphrase", "vault-load", "credentials-main"), _AGENT, "vault-credentials",
                    "mapped fields into the shell's environment; through the unlocked agent when it answers"),
    },
    "token_relay.py": {
        "status": (("session-passphrase", "vault-load", "relay-main"), _NONE, "token-relay", "versions and holders printed"),
        # the key commands go through the agent, which is vault-backed when the relay is in use (store off)
        "key-new": (("relay-key",) + _AGENT + ("vault-load", "vault-write", "relay-main"), _NONE, "token-relay",
                    "a new key, checked for an old one and stored through the agent"),
        "key-export": (_AGENT + ("vault-load", "relay-main"), _NONE, "token-relay", "the key read through the agent and "
                       "printed, to a terminal only"),
        "key-import": (("relay-prompt",) + _AGENT + ("vault-load", "vault-write", "relay-main"), _NONE, "token-relay",
                       "a typed key stored through the agent"),
        "seed": (("session-passphrase", "vault-load", "vault-write", "relay-encrypt", "relay-main"), _AGENT, "token-relay",
                 "the local token pushed as the shared record and saved with its version; through the agent when it is "
                 "unlocked, else the session passphrase"),
    },
    "vault_agent.py": {
        "serve": (("agent-auth-make", "agent-state-write", "agent-state-read", "agent-pipe"), _NONE, None,
                  "serve starts the real listener on this user's pipe with the key the agent made, writes the token and "
                  "key to the state file and reads it back to keep it there; its one caller of the pipe primitive, "
                  "_serve_connection, is run with a fake connection in every agent scenario, and the state file is "
                  "written and read in a temporary folder by the scenario agent-state"),
    },
    "vault_tray.py": {
        "(the tray)": (("tray-dialog", "agent-auth-make", "agent-state-write", "agent-state-read", "agent-pipe"), _NONE,
                       None, "pystray and the Win32 dialog need a desktop; the tray builds the same agent as serve (its "
                       "token and key) and runs serve_forever in its own process (_start_broker), which writes the token "
                       "and key to the state file and accepts connections; the tray reads the state file for its pid and "
                       "hands the typed passphrase to agent.unlock"),
    },
    "agent": {
        "status": (("agent-pipe", "keychain-read"), _PULL, "agent-store, agent-vault", "state only; with the store, a "
                   "hand-over file or a pending-write record, when one exists, is opened to name it"),
        "ping": (("agent-pipe",), _NONE, "agent-store", "no credential"),
        "lock": (("agent-pipe",), _NONE, "agent-store", "drops the held passphrase"),
        "unlock": (("agent-pipe", "vault-load"), _NONE, "agent-store, agent-vault", "the passphrase checked against the "
                   "vault, then held"),
        "get_fields": (("agent-pipe",) + _STORE_READ + ("vault-load",), _NONE, "agent-store, agent-vault",
                       "static fields; the vault when the store is off"),
        "get_json": (("agent-pipe",) + _STORE_READ + ("vault-load",), _NONE, "agent-store, agent-vault",
                     "a sign-in record by role; the vault when the store is off"),
        "set_json": (("agent-pipe",) + _POLICY_WRITE + ("vault-load", "vault-write"), _NONE, "agent-store, agent-vault",
                     "a typed JSON value with its record, or a refresh's save; the vault when the store is off"),
        "set_text": (("agent-pipe",) + _POLICY_WRITE + ("vault-load", "vault-write"), _NONE, "agent-store, agent-vault",
                     "a typed value with its record; the vault when the store is off"),
        "get_access_token": (("agent-pipe",) + _STORE_READ + ("vault-load",), _NONE, "agent-store, agent-vault",
                             "the access token only; the vault when the store is off"),
        "begin_refresh": (("agent-pipe",) + _STORE_WRITE, _NONE, "agent-store", "the record read; the calling record sealed"),
        "abort_refresh": (("agent-pipe", "open", "hpke-open"), _NONE, "agent-store", "the calling record read and removed"),
        "release_refresh": (("agent-pipe",), _NONE, "agent-store", "the lock released; nothing read"),
        "poll_refresh": (("agent-pipe",) + _STORE_READ, ("package", "hpke-seal"), "agent-store", "the published record "
                         "after a pull; a computer's first open builds its recovery package"),
        "clear_signin": (("agent-pipe",) + _STORE_WRITE, _NONE, "agent-store", "a revision without the tokens"),
        # the whole entry (design credential-xero-relay-per-person.md, 4): names only, and one whole-entry delete
        "entry_fields": (("agent-pipe",) + _STORE_READ + ("vault-load",), _NONE, "agent-store, agent-vault",
                         "one entry's field names, never a value; the vault when the store is off"),
        "delete_entry": (("agent-pipe",) + _POLICY_WRITE + ("vault-load", "vault-write"), _NONE, "agent-store, agent-vault",
                         "the whole entry in one write, or a member's delete request; the vault when the store is off"),
        "sync_store": (("agent-pipe", "keychain-read"), _PULL, "agent-store", "a pull; new commits open every object "
                       "this computer reads"),
        "shutdown": (("agent-pipe",), _NONE, "agent-store", "refused as unsupported, then the connection closes"),
        "vault_list_entries": (("agent-pipe", "vault-load"), _NONE, "agent-vault", "names and kinds"),
        "vault_get_fields": (("agent-pipe", "vault-load"), _NONE, "agent-vault", "values for the migration"),
        "vault_get_json": (("agent-pipe", "vault-load"), _NONE, "agent-vault", "a sign-in for the migration"),
        "vault_verify_copy": (("agent-pipe", "vault-load"), _NONE, "agent-vault", "the backup copy's entry names"),
        "vault_scrub_signin": (("agent-pipe", "vault-load", "vault-write"), _NONE, "agent-vault", "the tokens removed"),
        "vault_restore_static": (("agent-pipe", "vault-load", "vault-write"), _NONE, "agent-vault", "static values restored "
                                 "under names the marker does not hold; the whole request checked before one write"),
        "vault_restore_marked_static": (("agent-pipe", "vault-load", "vault-write"), _NONE, "agent-vault", "static values "
                                        "restored under names the marker holds, the marker left as it is; the whole "
                                        "request checked before one write (the rollback's late fields)"),
        "vault_clear_migration_marker": (("agent-pipe",), _NONE, "agent-vault", "the marker file only"),
    },
}
# Operations the scenarios reach only through another operation's code: the connector's refresh path.
EXTRA_OPERATIONS: dict[str, tuple[tuple[str, ...], tuple[str, ...], str | None, str]] = {
    "refresh path": (("token-endpoint", "session-passphrase") + _AGENT + _STORE_WRITE, _NONE, "refresh-path",
                     "a connector's PortableVaultJsonStore (the session passphrase read, unused with the agent), its "
                     "token call under the store's refresh: token_endpoint.post_token, the agent's begin_refresh and "
                     "the publication"),
    "the agent's state file": (("agent-auth-make", "agent-state-write", "agent-state-read"), _NONE, "agent-state",
                               "an agent made in-process, its token and key written to and read from a state file in a "
                               "temporary folder, then removed; agent-connect needs the real pipe and is never run"),
}


# -- Stage 4 (design credential-admin-stage-4.md): rows of sections (a), (b) and (d) ---------------------
# merged by credential_inventory.py into the table of the same name; reviewed against the 1.1.0 code
_SH, _SP = "shutil", "subprocess"
STAGE4_EXTERNAL_MODULES = frozenset({
    "_winapi",  # vault_agent_pipe.py: the pipe listener (4F), CreateNamedPipe with an explicit descriptor
    "io",  # install/source.py: BytesIO over git archive's output
    "runpy",  # install/start.py run_entry: an allowed command module run as __main__ from the version's folder
    "tarfile",  # install/source.py _extract: git archive's tar, every member checked, no link written
})
STAGE4_EXTERNAL_SYMBOLS: dict[tuple[str, str], tuple[str, ...]] = {
    ("ctypes", "vault_agent_pipe.py"): (
        "POINTER", "Structure", "WinDLL", "addressof", "byref", "c_int", "c_void_p", "get_last_error", "sizeof",
        "wintypes", "wintypes.BOOL", "wintypes.CloseHandle", "wintypes.ConnectNamedPipe", "wintypes.CreateNamedPipe",
        "wintypes.DWORD", "wintypes.ERROR_NO_DATA", "wintypes.FILE_FLAG_FIRST_PIPE_INSTANCE",
        "wintypes.FILE_FLAG_OVERLAPPED", "wintypes.HANDLE", "wintypes.INFINITE", "wintypes.NMPWAIT_WAIT_FOREVER",
        "wintypes.PIPE_ACCESS_DUPLEX", "wintypes.PIPE_READMODE_MESSAGE", "wintypes.PIPE_TYPE_MESSAGE",
        "wintypes.PIPE_UNLIMITED_INSTANCES", "wintypes.PIPE_WAIT", "wintypes.WORD", "wintypes.WaitForMultipleObjects"),
    ("ctypes", "install/acl.py"): ("POINTER", "WinDLL", "byref", "c_int", "c_void_p", "get_last_error", "wintypes",
                                   "wintypes.BOOL", "wintypes.DWORD", "wintypes.LPCWSTR", "wintypes.LPWSTR"),
    ("multiprocessing.connection", "vault_agent_pipe.py"): ("PipeConnection",),
    (_SH, "install/deps.py"): ("copytree", "ignore_patterns", "rmtree"),
    (_SH, "install/migrate.py"): ("copyfile", "rmtree"),
    (_SH, "install/mirror.py"): ("which",),
    (_SH, "install/prune.py"): ("rmtree",),
    (_SH, "install/pycopy.py"): ("copytree", "rmtree"),
    (_SH, "install/source.py"): ("rmtree",),
    # fix rounds 1 to 9: the build moved from start.py to rollback.py
    (_SH, "install/rollback.py"): ("rmtree",),
    # install.lock with the standard library, before anything but the boot modules is verified (round 1)
    ("fcntl", "install/start.py"): ("LOCK_EX", "LOCK_NB", "LOCK_UN", "flock"),
    ("fcntl", "install/switch.py"): ("LOCK_EX", "LOCK_NB", "LOCK_UN", "flock"),
    ("msvcrt", "install/start.py"): ("LK_NBLCK", "LK_UNLCK", "locking"),
    ("msvcrt", "install/switch.py"): ("LK_NBLCK", "LK_UNLCK", "locking"),
    (_SH, "install/switch.py"): ("copy2", "copyfile", "rmtree"),
    (_SP, "admin_page/launch.py"): ("DEVNULL", "run"),
    (_SP, "install/deps.py"): ("DEVNULL", "run"),
    (_SP, "install/manifest.py"): ("DEVNULL", "run"),
    (_SP, "install/pycopy.py"): ("DEVNULL", "run"),
    (_SP, "install/switch.py"): ("DEVNULL", "run"),
    ("tempfile", "install/deps.py"): ("TemporaryDirectory",),
    ("tkinter", "install_confirm.py"): ("Button", "Entry", "Frame", "Label", "StringVar", "Tk"),
}
# rows of an existing (module, skill module) pair: symbols added to the reviewed ones
STAGE4_MORE_SYMBOLS: dict[tuple[str, str], tuple[str, ...]] = {
    # 4F: the challenge answered in the connection's worker with a time limit (M1)
    ("multiprocessing.connection", "vault_agent.py"): ("answer_challenge", "deliver_challenge"),
    # 4F: the scanner reads the local name w, bound to _winapi in PipeListener, as the module-level alias of
    # ctypes.wintypes; these are _winapi's pipe calls and constants, and addressof the descriptor's buffer
}
STAGE4_NO_CREDENTIAL_EXTERNAL: dict[tuple[str, str], str] = {
    ("ctypes", "install/acl.py"): "SetNamedSecurityInfoW and the access list it builds: owner, SYSTEM and "
                                  "Administrators on the installed root; SIDs, no file content",
    ("ctypes", "vault_tray_message.py"): "MessageBoxW on a thread of its own: the tray's information, error and "
                                         "question boxes; text the caller made, never a credential",
    (_SH, "install/deps.py"): "copies the previous version's site-packages when the lock is unchanged",
    (_SH, "install/mirror.py"): "which: git in the admitted environment's PATH",
    (_SH, "install/prune.py"): "removes a version or Python folder no kept copy names",
    (_SH, "install/pycopy.py"): "copies the Python installation into the root",
    (_SH, "install/source.py"): "removes a partial export that failed its check",
    (_SH, "install/switch.py"): "copies start.py and the root's files into the switch backup",
    ("fcntl", "install/switch.py"): "install.lock with the standard library before anything but the boot modules "
                                    "is verified",
    ("msvcrt", "install/switch.py"): "install.lock with the standard library before anything but the boot modules "
                                     "is verified",
    (_SP, "admin_page/launch.py"): "install_update runs the installed start.py install, whose own typed window "
                                   "confirms; its output stays in the terminal, no key passes",
    (_SP, "install/deps.py"): "the private Python's bundled pip: install by hash from the lock, or the one-time "
                              "lock; no credential in its arguments or environment",
    (_SP, "install/manifest.py"): "the private Python's compileall over a version folder",
    (_SP, "install/pycopy.py"): "the private Python's compileall over its own standard library",
    (_SP, "install/switch.py"): "PowerShell runs install_vault_agent_login.ps1 with the Python and the root",
    ("tempfile", "install/deps.py"): "the folder of pip's resolution report, one time, for the lock",
    ("tkinter", "install_confirm.py"): "the confirmation window: the offer shown and the typed version number "
                                       "read; never a secret",
}
STAGE4_FORMS: dict[str, frozenset[tuple[str, str]]] = {
    # refusals with paths and repairs, progress lines, an offer's version, commit and files; never a value
    "terminal": frozenset({
        ("admin_page/launch.py", "install_update"), ("admin_page/launch.py", "prepare"),
        ("brain_secrets.py", "install_update"), ("install/first.py", "main"), ("install/first.py", "run"),
        ("install/migrate.py", "finish"), ("install/migrate.py", "move"), ("install/start.py", "ask_typed"),
        ("install/start.py", "install"), ("install/start.py", "rollback"),
        # fix rounds 1 to 9: start.py's refusals go through _say_refusal (stderr, or the tray log under pythonw);
        # its commands moved to rollback.py; first.py says which old places it found
        ("install/start.py", "_say_refusal"), ("install/first.py", "old_places"), ("install/first.py", "settled_places"),
        ("install/rollback.py", "ask_typed"), ("install/rollback.py", "install_locked"),
        ("install/rollback.py", "rollback_locked"), ("install/rollback.py", "self_check_main"),
        ("install/rollback.py", "status"),
        # the checkout guard (decision 9): the installed command to use, or the development warning
        ("portable_vault.py", "guard_checkout"), ("setup_store.py", "guard_checkout")}),
    # a version number, the origin URL or yes typed back: a confirmation, never a value
    "input": frozenset({("install/first.py", "run"), ("install/migrate.py", "finish"), ("install/migrate.py", "move"),
                        ("install/start.py", "ask_typed"), ("install/rollback.py", "ask_typed")}),
    # the installed copy's own files: JSON records, manifests, the lock, copies of code and of the
    # configuration and the legacy vault data (ciphertext copied byte for byte), the retired configuration
    "file-write": frozenset({
        ("admin_page/gitconfig.py", "_replace_if_different"), ("install/deps.py", "install"), ("install/deps.py", "lock"),
        ("install/layout.py", "write"), ("install/manifest.py", "write"), ("install/migrate.py", "_write"),
        ("install/migrate.py", "copy_config"), ("install/pycopy.py", "copy"),
        ("install/source.py", "_extract"), ("install/switch.py", "_copy_atomic"),
        ("install/switch.py", "_revert"), ("install/switch.py", "_switch"), ("install/switch.py", "_write_json"),
        ("secret_store/store_ops.py", "retire_checkout_config"),
        # fix rounds 1 to 9: one data file carried old over new (_carry, ciphertext); the private Python copied
        # again; the switch backup; install.lock opened to be held or tested; tray-state.json; self-check.log
        # (moved from start.py); a refusal appended to the tray log
        ("install/first.py", "private_python"), ("install/migrate.py", "_carry"), ("install/prune.py", "write_tray_state"),
        ("install/rollback.py", "check_child"), ("install/start.py", "_say_refusal"), ("install/start.py", "lock_held"),
        ("install/switch.py", "_backup"), ("install/switch.py", "hold_lock")}),
    # __import__("keyring") by its literal name, to read the backend class, never a secret
    "reflection": frozenset({("admin_page/inventory.py", "keyring_backend"),
                             # getattr of a clone path of layout.Paths over the literal field names
                             ("install/migrate.py", "pull_clones"), ("install/rollback.py", "moved_absent"),
                             ("install/rollback.py", "outside_key_row")}),
}
# rows a Stage 4 change took away from a table: (form, module, scope)
STAGE4_FORMS_GONE = frozenset({("file-write", "admin_page/gitconfig.py", "write"),  # now _replace_if_different
                               # --vault passed on as the path, never set in PORTABLE_VAULT_PATH (round 3, L9)
                               ("environment-write", "token_relay.py", "main")})
STAGE4_LIBRARY_SYMBOLS: dict[str, frozenset[tuple[str, str]]] = {
    "Entry": frozenset({("install_confirm.py", "_tk_window")}),  # the typed version number, not a secret
}
STAGE4_DIRECT_CALLERS: dict[str, dict[tuple[str, str], str]] = {
    "agent-state-read": {("vault_agent_runtime.py", "ipc_address"): "the published address only, checked by "
                         "is_published_address; the token and key are not used"},
}
STAGE4_CREDENTIAL: dict[str, str] = {
    "install/first.py": "no value of its own: it proves the checkout and builds the installed copy; listed here "
                        "because it runs the migration, whose store open reads the keychain (the stricter class)",
    "install/migrate.py": "no value of its own: it copies the configuration and the legacy vault data (ciphertext, "
                          "by SHA-256) and builds the clones; listed here because each clone is opened by its "
                          "store, which reads the keychain, under the agent's locks (the stricter class)",
    "install/start.py": "no value of its own: it verifies the copy and admits the tools; listed here because every "
                        "entry (tray, agent, page, cli) runs through it in its own process (the stricter class)",
    # fix rounds 1 to 9: parts split out of start.py and migrate.py (800-line limit), listed with them
    "install/rollback.py": "no value of its own: start.py's commands that do not run the current copy (rollback, "
                           "status, install, self-check) and the build of a new copy, split out of start.py and "
                           "listed with it; its self-check resolves the keyring backend class (the stricter class)",
    "install/tray_steps.py": "no value of its own: the tray's stop and start in a move's finish and in the repair "
                             "install, split out of install/migrate.py and listed with it; it asks the agent's "
                             "status (the stricter class)",
    "install/move_guards.py": "no value of its own: the refusals before a move overwrites the root's places, split "
                              "out of install/migrate.py and listed with it (the stricter class)",
}
STAGE4_NO_CREDENTIAL: dict[str, str] = {
    "install/__init__.py": "the published interface: names and signatures",
    "install/acl.py": "the access list of the installed root: SIDs and rights",
    "install/deps.py": "the locked packages: names, versions and hashes; pip by hash",
    "install/layout.py": "the root's paths and config\\layout.json: the origin URL, the refspec and clone paths",
    "install/manifest.py": "SHA-256 of every file of a version or Python folder",
    "install/mirror.py": "git init --bare and fetch on the mirror from the pinned URL",
    "install/prune.py": "names of version and Python folders and their times",
    "install/pycopy.py": "the copy of the Python installation and its _pth file",
    "install/source.py": "the offer (version, commit, author, date, file names) and the exported skill's files",
    "install/switch.py": "current.json, the switch journal, start.py and the autostart's paths",
    "install_confirm.py": "the confirmation window: the offer shown and the version number typed back",
    # fix rounds 1 to 9
    "install/recovery.py": "the recovery table: failure states, the step out of each, who runs it and with which "
                           "Python; text only",
    "install/tools.py": "admits git, gh and ssh for every entry: tool paths, the admitted configuration, the clone "
                        "checks",
    "vault_tray_autostart.py": "after the tray's start: tray-state.json, the prune and the autostart retry under "
                               "install.lock; versions and paths only",
    "vault_tray_message.py": "the tray's message boxes, each on a thread of its own, and the text of Status…: state, "
                             "pid, vault path and the running version from current.json or SKILL.md",
}
STAGE4_EXEMPT_IMPORTS: dict[tuple[str, str], tuple[tuple[str, ...], str]] = {
    ("admin_page/launch.py", "portable_vault.py"): (("installed_command",), "the installed command line, text only"),
    ("admin_page/launch.py", "secret_store/repo.py"): (("repo_lock",), "install.lock, held while an install starts"),
    ("agent_update.py", "secret_store/repo.py"): (("repo_lock",), "install.lock, held for a go-back"),
    ("install/prune.py", "secret_store/repo.py"): (("repo_lock",), "install.lock, held while old copies go"),
    # fix rounds 1 to 9: text of the recovery table and checks that open no key
    ("agent_update.py", "install/rollback.py"): (("root_row",), "the recovery row for a current copy that fails, "
                                                 "from start.verify's problems; text only"),
    ("agent_update.py", "install/start.py"): (("verify",), "the installed copy verified (manifests and access lists) "
                                              "before the row is chosen; no entry is run"),
    ("agent_update.py", "vault_agent_runtime.py"): (("state_path", "tray_log_path"), "the state file's path, looked "
                                                    "at by its times only, never read; the tray log's path, named in "
                                                    "a row"),
    ("install/acl.py", "install/rollback.py"): (("owner_command",), "the take-over command lines of the "
                                                "root-acl-failed row; text only"),
    ("install/layout.py", "install/first.py"): (("current_json_to_write",), "the current.json to write by hand, "
                                                "named in a refusal; reads version folders only"),
    ("install/layout.py", "install/migrate.py"): (("JOURNAL", "journal"), "migration.json read for its recorded "
                                                  "places and steps; no value"),
}
