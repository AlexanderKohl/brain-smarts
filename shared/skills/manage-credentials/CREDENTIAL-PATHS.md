---
id: skill-manage-credentials-credential-paths
title: Credential paths of the manage-credentials skill
type: knowledge
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-11-21T14:31:20+10:00
updated: 2026-12-12T18:30:00+10:00
---

# Credential paths

Read `/CONTRACT.md` first. This is the closed list of every path that reads, writes, spends, copies or
serves a credential of this skill and of the library connectors that use it, as the code stands after the
round-9 build (the cut-over rule, the token endpoint, `restore`, `recovery-package --team` and
`replace-signin`). `tests/test_credential_paths.py` holds the reviewed list of the callers below and fails
when a script gains a call it does not name. The section "Inside the store" is the inventory of the store's
own code (round 11, rule 6): every module, every function in which a credential first exists in the clear,
every function that writes or sends one, every public operation, with the checks that are exact and, in
plain words, what no check does.

## The rule the list rests on

While the secrets store is switched on, the old vault is closed: no path reads or writes a credential in it.
The rule is enforced where the data is opened, never caller by caller:

1. **The agent.** `vault_agent.build_agent` builds the agent for `vault_agent.py serve` and the login tray.
   Store on: a store-backed agent, no unlock window. A vault-backed agent refuses every credential request with
   the restart message while the store is on.
2. **The vault file.** `PortableVault` opens the vault with a passphrase only while the store is off, or when the
   caller passes `migration=True`: only the Vault Agent does, for the migration and rollback operations, under
   the migration lock that `migrate_to_store.py` holds.
3. **Token files.** A connector's plain token file is refused while the store is on.

So the callers below may call because the agent and the vault refuse for them; the list exists so that a new
caller is looked at before it ships.

## Reviewed callers

Every call of `broker_request` (or a stored `_broker_request`), every `PortableVault(` and every `migration=`
keyword in `scripts/`, by file and function, with the number of calls `tests/test_credential_paths.py` expects.
"Passed" means the function is handed on rather than called.

