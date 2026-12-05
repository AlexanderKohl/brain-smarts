"""Section (c) of the reviewed tables of CREDENTIAL-PATHS.md: the public operations. Split out of
credential_inventory.py (SMART-RULE-0041, the 800-line limit), which re-exports every name here;
the same review rules apply: change a table only after reading the code it describes."""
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
                 "deployed relay at 0.8.0 or later): start and resume; values read from the source vault and "
                 "written to the destination or sealed to the relay, the source retired; a move off the relay "
                 "types the values afresh in the masked window (a display); tests/test_move.py and "
                 "test_stage3_move_unit.py run it with stand-in homes"),
        **{step: (_NONE, _NONE, None, f"a step of handover and move, recorded under them: {why}")
           for step, why in (("resume", "continue an operation from its record"),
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