| Caller | What | Calls | Why it may call |
|---|---|---|---|
| `migrate_to_store.py` `main` | broker_request passed | 2 | migrate and rollback reach the agent's vault, scrub and marker operations only through it, under the migration lock |
| `portable_vault.py` `BrokerOAuthStore.__init__` | PortableVault( | 1 | path only: names the store and its local rotation lock |
| `portable_vault.py` `BrokerOAuthStore.__init__` | broker_request | 2 | ping, and with the store on status: a vault-only agent is refused |
| `portable_vault.py` `BrokerOAuthStore.__init__` | broker_request passed | 1 | keeps the broker function for the store's own calls |
| `portable_vault.py` `BrokerOAuthStore.clear` | broker_request | 1 | clear_signin: the agent checks the marker, the store switch and the refresher |
| `portable_vault.py` `BrokerOAuthStore.load` | broker_request | 1 | get_json of one sign-in: the agent answers by role and refuses a migrated field |
| `portable_vault.py` `BrokerOAuthStore.save` | broker_request | 1 | set_json of one sign-in, with the journalled operation in store mode |
| `portable_vault.py` `BrokerOAuthStore.store_mode` | broker_request | 1 | status only |
| `portable_vault.py` `BrokerOAuthStore.sync_store` | broker_request | 1 | the agent pulls the store; no credential is returned |
| `portable_vault.py` `PortableVaultJsonStore.__init__` | PortableVault( | 1 | the passphrase fallback's vault; its open refuses while the store is on |
| `secret_store/broker_backend.py` `agent_operation` | migration= | 1 | opens the old vault in store mode only while a live migration lock is held |
| `secret_store/broker_backend.py` `vault_request` | migration= | 1 | the verify-copy backup inherits the given vault's permission: under a live migration lock only |
| `token_relay.py` `_check_vault` | PortableVault( | 1 | path only: compares `--vault` with the vault the agent serves |
| `token_relay.py` `_store_key` | broker_request | 1 | key-import through the agent; every key command is refused in store mode first |
| `token_relay.py` `config_candidates` | PortableVault( | 1 | path only: where `token-relay.json` may sit |
| `token_relay.py` `config_path` | PortableVault( | 1 | path only: `token-relay.json` beside the vault |
| `token_relay.py` `main` | PortableVault( | 1 | path only: reads the migration marker, never the vault |
| `token_relay.py` `read_relay_key` | broker_request | 1 | the relay key through the agent; no relay is built while the store is on |
| `token_relay_store.py` `holder_name` | PortableVault( | 1 | path only: the non-secret computer id file |
| `vault_agent.py` `VaultAgent.__init__` | PortableVault( | 1 | the agent's vault; a vault-backed agent refuses every credential request while the store is on |
| `vault_agent.py` `VaultAgent.unlock` | PortableVault( | 1 | checks the passphrase without keeping a wrong one |
| `vault_agent.py` `VaultAgent.unlock` | migration= | 1 | store mode only: the passphrase is held for migration and rollback |
| `vault_entry.py` `BrokerEntryOps.client_id` | broker_request | 1 | get_fields of the one field client_id, after `entry_fields` named it; never another field |
| `vault_entry.py` `BrokerEntryOps.delete_entry` | broker_request | 1 | delete_entry: the whole entry in one write, or a member's delete request; refused while a refresh of the entry is pending |
| `vault_entry.py` `BrokerEntryOps.entry_fields` | broker_request | 1 | entry_fields: the entry's field names, never a value |
| `vault_broker_client.py` `_wait_for_refresher` | broker_request | 1 | poll_refresh: waits for the refresher, never calls the provider |
| `vault_broker_client.py` `broker_status` | broker_request | 1 | status, no credential |
| `vault_broker_client.py` `store_refresh` | broker_request | 1 | begin_refresh: the journalled refresh lock |
| `vault_broker_client.py` `store_refresh.end` | broker_request | 1 | abort or release of the journalled refresh |
| `vault_credentials.py` `_put_entry_window` | broker_request | 2 | typed values through the unlocked agent, which refuses a vault backend while the store is on |
| `vault_credentials.py` `_try_broker_fields` | broker_request | 2 | run and session: the store agent is required, then static fields only |
| `vault_credentials.py` `main` | PortableVault( | 1 | the command's vault; every passphrase open refuses while the store is on |
| `vault_credentials.py` `main` | broker_request | 1 | put through the agent, which refuses a vault backend while the store is on |
| `vaultctl.py` `_mapped_environment` | broker_request | 1 | run: static fields, after `main` required the store agent |
| `vaultctl.py` `main` | broker_request | 5 | unlock (terminal, or `--window` from 2.4.0), lock, access-token, secret-put; the store agent is required except for unlock and lock |

A new caller: review it against the rule above, add it to `REVIEWED` in the test with its reason, and add a
row here.

### Library connectors

When the brain holds `/library/skills`, the same test scans every `/library/skills/<skill>/scripts` folder for
the same names against `LIBRARY_REVIEWED`; test files there (a `tests` folder or a `test_*.py` file) are left
out. Without a library the check is skipped with a message.

| Caller | What | Calls | Why it may call |
|---|---|---|---|
| `abr-access/scripts/abr_import_guid_from_gmail.py` `_store_guid` | PortableVault( | 1 | the passphrase fallback writes the GUID text field; its open refuses while the store is on |
| `abr-access/scripts/abr_import_guid_from_gmail.py` `_store_guid` | broker_request | 1 | set_text of the GUID through the unlocked agent |
| `gohighlevel-access/scripts/ghl_oauth/vault_store.py` `_credential_modules` | PortableVault passed | 1 | returns the class to `_vault_static_fields`; no vault is opened |
| `gohighlevel-access/scripts/ghl_oauth/vault_store.py` `_vault_static_fields` | PortableVault( | 1 | the passphrase fallback for static fields; its open refuses while the store is on |
| `gohighlevel-access/scripts/ghl_oauth/vault_store.py` `_vault_static_fields` | broker_request | 1 | get_fields of static fields; off the refresher a client secret is refused |
| `google-workspace-access/scripts/google_oauth/client.py` `client_from_vault` | broker_request | 2 | get_fields of the client ID and secret, then the client ID alone when the secret lives on the refresher |
| `google-workspace-access/scripts/google_tray_token.py` `_broker` | broker_request passed | 1 | hands the agent client to the two tray functions |
| `google-workspace-access/scripts/google_tray_token.py` `_refresh_under_lock` | broker_request | 1 | client ID and secret inside the store's rotation lock, on the refresher |
| `google-workspace-access/scripts/google_tray_token.py` `load_tray_access_token` | broker_request | 1 | get_json of the account's sign-in: answered by role, a migrated field refused |
| `google-workspace-access/scripts/google_tray_token.py` `refresh_tray_access_token` | broker_request passed | 1 | passes the agent client on; no call of its own |
| `linkedin-access/scripts/linkedin_client.py` `vault_static_fields` | broker_request | 1 | get_fields of static fields through the unlocked agent; no passphrase fallback |

## All paths

States: **S1** store off, nothing migrated; **S2** store on, the agent serves the store; **S3** store on, no
agent, or an agent started before the store was switched on; **S4** store off, entry named in the migration
marker. Touches: a read, b write or delete, c provider token or revocation call, d export, copy or publish,
e start or configure the agent. `mc/` is this skill's `scripts/`, `lib/` the skill library.

| # | Path | Touches | Store on (S2, S3) | S4 | Status |
|---|---|---|---|---|---|
| 1 | `mc/brain_secrets.py` init, team-init | b, d | store only, no agent needed | same | OK |
| 2 | `brain_secrets.py` put, delete | b | direct store write; `delete --field F` by an administrator retires exactly that sign-in's oauth and grant ids, the entry's plain fields and other sign-ins untouched; `delete` without `--field` the whole entry | same | OK |
| 3 | `brain_secrets.py` status, list, get-check, grant-scan | a (names) | names only | same | OK |
| 4 | `brain_secrets.py recovery-package [--team]` | d | personal or team package; an unwritable folder warns and writes the upkeep-error file | same | OK |
| 5 | `brain_secrets.py` enrol-request, enrol-approve | b, d | direct store | same | OK |
| 6 | `brain_secrets.py` team-admit, team-remove (team-groups is gone from Stage 2: it exits 2 and names `template`) | b, d | direct store, re-key | same | OK |
| 7 | `brain_secrets.py` handover-release, handover-accept, supersede | b | refused without a verified profile where one is needed | same | OK |
| 8 | `brain_secrets.py restore [--team]` | a, d | words in the masked window only; wrong words, damaged package, non-empty target: nothing written | same | OK |
| 9 | `secret_store/store.py` package upkeep, `broker_backend` package timer | d | timer every 6 hours, both stores | n/a | OK |
| 10 | `store_ops.package_health`, the daily due check | a (files) | personal and team checked | none | OK |
| 11 | `secret_store/keys.py` keychain keys | a, b | allowlisted backends only, fails closed | same | OK |
| 12 | `secret_store/journal.py` `resolve_uncertain` | b | no production caller; refused while no profile is verified; an uncertain sign-in is ended by `replace-signin` (row 52) | same | OK |
| 13 | `mc/migrate_to_store.py` migrate | a, b, d | one run under the migration lock; an unverified sign-in has its store copy removed in the same run and the run exits non-zero | marked entries skipped | OK |
| 14 | `migrate_to_store.py` backup | d | encrypted byte copy inside the vault's own folder (`--backup-dir` too); status shows the newest backup's age; no retention limit | same | OK, noted |
| 15 | `migrate_to_store.py rollback` | b, d | under the lock; every static object of the store, entries created after the migration and static fields under a migrated sign-in's name included (restored after the ordinary fields through restore-marked-static, which leaves the marker as it is; the marker is cleared last, only when every restore succeeded, never early, and nothing is scrubbed); each field at the kind recorded in the store's payload and nothing else; no recorded kind (a store made before kinds were kept), malformed kind data, a token or a shadowing sign-in is named and exits 5; sign-ins need a browser sign-in | same | OK |
| 16 | `mc/portable_vault.py` `PortableVaultJsonStore` | a, b, e | store agent required; passphrase open refused; relay ignored | marked field refused | OK |
| 17 | `portable_vault.py` `BrokerOAuthStore` | a, b | store agent required | agent refuses marked field | OK |
| 18 | `mc/vault_credentials.py` run, session | a | store agent required | text only | OK |
| 19 | `vault_credentials.py` put, put-entry `--window` | b | a vault-backed agent refuses; passphrase open refused | text, no marker check | OK |
| 20 | `vault_credentials.py` check, list, change-passphrase, delete-entry, delete-field, init-json, init | a, b | every passphrase open refused; one refusal test per command | direct vault | OK |
| 21 | `mc/vaultctl.py` status, access-token, secret-put, run | a, b | store agent required | via the agent | OK |
| 22 | `vaultctl.py` unlock, lock | e | allowed; the passphrase is held only for migration and rollback; tested | vault | OK |
| 23 | `mc/vault_agent.py` `get_json`, `get_access_token`, `set_json` | a, b | store backend; a vault backend refuses | marker refuses | OK |
| 24 | `vault_agent.py` `get_fields`, `set_text` | a, b | store backend; a vault backend refuses | no marker check; the scrubbed record holds no token | GAP (low), store off only |
| 25 | `vault_agent.py` serve, status, unlock, lock | e | `build_agent`; a malformed configuration exits 2 | vault agent | OK |
| 26 | `mc/vault_tray.py`, `install_vault_agent_login.ps1` | e | built by `build_agent`: serves the store, no unlock window; a malformed configuration stops it. A newer recorded skill on disk (`agent_update.py`): `--self-check` in a child builds the agent in memory only, then, while the agent is idle, the tray restarts itself detached with the same arguments | vault agent | OK |
| 27 | `broker_backend.vault_request` list, get-fields, get-json, verify-copy | a | refused with the store on unless the migration lock is held | scrubbed records | OK |
| 28 | `broker_backend.vault_request` scrub, clear-marker, restore-static, restore-marked-static | b | only while a live migration lock is held; each restore checks its whole request before one write: restore-static refuses a marked name, restore-marked-static takes only marked names, neither a sign-in-shaped value | same | OK |
| 29 | `broker_backend.StoreBackend` get and set | a, b | refresher full record, others the access token | – | OK |
| 30 | `StoreBackend` begin, set with operation, abort, release, poll, sync, clear | b, c | journalled; a refused answer releases like not-sent | – | OK |
| 31 | `StoreBackend.status`, `package_state` | a (state) | both packages | – | OK |
| 32 | `mc/token_relay.py` seed, key commands | a, c, d | refused | refused (marker) | OK |
| 33 | `token_relay.py status` | a | "retired" | local error for marked | OK |
| 34 | relay store and backend | a, b, c, d | none built | not reached | OK |
| 35 | `lib/xero-access` exchange, refresh, tenant (the store-backed connection only: an account registry record naming `vault_entry`) | a, b, c | via 16 and `post_token` | refused | OK |
| 36 | Xero and Google plain token files | a, b, c | refused while the store is on | refused | OK |
| 37 | Xero `revoke` (the store-backed connection only) | b, c | refused unless this computer is the refresher | refused | OK |
| 38 | `lib/google-workspace-access` exchange, refresh | a, b, c | via 16 and `post_token` | refused | OK |
| 39 | Google `revoke` | b, c | refused unless this computer is the refresher | refused | OK |
| 40 | Google `client_from_vault`, tray token loader | a | refused by rule 1 or 2 | marker refuses | OK; per-client test is follow-up F1.3 |
| 41 | Google tray refresh | a, b, c | journalled | refused | OK |
| 42 | HighLevel static fields | a | refused by rule 1 or 2 | text | OK; per-client test is follow-up F2.3 |
| 43 | `lib/gohighlevel-access` exchange, refresh, location token | a, b, c | via 16 and `post_token` | refused | OK |
| 44 | LinkedIn static fields | a | refused by rule 1 | text | OK; per-client test is follow-up F2.3 |
| 45 | LinkedIn token store and connect | a, b, c | via 16 and `post_token` | refused | OK |
| 46 | Meta token store and exchange | a, b, c | via 16; no rotating refresh | refused | OK; store-mode test is follow-up F2.2, F2.3 |
| 47 | ABR GUID store | b | refused by rule 1 or 2 | text | OK; per-client test is follow-up F2.3 |
| 48 | ABR, Railway, mail-review clients (environment from row 18) | a | via 18 | via 18 | OK |
| 49 | `repository-preflight` host wiring | none | – | – | not a credential path |
| 50 | `mc/token_endpoint.py` `post_token` | c | not sent, refused and uncertain decided by fact; https only; never retried | – | OK |
| 51 | `mc/migration_lock.py` | b (lock file) | exclusive; an absent, dead, old or malformed lock refuses | – | OK |
| 52 | `brain_secrets.py replace-signin` | b, d | the refresher that is an administrator; a refresher that is not an administrator changes nothing and gets the step, `delete --entry E --field F` by an administrator (exit 3), and is refused with `--even-if-working`; an administrator that is not the refresher is refused, naming `delete --field`; settings kept in an encrypted hand-over file; one commit retires both ids; a failed push changes nothing; the old refresher discards its record of the retired grant | – | OK |
| 54 | `brain_secrets.py invite`, `secret_store/invite.py` `invite_member` | b, d | an administrator's computer: `team_github.py` invites the login with write permission, the command prints the team fingerprint (public) and, from 2.3.0, the colleague's one `brain-vault join --login L ... --join ID` line (the join id routes, it protects nothing; `secrets.token_hex(8)`, not a secret) and waits; it answers only a well-formed, unexpired request from that login (the one carrying its join id when one exists, else one without, saying `NO_JOIN_ID`; never one carrying `root`), compares the words (`enrol.approve`): a new person's words window, or for a person already in the team the Allow window with the words in it, no typed login anywhere; then admits only a person new in this run through `team.admit` (an existing person keeps their templates and shares, `KEEPS`); no write of its own beyond enrol's and team's | same | OK |
| 55 | `mc/setup_store.py`, `secret_store/invite.py` `join_team`, `brain_secrets.py add-computer` | a, b, d, e | the cut-over's steps in order, each skipped when done (the migration counts as done only when the newest record of this vault names no unmoved sign-in and is newer than the vault; setup never runs it over entries the store already holds (it stops and says why), nor with `--replace`; a store that cannot be read stops it instead of counting as not enrolled; a computer that joins a store made elsewhere records, before its enrolment can finish, that its old vault stays as it is): the agent started on the old vault (its own passphrase window), the store switched on, `init` (words window), `migrate_to_store.py` main, then with `--join` the GitHub invitation accepted, `team_repo_url` written, the pasted fingerprint pinned, the enrolment requested and proved (`enrol.request`, `enrol.prove`), and the agent restarted after the person quits it; never the rehearsal; prints names, steps and times only | same | OK |
| 53 | `brain_secrets.py unfinished [--team] [--apply ID \| --discard ID]`, `secret_store/pending.py`, `secret_store/typed_write.py` | a, b | one pending-write record per typed write (`put`, the agent's `set_text` and `set_json` of a static or grant field), encrypted to this computer's key beside the journal; a typed value whatever its field is called; a provider's token answer never enters a record (an authorisation, the migration, `save_settings` and a refresh make none); listed by write id, entry and time, never a value; replayed only while every base identity holds, held otherwise; `--apply` writes through the normal store path; `--discard` removes a record after its id is typed; a damaged record, one of another repository or one without field kinds is never applied; nothing is read from or sent to the vault | same | OK |
| 56 | `brain_secrets.py share`, `share-accept`, `secret_store/share.py` | a, b, d | a member's own login (design team-credential-relay.md 8.6): read from the sharer's personal store, sealed to every computer the other member has in the team policy, in a share file of the team repository signed by the sharer's computer key; refused for an entry the relay document names, for oneself, for a member with no computer; accepted only when the file verifies against the policy and is addressed to this person, then written into the personal store under its name (or `--as`) and the file removed; prints entry and person names only; cannot be recalled once read | same | OK |
| 57 | `team_relay/` relay keys, `relay-enrol`, `relay-admit`, `relay-init`, `relay-record` | a, b, d | the computer's relay signing key in the allowlisted keychain under its own service, never replaced silently; an enrolment is a public key signed by the store key; `relay.json` is signed by a relay administrator of the team policy and checked at the relay (`check`) before it is pushed | same | OK |
| 58 | `team_relay/` `relay-put`, `relay-move`, `relay-test`, `relay-connect`, `relay-revoke`, `relay-serve`, `relay-status`, `relay-log`, `relay-disable`, `relay-enable`, `relay-delete`, `relay-keygen` | a, b, c, d | values typed into the masked window are sealed to the relay's key on this computer; a grant goes from the provider to the relay, never here; the old refresh token is sent once to Google's revocation endpoint and an uncertain answer probed with the old access token while it is unexpired; the relay's private key is sealed to the personal recovery key in its recovery file and sent to Railway's API, never printed; administrator requests are signed with the store key | same | OK |
| 60 | `setup_store.py --join`, `brain_secrets.py invite`, `team_relay/join.py` | a, b, d | at a join, once enrolled and admitted: the read-only invitation to brain-team-relay accepted and cloned, the computer's relay key made, its enrolment (a public key signed by the store key) left as `requests/<id>.relay.json`; the administrator's invite checks it against the policy, adds it to relay.json and removes the file | same | OK |
| 61 | `brain_secrets.py relay-page` (an alias of `admin-page`, row 63), `team_relay/page.py`, `team_relay/assign.py` | b, d | the ticks of the admin page's `POST /api/assign`, administrators only, under the inventory lock: `page.check` admits the three ticks and their names only, `page.act` runs one; each tick is one signed policy change or relay.json version, checked at the relay; no value is read or shown | same | OK |
| 63 | `brain_secrets.py admin-page`, `admin_page/` (design credential-admin-page.md, Stage 1) | a, b, d | the launcher (`launch.py`, `proof.py`, `gitconfig.py`) proves the interpreter, the code (the scripts folder and every folder and file under it, each file's own access list included), the clones and the tools and writes the admitted Git and SSH configuration before any other skill module is imported or any key loaded, else exits naming each path and its repair; the listener (`server.py`) answers on 127.0.0.1 only: `GET /?t=` spends the one-time token once and embeds the session value, no cookie is ever set, `/static/page.js`, `/static/screens.js`, `/static/moves.js`, `/static/activity.js` (1.2.0), `/static/jobs.js` (the running job and the invite overlay), `/static/page.css` and `/static/explain.json` are the only routes without the `X-Admin-Page` header, every request needs the exact Host and every POST the exact Origin; routes `GET /api/state`, `GET /api/history` (row 66), `POST /api/run`, `GET /api/jobs/ID`, `POST /api/jobs/ID/answer`, `POST /api/jobs/ID/cancel`, `POST /api/assign`, `POST /api/act` (one Stage 2 action, row 64), `POST /api/activity` (deliberate activity for the 10-minute idle time-out; polls do not count); a job runs today's command with its hooks rebound (`jobs.py`): values only in the masked window on this computer (`windows.py`), the browser learns registered codes (`codes.py`), typed events, field names and the command's own prompt text, and from `GET /api/state` only the structured fields `schemas/inventory.json` names (states, codes, counts, names and times; a home is its state, code, terminal command and epoch), never a value, command output, exception text or a store's `status()` text; building the page state calls no `status()` and opens no hand-over file; a words window offers Approve only once it is on the screen, and one that cannot open fails the job with `no-window`, never a mismatch | same | OK |
| 64 | `brain_secrets.py` template, request, suspend, revoke, migrate-templates (their code in `brain_secrets_relay.py`); the admin page's `POST /api/act` (`forms.ACTIONS`, `server.Operations`, its code in `admin_page/operations.py`); `secret_store/request.py` (its checks in `secret_store/request_check.py`), `secret_store/migrate_templates.py`, `secret_store/access.py`, `admin_page/preview.py` (design credential-admin-stage-2.md, Stage 2) | a, b, d | templates, sharing, co-managers, transfer, suspension and revocation are administrator policy changes (objects whose readers change re-keyed, the person index of everyone whose reading set changes rewritten in the same commit, L1) or relay.json versions bound to the record's cid; an owner's or co-manager's change is a signed request file under `requests/` that names logins and ids only, approved by an administrator bound to the preview's hash and snapshot; a member's register request (static only, G6) seals the values typed into the masked window into the staged object `requests/<id>.object.json`, readable by the member's computers, the administrators and the recovery key; the approval preview never opens an object; `migrate-templates publish` writes policy epoch n+1 of schema 2 with the person indexes and the group indexes retired, then relay.json; `finish` pushes relay.json only, there is no undo; `relay-serve`, `relay-delete` and `relay-revoke-grant` (command line and page) send the cid, incarnation and revision relay-status showed, and relay-delete the complete grant set; `relay-revoke` stays command-line only | same | OK |
| 65 | `brain_secrets.py` handover start, resume, recover and move start, resume (their code in `brain_secrets_relay.py`); `relay-move`, now an alias of handover start; `secret_store/handover_record.py`, `secret_store/move.py`, `team_relay/handover.py`, `team_relay/payload.py`; the admin page's Move screen (`admin_page/moves.py` `Moves`, `move_main`, `stage3_state`, split out of `admin_page/operations.py`) (design credential-admin-stage-3.md, Stage 3) | a, b, c, d | a rotating sign-in (HighLevel) is fenced under the journal's lock before its payload is built from the latest grant, sealed to the relay under the record's cid and put once as an operation with its digest; the handover record holding that envelope is sealed to this computer's key; only the relay's settled outcome refused unfences the source; a provider that keeps its refresh token is refused before anything is fenced; a static move copies, verifies, switches and stops (skill 2.0.0, design credential-move-fix.md): it never retires or deletes its source, which stays until a person deletes it with an ordinary delete that warns on this computer when the other copy does not serve; start, resume and drop run under one lock with the stage rechecked before each publication, resume and drop take an operation id only, and a drop at copied or verified removes only the copy this move recorded; a move off the relay types the values afresh in the masked window; every advance, relay-serve and relay-delete carries the condition read at that step | same | OK |
| 66 | the admin page's Activity screen and publication status: `GET /api/history` (`admin_page/activity.py`, `Sources.history`, `App.history`), `secret_store/history.py`, `team_relay/history.py`, `SecretRepo.commits` by name, `commit_time`, `on_remote`, `document.history_commits`, `document.on_remote`; `GET /api/state`'s `relay.served_policy_epoch` and `homes.team.on_github`, `homes.relay.on_github` (`inventory._on_github`, `activity.on_github`); `migrate_templates.served_at_least` (credential skill 1.2.0) | a | the team store is opened as `/api/state` opens it (its pull verifies every new commit); `relay.json` is read from the clone without a pull and verified against that policy; the relay is not called: served comes from the relay status the last `/api/state` fetched. Only `policy.json` and `relay.json` are read from the clones (`rev-list` by name, `cat-file` and `show` of those two files), never an object, and no team index is decrypted: credential names come from `relay.json`'s records, else the id is shown; each version is checked again against the one before it (`validate_transition`, `document.verify` with the team policy of the epoch it names) and the hash chain from the verified head, and the first that fails is shown unverified with its epoch only and nothing older; a relay version is verified only with the credential ids its whole schema-2 chain retired (`team_relay/history.read_chain`, folded as `document.retired_along` folds, at most 1000 versions), so a version git cannot show or parse on that chain leaves no newer schema-2 row verified (`history-unreadable`); the `show` of each relay version runs outside `inventory.LOCK`, cached by the relay clone's HEAD; `On GitHub` reads the branch as the clone last fetched it, no fetch; the page gets names, logins, computers, template names, ids, epochs, commits and Git's unsigned times, shaped as `schemas/history.json`, never a value, an account address, command output or exception text; an unreadable or unverifiable read shows `unknown` or unverified, never served | same | OK |
| 62 | `relay-signin`, `relay-signout`, `relay-revoke-grant`, `relay-account`, `team_relay/client.py` `signin`/`signin_status`/`signout`, `lib/google-workspace-access` relay mode, `lib/xero-access` relay mode | a, b, d | per-person grants (design team-credential-relay.md 16): a member's request signed with the relay key names no person, so it is only ever about this computer's own grant; the one-time sign-in address is opened in the browser and printed once to the member's terminal only when no browser opens; the grant goes from the provider to the relay and never to this computer; sign-out and the administrator's revoke-grant make the relay send the person's refresh token to the provider's revocation endpoint; `relay-account` names the one account a person may connect, signed in relay.json and checked at the relay; the connector's relay mode sends every call with the selector `own` and never falls back to a local token; Xero (design credential-xero-relay-per-person.md): the credential `xero` holds the relay app's client alone (`payload.PUT_RULES["xero"]`: `client_id` and `client_secret`, rotating, `movable` False), each person's grant comes from `relay-signin`, the connector chooses relay mode from its account registry record naming `relay_credential` and then opens no store entry, and `relay-move --credential xero` is refused by `payload.check_provider` with `PER_PERSON` before anything is asked, fenced or built | same | OK |
| 67 | the whole entry (design credential-xero-relay-per-person.md, 4): the agent's `entry_fields` and `delete_entry`, `StoreBackend.entry_fields` and `delete_entry`, `PortableVault.entry_fields`, the store wrapper's `entry_fields`, `delete_entry` and `client_id` (`vault_entry.py`, mixed into `PortableVaultJsonStore` and `BrokerOAuthStore`), for `lib/xero-access` `retire-local` | a (names), b | field names only, never a value: the static record's keys and the sign-ins' fields; the whole entry deleted in one write (`SecretStore.delete_entry`: the static object and every sign-in under it), refused while a refresh of any field of the entry is pending; on a team store whose administrator this computer is not, the member's delete request of `delete_ops.retire` instead, its id returned (one whole credential only, else nothing is requested); `client_id` reads that one field; an agent older than the build answers `Unsupported broker operation` and nothing is deleted; never through the old token relay | the vault's own `entry_fields` and `delete_entry` under its file lock, with the in-process passphrase or the unlocked agent; "absent" for an entry it does not hold | OK |
| 59 | `team_relay/client.py` the relay transport, `lib/google-ads-access` relay mode | a | a connector's call signed with the relay key; no provider credential is sent from or received by this computer; while the relay answers credential-not-serving, the store's copy is still used | same | OK |

Tests: row 64 in `test_requests.py`, `test_preview.py`, `test_permission_matrix.py`, `test_lookup.py`, `test_migrate_templates.py` and `test_stage2_*.py`, and in the scenario cli-stage2 of `test_credential_paths_runtime.py`; row 63 in `test_admin_page_*.py` and `test_enrol_approve_shows_login.py` (H2), row 61 in `test_team_relay_page.py` and `test_admin_page_server.py`; row 62 in `test_team_relay_grants.py` and `google-workspace-access`'s relay-mode tests; rows 56 in `test_secret_store_share.py`; rows 57 to 59 in `test_team_relay.py` and `google-ads-access`'s
tests; the copied modules in `test_relay_copies.py`. Rows 1 to 11 and 29 to 31 in `tests/test_secret_store_*.py`; rows 13 to 28 in `test_secret_store_round8.py`
and `test_secret_store_round9.py`, and row 15 also in `test_secret_store_rollback_static.py`; rows 4, 8 and 52 in `test_secret_store_restore_cli.py`,
`test_secret_store_replace_signin.py` and `test_secret_store_replace_team.py`; rows 30 and 50 in
`test_token_endpoint.py`; row 53 in `test_secret_store_typed_write.py` (the pending-write records and their replay)
and `test_secret_store_two_processes.py` (two processes on one clone); rows 35 to 47 in
`test_secret_store_connectors.py` and each library skill's own tests; row 54 and `join_team` in
`test_secret_store_invite.py` (both ends against one team repository), row 55 in `test_setup_store.py` (the order
and the skips, with fakes).
Row 67 in `test_secret_store_broker.py` (`WholeEntry`, `MemberDelete`), `test_agent_connections.py`
(`WholeEntryOperations`) and `test_broker_request_payload.py` (`WholeEntryRequests`), and in the scenarios
agent-store and agent-vault of `test_credential_paths_runtime.py`; the Xero part of row 62 in `test_payload.py`.

## Inside the store

The inventory of this skill's own code under `scripts/` and `scripts/secret_store/`, as the code stands after the
round-11 fixes (merge `43d1374`). Its tables are held, in the same words, in `tests/credential_inventory.py` (the stage 1 one-command-join rows in
`tests/credential_inventory_join.py`, merged into it);
`tests/test_credential_paths.py` compares them with the source (never by running it) and
`tests/test_credential_paths_runtime.py` with what the code does when its operations run in-process. A test
fails when the code and a table disagree, in either direction: a path a table lacks, or a row the code no longer
has. Section "The limit" says, in plain words, what none of these checks does.

What "a credential" means here: a stored value (a static field, a sign-in record, a grant, a passphrase, the
recovery words, the relay key, the agent's IPC key) and this computer's private keys as read from or written to
the keychain. A module that uses a private-key object to sign or to decrypt, without reading its bytes, is listed
by that use, not as carrying the key. "In the clear" means the value is in the process's memory as plaintext,
whether a Python string, a dictionary or the canonical bytes before encryption or after decryption.

### External modules, closed

Every external module the scripts import, and nothing else, is one of: `PIL`, `__future__`, `argparse`, `atexit`,
`base64`, `binascii`, `contextlib`, `copy`, `cryptography`, `ctypes`, `dataclasses`, `datetime`, `errno`, `fcntl`,
`functools`, `getpass`, `hashlib`, `hmac`, `http`, `importlib` (`setup_store.py`: installed package versions, read through `importlib.metadata`; `vault_tray.py` `self_check`: the store's lazily imported modules, by name), `json`, `keyring`, `math`, `msvcrt`, `multiprocessing`, `os`,
`pathlib`, `pystray`, `re`, `secrets`, `shutil`, `socket`, `ssl`, `stat`, `struct`, `subprocess`, `sys`,
`tempfile`, `threading`, `time`, `tkinter`, `types`, `typing`, `urllib`, `warnings`, `webbrowser`, and for the
admin page `queue`, `shlex`, `traceback`, and `gitconfig` and `proof` (`admin_page/launch.py` run as a file imports
its two sibling modules by name), and `builtins` (`secret_store/request.py` names `builtins.list`, because its
interface defines `list`). Stage 4 (design credential-admin-stage-4.md, the installed copy) adds `_winapi`
(`vault_agent_pipe.py`: the agent's pipe, made with an explicit security descriptor), `io` and `tarfile`
(`install/source.py`: the tar `git archive` writes, read from memory, every member checked, no link written) and
`runpy` (`install/start.py`: an allowed command module run as `__main__` from the version's folder). Stage 1 of
the one-command join adds `winreg` (`brain_vault_check.py` `_user_path`, `_set_user_path`: the user's `Path` value
in `HKCU\Environment`, read, and with `--fix` the installed root appended). An import of
any other fails the test (`logging` and every HTTP client library
among them).

Of these, the ones that can carry data into or out of the process are `cryptography`, `keyring`, `getpass`,
`tkinter`, `socket`, `ssl`, `http`, `urllib`, `subprocess`, `multiprocessing`, `ctypes`, `msvcrt`, `fcntl`,
`tempfile` and `shutil`. For each, the table names the skill modules allowed to import it and the exact symbols
each takes; an import anywhere else, or one symbol more, fails. A symbol is counted whatever its form: `import x
as y`, `from x import a as b`, a re-export through another module of the skill (`from secret_store.envelope import
AESGCM`), a name bound to the symbol later (`user32 = ctypes.windll.user32`) and `getattr(obj, "literal")`.
Symbols are written as the import name followed by the attribute path used, three components at most.

| External module | Skill module: exact symbols taken |
|---|---|
| `cryptography.exceptions` | `portable_vault.py`, `secret_store/envelope.py`, `secret_store/hpke.py`, `secret_store/recovery_package.py`, `token_relay_backend.py`: InvalidTag. `secret_store/policy.py`, `secret_store/signing.py`: InvalidSignature |
| `cryptography.hazmat.primitives` | `secret_store/recovery.py`: hashes, hashes.SHA256 |
| `cryptography.hazmat.primitives.asymmetric.ed25519` | `secret_store/checkpoint.py`, `secret_store/signing.py`: Ed25519PrivateKey, Ed25519PublicKey. `secret_store/keys.py`: those two, Ed25519PrivateKey.from_private_bytes, Ed25519PrivateKey.generate. `secret_store/policy.py`: those two, Ed25519PublicKey.from_public_bytes. `secret_store/recovery.py`: Ed25519PrivateKey, Ed25519PrivateKey.from_private_bytes. `secret_store/recovery_package.py`: Ed25519PublicKey. `secret_store/store.py`, `secret_store/store_ops.py`: Ed25519PrivateKey |
| `cryptography.hazmat.primitives.asymmetric.x25519` | `secret_store/envelope.py`, `secret_store/recovery_package.py`: X25519PrivateKey, X25519PublicKey. `secret_store/hpke.py`: those two, X25519PrivateKey.from_private_bytes, X25519PrivateKey.generate, X25519PublicKey.from_public_bytes. `secret_store/keys.py`: those two, X25519PrivateKey.from_private_bytes, X25519PrivateKey.generate. `secret_store/policy.py`: X25519PublicKey, X25519PublicKey.from_public_bytes. `secret_store/recovery.py`: X25519PrivateKey, X25519PrivateKey.from_private_bytes. `secret_store/store.py`: X25519PrivateKey |
| `cryptography.hazmat.primitives.ciphers.aead` | `portable_vault.py`, `secret_store/hpke.py`, `token_relay_backend.py`: AESGCM. `secret_store/envelope.py`, `secret_store/recovery_package.py`: AESGCM, AESGCM.generate_key |
| `cryptography.hazmat.primitives.kdf.hkdf` | `secret_store/recovery.py`: HKDF |
| `cryptography.hazmat.primitives.serialization` | `secret_store/hpke.py`: Encoding, Encoding.Raw, PublicFormat, PublicFormat.Raw. `secret_store/keys.py`: those four, NoEncryption, PrivateFormat, PrivateFormat.Raw |
| `ctypes` | `admin_page/proof.py`: POINTER, Structure, WinDLL, byref, c_int, c_ubyte, c_ushort, c_void_p, c_void_p.from_buffer, cast, create_string_buffer, create_unicode_buffer, get_last_error, sizeof, wintypes and its BOOL, DWORD, HANDLE, LPCWSTR, LPWSTR, WORD (the owner and access list of each path the launch proves). `secret_store/fileio.py`: WinDLL, WinError, get_last_error, wintypes, wintypes.BOOL, wintypes.DWORD, wintypes.LPCWSTR (MoveFileExW with write-through). `vault_agent_runtime.py`: CDLL, POINTER, Structure, WinDLL, byref, c_int, c_long, c_long.from_buffer, c_ubyte, c_ushort, c_void_p, c_void_p.from_buffer, cast, create_string_buffer, get_errno, get_last_error, sizeof, wintypes and its BOOL, DWORD, HANDLE, LPCWSTR, LPWSTR, ULONG, WORD (`make_private` and `is_private`: advapi32 and kernel32 through WinDLL – the process token's user, the access list and the owner set and read back; on Linux the C library's `fstatfs` through CDLL, into a zeroed 1,024-byte buffer, for the file system's type); windll, windll.kernel32, windll.kernel32.CloseHandle, windll.kernel32.OpenProcess (is a process alive). `console_check.py` (moved from `vault_credentials.py` in stage 1 of the one-command join): byref, c_ulong, c_void_p, windll, windll.kernel32, windll.kernel32.GetConsoleMode (is there a console). `vault_tray.py`: Structure, WINFUNCTYPE, byref, c_int, c_ssize_t, c_void_p, create_unicode_buffer, windll, windll.kernel32, windll.kernel32.GetModuleHandleW, windll.user32 and its AdjustWindowRectEx, CreateWindowExW, DefWindowProcW (argtypes, restype), DestroyWindow, DispatchMessageW, GetMessageW, GetWindowTextLengthW, GetWindowTextW, IsDialogMessageW, LoadCursorW, PostMessageW (argtypes, restype; closes the passphrase window when the agent stops), PostQuitMessage, RegisterClassW, SendMessageW (argtypes, restype), SetFocus, SetForegroundWindow, SetWindowPos, ShowWindow, SystemParametersInfoW, TranslateMessage, UpdateWindow; wintypes and its BOOL, HANDLE, HBRUSH, HICON, HINSTANCE, HWND, LONG, LPARAM, LPCWSTR, MSG, UINT, WPARAM (the passphrase dialog). `vault_tray_message.py`: windll, windll.user32, windll.user32.MessageBoxW (the tray's boxes, each on a thread of its own). Stage 4: `install/acl.py`: POINTER, WinDLL, byref, c_int, c_void_p, get_last_error, wintypes and its BOOL, DWORD, LPCWSTR, LPWSTR (SetNamedSecurityInfoW: the installed root's access list). `vault_agent_pipe.py` (moved out of `vault_agent_runtime.py`, which keeps the rest): POINTER, Structure, WinDLL, byref, c_int, c_void_p, get_last_error, sizeof, wintypes and its BOOL, DWORD, HANDLE, WORD, and addressof (the pipe's security descriptor) and, as the scanner reads the local name `w`, bound to `_winapi` in `PipeListener`, as `ctypes.wintypes`: wintypes.CloseHandle, ConnectNamedPipe, CreateNamedPipe, ERROR_NO_DATA, FILE_FLAG_FIRST_PIPE_INSTANCE, FILE_FLAG_OVERLAPPED, INFINITE, NMPWAIT_WAIT_FOREVER, PIPE_ACCESS_DUPLEX, PIPE_READMODE_MESSAGE, PIPE_TYPE_MESSAGE, PIPE_UNLIMITED_INSTANCES, PIPE_WAIT, WaitForMultipleObjects (the `_winapi` pipe calls and constants of packet 4F) |
| `fcntl` | `secret_store/fileio.py`, `secret_store/repo.py`, `vault_agent_singleton.py`: LOCK_EX, LOCK_NB, LOCK_UN, flock. Stage 4: `install/start.py`, `install/switch.py`: the same (install.lock with the standard library, before anything but the boot modules is verified) |
| `getpass` | `token_relay.py`, `vault_credentials.py`, `vaultctl.py`: GetPassWarning, getpass |
| `http.client` | `token_endpoint.py`: HTTPSConnection |
| `keyring` | `secret_store/keys.py`: get_keyring |
| `msvcrt` | `secret_store/fileio.py`, `secret_store/repo.py`, `vault_agent_singleton.py`: LK_NBLCK, LK_UNLCK, locking. `console_check.py` (moved from `vault_credentials.py`): get_osfhandle. Stage 4: `install/start.py`, `install/switch.py`: LK_NBLCK, LK_UNLCK, locking (install.lock, as above) |
| `multiprocessing` | `vault_agent.py`, `vault_agent_pipe.py`: AuthenticationError |
| `multiprocessing.connection` | `vault_agent.py`: Client (one connection without a key, to end a waiting accept after `_keep_state`, a stop signal or the tray's restart on a newer skill shut the agent down), Listener; Stage 4 (4F): answer_challenge, deliver_challenge (the challenge in the connection's worker, with a time limit). `vault_agent_pipe.py`: PipeConnection (a connection over the pipe instance it made). `vault_broker_client.py`: Client |
| `http.server` | `admin_page/server.py`: BaseHTTPRequestHandler, ThreadingHTTPServer (127.0.0.1 only) |
| `shutil` | `admin_page/gitconfig.py`: which (git, gh and ssh on PATH, to be proved). `migrate_to_store.py`: copyfile (the backup, a byte copy of ciphertext). `secret_store/recovery_package.py`, `secret_store/team.py`: rmtree. Stage 4: `install/deps.py`: copytree, ignore_patterns, rmtree (the previous version's site-packages, for an unchanged lock). `install/migrate.py`: copyfile, rmtree (the configuration and the legacy vault data, ciphertext, checked by SHA-256). `install/mirror.py`: which (git in the admitted PATH). `install/prune.py`, `install/source.py`, `install/first.py`, `install/rollback.py`: rmtree (an old or failed copy, a failed private Python). `install/pycopy.py`: copytree, rmtree (the Python copy). `install/switch.py`: copy2, copyfile, rmtree (start.py and the switch backup). 2.5.0: `install/packages.py`: rmtree (the installer's own packages, when it ends); `install/tray_steps.py`: rmtree (a version not accepted) |
| `socket` | `secret_store/store_ops.py`, `token_relay_store.py`: gethostname |
| `ssl` | `token_endpoint.py`: create_default_context |
| `subprocess` | `child_process.py`: CREATE_NEW_PROCESS_GROUP, CREATE_NO_WINDOW, DETACHED_PROCESS, DEVNULL, Popen, STDOUT, run (every `git` and `gh` the skill starts, without a console window; plan R23; and the tray restarting itself on a newer skill, detached, through `popen_detached`). `secret_store/repo.py`: CompletedProcess, PIPE (its `git` calls and the one launch of `git commit` go through `child_process.py`). `secret_store/store.py`, `secret_store/team.py`: none (annotations only). `token_relay_backend.py`: TimeoutExpired. `vault_credentials.py`, `vaultctl.py`: run (the person's own command, in the person's console). Stage 4: `admin_page/launch.py`: DEVNULL, run (`install_update` runs the installed `start.py install`). `install/deps.py`: DEVNULL, run (the private Python's bundled pip, by hash). `install/manifest.py`, `install/pycopy.py`: DEVNULL, run (the private Python's compileall). `install/switch.py`: DEVNULL, run (PowerShell runs `install_vault_agent_login.ps1` for the autostart). 2.5.0: `install/packages.py`: DEVNULL, SubprocessError, run (pip, once, for the installer's own packages) |
| `tempfile` | `portable_vault.py`: gettempdir, mkstemp. `secret_store/recovery_package.py`: TemporaryDirectory, mkstemp. `vault_agent_runtime.py`: mkstemp. Stage 4: `install/deps.py`: TemporaryDirectory (pip's report, for the one-time lock). 2.5.0: `install/packages.py`: mkdtemp (the folder of those packages) |
| `tkinter` | `admin_page/windows.py`: Tk (the window host's root; its widgets through the module object). `secret_window.py`: BooleanVar, Button, Checkbutton, Entry, Frame, Label, TclError, Tk. Stage 4: `install_confirm.py`: Button, Entry, Frame, Label, StringVar, Tk (the confirmation window: the offer shown, the version number typed back) |
| `urllib.parse` | `admin_page/server.py`: parse_qs, urlsplit. `token_endpoint.py`: urlencode, urlsplit. `token_relay_backend.py`: quote |
| `urllib.request` | `token_endpoint.py`: getproxies, proxy_bypass |

Where a module of the no-credential table holds one of these imports, the test requires a reason: `policy.py`,
`checkpoint.py` and `signing.py` take key types and `InvalidSignature` for signatures and public keys, never the
cipher or key bytes; `fileio.py` takes the lock calls and the write-through move; `child_process.py` starts
`git` and `gh` with `CREATE_NO_WINDOW`, and the tray restarting itself detached, and their arguments and input
(names, paths and sealed bytes) pass through it unread; `admin_page/proof.py` reads owners and access lists of
paths; `admin_page/gitconfig.py` finds git, gh and ssh on PATH. Stage 4: `install/acl.py` sets the installed root's
access list (SIDs and rights); `install/deps.py`, `install/manifest.py` and `install/pycopy.py` run the private
Python (pip by hash, compileall) and `install/switch.py` runs PowerShell for the autostart, with no credential in
their arguments or environment; the `shutil` copies and removals of `install/` move code, site-packages, the
Python copy and the switch backup; `admin_page/launch.py` runs the installed `start.py install`, whose own window
confirms; `install_confirm.py` reads the version number typed back, never a secret; `install/switch.py` takes
the lock calls of `msvcrt` and `fcntl` for `install.lock` before anything but the boot modules is verified.

### Forms that need no import

The exact forms and the functions allowed each. A use anywhere else fails; so does a listed function that no
longer uses the form.

| Form | Allowed in |
|---|---|
| the terminal: `print`, or a reference to `sys.stdout` or `sys.stderr` (names, presence and fingerprints only, except the two sinks `vaultctl.py` `main` and `token_relay.py` `main` below) | `brain_secrets.py` `_delete`, `_recovery_package`, `_restore`, `_unfinished`, `main`; `migrate_to_store.py` `_say` (the default output of `migrate` and `rollback`: the progress lines and the summary, flushed at once; names only), `main`; `token_relay.py` `_seed`, `_status`, `main`; `token_relay_store.py` `RelayedStore._warn`; `vault_agent.py` `VaultAgent._serve_with_listener`, `_diagnose.write` (in a bounded daemon thread, best effort, only when standard error exists: why a rewrite could not be proved private, or why the agent ends its process), `main`; `vault_credentials.py` `_cancelled`, `_put_entry_window`, `main`; `vaultctl.py` `main`; `brain_secrets.py` `_add_computer`, `_invite`, `secret_store/invite.py` `invite_member`, `join_team`, `enrol_expected`, `own_computer.py` `add_computer`, `main`, `brain_vault_join.py` `main`, `setup_store.py` `Setup.__init__`, `main`, `skill_version.py` `main` (the skill's version, commit and branch; the invitation's message with the team fingerprint, a public name of the trust root, and progress lines); `brain_secrets.py` `print_event`, `team_relay/commands.py` `print_event` (the three typed events' terminal text); `admin_page/jobs.py` `Runner._event`, `Runner._run`, `admin_page/launch.py` `main`, `admin_page/server.py` `App.assign`, `App.history`, `App.state`, `_open_browser`, `main`, `serve`, `admin_page/sources.py` `Sources._relay`, `Sources._stores` (the launcher's refusal, tracebacks and progress, to this terminal only, never to the browser); Stage 2: `brain_secrets_relay.py` `_migrate`, `_request`, `_request_make`, `_revoke`, `_suspend`, `_template` (names, logins, ids, template names and states, never a value), `admin_page/server.py` `App.act`, `register_main`, `admin_page/operations.py` `Operations._applied`, `Operations._migration`, `Operations.relay`, `Operations.run` (tracebacks, gate words and names, to this terminal only; since 2.0.0 the other-copy warning of the page's relay-delete); Stage 3: `brain_secrets_relay.py` `_said`, `handover_start`, `handover_step`, `move_step`, `team_relay/commands.py` `_put_operation` (entries, credentials, stages, states, outcomes, codes and operation ids, never a value), `admin_page/moves.py` `Moves._progressed`, `Moves.check`, `Moves.store`, `move_main`, `stage3_state`, `admin_page/server.py` `App._stage3` (tracebacks and step messages, to this terminal only; the page gets the stage and the operation id); Stage 4: `install/start.py` `_say_refusal` (to stderr, or the tray log under pythonw), `ask_typed`, `install`, `rollback`, `install/rollback.py` `ask_typed`, `install_locked`, `rollback_locked`, `self_check_main`, `status` (moved from `start.py`), `install/first.py` `main`, `run`, `old_places`, `settled_places`, `install/migrate.py` `finish`, `move`, `admin_page/launch.py` `install_update`, `prepare`, `brain_secrets.py` `install_update`, `portable_vault.py` `guard_checkout`, `setup_store.py` `guard_checkout` (refusals with paths and repairs, progress lines, an offer's version, commit and files, the installed command to use; never a value). The page's update offer (`admin_page/update.py` `installed_root`, `Update._read`, `update_main`) writes nothing to the terminal: its state and the event's result code carry it |
| `input()`: a typed confirmation (an entry name, a write id, a login), never a value | `brain_secrets.py` `_delete`, `_unfinished`, `main` (the default of the confirm hook for enrol-approve, invite and add-computer); `vault_credentials.py` `main`; `setup_store.py` `Setup.__init__` (the pasted team fingerprint, which is public); `brain_secrets_relay.py` `_request` (a request id typed again before Approve), `_migrate` (`migrate` typed before publish); Stage 3: `brain_secrets_relay.py` `handover_start` (the relay credential's name), `handover_step` (the operation id before a recovery), `move_step` (the entry's name), `_typed_test.test` (the name again once a call through the new home worked); Stage 4: `install/start.py` `ask_typed`, `install/rollback.py` `ask_typed` (the version number typed back), `install/first.py` `run` (the origin URL and the version typed back), `install/migrate.py` `move`, `finish` (yes before the clones move and before the tray restarts) |
| `sys.stdin.read`: a value piped in | `vault_credentials.py` `_secret_value` (put --stdin) |
| an environment write: `os.environ[...] =`, `del`, `update`, `pop`, `setdefault`, `clear`, `os.putenv`, `os.unsetenv` none since Stage 4: `token_relay.py` `main` passes `--vault` on as the path and no longer sets PORTABLE_VAULT_PATH (review round 3, L9) |
| a file write: `open` or `Path.open` in a writing mode, `os.fdopen`, `write_text`, `write_bytes`, `os.replace`, `os.rename`, `tempfile.mkstemp`, `NamedTemporaryFile`, `shutil.copyfile`, `copy`, `copy2`, `copytree`, `move` | `migrate_to_store.py` `_backup`, `_migrate`; `migration_lock.py` `MigrationLock._create`; `portable_vault.py` `PortableVault._write_unlocked`; `migration_marker.py` `write_migration_marker`; `secret_store/checkpoint.py` `save`; `secret_store/enrol.py` `_save_pending`; `own_computer.py` `_save_record` (the continuation record of an own second computer, beside the open enrolments: names, public keys, a fingerprint and step names); `secret_store/fileio.py` `locked`, `write_durable`; `secret_store/recovery_package.py` `_write_atomic`, `restore`; `secret_store/repo.py` `SecretRepo._set_state`, `SecretRepo._stage`, `SecretRepo.clone_or_open`, `repo_lock`; `secret_store/store.py` `SecretStore._save_pin`; `secret_store/store_ops.py` `write_marker`, `write_upkeep_error`; `token_relay_store.py` `holder_name`; `vault_agent_singleton.py` `SingletonMixin._acquire_singleton`; `vault_agent_runtime.py` `log_tray`, `write_state`; `setup_store.py` `Setup.mark_vault_left` (a record that a computer which joined an existing store keeps its old vault unmoved), `Setup.set_config` (the store's configuration: a switch, a login and an address); `skill_version.py` `record` (`VERSION-LEDGER.json`: a version and a hash of the skill's files); `admin_page/gitconfig.py` `_replace_if_different` (the admitted gitconfig and ssh_config, replaced only when their bytes differ); `admin_page/server.py` `App._spool` (a pasted relay record, no value), `_open_browser` (macOS and Linux: the launcher file with the address); Stage 4: `install/layout.py` `write`, `install/manifest.py` `write`, `install/switch.py` `_write_json`, `_copy_atomic`, `_switch`, `_revert`, `install/migrate.py` `_write` (layout.json, MANIFEST.json, current.json, switch.json, the migration journal and start.py: paths, names and hashes); `install/deps.py` `install`, `lock` (the previous site-packages copied; requirements.lock written once), `install/pycopy.py` `copy`, `install/source.py` `_extract` (code exported from the mirror), `install/rollback.py` `check_child` (`self-check.log`), `install/migrate.py` `copy_config`, `_carry` (the configuration and the legacy vault data, ciphertext copied byte for byte), `install/first.py` `private_python` (the private Python copied again), `install/switch.py` `_backup` (the switch backup), `hold_lock`, `install/start.py` `lock_held` (`install.lock` opened to be held or tested), `install/prune.py` `write_tray_state` (`tray-state.json`: a format, a pid, a version), `install/start.py` `_say_refusal` (a refusal appended to the tray log), `secret_store/store_ops.py` `retire_checkout_config` (`{"enabled": true}` in the old configuration file) |
| reflection: `eval`, `exec`, `__import__`, `compile`, `globals`, `locals`, `vars`; `getattr`, `setattr` or `delattr` with a name that is not a literal | `secret_store/store_ops.py` `store_status` (getattr over a tuple of two literal attribute names); `admin_page/inventory.py` `_configured` (getattr over two literal path names); `secret_store/access.py` `_field` (getattr of an access field, such as owner or people, on a policy assignment or relay record given as an object; names only); Stage 4: `admin_page/inventory.py` `keyring_backend` (`__import__("keyring")` by its literal name, for the backend's class name; no secret is read); `install/migrate.py` `pull_clones`, `install/rollback.py` `moved_absent`, `outside_key_row` (getattr of a clone path of `layout.Paths` over the literal field names) |
| the string `PORTABLE_VAULT_PASSPHRASE`: read from the environment, or removed from a child's | `portable_vault.py` `PortableVaultJsonStore.__init__`; `vault_credentials.py` `_passphrase`, `_credential_environment`; `vaultctl.py` `_mapped_environment` |

### Primitives

The functions in which a credential first exists in the clear in the process. The test fails when a function
outside this table and the sinks uses one of the library symbols beneath (next table), and when a function calls
a primitive, or names it without calling it (assigns, passes, returns or stores it; `getattr` with its literal
name), without being one of its reviewed direct callers.

| Id | Function | What first exists here | Reviewed direct callers |
|---|---|---|---|
| open | `secret_store/envelope.py` `open_` | the payload of a store object: static values and kinds, a sign-in record, a grant, an index, a journal, pending-write or hand-over record | `secret_store/store.py` `SecretStore._open_object` (the store's one reader); `secret_store/accept.py` `_content` (every object this computer reads when a commit is judged); `secret_store/journal.py` `Journal.read`; `secret_store/pending.py` `PendingWrites.read`; `secret_store/replace_ops.py` `_open` (a hand-over file), `discard_retired` (the entry name of each journal record) |
| hpke-open | `secret_store/hpke.py` `open_` | the data key of an object or package; the enrolment challenge | `secret_store/envelope.py` `open_`; `secret_store/recovery_package.py` `_open`; `secret_store/enrol.py` `prove` |
| package-open | `secret_store/recovery_package.py` `_open` | the package plaintext: the signed checkpoint and the Git bundle of sealed objects (listed because it calls the cipher's decryption) | `secret_store/recovery_package.py` `restore` |
| vault-load | `portable_vault.py` `PortableVault._load_unlocked` | the whole old vault | `PortableVault.load`, `change_passphrase`, `set_fields`, `delete_entry`, `delete_field` (its own read-modify-write) |
| relay-decrypt | `token_relay_backend.py` `decrypt_token` | the relayed token record | `token_relay_store.py` `RelayedStore._verified` |
| keychain-read | `secret_store/keys.py` `load_private_keys` | this computer's private keys from the keychain | `secret_store/store.py` `SecretStore._identity` (once per store object) |
| token-endpoint | `token_endpoint.py` `post_token` | the token endpoint's answer (also a sink: the request carries the refresh token or code) | none under `scripts/`: the library connectors call it (section "Library connectors") |
| window | `secret_window.py` `_dialog` | values typed into the masked window: secrets, passphrases, recovery words | `secret_window.py` `ask_new_passphrase`, `ask_secrets` |
| prompt-passphrase | `vault_credentials.py` `_passphrase` | the vault passphrase from the hidden prompt or PORTABLE_VAULT_PASSPHRASE | `vault_credentials.py` `_new_passphrase`, `main` |
| prompt-value | `vault_credentials.py` `_secret_value` | a value from the hidden prompt or standard input | `vault_credentials.py` `main` (put, put-entry) |
| vaultctl-prompt | `vaultctl.py` `_hidden_passphrase` | the passphrase or a value from the hidden prompt | `vaultctl.py` `main` (unlock, secret-put) |
| relay-prompt | `token_relay.py` `_hidden_input` | the relay key from the hidden prompt | `token_relay.py` `main` (key-import) |
| tray-dialog | `vault_tray.py` `_win_password_dialog` | the passphrase from the Win32 dialog | `vault_tray.py` `_prompt_passphrase.ui` (its own thread, with a time limit) |
| session-passphrase | `portable_vault.py` `PortableVaultJsonStore` (its `__init__`) | PORTABLE_VAULT_PASSPHRASE from the environment | `token_relay.py` `_status`, `_seed` |
| agent-client | `vault_broker_client.py` `broker_request` (also stored as `_broker_request`) | the agent's answer: values, records, access tokens (also a sink: the request carries a value or the unlock passphrase, and the authentication token in every request) | the rows of "Reviewed callers" above with broker_request: `migrate_to_store.py` `main`; `portable_vault.py` `BrokerOAuthStore.__init__`, `clear`, `load`, `save`, `store_mode`, `sync_store`; `token_relay.py` `_store_key`, `read_relay_key`; `vault_broker_client.py` `_wait_for_refresher`, `broker_status`, `store_refresh`, `store_refresh.end`; `vault_credentials.py` `_put_entry_window`, `_try_broker_fields`, `main`; `vaultctl.py` `_mapped_environment`, `main`; `vault_entry.py` `BrokerEntryOps.client_id`, `delete_entry`, `entry_fields` |
| agent-pipe | `vault_agent.py` `VaultAgent._serve_connection` | the request from the pipe: a passphrase, a value (`handle` compares its token; also a sink: the reply) | `vault_agent.py` `VaultAgent._accept_loop` (one thread per admitted connection) |
| agent-auth-make | `vault_agent.py` `VaultAgent` (its `__init__`) | the agent's authentication token and pipe key, made fresh at each start (`secrets.token_hex`, `secrets.token_bytes`); `serve_forever` gives the key to the `Listener` | `vault_agent.py` `build_agent` (the one way serve and the tray build the agent); `vault_tray.py` `VaultTrayApp._start_broker` (reads `LOCK_WAIT_SECONDS` only) |
| agent-state-read | `vault_agent_runtime.py` `read_state` | the token and key first in the client process, from the state file | `vault_broker_client.py` `_connect` (the client's one read); `vault_agent.py` `VaultAgent._keep_state` (compares the file with its own payload); `vault_agent_runtime.py` `clear_state` (the pid only); `vault_tray.py` `VaultTrayApp._start_broker` (the pid only); Stage 4: `vault_agent_runtime.py` `ipc_address` (the published `address` only, checked by `is_published_address`; the token and key are not used) |
| agent-connect | `vault_broker_client.py` `_connect` | spends the key in the pipe's handshake (`Client(..., authkey=...)`) and returns the token to `broker_request` (also a sink: the key goes into the handshake) | `vault_broker_client.py` `broker_request` (every request) |
| keygen | `secret_store/keys.py` `generate_key_pairs` | new private keys | `secret_store/store.py` `SecretStore.init_personal`; `secret_store/enrol.py` `request`; `secret_store/team.py` `TeamStore.init_team` |
| words | `secret_store/recovery.py` `generate_mnemonic` | new recovery words | `secret_store/store.py` `SecretStore.init_personal`; `secret_store/team.py` `TeamStore.init_team` |
| recovery-keys | `secret_store/recovery.py` `derive_recovery_keys` | the recovery keys from typed words | `secret_store/store.py` `SecretStore.init_personal`, `SecretStore.restore_from_package`; `secret_store/team.py` `TeamStore.init_team` |
| relay-key | `token_relay_backend.py` `new_key_text` | a new relay key | `token_relay.py` `main` (key-new) |
| page-window | `admin_page/windows.py` `TkBackend._ask` | values typed into the admin page's masked window, handed to the waiting job's command only | `admin_page/windows.py` `TkBackend.open` (the one open window, on the main thread) |

### Sinks

The functions that write or send cleartext. The journal, the pending-write records and the hand-over file are
sealed by `envelope.seal` in `Journal.write`, `PendingWrites.write` and `replace_ops._write`, which are its
reviewed callers; the ciphertext then goes to disk through `fileio.write_durable`. The store objects are sealed in
`store_ops.seal_object` and `oauth_ops.seal_revision` and committed by `repo.py`.

| Id | Function | What leaves here | Reviewed direct callers |
|---|---|---|---|
| seal | `secret_store/envelope.py` `seal` | encryption into a store object (`store_ops.seal_object`, `oauth_ops.seal_revision`), a journal record (`Journal.write`), a pending-write record (`PendingWrites.write`), a hand-over file (`replace_ops._write`) | those five |
| hpke-seal | `secret_store/hpke.py` `seal` | a data key wrapped to a reader; the sealed challenge | `secret_store/envelope.py` `seal`; `secret_store/recovery_package.py` `build`; `secret_store/enrol.py` `answer` |
| package | `secret_store/recovery_package.py` `build` | the recovery package | `secret_store/store.py` `SecretStore.refresh_recovery_package` (weekly, or after a policy change) |
| keychain-write | `secret_store/keys.py` `store_private_keys` | the keychain (it also reads, to refuse an overwrite) | `secret_store/store.py` `SecretStore.init_personal`; `secret_store/enrol.py` `request`; `secret_store/team.py` `TeamStore.init_team` |
| vault-write | `portable_vault.py` `PortableVault._write_unlocked` | the old vault file (migration, rollback, and every write while the store is off) | `PortableVault.initialize`, `save`, `change_passphrase`, `set_fields`, `delete_entry`, `delete_field` |
| relay-encrypt | `token_relay_backend.py` `encrypt_token` | the relay record | `token_relay_backend.py` `build_record` |
| agent-pipe | `vault_agent.py` `VaultAgent._serve_connection` | the agent's reply to its caller | as above |
| agent-state-write | `vault_agent_runtime.py` `write_state` | the agent's token and key in the clear, written only into the published file, made private while empty, proved private in place before the first byte (`is_private`) and again after the last, through a handle kept open that empties the file on any failure after the first byte (or `NotPrivate` says content remains), inside a folder proved private the same way; proved on Windows and on Linux (the ext family and tmpfs only); macOS and every other system refused; the agent does not start, or stops, when that cannot be proved (`NotPrivate`), and its shutdown is a barrier after which nothing is served or answered | `vault_agent.py` `VaultAgent._serve_with_listener` (once the listener is up; `serve_forever` fences any failure), `VaultAgent._keep_state` (again when the file went missing) |
| agent-connect | `vault_broker_client.py` `_connect` | the key into the pipe's handshake | as above |
| token-endpoint | `token_endpoint.py` `post_token` | the request to the token endpoint | as above |
| agent-client | `vault_broker_client.py` `broker_request` | the request to the agent | as above |
| vaultctl-main | `vaultctl.py` `main` | the terminal: `access-token` prints the token, for piping; a child's environment: `run` | the command line (`<module>`) |
| relay-main | `token_relay.py` `main` | the terminal: `key-export` prints the relay key, to a terminal only, never a pipe | the command line |
| credentials-main | `vault_credentials.py` `main` | a child's environment: `run`, `session` | the command line |
| words-window | `secret_window.py` `show_recovery_words` | the screen: the recovery words, once, behind a mask until shown | `secret_store/store.py` `_default_words_window` (init, team-init) |

Library symbols beneath the primitives and sinks, and the only functions allowed to use each (through an alias, a
bound name or `getattr` with a literal too): `decrypt` in `envelope.open_`, `hpke.open_`, `recovery_package._open`,
`PortableVault._load_unlocked`, `decrypt_token`; `encrypt` in `envelope.seal`, `hpke.seal`, `recovery_package.build`,
`PortableVault._write_unlocked`, `encrypt_token`; `generate_key` in `envelope.seal`, `recovery_package.build`;
`get_password` in `keys.load_private_keys`, `keys.store_private_keys`; `set_password` in `keys.store_private_keys`;
`getpass` in `token_relay._hidden_input`, `vault_credentials._passphrase`, `vault_credentials._secret_value`,
`vaultctl._hidden_passphrase`; `scrypt` in `portable_vault._derive_key`, `PortableVault._write_unlocked`; `derive`
in `recovery._hkdf`; `from_private_bytes` in `keys.load_private_keys`, `recovery.derive_recovery_keys`,
`hpke.derive_key_pair` (the RFC test vectors; no caller under `scripts/`); `private_bytes` in `keys.raw_private`;
`generate` in `keys.generate_key_pairs`, `hpke.load_public_key`, `hpke.encap` (ephemeral keys); `exchange` in
`hpke._dh`; `Entry` (the masked field) in `secret_window._dialog`, `windows.TkBackend._ask`, and (Stage 4) in
`install_confirm._tk_window` (the version number typed back, not a secret); `GetWindowTextW` in
`vault_tray._win_password_dialog.wndproc`; `recv` and `send` in `VaultAgent._serve_connection`, `broker_request`.

### Public operations

Read from the code: every subcommand of every argument parser under `scripts/` (a module that builds an
`ArgumentParser` and the names it gives `add_parser` or `choices`), and every name `VaultAgent.handle` dispatches
on (its comparisons, the frozensets `VAULT_OPS` and `STORE_OPS`, and `shutdown` in `_serve_connection`). An
operation the code gains and this table does not name fails the test, as does a row the code no longer has. What
each uses is a person's reading of the code, corroborated by the runtime recorder: the scenario named produced
every pair of "Uses"; "May also use" names pairs another branch adds (a pull with new commits, a computer's first
open, a hand-over file present), each explained in the note, which the recorder accepts but no scenario is held
to; `window`, `words-window` and `tray-dialog` need a display, and their callers run with the typed values
injected. `open` always brings `hpke-open` (the object's data key) and `package` brings `hpke-seal`. Every operation
that goes through the agent client reads the state file (`agent-state-read`) and spends the key (`agent-connect`)
before its request; the scenarios' stand-in for the agent client answers in-process without a state file, so those
two pairs are excused for such an operation and are produced instead by the scenario agent-state (the row "the
agent's state file"), while `agent-connect` needs the real pipe and is never run by a test. Behind every command
line that talks to the agent, the stand-in answers through the in-process agent's pipe handler, so `agent-pipe` and
the agent's own pairs are recorded under the command too. The ids are those of the two tables above.

| Parser | Operation | Uses | May also use | Scenario | Note |
|---|---|---|---|---|---|
| `brain_secrets.py` | `init` | words, recovery-keys, keygen, keychain-write, package, hpke-seal | | cli-init | the words window needs a display: the callback is injected |
| | `status` | keychain-read | open, hpke-open | cli-status | names, state and pending-write ids only; a hand-over file or a pending-write record, when one exists, is opened to name it |
| | `list` | keychain-read, open, hpke-open | | cli-list | the index: entry names |
| | `put` | keychain-read, open, hpke-open, seal, hpke-seal, package, window | | cli-put | the typed values are injected; the record, the object, the index and the package follow |
| | `get-check` | keychain-read, open, hpke-open | | cli-get-check | field names printed |
| | `delete` | keychain-read, open, hpke-open, seal, hpke-seal, package | | cli-delete | tombstones and the index, of the whole entry or with `--field` of exactly one sign-in's oauth and grant objects (`replace_ops.delete_signin`, `delete_ops.build_signin_delete`); the typed name is a confirmation |
| | `recovery-package` | keychain-read, package, hpke-seal | open, hpke-open | cli-recovery-package | a pull with new commits opens every object this computer reads |
| | `restore` | recovery-keys, package-open, hpke-open, open, window | | cli-restore | the words are injected; every commit of the bundle is verified again |
| | `replace-signin` | keychain-read, open, hpke-open, seal, hpke-seal, package | | cli-replace-signin | the hand-over file, the tombstones and the index |
| | `enrol-request` | keychain-read, keygen, keychain-write, hpke-open, package, hpke-seal | | cli-enrol | `--fingerprint` makes keys, a signed request and the computer's first package; `--request` opens the challenge |
| | `enrol-approve` | keychain-read, open, hpke-open, seal, hpke-seal, package | | cli-enrol | the challenge sealed, then every object re-keyed |
| | `team-init` | keychain-read, words, recovery-keys, keygen, keychain-write, package, hpke-seal | | cli-team | as init, for the team repository |
| | `add-computer` | keychain-read, open, hpke-open, seal, hpke-seal, package | | none | waits for the person's new computer (`setup_store.py`) through the personal repository; its writes are enrol-approve's, run by cli-enrol, and `tests/test_secret_store_invite.py` runs both ends on a personal store |
| | `invitation` (steps `new`, `list`, `continue`, `cancel`) | keychain-read, open, hpke-open, seal, hpke-seal, package, relay-keychain-read | | none | the one-line join, off until its trial has passed: needs gh, the relay and a second computer; its writes are enrol-approve's in one commit and one version of relay.json; `tests/test_invitation.py` runs both ends |
| | `invite` | keychain-read, open, hpke-open, seal, hpke-seal, package | | none | needs `gh` and a second computer answering through the team repository; its writes are enrol-approve's and team-admit's, run by cli-enrol and cli-team, and `tests/test_secret_store_invite.py` runs both ends |
| | `team-admit` | keychain-read, open, hpke-open, seal, hpke-seal, package | | cli-team | objects whose readers change are re-keyed; team-groups is gone (Stage 2): it exits 2 and names `template` |
| | `migrate-templates` | keychain-read, open, hpke-open, seal, hpke-seal, package | | cli-stage2 | gate, compare and publish on a team without a relay: compare opens what it compares, publish writes policy epoch n+1 with the person indexes and retires the group indexes; `finish` needs a relay clone |
| | `template` | keychain-read, open, hpke-open, package, hpke-seal | seal | cli-stage2 | list, create, rename, people, retire: a policy change and the package; `seal` when the template is on a credential whose readers change (objects re-keyed, person indexes rewritten), which the scenario's new template is not |
| | `request` | keychain-read, open, hpke-open, seal, hpke-seal, package | | cli-stage2 | make (an administrator's own change applied at once, a member's signed request file), list, show, approve (the policy, re-keyed objects and indexes in one commit) and cleanup |
| | `suspend` | keychain-read, open, hpke-open, seal, hpke-seal, package | | cli-stage2 | the suspended person's readers removed, objects re-keyed, person indexes rewritten; `--clear` restores them |
| | `revoke` | keychain-read, open, hpke-open, seal, hpke-seal, package | | cli-stage2 | every source of one person on one credential removed and the person suspended there; objects re-keyed |
| | `cleanup`, `compare`, `create`, `finish`, `gate`, `make`, `people`, `publish`, `rename`, `retire` | | | none | the steps of `template`, `request` and `migrate-templates`, which the scanner reads as operation names; each runs only as part of its command, which records it in cli-stage2 |
| | `register` | | | none | a step of `request`: a member's static credential typed into the masked window (a display) and staged as a sealed object; `tests/test_stage2_requests_unit.py` runs it on real team stores with the values injected, and `tests/test_requests.py` refuses a sign-in kind |
| | `relay`, `team` | | | none | not operations: the `--home` choices of `request make`, naming where the credential lives |
| | `team-remove` | keychain-read, open, hpke-open, seal, hpke-seal, package | | cli-team | every object the removed computer could read is re-keyed |
| | `handover-release` | keychain-read, open, hpke-open, seal, hpke-seal | | cli-handover | the grant re-sealed to the new refresher |
| | `handover-accept` | keychain-read, open, hpke-open, package, hpke-seal | | cli-handover | the policy change and the prepared revision, then the package; no object is re-keyed (the moved grant is the prepared revision) |
| | `supersede` | keychain-read, open, hpke-open, package, hpke-seal | | cli-supersede | no object is re-keyed (a disabled refresher changes no readers); needs a verified provider profile, none is, so the scenario patches the refusal away, and every other computer then refuses that commit |
| | `grant-scan` | keychain-read, open, hpke-open | | cli-grant-scan | static payloads opened; names printed |
| | `handover` | keychain-read, open, hpke-open, seal, hpke-seal, relay-seal | package | none | Stage 3, needs the deployed relay at 0.8.0 or later: `start`, `resume`, `recover`; the sign-in read and its answered journal record published, the handover record sealed and opened, the payload sealed to the relay; step 7's retire is a store write and may write the package; `tests/test_handover_states.py` and `test_handover_crashes.py` run every step and crash boundary with a stand-in relay |
| | `move` | keychain-read, open, hpke-open, seal, hpke-seal, package, relay-seal | window | none | Stage 3, needs a second home (the team store, or the deployed relay at 0.8.0 or later): `start`, `resume`, `drop`; values read from the source vault and written to the destination or sealed to the relay, the source never retired (2.0.0); a drop removes only this move's own copy; a move off the relay types the values afresh in the masked window; `tests/test_move.py` and `test_stage3_move_unit.py` run it with stand-in homes |
| | `start`, `resume`, `drop` | | | none | the steps of `handover` and `move`, which the scanner reads as operation names; each runs only as part of its command |
| | `personal` | | | none | not an operation: a `--to` and `--from` choice of `move`, naming a home (with `relay` and `team`, above) |
| | `unfinished` | keychain-read, open, hpke-open, seal, hpke-seal | package | cli-unfinished | list and `--discard` read records; `--apply` writes through the normal path, and a record that adds an entry changes the policy |
| `migrate_to_store.py` | `migrate` | agent-client, agent-state-read, agent-connect, agent-pipe, vault-load, vault-write, keychain-read, open, hpke-open, seal, hpke-seal, package | | migrate | the old vault through the agent; every entry into the store; the scrub |
| | `rollback` | agent-client, agent-state-read, agent-connect, agent-pipe, vault-load, vault-write, keychain-read, open, hpke-open | | rollback | static values read from the store and restored through the agent: `vault_restore_static`, then `vault_restore_marked_static` for fields under a migrated sign-in's name, then the marker cleared only when every restore succeeded |
| `install/first.py` | `(the command)` | | | none | Stage 4, the migration run once per computer from the checkout: it proves the checkout, builds the installed copy (no credential) and moves the clones, whose store open reads the keychain (`migrate.open_store`); needs this computer's real keychain and clones, so no scenario runs it; the copy and every refusal run in `tests/test_install_4b_unit.py` and `test_install_migrate_unit.py` with a stub opener |
| `setup_store.py` | `(the command)` | words, recovery-keys, keygen, keychain-write, keychain-read, package, hpke-seal, hpke-open, open, seal, vault-load, vault-write, agent-client, agent-state-read, agent-connect, agent-pipe | | none | needs `gh`, a desktop for the tray and the words windows, and a live Vault Agent; its credential steps are other operations' code: init (cli-init), `migrate_to_store.py` main (migrate) and the enrolment request and proof (cli-enrol); `tests/test_setup_store.py` checks the order and the skips with fakes |
| `skill_version.py` | `(the command)` | | | none | no credential: the version, the commit and branch, or the ledger recorded; `tests/test_skill_version.py` runs it |
| `vaultctl.py` | `status` | agent-client, agent-state-read, agent-connect, agent-pipe, vaultctl-main, keychain-read | open, hpke-open | vaultctl | status only; `main` is the sink function for every command; the agent loads its keys at its first operation and opens a hand-over file or pending record to name it |
| | `unlock` | vaultctl-prompt, agent-client, agent-state-read, agent-connect, agent-pipe, vaultctl-main, vault-load | | vaultctl | the passphrase, checked by the agent against the vault |
| | `lock` | agent-client, agent-state-read, agent-connect, agent-pipe, vaultctl-main | | vaultctl | no credential |
| | `access-token` | agent-client, agent-state-read, agent-connect, agent-pipe, vaultctl-main, open, hpke-open | keychain-read | vaultctl | the sign-in record opened; the access token printed, for piping |
| | `secret-put` | vaultctl-prompt, agent-client, agent-state-read, agent-connect, agent-pipe, vaultctl-main, open, hpke-open, seal, hpke-seal | keychain-read, package | vaultctl | a typed value to the agent: its record and object; the package when the entry is new |
| | `run` | agent-client, agent-state-read, agent-connect, agent-pipe, vaultctl-main, open, hpke-open | keychain-read | vaultctl | mapped fields read and put into the child's environment |
| `vault_credentials.py` | `init` | prompt-passphrase, vault-write, credentials-main | window | vault-credentials | `--window` asks in the masked window, which needs a display |
| | `check`, `list` | prompt-passphrase, vault-load, credentials-main | | vault-credentials | |
| | `change-passphrase`, `delete-entry`, `delete-field`, `init-json` | prompt-passphrase, vault-load, vault-write, credentials-main | | vault-credentials | the typed name is a confirmation |
| | `put` | agent-client, agent-state-read, agent-connect, agent-pipe, prompt-passphrase, prompt-value, vault-load, vault-write, credentials-main | | vault-credentials | through the unlocked agent, else the vault |
| | `put-entry` | prompt-passphrase, prompt-value, vault-load, vault-write, credentials-main | window, agent-client, agent-state-read, agent-connect, agent-pipe | vault-credentials | `--window` asks in the masked window, which needs a display, and with the agent unlocked writes through it |
| | `run` | agent-client, agent-state-read, agent-connect, agent-pipe, prompt-passphrase, vault-load, credentials-main | | vault-credentials | mapped fields into the child's environment |
| | `session` | prompt-passphrase, vault-load, credentials-main | agent-client, agent-state-read, agent-connect, agent-pipe | vault-credentials | mapped fields into the shell's environment; through the unlocked agent when it answers |
| `token_relay.py` | `status` | session-passphrase, vault-load, relay-main | | token-relay | versions and holders printed |
| | `key-new` | relay-key, agent-client, agent-state-read, agent-connect, agent-pipe, vault-load, vault-write, relay-main | | token-relay | a new key, checked for an old one and stored through the agent (vault-backed, the store off) |
| | `key-import` | relay-prompt, agent-client, agent-state-read, agent-connect, agent-pipe, vault-load, vault-write, relay-main | | token-relay | a typed key stored through the agent |
| | `key-export` | agent-client, agent-state-read, agent-connect, agent-pipe, vault-load, relay-main | | token-relay | the key read through the agent and printed, to a terminal only |
| | `seed` | session-passphrase, vault-load, vault-write, relay-encrypt, relay-main | agent-client, agent-state-read, agent-connect, agent-pipe | token-relay | the local token pushed as the shared record and saved with its version; through the agent when it is unlocked |
| `vault_agent.py` | `serve` | agent-auth-make, agent-state-write, agent-state-read, agent-pipe | | none | starts the real listener on this user's pipe with the key the agent made, writes the token and key to the state file and reads it back to keep it there; its one caller of the pipe primitive, `_serve_connection`, runs with a fake connection in every agent scenario, and the state file is written and read in a temporary folder by the scenario agent-state |
| `vault_tray.py` | `(the tray)` | tray-dialog, agent-auth-make, agent-state-write, agent-state-read, agent-pipe | | none | pystray and the Win32 dialog need a desktop; the tray builds the same agent as `serve` (its token and key) and runs `serve_forever` in its own process (`VaultTrayApp._start_broker`), which writes the token and key to the state file and accepts connections; the tray reads the state file for its pid and hands the typed passphrase to `agent.unlock` |
| agent | `status` | agent-pipe, keychain-read | open, hpke-open | agent-store, agent-vault | state only; with the store, a hand-over file or pending-write record, when one exists, is opened to name it |
| | `ping`, `lock`, `release_refresh`, `shutdown` | agent-pipe | | agent-store | no credential: a lock released, the held passphrase dropped, a refused unknown operation |
| | `unlock` | agent-pipe, vault-load | | agent-store, agent-vault | the passphrase checked against the vault, then held |
| | `get_fields`, `get_json`, `get_access_token` | agent-pipe, keychain-read, open, hpke-open, vault-load | | agent-store, agent-vault | static fields, a sign-in record by role, the access token; the vault when the store is off |
| | `set_json`, `set_text` | agent-pipe, keychain-read, open, hpke-open, seal, hpke-seal, package, vault-load, vault-write | | agent-store, agent-vault | a typed value with its record, or a refresh's save; the vault when the store is off |
| | `begin_refresh` | agent-pipe, keychain-read, open, hpke-open, seal, hpke-seal | | agent-store | the record read; the calling record sealed |
| | `abort_refresh` | agent-pipe, open, hpke-open | | agent-store | the calling record read and removed |
| | `poll_refresh` | agent-pipe, keychain-read, open, hpke-open | package, hpke-seal | agent-store | the published record after a pull; a computer's first open builds its recovery package |
| | `sync_store` | agent-pipe, keychain-read | open, hpke-open | agent-store | a pull; new commits open every object this computer reads |
| | `clear_signin` | agent-pipe, keychain-read, open, hpke-open, seal, hpke-seal | | agent-store | a revision without the tokens |
| | `entry_fields` | agent-pipe, keychain-read, open, hpke-open, vault-load | | agent-store, agent-vault | one entry's field names, never a value; the vault when the store is off |
| | `delete_entry` | agent-pipe, keychain-read, open, hpke-open, seal, hpke-seal, package, vault-load, vault-write | | agent-store, agent-vault | the whole entry in one write: the tombstones of its static object and every sign-in under it and the index, or a member's delete request; the vault when the store is off |
| | `vault_list_entries`, `vault_get_fields`, `vault_get_json`, `vault_verify_copy` | agent-pipe, vault-load | | agent-vault | names and kinds; values and a sign-in for the migration; the backup copy's names |
| | `vault_scrub_signin`, `vault_restore_static`, `vault_restore_marked_static` | agent-pipe, vault-load, vault-write | | agent-vault | the tokens removed; static values restored under names the marker does not hold, or (marked) only under names it holds, the marker left as it is; each request is checked whole (`static_restore`) before one write |
| | `vault_clear_migration_marker` | agent-pipe | | agent-vault | the marker file only |
| (the agent) | the agent's state file | agent-auth-make, agent-state-write, agent-state-read | | agent-state | an agent made in-process, its token and key written to and read from a state file in a temporary folder, then removed; `agent-connect` needs the real pipe and is never run |
| (a connector) | the refresh path | token-endpoint, session-passphrase, agent-client, agent-state-read, agent-connect, agent-pipe, keychain-read, open, hpke-open, seal, hpke-seal | | refresh-path | a connector's `PortableVaultJsonStore` (the session passphrase read, unused with the agent), its token call under the store's refresh: `post_token`, the agent's `begin_refresh`, the publication |

### Modules

Every module under `scripts/` and `scripts/secret_store/` is in exactly one of the two tables; a file in neither
or in both fails the test. A module of the second table may not import a module of the first except the names
its exemption row allows, may take from a data-carrying external module only the symbols its row allows (with a
reason, above), and may use none of the forms (above). The runtime recorder fails when a module of the second
table is on the chain of frames to a primitive or sink.

Through these a credential passes in the clear:

| Module | What it reads, copies or rewrites |
|---|---|
| `brain_secrets.py` | typed values from the window (put) and the recovery words (restore); prints names only |
| `brain_secrets_relay.py` | the Stage 2 commands of `brain_secrets.py` (template, request, suspend, revoke, migrate-templates), split out of it and listed with it: names, logins and ids printed, a request id or "migrate" typed again; it drives the relay's signed edits (the stricter class) |
| `migrate_to_store.py` | every old-vault value read through the agent and copied into the store; the store's static values sent back to the agent at rollback |
| `portable_vault.py` | the whole old vault (decrypt, encrypt); sign-in records through the agent (`BrokerOAuthStore`); the session passphrase (`PortableVaultJsonStore`) |
| `vault_entry.py` | no value of its own: one entry's field names and its delete outcome, and the one field `client_id` (not a secret), through the agent or the old vault; listed here because its delete reaches the old vault's load and write and its requests the agent (the stricter class); split out of `portable_vault.py` and listed with it |
| `secret_window.py` | typed secrets and passphrases; the recovery words shown |
| `setup_store.py` | no value of its own: it writes the store's configuration and starts the steps; listed here because it drives init (the recovery words in their window), the migration and the team enrolment (the stricter class) |
| `token_endpoint.py` | the refresh token or code sent; the token answer |
| `token_relay.py` | the relay key (read, stored, printed by key-export); the token seeded |
| `token_relay_backend.py` | the token record encrypted and decrypted |
| `token_relay_store.py` | the token held, synced, pushed and adopted |
| `vault_agent.py` | every request's value and every answer; the unlock passphrase held in memory |
| `vault_agent_pipe.py` | the pipe's security descriptor and its listener; the challenge answered over each connection (the key is not held here) |
| `vault_agent_singleton.py` | no value of its own: the one-agent lock file, which holds the process id |
| `vault_agent_runtime.py` | the agent's IPC key and token, written to and read from the state file (written only into a file and a folder proved private to the user and the system account; the agent does not start, or stops, when that cannot be proved) |
| `vault_broker_client.py` | every request and answer; the IPC key read from the state file |
| `vault_credentials.py` | the passphrase and typed values; vault reads; a child's environment |
| `vault_tray.py` | the passphrase from the Win32 dialog to the agent |
| `vaultctl.py` | the passphrase and a typed value; the access token printed; a child's environment |
| `secret_store/accept.py` | the payload of every object this computer reads, opened to judge a commit |
| `secret_store/accept_rules.py` | an oauth payload and its baseline, compared field by field |
| `secret_store/broker_backend.py` | every value the agent serves or saves; the old vault's values for the migration |
| `secret_store/canonical.py` | the canonical bytes of every payload before encryption and after decryption |
| `secret_store/delete_ops.py` | no value: the tombstones it seals carry the empty payload `{}`; listed here because `build_delete` and `build_signin_delete` reach `envelope.seal` through `_tombstone_commit` and `seal_object` (the stricter class) |
| `secret_store/enrol.py` | new private keys; every object re-keyed at approval; the challenge |
| `secret_store/envelope.py` | the payload sealed and opened |
| `secret_store/handover.py` | the grant re-sealed to the new refresher; every object re-keyed |
| `secret_store/handover_record.py` | Stage 3: a handover record (the source's ids and revisions and the envelope sealed to the relay, whose payload holds the refresh token), sealed to this computer's key in `HandoverRecord.write` and opened in `HandoverRecord._open` |
| `secret_store/move.py` | Stage 3: a static credential's values read from its source home and written to its destination (a vault put, or sealed to the relay in `_copy_relay`); a register request for a member, and the removal of the move's own copy by a drop (a delete request for a member); since 2.0.0 never the source |
| `secret_store/move_warning.py` | 2.0.0: a moved copy's value opened to check that it serves before an ordinary delete of the other copy; never returned or shown |
| `secret_store/invite.py` | no value of its own: it reads enrolment files (public keys and hashes) and waits; listed here because `invite_member` and `join_team` reach enrol's answer, prove and approve (every object re-keyed) and `team.admit` (the stricter class) |
| `secret_store/hpke.py` | data keys and the challenge: the cipher's seal and open |
| `secret_store/journal.py` | refresh records with the provider's answer |
| `secret_store/keys.py` | this computer's private keys, generated, stored and loaded |
| `secret_store/oauth_ops.py` | sign-in records, grants and static payloads read, merged, split and sealed |
| `secret_store/pending.py` | pending-write records with the typed values |
| `secret_store/recovery.py` | the recovery words and the keys derived from them |
| `secret_store/recovery_package.py` | the package: the data key, and the checkpoint and bundle it encrypts |
| `secret_store/replace_ops.py` | the kept shared settings of a replaced sign-in; journal records opened |
| `secret_store/repo.py` | no value of its own: git over sealed objects and the policy; listed here because `pull` runs the store's verify callback inside its frames, which opens every object this computer reads, so `SecretRepo.pull` is on every recorded chain to `open` (the stricter class) |
| `secret_store/static_fields.py` | every static payload: its values and kinds, read (`split`), copied (`build`, `merged`) and rewritten (`without`) |
| `secret_store/store.py` | every payload read (`get_record`, `get_typed`, `get_fields`, `static_payload`) and written; the recovery words at init and restore |
| `secret_store/store_ops.py` | payloads sealed (`build_put`, `seal_object`) and re-keyed (`build_policy_change`) |
| `secret_store/team.py` | the team recovery words and keys; every object re-keyed at a policy change |
| `secret_store/migrate_templates.py` | no value of its own: it converts the policy and relay.json from groups to templates; listed here because `publish` reaches `build_policy_change` and `seal_object` (person indexes written, objects re-keyed when readers change) and `compare` opens what the store reads (the stricter class) |
| `secret_store/request.py` | a member's register request: the typed static values sealed into the staged object (`seal_object`); approval re-keys objects and writes person indexes through `build_policy_change`; every other request names logins and ids only |
| `secret_store/typed_write.py` | the typed plain and grant values of one write, and its record |
| `admin_page/health.py` | a journal record opened for its state only (it carries the provider's answer) |
| `admin_page/inventory.py` | a static entry's record opened for its field names only; pending-write records (typed values) read for id, entry and time only |
| `admin_page/inventory_relay.py` | no value of its own: the relay part of the inventory, split out of `admin_page/inventory.py` and listed with it: names, states, epochs and codes |
| `admin_page/jobs.py` | the masked window's answer handed from the window host to the waiting command |
| `admin_page/operations.py` | no value of its own: the commands behind the page's actions (`/api/act`), split out of `admin_page/server.py` and listed with it: they run the commands and the ticks signed with the store key (the stricter class) |
| `admin_page/moves.py` | no value of its own: the Move screen's steps (moves and the sign-in handover), split out of `admin_page/operations.py` and listed with it: names, stages and codes |
| `admin_page/update.py` | no value of its own: the update offer and the Install update job, split out of `admin_page/operations.py` and listed with it: versions, commits and file names |
| `admin_page/server.py` | no value of its own: names, states and codes on 127.0.0.1; listed here because it runs the commands, the window host and the ticks signed with the store key (the stricter class) |
| `admin_page/sources.py` | no value of its own: where the page's data comes from, split out of `admin_page/server.py` and listed with it: it opens the stores and the relay client; `history` (1.2.0) hands them to `activity.load` |
| `admin_page/activity.py` | no value of its own: the activity history and publication status (1.2.0): names, logins, epochs, commits and times; listed here because it opens the team store, the stricter class; it reads no team object and decrypts no index: credential names come from `relay.json`'s records only (review round 1 of 1.2.0) |
| `team_relay/history.py` | no value of its own: the versions of `relay.json` (public keys, records and signatures) checked again and described by name; listed with `team_relay/document.py`, whose git it uses |
| `admin_page/windows.py` | values typed into the masked window, handed to the waiting job only |
| `install/first.py` | Stage 4: no value of its own: it proves the checkout and builds the installed copy; listed here because it runs the migration, whose store open reads the keychain (the stricter class) |
| `install/migrate.py` | Stage 4: no value of its own: it copies the configuration and the legacy vault data (ciphertext, checked by SHA-256) and builds the clones; listed here because each clone is opened by its store, which reads the keychain, under the agent's locks (the stricter class) |
| `install/start.py` | Stage 4: no value of its own: it verifies the copy and admits the tools; listed here because every entry (tray, agent, page, cli) runs through it in its own process (the stricter class) |
| `install/rollback.py` | Stage 4, fix rounds: no value of its own: `start.py`'s commands that do not run the current copy (rollback, status, install, self-check) and the build of a new copy, split out of `install/start.py` and listed with it; its self-check resolves the keyring backend class (the stricter class) |
| `install/tray_steps.py` | Stage 4, fix rounds: no value of its own: the tray's stop and start in a move's finish and in the repair install, split out of `install/migrate.py` and listed with it; it asks the agent's status (the stricter class) |
| `install/move_guards.py` | Stage 4, fix rounds: no value of its own: the refusals before a move overwrites the root's places, split out of `install/migrate.py` and listed with it (the stricter class) |
| `brain_vault.py` | Stage 1 of the one-command join: no value of its own: the `brain-vault` command; from a checkout it forwards its words, as an argument list run by `subprocess.run` in this console (no shell, no redirected stream), to the installed `start.py`; inside the installed copy it dispatches to `brain_vault_check.py`, `start.py`'s cli commands and the later verbs; listed here because those open keys in its process (the stricter class) |
| `brain_vault_check.py` | Stage 1 of the one-command join: `brain-vault check [--fix]`: opens the personal and team stores (keychain) to see whether this computer is in their policy, and loads this computer's relay key only to compare its public text with relay.json (`_relay_public`); prints item names, paths, versions, logins and yes or no, never a key, fingerprint or token; `--fix` runs the connectors' Python's pip with `--require-hashes` on a temporary copy of the lock restricted to the missing names, clones the relay, writes the launcher and appends the root to the user's `Path` |
| `brain_vault_join.py` | Stage 1 of the one-command join: `brain-vault join` on the new computer, composed from `setup_store.py` `Setup`: requirements, the GitHub login, the store switched on, this computer enrolled in the personal store (`add_this_computer`, one words window) and in the team store (`join_own`: the trust root pinned by the fingerprint given, the relay enrolment left first, then `invite.join_team`; no words window only with the `--team` line add-computer printed, else the ordinary window), then the relay; opens both stores and makes this computer's keys (keychain) through those steps; prints step lines and refusals, never a value |
| `own_computer.py` | Stage 1 of the one-command join: `brain-vault add-computer` on a computer already in the person's stores (`brain_secrets.py add-computer` calls it): prints the one join line with the personal and, for a team administrator, the team fingerprint and URL (public names of trust roots), enrols the new computer in the personal store (`invite.invite_member`, one words window), then in the team store by key (`invite.enrol_expected`: only the request carrying the computer, both public keys and the team trust root just enrolled, an administrator here, the Allow window from 2.3.0 where the typed login stood) and admits its relay key (`team_relay/join.py` `admit_waiting`, needing relay authority as well); keeps a continuation record (login, computer, public keys, team fingerprint, steps done; no secret) beside the open enrolments in the store's state folder; opens both stores (keychain); never prints a key or a value |
| `brain_secrets_invite.py` | the administrator's side of the one-line join: names, ids and addresses; it drives the enrolment that re-keys every object (the stricter class) |
| `secret_store/invitation.py` | the kept invitation: names, ids, public keys and hashes in its record (`<checkpoint_dir>/invitations/<id>.json`); one Allow window, then one commit of the team store through `enrol.approve` `grants=` and one version of relay.json, each naming the invitation in `applied_requests` |

Through these none does:

| Module | Why | Imports from a credential module (exempt, with the names) |
|---|---|---|
| `agent_update.py` | the mirror's offer (versions, a commit, file names) and `start.py` install, rollback and tray through `child_process.py`, with arguments only; the agent state file looked at by its times only; the agent's in-flight count and begun refreshes looked at, never read | `secret_store/repo.py`: repo_lock (install.lock, held for a go-back); `vault_agent_runtime.py`: state_path (the state file's path, looked at by its times only, never read); fix rounds: `vault_agent_runtime.py`: tray_log_path (the tray log's path, named in a row); `install/start.py`: verify (the copy verified before the row is chosen; no entry is run); `install/rollback.py`: root_row (the recovery row, text only) |
| `child_process.py` | starts `git` and `gh` without a console window; reads nothing that passes through | none |
| `migration_marker.py` | the migration marker beside the old vault: entry and field names; split out of `portable_vault.py`, which re-exports it | `portable_vault.py`: CredentialError (the error class, imported when one is raised) |
| `migration_lock.py` | a lock file with a process id, a time and a command name | `portable_vault.py`: CredentialError; `vault_agent_runtime.py`: _pid_is_running (a process-id check; reads no state file) |
| `secret_store/__init__.py` | re-exports the error class | none |
| `secret_store/checkpoint.py` | object ids, revisions and hashes, signed with the key object | `canonical.py`: dumps, loads (the signed checkpoint); `keys.py`: key_id |
| `secret_store/errors.py` | the error classes | none |
| `secret_store/fileio.py` | locks, and bytes already sealed (the journal, pending and hand-over files) | none |
| `secret_store/policy.py` | public keys, assignments, groups and signatures | `canonical.py`: dumps (hashes and endorsement bytes); `hpke.py`: load_public_key; `keys.py`: key_id, raw_public |
| `secret_store/provider_profiles.py` | field names per provider | none |
| `secret_store/signing.py` | signatures over documents and sealed objects, with the key object | `canonical.py`: dumps (the bytes signed or verified) |
| `admin_page/__init__.py` | the package's description | none |
| `admin_page/codes.py` | registered codes and event patterns | none |
| `admin_page/forms.py` | the argv of today's commands: names, ids and flags; no field for a value | none |
| `admin_page/gitconfig.py` | the admitted Git and SSH configuration: tool paths, a name and an e-mail address | none |
| `admin_page/launch.py` | proves paths and admits the tools before any key is loaded; loads none | `admin_page/server.py`: main (the page, started only after the proof); Stage 4: `portable_vault.py`: installed_command (the installed command line, text only); `secret_store/repo.py`: repo_lock (install.lock, held while an install starts) |
| `admin_page/proof.py` | owners and access lists of paths | none |
| `admin_page/preview.py` | the approval preview: names, logins, template ids and account addresses from the verified snapshot; it never opens an object | `secret_store/request.py`: changed_access, check_request, credential_indexes, stale (the request's checks and access change); `secret_store/store_ops.py`: new_assignment (the access fields of a new static credential, for its readers) |
| `secret_store/request_check.py` | the vocabulary of an assignment request and the checks of its shape, split out of `secret_store/request.py`: actions, homes, field names, hashes, logins and account addresses; it opens no object | none |
| `secret_store/history.py` | the versions of `policy.json` read through `SecretRepo.commits` and `read_at`, checked again and described by name: logins, computers, template names, credential ids and request ids; it opens no object | none |
| `secret_store/access.py` | readers, callers, managers and account requirements computed from policy and relay.json documents: logins and ids only | none |
| `skill_version.py` | the skill's version and a hash of its own files; `git` for the commit and branch | none |
| `team_github.py` | `gh` calls with a repository and a login name; `gh` keeps its own sign-in | none |
| `install/__init__.py` | Stage 4: the published interface: names and signatures | none |
| `install/acl.py` | Stage 4: the access list of the installed root: SIDs and rights | fix rounds: `install/rollback.py`: owner_command (the take-over command lines of the root-acl-failed row; text only) |
| `install/deps.py` | Stage 4: the locked packages: names, versions and hashes; pip by hash | none |
| `install/packages.py` | 2.5.0: the packages the installer itself needs on a Python that has none: names, versions and hashes | none |
| `install/fresh.py` | 2.6.0: the install of a person with no vault: arguments, places that do not exist, a commit on the origin's main | none |
| `join_finish.py` | the end of the one-line join: one read per login through the relay, whose answer is dropped; the sign-in is `team_relay/commands.py` `signin_with` | none |
| `join_line.py` | the parts of the one line: names, public addresses, a commit and SHA-256 values of the two public starter scripts, read back over https and compared | none |
| `install/layout.py` | Stage 4: the root's paths and `config\layout.json`: the origin URL, the refspec and the clone paths | fix rounds: `install/first.py`: current_json_to_write (the current.json to write by hand, named in a refusal); `install/migrate.py`: JOURNAL, journal (migration.json read for its recorded places and steps) |
| `install/manifest.py` | Stage 4: SHA-256 of every file of a version or Python folder | none |
| `install/mirror.py` | Stage 4: `git init --bare` and fetch on the mirror from the pinned URL | none |
| `install/prune.py` | Stage 4: names of version and Python folders and their times | `secret_store/repo.py`: repo_lock (install.lock, held while old copies go) |
| `install/pycopy.py` | Stage 4: the copy of the Python installation and its `._pth` file | none |
| `install/source.py` | Stage 4: the offer (version, commit, author, date, file names) and the exported skill's files | none |
| `install/switch.py` | Stage 4: `current.json`, the switch journal, `start.py` and the autostart's paths | none |
| `install_confirm.py` | Stage 4: the confirmation window: the offer shown and the version number typed back | none |
| `install/recovery.py` | Stage 4, fix rounds: the recovery table: failure states, the step out of each, who runs it and with which Python; text only | none |
| `install/tools.py` | Stage 4, fix rounds: admits git, gh and ssh for every entry: tool paths, the admitted configuration, the clone checks | none |
| `vault_tray_autostart.py` | Stage 4, fix rounds: after the tray's start: `tray-state.json`, the prune and the autostart retry under `install.lock`; versions and paths only | none |
| `vault_tray_message.py` | The Status-box fix (RUN-20261207-130515): the tray's message boxes, each on a thread of its own (a box on pystray's thread takes no click), and the text of Status…: state, pid, vault path and the running version from the root's `current.json` or the skill's `SKILL.md` | none |
| `console_check.py` | Stage 1 of the one-command join: whether standard input is a console (`console_stdin`) and the refusal sentence `NOT_A_CONSOLE`; moved out of `vault_credentials.py` | none |
| `install/launcher.py` | Stage 1 of the one-command join: `<root>\brain-vault.cmd`, naming the current version's interpreter and `start.py` by absolute path (`write`, `stale`, `command`); paths only | none |

### The team credential relay's side

`team_relay/` (design team-credential-relay.md): each computer's relay key, the relay document, the transport,
the revocation of an old grant, the relay's own key, and the `relay-*` commands of `brain_secrets.py`, which hands
every word starting `relay-` to `team_relay/commands.py`. `team_relay/envelope.py` is the same file as the relay's
`relay/envelope.py`; `team_relay/relay-copies.json` pins it and every other module the relay copies.

| Id | Function | Kind | What | Reviewed direct callers |
|---|---|---|---|---|
| relay-keychain-read | `team_relay/keys.py` `load` | primitive | this computer's relay signing key | `team_relay/client.py` `for_this_computer`; `team_relay/commands.py` `relay_admit`, `relay_enrol` |
| relay-keychain-write | `team_relay/keys.py` `create_relay_key` | both | a new relay signing key, made and stored | `team_relay/commands.py` `relay_admit`, `relay_enrol` |
| relay-seal | `team_relay/envelope.py` `seal` | sink | a credential's fields sealed to the relay's key | `team_relay/commands.py` `relay_put`, `_put_operation` (a rotating sign-in's typed fields as an operation); `team_relay/handover.py` `_seal` (the handover payload, after the fence), `recover` (the client material only); `secret_store/move.py` `_copy_relay` (a static move's values); `relay_move` seals nothing since it became an alias of handover start |
| relay-open | `team_relay/envelope.py` `open_` | primitive | a credential's fields, opened by the relay only | none in the brain |
| relay-key-make | `team_relay/keygen.py` `relay_keygen` | both | the relay's new private key | `team_relay/commands.py` `main` |
| relay-railway | `team_relay/keygen.py` `set_railway_variable` | sink | the relay's private key sent to Railway's API | `team_relay/keygen.py` `relay_keygen` |
| relay-recovery-open | `team_relay/keygen.py` `open_recovery` | primitive | the relay's private key from its recovery file | none yet (relay-restore is not built) |
| revoke-probe | `team_relay/revoke.py` `http_status` | sink | an old access token sent to Google's token information endpoint | `team_relay/commands.py` `relay_revoke` |

`team_relay/join.py` `leave_enrolment` and `join_relay` are reviewed callers of relay-keychain-read, and
`leave_enrolment` of relay-keychain-write. `team_relay/revoke.py` `google_revoke` is a reviewed caller of token-endpoint, `team_relay/keygen.py`
`seal_recovery` of seal, `open_recovery` of open, and `secret_store/share.py` `share.build` of seal and `accept` of
open. `secret_store/handover_record.py` `HandoverRecord.write` is a reviewed caller of seal and `HandoverRecord._open`
of open: the Stage 3 handover record, this computer's key only.

| Operation | Uses | Note |
|---|---|---|
| `share`, `share-accept` (`brain_secrets.py`) | keychain-read, open, hpke-open, seal, hpke-seal; may also package | two members' stores: `test_secret_store_share.py` |
| `relay-enrol`, `relay-admit` | keychain-read, relay-keychain-read, a pull; may also relay-keychain-write | a relay key made when the computer has none |
| `relay-init`, `relay-page`, `relay-record`, `relay-status`, `relay-test`, `relay-log`, `relay-disable`, `relay-enable`, `relay-delete`, `relay-serve`, `relay-connect` | keychain-read, a pull | signed administrator requests and relay.json; no value |
| `relay-put` | keychain-read, window, relay-seal, hpke-seal, a pull | typed values sealed before they leave; a rotating sign-in's refresh token goes as an operation with its cid and digest (H4) |
| `relay-move` | keychain-read, open, hpke-open, seal, hpke-seal, relay-seal, a pull; may also package | Stage 3: an alias of `handover start` (row 65): the sign-in fenced under the journal's lock, its payload sealed to the relay and put as an operation, advanced only on the relay's record of the rotation |
| `relay-revoke` | keychain-read, token-endpoint, a pull; may also revoke-probe | the old refresh token sent once |
| `relay-keygen` | relay-key-make, relay-railway, keychain-read, seal, hpke-seal, a pull | the recovery file and Railway's variable |

None has a runtime scenario: each needs the deployed relay or a GitHub remote for brain-team-relay, which the
scenarios' world does not have; `test_team_relay.py` runs their logic with a stand-in relay.

| Module | What passes through it in the clear |
|---|---|
| `secret_store/share.py` | a shared login's values and kinds |
| `team_relay/__init__.py` | none: the package's description |
| `team_relay/assign.py` | none: names, groups and states; its ticks sign with the store key object |
| `team_relay/join.py` | this computer's relay key at a team join |
| `team_relay/page.py` | none: the tick check and dispatch the admin page reuses; its assigner signs each tick with the store key object |
| `team_relay/client.py` | the signing keys as objects; requests and answers of provider calls, never a provider credential |
| `team_relay/commands.py` | typed values (relay-put), sealed before they leave; an old sign-in's tokens (relay-revoke) |
| `team_relay/document.py` | none of its own: public keys, records and signatures, signed with the store key object |
| `team_relay/envelope.py` | a credential's fields, sealed and (at the relay) opened |
| `team_relay/handover.py` | Stage 3: the handover payload of a rotating sign-in (its refresh token) sealed to the relay; an answered journal record published before the seal |
| `team_relay/payload.py` | Stage 3: the handover payload built from the sign-in's shared settings, grant and static record (client secret and refresh token), checked by field name and digested, never printed |
| `team_relay/keygen.py` | the relay's private key |
| `team_relay/keys.py` | this computer's relay signing key |
| `team_relay/revoke.py` | an old refresh token and access token |

### Stage 4: the names of the fix rounds

The review rounds after the Stage 4 build (rounds 1 to 9, credential skill 1.1.0) added these names. None
reads, writes or sends a credential beyond the rows above; they are listed so that the next reader of this
file finds them. Modules: `install/rollback.py`, `install/tray_steps.py` and `install/move_guards.py` (split
out of `start.py` and `migrate.py`, credential table), `install/recovery.py`, `install/tools.py` and
`vault_tray_autostart.py` (no-credential table); the Status-box fix (RUN-20261207-130515) added `vault_tray_message.py` (no-credential table):
the tray's message boxes on threads of their own, and `status_text` and `running_version` for Status….

- **Files in the installed root:** `install.lock` (`switch.LOCK`, held by `switch.hold_lock` and tested by
  `start.lock_held`); `autostart-pending` (`switch.AUTOSTART_PENDING`: an autostart a revert could not rewrite,
  retried by `switch.retry_autostart` under the lock); `tray-state.json` (`prune.TRAY_STATE`: format, pid and
  version of the running tray, written by `prune.write_tray_state`); version folders set aside as
  `<name>.aside.<time>` (`switch.ASIDE`, `ASIDE_NAME`, kept `ASIDE_KEPT_DAYS`); `self-check.log` in a partial
  folder; the switch journal's fields `format`, `files` and `aside`, its backup (`switch._backup`); the migration
  journal's `old_hashes` and `new_hashes`; a refusal appended to the tray log under pythonw (`start.TRAY_LOG`,
  `start._say_refusal`).
- **`install/switch.py`:** `KINDS` (with `repair`), `FORMAT`, `RECOVER_WAIT_SECONDS`, `VERSION_NAME`,
  `InstallRunning`, `pending`, `journal_problems`, `_backup_problems`, `mark_autostart_pending`,
  `autostart_pending`, `autostart_problems`, `AUTOSTART_SCRIPT`, `NO_WINDOW`, `repair`, `manual_repair`
  (replaces `MANUAL_REPAIR`), `layout_problems`, `write_root_manifest`.
- **`install/start.py`:** `AUTOSTART_RETRIED`, `BOOT_FALLBACK`, `BOOT_MODULES` (now with `install/rollback.py` and
  `install/recovery.py`), `RECOVERY`, `SELF`, `boot_version` (`fallback=`, `previous_first=`), `check_interpreter`
  (`script=`, `running=`, `args=`), `check_root`, `recover_switch`, `layout_paths`, `go_back_command`,
  `go_back_possible`, `state_row`, `python_folder`, `repair`, `Refused(state=)`, `rollback(verified=, name=)`;
  `admit_tools` forwards to `install/tools.py` `admit`; `PRUNED_AFTER` is gone.
- **`install/rollback.py`:** `go_back`, `status`, `self_check`, `self_check_main`, `self_check_vault`,
  `ask_typed`, `offer_lines`, `confirm_window`, `Previous`, `GO_BACK_NOTE`, `build_version`, `check_child`,
  `SELF_CHECK_SECONDS`, `install_locked`, `rollback_locked`, `root_row`, `owner_command`, `above_profile`
  (moved from `start.py`, which keeps forwarding names).
- **`install/recovery.py`:** `ROWS`, `rows`, `repair`, `markdown`, `start_module`; rows include
  `move-places-differ`, `old-agent-holds-lock`, `old-tray-answering`, `tray-not-answering`,
  `verifies-not-starting`, `layout-unproven`, `root-acl-failed`, `current-json-absent`.
- **`install/first.py`:** `clone_paths`, `journal_places`, `settled_places`, `old_places` (`say=`),
  `proof_paths`, `repair_needed`, `repair_switch`, `private_python`, `install_and_move(repairing=)`,
  `variable_vault_folder`, `typed_url`, `UNPROVEN_WHY`, `LAUNCHED_WHY`, `current_json_to_write`.
- **`install/migrate.py`** (with `install/tray_steps.py` and `install/move_guards.py`, re-exported):
  `sync_data`, `data_fenced`, `VAULT_LOCK`, `copy_data(source, target)`, `resync_data`, `RECORDED_DATA`,
  `LIVE_PLACES`, `VAULT_PATH_VARIABLE`, `differing_places`, `held_values`, `pull_clones`, `stop_tray`,
  `start_tray`, `restart_tray`, `launch_tray`, `tray_row`, `cli_status`, `singleton_holder`,
  `first_install_guard`, `retired_source_guard`, `journal_state`, `replace_guard`.
- **Others:** `prune.tray_version`, `prune.plan(keep=)`, `prune.prune(keep=)`; `source.offer(repair=)`;
  `deps.install_repair`, `deps.wheelhouse_folder` (the variable `CREDENTIAL_WHEELHOUSE`, a folder of the locked
  wheels); `portable_vault._variable_vault_path`, `VAULT_PATH_VARIABLE`, `VAULT_PATH_REFUSAL` (an installed copy
  refuses `PORTABLE_VAULT_PATH`); `agent_update.state_row`, `go_back_command`; `vault_tray.VaultTrayApp._after_start`
  and `vault_tray_autostart.after_start`, `write_state_and_prune`, `retry_autostart`, `LOCK_SECONDS`;
  `manifest.Problem` (a problem line with its path and kind).
- **Flags, commands and routes:** `start.py install --commit <sha>`; `brain_secrets.py install-update [--commit
  <sha>]`, the only two forms the page's server routes; the result code `bad-commit` (a `--commit` that is not 40
  lowercase hex: nothing started); `BRAIN_VAULT_FROM_CHECKOUT=1` (the checkout guard's development override).

### Stage 1 of the one-command join: the new scripts

Plan `credential-one-command-join-stage1-plan.md`. None reads, writes or sends a credential beyond the rows
above; they are listed so that the next reader of this file finds them. Modules: `brain_vault.py`,
`brain_vault_check.py`, `brain_vault_join.py` and `own_computer.py` (credential table), `console_check.py` and `install/launcher.py` (no-credential table);
`scripts/brain-vault` is the committed macOS launcher (a POSIX script, no Python of its own).

- **`brain_vault.py`:** `main`, `VERBS`, `NOT_BUILT`, `_forward` and `_run_in_console` (`[python, "-I", "-B",
  start, "cli", "brain_vault.py", *words]` through `subprocess.run`, `shell=False`, the child keeping this
  console; never a string); prints its usage and refusals.
- **The relay key in `brain_vault_check.py`:** `_relay_public` loads this computer's relay key from the keychain
  (`team_relay/keys.py` `load`, a reviewed caller of relay-keychain-read) only to compute its public text and
  compare it with relay.json; the keychain holds no public key alone, and only the public text leaves the
  function.
- **`brain_vault_check.py`:** `main(words)`, `items(root, environ)`, `Item(name, ok, sentence, fix)`,
  `ConfigurationError` (exit 2), `FixFailed`, `NO_STORE`, `NOT_ADMITTED`, `NO_INSTALLED`, `NO_INTERPRETER`,
  `PATH_INFO`; the connectors' Python is only the installed copy's `python.exe` from `switch.python_of` (the file
  the launcher runs), run with `-I -c` as an argument list for its version and reported by that path; no path a
  program prints is adopted. Without an installed copy (macOS) or that file, the item is no and `--fix` runs no
  pip. No Python on the PATH is looked up or started (no `shutil.which`): a fixed information line
  (`Item(info=True)`) names no path and says connectors started with another Python need the packages there, with
  the pip command the person can run themselves;
  the packages are looked for in the installed version's own `site-packages`, and check runs no pip (2.5.6); prints item lines (`main`), never a value.
- **`brain_vault_join.py`:** `main(words, setup=None, platform=sys.platform)`, `parse`, `USAGE`, `FLAGS`,
  `FINGERPRINTS`, `_fingerprint` (a fingerprint given as one word or several, with or without quotes, made one
  word as `enrol.root_of` compares it; a public trust-root name, no secret); refuses a
  stdin that is not a console before any store opens; prints its usage and "Join stopped: ..." (`main`), never a
  value. `setup_store.py` gains `Setup.add_this_computer(repository, fingerprint=None)` (no prompt when the
  fingerprint is given) and `Setup.join_own(url, fingerprint, words=False, by_key=False)`, `TEAM_WORDS_NOT_SHOWN`;
  `join_own` keeps `team_repo_url` only once the team store opens with the fingerprint (`Setup.set_config(remove=)`
  takes it out again when that run added it).
- **`console_check.py`:** `console_stdin`, `NOT_A_CONSOLE`.
- **`install/launcher.py`:** `NAME` (`brain-vault.cmd`), `INCOMPLETE`, `text`, `write` (the file written
  through `brain-vault.cmd.partial` and `os.replace`), `stale`, `command`.
- **`own_computer.py`:** `main(words)` (refuses a stdin that is not a console before any store opens; `input` is the typed login's `confirm`; stage 2a: `_pick`'s `ask` only), `add_computer(store, display, wait, confirm, say, *,
  team, relay_clone, clock, sleep)` (stage 2a: `ask` and `allow` in place of `confirm`), `JOIN`, `NOT_ADMIN` (stage 2a: `TEAM_BY_INVITE`), `NOT_RELAY_ADMIN`, `NO_RELAY`, `STEPS`; `_save_record` writes the continuation
  record (`checkpoint_dir/enrolment/own-computer-<login>.json`, as `enrol._save_pending` writes the open
  enrolments: names, public keys, a fingerprint and step names, no secret); `_relay_admin` reads relay.json's
  administrators; `_relay_admitted` and `_confirmed` read the team policy and the verified relay.json before the
  last sentence (`NOT_CONFIRMED`), whatever the record's steps say. `secret_store/enrol.py` gains
  `Expected(computer, keys, root)`, the request's optional `root` field (the pinned trust root, written only with
  `request(root=True)`, the team request checked by key; personal and ordinary words requests keep the skill
  2.1.x field set, and a request without it enrols through the words window as before), `approve(expected=)`
  (with a display too, the words window in addition to the key check) and the hash of the answer issued kept in
  the pending state; `secret_store/invite.py` gains `enrol_expected(display=)`, `open_request(expected=)`,
  `join_team(root=)`, `OWN_TEAM_CHECK` and `OWN_TEAM_WORDS`. After the stage 1 rehearsal: `add_computer` prints
  each fingerprint as one word (`enrol.root_of`); `join_team(after_words=)` with `REQUESTED`, `SEND_AFTER`,
  `OWN_AFTER` and `WAIT_FOR_GROUP` (lines said, no value), and a person the policy already names with another
  computer finishes once this computer is enrolled, without waiting for a group; `enrol.approve` says the words
  window's title only where that window is shown; `team_relay/join.py leave_enrolment` reads the enrolment file
  already in the team clone (a public key, signed) and writes nothing when it is the same bytes. One informed
  press (card CARD-20261211-054345): `own_computer.py main` passes `display=None` (this skill's own window) and
  `input` as `confirm` for `_pick` and every non-silent team step (stage 2a: `input` for `_pick` only; every non-silent team step shows the Allow window); `reach_line(team_opened, person)` (the grant
  from the signed team policy only; the store named by `team_name`, owner/name from this computer's own
  `team_repo_url`, display only, else the policy's repository id; a team store left `{` or `}` gives no reach), `TEAM_REACH`, `ADMIN_CLAUSE`, `NO_QUESTION`; the team step asks no typed login only inside
  the same `add_computer` call in which our own window, with the reach in its body, returned True: `informed` is a
  local of that call, passed once to `enrol_expected`, never stored; the continuation record is unchanged.
  `approve(expected=, informed=)` asks no typed login only when informed (and then says `OWN_REACH`; `informed`
  without `expected` is a `ValueError`), and its expiry sentence is `EXPIRED_SILENT` where no words window was
  shown, `EXPIRED_WORDS` otherwise; `enrol_expected(display=, confirm=, informed=)` (stage 2a: `allow=` in place of `confirm=`); `invite_member(intro=)` (the
  body of our own window when no display is given); `invite.py` gains `ANSWERED` (the own silent path only),
  `ENDED_ANSWERED`, `ENDED_UNANSWERED` and `NEW_WORDS` (the suffix where a words window is shown);
  `brain_vault_join.py` `ENDED` matches `ENDED_UNANSWERED`, `ANSWERED_MARKS`, and names the older version only
  when no answer was seen; `secret_window.show_words` cancels every timer it armed before the window is destroyed.
  On a Mac (2.4.4) `secret_window._run` draws a new window again and `_close` takes it off the screen before it is
  destroyed; the first answer stands, whatever press was still queued.

### Stage 2a of the one-command join: the Allow window and the colleague's one join

Card CARD-20261212-090217. No new committed path or file type: commit acceptance is unchanged, the team request is a dict at an admitted path (`accept_rules.py` untouched), and `input` reaches no enrolment path in `scripts/`.

- **`secret_store/enrol.py`:** `Grant`, `grant_of(store, req, request_hash)` (the signed policy and `access.readers_v2` only; names, a repository id, template names, a count), `lines(grant, now)` (`SecretStoreError` on a placeholder), `JOIN` (the request's optional `join`, 16 hex, beside `root`), `request(join=)`, `pending()` with `join`, `approve(allow=)` without `confirm` (`REFUSED`; the re-check inside `build()` after `_write`'s sync on every path that showed an Allow window: expiry, `_check_approver`, the grant again, else `CHANGED`; `change()` never re-creates a removed person there; the stage 1 silent cell keeps its `build()` and computes no grant), `approve_step(allow=)`.
- **`secret_store/invite.py`:** `invite_member(allow=, join_id=, source=)` (`was_new`, `KEEPS`, `NO_TEMPLATE_YET`, `NO_JOIN_ID`, `WINDOW_OPEN`, `SEND_SOURCE`, `OWN_SOURCE`), `enrol_expected(allow=)`, `join_team(join_id=)`, `open_request(join_id=, without_root=)`.
- **`secret_window.py`:** `AllowGate` (plain state; the focus read as a Tk path through `tk.call("focus", "-displayof", ...)` and `winfo toplevel`), `show_allow` (sink: the screen; names, a repository id, template names, a count, a request hash prefix and the words; no forced focus, Allow disabled until armed, Return, Escape and closing refuse), `ALLOW_TITLE`, `ALLOW_WORDS`, `ALLOW_OWN`, `ALLOW_HINT`, `ALLOW`, `REFUSE`, `ALLOW_ARM_S`, `ALLOW_POLL_MS`.
- **`own_computer.py`:** `add_computer(ask=, allow=)`, `TEAM_BY_INVITE`, `TEAM_BY_INVITE_RESUME`, `DONE_BY_INVITE` and `OTHER_KEYS_IN_TEAM` (the record dropped only when the team policy holds its computer with its keys); `main` `--forget COMPUTER` (one Allow window, then `store_ops.build_policy_change` on the personal policy; `FORGET_TEAM`, `FORGET_ONLY_WAITING`, `FORGET_REFRESHER`, `FORGET_REFUSED`, `FORGOTTEN`, the entry names it could read).
- **`brain_secrets.py`:** `main(allow=)` passed to `enrol-approve`, `invite` and `add-computer` in place of `confirm`; `_invite` makes the join id and prints `JOIN_LINE`; the `invitation` event's `join` and `command` (`admin_page/codes.py`, which also registers the code `allow`).
- **The admin page:** `jobs.py` `_allow` (the sixth hook: an `ALLOW` window in the host with the body and the words or the note; the page shows `ALLOW_PAGE`, takes no answer for it, and a window that cannot open is `no-window`), `windows.py` `ALLOW` and `TkBackend._allow` (`AllowGate`, the same focus poll and bindings as `show_allow`, no `-topmost`), `forms.py` hooks `("display", "allow")` and `("display", "allow", "event")`, `static/jobs.js` (the `allow` prompt as text alone; the invitation overlay shows `command`).
- **`agent_update.py` (2.3.0):** `UpdateWatcher.later` writes `update-reminder.json` beside `tray.log` (a commit, a version and a time; no secret), reviewed in `tests/credential_inventory.py` (file-write); the tray starts `start.py install --commit C --ask-now`, whose own window (`install_confirm.ask_now`) asks Install now or Later; Later is said back as `install_confirm.LATER` through `_say_refusal`.
- **`brain_vault_join.py`:** `--login` and `--join` (`WRONG_LOGIN`, `NEED_PERSONAL`, `CANCELLED`, `ALREADY`, `GRANTED` read from the stores, `OLDER_VERSION`); the join record `checkpoint_dir/enrolment/join-<id>.json` (names, a fingerprint, state and step names; no secret); `setup_store.py` `join(join_id=)`; `team_relay/join.py` `RELAY_WAIT` with `who`; `brain_vault_check.py` item names only. Reviewed in `tests/credential_inventory.py`: `brain_vault_join.py` `_granted` loads this computer's relay key (relay-keychain-read) only to compare its public text with relay.json for `GRANTED`, as `_relay_public` does, and returns that line; `brain_vault_join.py` `JoinRecord._write` writes only the join record (file-write); `own_computer.py` `forget_computer` prints names and entry names only (terminal).

### Stage 3: the Mac installed copy (2.4.0)

Card CARD-20261215-110006. One new passphrase path, no new store path: `vaultctl.py unlock --window` (`_window_passphrase`, a reviewed caller of the window primitive) asks in `secret_window`'s hidden-entry window and sends the passphrase to the agent's unlock in `main`, as the terminal unlock does. The Mac tray starts that command as a child and never sees the value. Every other row is a path, a version, a hash or a window's text, reviewed in `tests/credential_inventory.py` (the Stage 3 block).

- **`vault_tray_mac.py`** (no credential): osascript dialogs; `prompt_passphrase` starts the unlock child through `install/layout.py` `spawn`, discards its stdout, shows only the last line of its stderr; `PyObjCTools.AppHelper.callAfter` hands an update to the main thread; `offloaded.wrap.menu_callback` reaches the tray's own method by its name (reflection); `log_tray` from `vault_agent_runtime.py`.
- **`install/autostart_mac.py`** (no credential): `write` puts the login item's plist (paths and PATH, `plistlib`) in place; launchctl bootstrap and bootout through `spawn`.
- **`install/pyfetch.py`** (no credential): the pinned python-build-standalone archive (`urllib.request.urlopen`, no credential), checked by SHA-256 before any use, extracted member by member with links dropped (`_download`, `_extract`, `fetch`: file-write; `fetch` prints the version, tag, machine and hash).
- **`install/layout.py`** `spawn`: every Mac child of the installed copy, the person's own command of `vaultctl.py run` included, with the environment the caller gives and the signals reset (`_reset_signals`, getattr over literal names); its `input=` keyword feeds a child's stdin, never reads the terminal.
- **`install/deps.py`:** `resolve_on_mac` writes the lock resolved on the Mac; `_install_mac` and `copy_previous` write the version's site-packages and copy the previous lock (`shutil.copyfile`); names, versions and hashes only.
- **`install/tools.py`** `record_tool_path`: `runtime/tool-path`, the folders of git, gh and ssh.
- **`install_confirm.py`:** `main` reads the offer's text from stdin and prints usage or why no window could be made; `_mac_now` says when the native dialog was not shown.
- **`admin_page/proof.py`:** the admin group's id from `grp`; **`install/first.py`**, **`install/rollback.py`:** `platform.machine()` picks the Python pin and the lock.

### The limit

These checks are exact about what they look at: the imports and the symbols taken, the forms, the functions
that call or name a primitive or a sink, the operations the parsers and the agent define, and the frames and
pairs the scenarios record. None of them follows a credential, an object that carries one, or a callback handed
from one function to another: a listed module that passes a value to a helper in the other table is not seen,
unless a scenario runs that path and the helper's frame appears on the recorded chain. None of them runs a branch
no scenario runs, and the scenarios run with fixtures (a fake keyring, in-process agents, bare local repositories,
an in-memory relay, injected typed values), not with a display, a keychain, a real agent or a provider. The
reasons given where an operation has no scenario, and the mapping of each operation to what it uses, are a
person's reading of the code, corroborated by the recorder for the paths it ran, not a result of a test. A static
call graph with call-site exemptions would follow the hand-overs; its measured size at `6119672` (744 functions,
2,875 attribute calls, 788 unresolved call sites that share a name with a function of the skill) is in the plan,
and it is a task of its own.

The proof of a private state file (`make_private`, `is_private` in `vault_agent_runtime.py`) has run for real on
Windows (NTFS) and on Linux, in WSL on the computer it was written on (`tests/test_state_private_posix.py`: ext4
and tmpfs, a second, unprivileged user id refused after the proof, a 9p folder refused). Never run, and therefore
refused: macOS (no proof is shipped for it; a task carries it) and every POSIX system but Linux, and on Linux
every file system but the ext family and tmpfs (XFS, Btrfs, F2FS, ZFS, NFS, CIFS, 9p, FUSE, overlay). On a refused
POSIX system `restrict_to_current_user` still sets the mode best effort, nothing proved. The proof covers the
runtime folder and the state file, not the folder's ancestors; SYSTEM and the Administrators group on Windows, and
root on Linux, can read by design.

## Open

- Row 24: with the store off, the agent's `get_fields` and `set_text` skip the marker check. A scrubbed record
  holds no token, so nothing can be spent.
- Row 14: migration backups keep old refresh tokens, encrypted, with no retention limit; status shows their age.
