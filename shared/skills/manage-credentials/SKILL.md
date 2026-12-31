---
name: manage-credentials
description: Create and operate the Portable AI Brain's self-contained passphrase-encrypted credential vault via a per-login Vault Agent broker, inject selected static secrets into authorised child processes without exporting the master passphrase, and provide reusable authenticated JSON storage for rotating OAuth tokens. Use when Codex needs to initialise, retrieve, pass, rotate, audit, or troubleshoot passwords, API keys, client secrets, access tokens, refresh tokens, OAuth state, or other integration credentials without Windows Credential Manager, LastPass, or committed secrets.
metadata:
  id: skill-manage-credentials
  title: Credential Management
  type: skill
  schema_version: 0.2
  contract: /CONTRACT.md
  status: active
  scope: shared
  version: 2.8.1
  project_ref: /memory/projects/credential-management
  created: 2026-08-04T16:11:53+10:00
  updated: 2026-12-31T20:43:24+10:00
---

# Credential Management

## Purpose

Operate one portable encrypted credential vault without an external secret service. The recovery passphrase is the only unlock factor and must never be stored in the repository, vault, scripts, command arguments, logs, persistent environment configuration, or child-process environments.

Runtime unlock is held by the **per-login Vault Agent**. Applications receive scoped results through the local broker (normally mapped static fields or OAuth JSON load/save). Closing PowerShell does not revoke OAuth grants; those remain encrypted in the vault.

## Credential policy

The rules every use of this skill follows (moved here from an owner's node rules on 9 November 2026, PROPOSAL-promote-owner-rules-2).

### Storage policy

- Use the vault file named under *Required inputs* as the canonical encrypted store for future credentials unless a credential set explicitly declares another approved provider. The synced secrets store (`scripts/secret_store/`) is an approved provider for a brain whose owner has switched it on.
- Store no plaintext password, API key, client secret, access token, refresh token, private key or recovery passphrase in the brain.
- Permit only the approved authenticated encrypted `credentials.vault` container in the project data directory; exclude it from Git. The synced secrets store's objects are permitted too: signed and encrypted, in their own private repositories outside every brain repository.
- Store only non-secret aliases, provider names, field names, ownership, consumers and lifecycle metadata in the repository.
- Do not duplicate connector-managed credentials into the portable vault when the connector keeps them opaque and local code does not require them.
- Do not use Windows Credential Manager or an external password manager as the default backend. The synced secrets store keeps each computer's private keys there (or in the macOS login keychain or the Linux Secret Service), and only those keys.
- Do not place secrets in command-line arguments, Markdown, committed JSON, `.env` files, shell history, logs or task records.
- Accept new secret values through a hidden prompt or standard input. The masked window (`--window`, `secret_window.py`) counts as a hidden prompt.
- Collect all fields for a new credential entry after one vault unlock and commit them together only after every required input validates.
- Inject static credentials only into the environment of an authorised short-lived child process when that process cannot use the Vault Agent broker, and do not persist that environment. Do not place the vault recovery passphrase or vault encryption key in any child environment.
- Prefer the per-login Vault Agent as the runtime unlock holder: the owner unlocks once after Windows login (or after agent restart / explicit lock) through a hidden prompt; the agent retains the derived vault key in its own memory only; authorised consumers obtain scoped results (normally short-lived OAuth access tokens or explicitly mapped static fields) through the local broker without a chat-long credential-aware shell.
- Treat `vault_credentials.py session` as deprecated emergency compatibility only. Do not use it as the default operating model for new work or agentic shells.

### Vault structure

- Use stable lowercase entry aliases such as `xero-oauth`.
- Use lowercase snake-case field names.
- Store static values in separate fields, such as `client_id`, `client_secret` or `api_key`.
- Store a provider's complete rotating OAuth record as one JSON field so token pairs are updated together.
- Initialise OAuth JSON fields with `{}` through the credential skill; never paste live tokens into repository files.
- Fail when an entry or field is missing or malformed.

### Passphrase and encryption

- Use a unique recovery passphrase of at least 20 characters.
- Never supply the recovery passphrase in chat, command arguments, Markdown, scripts, logs, shell profiles, `.env` files, persistent environment variables, or child-process environments. Enter it only through the skill's hidden unlock prompt into the Vault Agent (or an emergency interactive vault CLI that does not export the passphrase to children). Store the recovery copy separately from the encrypted vault.
- Derive the encryption key with the fixed approved scrypt parameters and protect the complete vault with AES-256-GCM.
- Use fresh salt and nonce values for every vault write.
- Treat authentication failure as either a wrong passphrase or possible alteration; do not attempt partial recovery.

### OAuth lifecycle

- Request only required scopes.
- Replace the stored token bundle immediately after a successful refresh.
- Allow only one active refresh writer for a credential set across all devices, unless the
  entry is listed in the token relay's configuration. Brains that share a relayed entry refresh
  only while holding the relay's lease, take the newest token from the relay before refreshing,
  and write the new token back at once.
  In the synced secrets store the policy names one refresher computer per rotating sign-in; only that
  computer refreshes, and its refresh token is encrypted to it and the recovery key only.
- Pass tenant or organisation context explicitly; do not infer it from an unrelated process.
- Reauthorise when refresh credentials expire, are revoked or cannot be reconciled safely.

### Portability and concurrency

- Copy or synchronise the encrypted vault only while it is closed.
- Keep a verified offline backup of the encrypted vault and keep its passphrase separately.
- Do not commit the vault, merge divergent copies, or assume file synchronisation provides
  locking. The token relay's record is not the vault: it is one rotating token bundle, encrypted
  with the relay key, and may be committed only to the private store named in the relay's
  configuration.
  The synced secrets store's objects are committed to their own repositories by design; they are
  never merged as text.
- Use one active writer for each rotating OAuth credential set across devices, or the token
  relay for an entry several brains share.
- The relay store holds ciphertext only. The relay key and the provider's client secret live in
  each brain's vault and reach another person only through a password manager, never through
  chat, e-mail or a repository. When the relay cannot be reached and the local token is about
  to expire, a brain refuses to refresh.
  With the synced secrets store, a secret reaches another person only as an object encrypted to
  that person's computers, after an administrator's signed policy change.
- Do not enable unattended vault unlock after reboot without a separately accepted runtime design (for example a future TPM/device-bound key slot). Per-login interactive unlock into the Vault Agent is the approved workstation model. The synced secrets store's computer keys in the operating system's keychain are that accepted design (`PROPOSAL-synced-secrets-store`); they unlock with the person's sign-in to the computer.
- Do not substitute a plaintext `.env` passphrase for interactive unlock.
- Before prompting for the recovery passphrase, check whether the Vault Agent is already unlocked for this Windows login. If it is unlocked, reuse it for further credential operations; do not prompt again and do not start a second agent instance.
- Keep the vault file data lock short-lived around each authenticated read or write. Do not treat `credentials.vault.lock` as a session lease. Use a distinct agent singleton / session lease so only one Vault Agent instance holds the unlock key, while OAuth token refresh can still serialise per entry without blocking unrelated vault maintenance incorrectly.
- Do not create parallel unlocked agents or parallel processes that each hold the recovery passphrase.

### Logging and failure

- Log credential aliases and operation results only.
- Never log secret values, passphrases, token payloads, child environments or decrypted vault contents.
- Fail closed when the vault is missing, cannot authenticate, is malformed, has unsupported parameters, or the cryptography dependency is unavailable.
- Create a task for rotation failure, provider outage, suspected disclosure or required reauthorisation.

### Synced secrets store

- No secret value, private key or recovery word is ever written to Git, the chat, a log or a
  command argument. Recovery words are shown once, and typed for a restore, only in the masked
  window.
- Who can read an object changes only through a policy change signed by an administrator of that
  repository, judged against the current trusted policy; a commit that does not verify in full is
  refused whole.
- Removing a person or a computer re-encrypts, in the same commit, every object it could read, and
  the agent lists the provider secrets to change, because what was read cannot be recalled.
- A rotating sign-in is handed to another refresher only through a signed release, or after a
  revocation the provider's profile proves complete; without such a profile it is never handed
  over.
- A refresh whose answer is lost is never repeated with the old refresh token. The sign-in is
  blocked until it is replaced: deleted by an administrator, its identifiers retired, and signed
  in again in the browser.
- While the store is switched on, the old vault is closed: no path reads or writes a credential
  in it, and the token relay is not used. Moving to the store is one cut-over, which removes the
  old vault's sign-in tokens once the store's copy of each is verified.
- The store's rules in full are in `scripts/secret_store/README.md`; they apply to every brain
  that switches the store on.

## Allowed operations and permissions

Read `/memory/projects/credential-management/RULES.md` before changing credential storage.

- Initialise and authenticate the approved vault.
- Start, unlock and lock the Vault Agent.
- Add or replace fields through hidden input or standard input from an authorised producer.
- Inject selected text fields only into an authorised child process (never the master passphrase).
- Read and atomically replace rotating JSON credentials through `BrokerOAuthStore` / `PortableVaultJsonStore` via the agent.
- Change the vault passphrase after authenticating with the current passphrase.
- List the entry names held in this computer's vault (`list`): names and their count only, never a field name or value.
- Log aliases and results only; never expose values or decrypted payloads.

## Required inputs

- The recovery passphrase, entered interactively by the owner through a hidden prompt; never as an argument, a file or an environment variable.
- The vault path: `/memory/projects/credential-management/data/credentials.vault` by default (the scripts find the brain root by walking up to `CONTRACT.md`), or `--vault` / `PORTABLE_VAULT_PATH`.
- For each operation: the entry name and field names from the credential registry, and for consumers the `--map ENV=field` list and the command to run.
- The `cryptography` Python package.

## Data sources

- The encrypted vault file, the only store of secret values, excluded from Git.
- `/memory/projects/credential-management/data/credential-registry.json` for non-secret entry and field names.
- The per-login Vault Agent broker for unlocked reads and rotating-JSON writes.

## Cryptographic design

`scripts/portable_vault.py` derives a 256-bit key from the recovery passphrase using scrypt with `N=2^17`, `r=8`, and `p=1`. It encrypts and authenticates every complete vault snapshot with AES-256-GCM, using a fresh 16-byte salt and 12-byte nonce for every write. The header is authenticated as associated data, and writes use an atomic same-directory replacement. On Windows, best-effort user ACLs are applied after write.

Install Python dependencies on each device:

```powershell
cd <brain-root>   # the folder holding CONTRACT.md (brain_root in /memory/OWNER.md)
python -m pip install -r shared/skills/manage-credentials/requirements.txt
```

## Initialise the vault

Run this yourself. Enter a unique recovery passphrase of at least 20 characters twice and store it securely outside this repository.

```powershell
cd <brain-root>   # the folder holding CONTRACT.md (brain_root in /memory/OWNER.md)
python shared/skills/manage-credentials/scripts/vault_credentials.py init
```

An agent can start `init --window` instead, so the person types the passphrase in a small window,
not a terminal (see Password windows under Store credentials).

The default file is `/memory/projects/credential-management/data/credentials.vault`. It is explicitly excluded from Git. To use another location, add `--vault "D:\secure\credentials.vault"` or set `PORTABLE_VAULT_PATH`.

Verify the passphrase and authenticated vault:

```powershell
cd <brain-root>   # the folder holding CONTRACT.md (brain_root in /memory/OWNER.md)
python shared/skills/manage-credentials/scripts/vault_credentials.py check
```

List the names of the entries this computer's vault holds, in alphabetical order, then one line with their count. It unlocks the way `check` does and never prints a field name, value, token or passphrase; when the vault cannot be unlocked it prints nothing, gives a one-line reason on stderr and exits non-zero:

```powershell
cd <brain-root>   # the folder holding CONTRACT.md (brain_root in /memory/OWNER.md)
python shared/skills/manage-credentials/scripts/vault_credentials.py list
```

There is no password reset or recovery bypass. Loss of the passphrase means loss of vault contents.

## Start and unlock the Vault Agent

The Vault Agent runs as the tray app with no PowerShell window. Grey icon = locked; red icon = unlocked. At startup it asks whether to unlock.

```powershell
cd <brain-root>   # the folder holding CONTRACT.md (brain_root in /memory/OWNER.md)
python -m pip install -r shared/skills/manage-credentials/requirements.txt
powershell -NoProfile -File shared/skills/manage-credentials/scripts/install_vault_agent_login.ps1
pythonw shared\skills\manage-credentials\scripts\vault_tray.py
```

Tray menu: Unlock… / Lock / Status… / Quit. After reboot/login the Startup shortcut (and the logon task, when one could be registered) starts the tray app automatically.

A start that finds the agent's lock busy retries for 10 seconds before it concludes another agent is running. When a healthy agent already answers, the second tray ends quietly with no dialog. Every other start failure is shown with its real cause. The tray has no console, so each start, quiet exit and failure is also written to `%USERPROFILE%\.portable-ai-brain\vault-agent\tray.log` (never secret material; the file is cut back once it passes 64 KiB). When the icon is missing after login, read that file first.

**A newer skill on disk (from 0.6.0).** The tray runs for days, so the rules it loaded at start can fall
behind the skill on disk: a store commit a newer version allows (a new request file, a new record) is
refused by the running agent while a fresh process accepts it. The tray looks at `metadata.version`
every minute (`scripts/agent_update.py`). It acts on a newer version only once it has been seen on two
looks in a row and `VERSION-LEDGER.json` records it with the fingerprint of the files as they are, so
a checkout still being written is never started. It then runs `vault_tray.py --self-check` in a child
process (every module imports, those the store loads only when used included, and the agent is built
as a start builds it; no keychain, repository, lock, pipe or credential is opened), and:

- with the secrets store on, the agent holds no passphrase, so the tray restarts itself on the new
  code, with the arguments it was started with, but only while the agent is idle: no request in
  flight and no sign-in refresh between its begin and its end (a restart there would leave that
  sign-in uncertain). Busy, it waits for a later look. The agent is fenced in the same step as the
  look, then shut down, then the new tray starts; nothing is asked of the owner;
- with the vault (store off), a restart would drop the unlock, so it only shows a tray message once:
  quit the tray, start it again and unlock it;
- when the self-check fails, the running agent stays as it is, the message and `tray.log` name why,
  and the same files are not tried again; a change to them is.

Until then, a refusal from an agent behind the skill on disk says so: it names both versions and what
will really happen (a restart only where a tray that restarts itself runs and the new version
starts). `vault_agent.py serve` on macOS and Linux has no tray and does not restart itself: restart
it. A computer whose own checkout is behind (another person's newer version wrote the commit) is not
helped by this: bring that brain up to date (`sync.py`), and its tray follows within a few minutes.

### On macOS

From 2.4.0 a Mac runs the installed copy as Windows does (see "The installed copy" below): `first.py`
once from the checkout, then the join line. The tray is a menu-bar icon with the same eight items
(Unlock…, Lock, Status…, Open the admin page…, Install update…, Go back to …, Check for updates,
Quit); its dialogs are macOS's own (`osascript`, no System Events, so no consent prompt), and a menu
item never waits on the menu bar's thread. Unlock… opens the hidden-entry window in a child of the
copy, brought to the front. The login item is the LaunchAgent
`~/Library/LaunchAgents/com.portableaibrain.vaultagent.plist`, written by every switch and rollback: the
copy's `bin/python3.13 -I -S -B <root>/start.py tray`, with `PATH` the tools' folders recorded in
`<root>/runtime/tool-path`, so a tray started at login finds the same `git`, `gh` and `ssh` as the
terminal. `brain-vault` runs inside the installed copy (see "The brain-vault command"). Without an
installed copy a Mac keeps the checkout behaviour of 2.3.x: `setup_store.py` starts `vault_agent.py
serve` and writes a login item for it; once installed it writes none. The update window is the
installer's Tk window when Tk works from the copy's Python, else a native dialog. The words windows need
tkinter: on a Homebrew Python, `brew install python-tk@3.X` for its version.

### On Linux

There is no tray and no installed copy on Linux: the agent runs as `python3
shared/skills/manage-credentials/scripts/vault_agent.py serve`; `setup_store.py` starts it in a session
of its own (its output goes to `tray.log` in the runtime folder, `~/.cache/PortableAIBrain/vault-agent`
unless `XDG_RUNTIME_DIR` is set), unlocks the old vault with `vaultctl.py unlock` in the terminal, and
stops it with SIGTERM, on which it shuts down as the tray's Quit does. `start.py` and `first.py` say
"this computer is neither Windows nor macOS" and name the checkout.

The agent starts only where its runtime folder can be proved private to the user. On macOS that is
APFS or HFS+ without "ignore ownership" (the default of removable drives); the mode is set to 0700 or
0600 and the extended access list (`ls -le`) is removed and proved gone. On Linux it is the ext family
and tmpfs. Every other system refuses. The macOS proof is checked on every system with the C library
replaced (tests/test_state_private_mac.py); its real calls run on a Mac with `python3
tests/run_all.py --pattern test_state_private_posix.py`, which is run on a Mac before the first person
uses the agent there (TASK-alec-2026-0365).

Before prompting for the recovery passphrase, check the tray colour or run `python shared/skills/manage-credentials/scripts/vaultctl.py status`. If already unlocked, reuse that same tray agent and do not prompt again.

### Access from a sandboxed Python process

The tray broker publishes its discovery record at `%USERPROFILE%\.portable-ai-brain\vault-agent\agent-state.json` (until 1 October 2026 it was under `%LOCALAPPDATA%\PortableAIBrain\`). The file contains broker authentication material, is restricted to the current Windows user, and must never be displayed, copied into the repository, or logged.

A restricted or sandboxed process may be able to see this file while being unable to read it. In that case, `vaultctl status`, `BrokerOAuthStore`, or an integration client may misleadingly report that the Vault Agent is not running even when the tray icon is red and unlocked.

A process started by a packaged Windows app (MSIX), such as the Claude desktop app, sees the app's
own view of `%LOCALAPPDATA%`, which hides files the tray writes there. That is why the runtime folder
is in the user profile outside AppData: sessions in such an app read the running tray's state file
like any other process. Still, never start the tray or `vault_agent.py serve` from a session: start it
from your own terminal or the login shortcut. The client refuses a state file whose process has ended
rather than connect with a dead agent's key, and the agent survives a client with a wrong key.

The state file belongs to the running agent. An agent that stops removes it only when it names
its own process; a running agent writes it back within a few seconds if it goes missing; and a
second tray started by mistake leaves it alone. Until 16 November 2026 the skill's own test run
could remove a running tray's state file, which left the tray looking unlocked while no script
could reach it.

`vaultctl.py get-access-token` returns the access token stored on this computer and never
refreshes or syncs. For an entry shared through the token relay, use the provider's client, which
takes the newest shared token first.

Use this recovery sequence:

1. Keep using the existing tray agent and do not ask for the passphrase again.
2. Confirm only that `agent-state.json` exists and whether it is readable; never print its contents.
3. Retry the exact Python consumer command in the approved current-user execution context outside the restricted sandbox. This is access to the already-authorised local broker, not permission to broaden the consumer's external operations.
4. Run `python shared/skills/manage-credentials/scripts/vaultctl.py status` in that same context. Continue only when it reports the existing agent as unlocked.
5. If the discovery file is genuinely absent or the broker remains unreachable in the current-user context, have the owner quit the tray, restart it, and unlock once. Do not attempt to reconstruct the broker auth key or connect to the named pipe without the broker client.

Python integrations should use their established client, which will select `BrokerOAuthStore` automatically. For example, the HighLevel client in `/library/skills/gohighlevel-access/` uses `HighLevelConnection.from_environment()`. Connector code that needs the rotating JSON store directly may use:

```python
from portable_vault import PortableVaultJsonStore

store = PortableVaultJsonStore(
    entry="ghl-agency-oauth",
    field="oauth_token_json",
)
record = store.load()
```

Keep decrypted records in process memory only. Never print the record, tokens, broker state, or child environment. For a safe connectivity test, report only success, the credential alias, and non-secret structural facts such as whether the result is a JSON object.

## Store credentials

Use the canonical entry and fields from `/memory/projects/credential-management/data/credential-registry.json`:

```powershell
python shared/skills/manage-credentials/scripts/vault_credentials.py put-entry `
  --entry xero-oauth `
  --secret client_id `
  --secret client_secret `
  --empty-json oauth_token_json
```

With an unlocked agent, `put` / `vaultctl secret-put` can store fields without a second passphrase prompt. Use `--empty-json` for rotating OAuth records that an authorised connector will populate.

### Password windows (`--window`)

`init --window` and `put-entry --window` ask in a small masked window instead of a terminal, so an
agent can start them and the person only types or pastes. One script, `scripts/secret_window.py`
(Python's own tkinter), serves Windows, macOS and Linux. The window stays on top; Enter is OK,
Esc or closing it is Cancel, which exits with code 1 and `Cancelled; nothing stored.`

- `init --window` asks for the new passphrase twice and refuses, inside the window, fewer than
  20 characters or a mismatch. There is no reset.
- `put-entry --window` shows one masked field per `--secret`. With the Vault Agent unlocked, each
  field is stored through the agent (`set_text`, and `set_json` with an empty object for each
  `--empty-json`) and no passphrase is asked; that path writes field by field. With the agent
  locked, the window asks for the vault passphrase too and the whole entry is written at once.
  With the agent unlocked and only `--empty-json` fields, no window opens.

Values are never printed, logged, or put in the command line or the environment; the output names
only the entry and its fields. Where tkinter is missing or there is no display, the command fails
at once and says to install python-tk (macOS with Homebrew: `brew install python-tk`) or to run
the terminal command without `--window`. Without `--window` both commands behave as before.

Delete an obsolete complete entry only after the owner explicitly requests it:

```powershell
python shared/skills/manage-credentials/scripts/vault_credentials.py delete-entry `
  --entry obsolete-entry
```

Delete one obsolete field and keep the rest of its entry, for example a client secret that now
lives in a shared entry, the same way:

```powershell
python shared/skills/manage-credentials/scripts/vault_credentials.py delete-field `
  --entry example-entry --field obsolete_field
```

Both deletions are the owner's own act: each asks the owner to type what is deleted, then for the
vault passphrase, in a terminal. Neither goes through the unlocked Vault Agent, so an agent or a
script cannot delete on its own. `delete-field` refuses the last field of an entry.

## Run an authorised consumer

Prefer the unlocked agent. Mapped fields are injected; the master passphrase is never exported:

```powershell
$env:XERO_TOKEN_STORE = "vault"
$env:XERO_VAULT_ENTRY = "xero-oauth"
$env:XERO_VAULT_FIELD = "oauth_token_json"

python shared/skills/manage-credentials/scripts/vaultctl.py run `
  --entry xero-oauth `
  --map XERO_CLIENT_ID=client_id `
  --map XERO_CLIENT_SECRET=client_secret `
  -- python library/skills/xero-access/scripts/xero_connect.py
```

Equivalent: `vault_credentials.py run` (also prefers the agent; interactive passphrase only for one-shot mapped-field injection when the agent is unavailable).

## Deprecated session command

`vault_credentials.py session` is emergency compatibility only. It opens a mapped-field shell with `-NoProfile` on Windows and does **not** export `PORTABLE_VAULT_PASSPHRASE`. OAuth refresh requires the Vault Agent.

## Use rotating JSON storage

```python
from portable_vault import PortableVaultJsonStore  # prefers BrokerOAuthStore

store = PortableVaultJsonStore(entry="xero-oauth", field="oauth_token_json")
with store.rotation_lock():
    current = store.load()
    store.save(updated_token_record)
```

Library consumers do not prompt. They require an unlocked Vault Agent (or an emergency in-process passphrase that must not be placed in child environments). `rotation_lock()` protects the complete local read-refresh-write sequence.

## Running without a terminal

`run` never waits for input nobody can give. When the unlocked Vault Agent answers that an entry
or a field does not exist, `run` fails at once with that message: it does not fall back to a
passphrase prompt, which could only find the same vault lacking the same field. When the
passphrase is needed and there is no terminal to ask for it (a scheduled run, an agent's
shell), every command fails at once and says to unlock the tray app.

## Share a rotating sign-in between brains (token relay)

Some providers issue a new refresh token at every refresh and retire the old one. When several
people's brains use the same sign-in, the token relay lets each of them refresh without one
computer being the refresher for all. It is off until an owner sets it up, and it is governed by
the *Credential policy* above: without a relay, one writer per sign-in.

**What it is.** One private store all the sharing brains can reach – a private GitHub repository,
read and written through the `gh` command line each brain is already signed in to – holding one
file per shared vault entry. The file carries the current token bundle, encrypted with the relay
key (AES-256-GCM), a version number and a lease. The store never holds the relay key or the
provider's client secret, so the file is useless to anyone who takes it.

**How a refresh goes.** A brain whose token is about to expire reads the file. If another brain
has already refreshed, it adopts that token and is done. Otherwise it writes a lease into the
file; the store refuses the write when someone else wrote first, so one brain holds it. It
refreshes with the provider, saves the new token in its own vault, writes it to the file and
clears the lease. Only a lease holder changes the tokens in the file; any other save changes
other data only.

**It refuses instead of guessing.** A listed entry is not refreshed when the store cannot be
reached, the file is missing, the file is older than this computer's copy, the file does not
decrypt, or the relay key is absent. A token saved locally whose write-back failed is pushed at
the next use; if another brain has moved on meanwhile, the shared token wins and a warning says
so.

**Limits.** Everyone sharing an entry holds the client secret and a working token, so the relay
suits trusted partners and cannot make anyone read-only. A brain that crashes while holding the
lease blocks the others for the length of the lease (`lease_seconds`, 300 unless set, 120 to
900). Only the field `oauth_token_json` is relayed. A client must pass its token keys to the
store and skip the provider when the token is already fresh; the Xero and HighLevel clients in
the skill library do.

**Where the config is found, and failing closed.** `token-relay.json` is looked for beside the
vault the unlocked Vault Agent serves, then beside the named or default vault, then (when that is
the default vault, as in a session copy whose own memory holds no vault) beside the default vault
under `brain_root` in `/memory/OWNER.md`; the first that exists is used. `token_relay.py status`
names it in each row, and the Xero vault store prints `Token relay config: <path>` (or where it
looked) on stderr. When none is found and the stored token carries a relay version, a refresh or
a new authorisation is refused with the places looked in, and nothing is sent to the provider.

### Set it up (the owner, once)

1. Create a private repository for the relay and invite each person who shares the sign-in.
2. Beside the vault file, write `token-relay.json`:

   ```json
   {"backend": "github", "repository": "<owner>/<name>", "entries": ["<vault entry>"], "lease_seconds": 300}
   ```

3. With the Vault Agent unlocked, in your own terminal:

   ```powershell
   python shared/skills/manage-credentials/scripts/token_relay.py key-new
   python shared/skills/manage-credentials/scripts/token_relay.py seed --entry <vault entry>
   python shared/skills/manage-credentials/scripts/token_relay.py status
   ```

   `seed` pushes this computer's token as version 1 and refuses when a file already exists.
   `seed --replace` overwrites the shared file with this computer's token at a higher version;
   use it after replacing the relay key, or when the file is damaged. An entry listed before
   its first sign-in signs in locally with a warning; run `seed` straight after.
4. `key-export` prints the relay key to a terminal only. Put it and the provider's client id and
   secret in a password manager entry shared with the other person; never in chat, e-mail or a
   repository.

### Join it (each other person, once)

1. Accept the invitation to the relay repository and check `gh auth status`.
2. Write the same `token-relay.json` beside your vault file.
3. Store the client id and secret in the vault entry as usual, with an empty `oauth_token_json`
   (`init-json`), then `token_relay.py key-import` (a hidden prompt).
4. `token_relay.py status` shows the shared version; the first use of the sign-in adopts it.

### Remove a person

Remove them from the relay repository, then refresh once from any remaining brain (each client's
manual refresh does it). Their copy of the refresh token stops working; an access token they
still hold runs until it expires. After an exit that was not friendly, replace the client secret
and the relay key (`key-new --replace`), authorise again, run `seed --replace`, and give the
others the new key.

A computer whose local token was cleared takes the shared one again at its next use. With
`--vault`, the relay commands refuse a vault other than the one the running Vault Agent serves;
the JSON store itself does not make that check.

`status` prints, per entry, the shared and local versions, the lease and whether a local change
is still unpushed; never a secret.

## Synced secrets store (opt-in)

An alternative provider keeps secrets as encrypted, signed files in private Git repositories, with
each computer's keys in the operating system's keychain and no passphrase. Its code is in
`scripts/secret_store/`, its commands are `scripts/brain_secrets.py` and `scripts/migrate_to_store.py`,
and `scripts/secret_store/README.md` describes the rules, files, roles, commands and recovery. The
*Credential policy* names it an approved provider (`PROPOSAL-synced-secrets-store`); the vault rules
above apply to a brain until its owner switches the store on (`config/secret-store.json` in the
owner's memory folder for this skill, `enabled` true). `CREDENTIAL-PATHS.md` in this folder lists every path that reads, writes, spends or
copies a credential, and `tests/test_credential_paths.py` fails when a script gains a caller of the
agent or the vault that the list does not name.

With the store on the old vault is closed: no path reads or writes a credential in it.

- `vault_agent.py serve` and the login tray build their agent through one function: with the store on
  it serves the store and shows no unlock window. A Vault Agent that was started before the store was
  switched on still has the old vault as its backend; it refuses every credential request, and
  `vaultctl.py` (except `unlock` and `lock`), the broker client and the vault stores refuse it, with
  "the Vault Agent was started before the secrets store was switched on; restart it". Restart the agent.
- Opening the vault with the passphrase is refused ("the secrets store is on; start the Vault Agent"),
  for every `vault_credentials.py` command and every connector's passphrase fallback. Only the Vault
  Agent opens it, for the migration and rollback operations, while the migration lock is held.
- A connector's plain token file is refused.
- A store configuration that cannot be read, has unknown keys, or is enabled without a person stops
  the Vault Agent at start (exit code 2, with the reason on stderr). It never falls back to the old vault.
- The token relay is ignored: no relay is built, whatever `token-relay.json` lists, and the store's
  journal decides every refresh. `vaultctl.py status` shows a line "Token relay: ignored while the
  secrets store is on (<path>)" when such a file is still found.
- The Vault Agent rebuilds the personal recovery package on a timer, at least every 6 hours, with no
  credential request: it pulls the stores, then rebuilds a package that is stale or no longer matches
  the policy. If a check fails, `vaultctl.py status` shows "Package timer: ..." and the failure is
  written to a `.upkeep-error` file beside the checkpoint on this computer. The daily due check reads
  that file and reports it; the next timer run retries, and a success clears the file.

### How fresh a read is

A read of plain (static) fields is answered from this computer's last verified copy when that copy is at
most ten minutes old, so it waits for no fetch. The agent pulls the stores every five minutes for it. A
field changed on another computer is therefore seen here within about five minutes; one changed on this
computer is seen at once. When the copy is older, or lacks the entry or a field, the read pulls first. A
sign-in and its grant fields (`client_secret` among them) keep the strict limit of 30 seconds. `vaultctl.py status` still asks the
secrets repository; the state checks before a request ask for the brief status, which never does.

### One command per person: setup and invitation

`python setup_store.py [--join TEAM_REPOSITORY_URL]` does the cut-over below on a person's own
computer, and joins a team store: it brings the brain up to date, installs the requirements, reads the
person's GitHub login through `gh`, has the Vault Agent unlocked on the old vault (the tray's own
passphrase window on Windows, the terminal on macOS and Linux), switches the store on, runs `init` (the
recovery words in their window) and the migration, and restarts the agent: on Windows once the person
has quit it from its tray icon, elsewhere by stopping it itself (see *On macOS and Linux*). With `--join` it also accepts
the GitHub invitation, adds the team repository to the configuration, takes the team fingerprint
pasted from the administrator's message, requests enrolment, shows the four words to send back and
waits until the administrator has enrolled and admitted the computer. Each step says how long it took,
and a step already done is skipped, so the command is simply run again after an interruption: the
migration counts as done only when the newest record of this vault names no sign-in it could not move
and is newer than the vault. Setup never copies the old vault over entries the store already holds:
after a migration that stopped part-way it stops and says so, and the person decides which copy of
each entry is current before running `migrate_to_store.py --replace` themselves.

A person's second computer finds their store already made on GitHub. Setup then adds the computer to
it instead of creating one: on a computer that already has the store the person runs `python
brain_secrets.py add-computer`, which prints the personal fingerprint and waits; setup takes the pasted
fingerprint, requests enrolment, and both screens show the same four words. The second computer's own
old vault is left as it is and never copied over the store, which may be newer.

With a team store this computer administers, `brain-vault add-computer` run from a terminal also enrols the
new computer there. On its first run the personal words window says, before "They match" can be pressed, that
the press also enrols the computer in the team store with everything the login can read there; the team step of
that same run then asks nothing more, no typed login, and says in one line what it is doing. From 2.3.0 a rerun,
a resume after a stop, and "Enrol your new computer" on the admin page show the Allow window where the typed
login stood (described below): on a resume it names the new computer by its keys, with no words; on a rerun the
words are in it. On a computer that is not a team administrator, `add-computer` enrols the new computer in the
personal store and then says that the team step is an administrator's invitation; once that invitation has gone
through, the next `add-computer` says the new computer is done and forgets its record. To give up a new computer
that waits for the invitation (lost, or never invited), run `brain-vault add-computer --forget COMPUTER`: after
its own Allow window it removes that computer from your personal store, lists what it could read, and the next
`add-computer` starts fresh. It takes only a computer that is in your personal store and not yet in the team
store; a computer the team store holds is removed by an administrator (`brain_secrets.py team-remove`).

`first.py --fresh --origin URL --commit ID --expect VERSION:FINGERPRINT` (2.6.0) installs the vault for a person who has none,
from a temporary checkout of the original at that commit and on its own CPython 3.13. It looks for no earlier vault or store,
moves nothing and leaves what it could have found where it is; the commit must be on the origin's `main`. It is a part of the
one-line join, which is not offered yet.

On an administrator's computer, `brain-vault invite --login L --template T` (the template's id, such as `t-google`)
invites the person on GitHub and prints the one message to send them (2.5.0): the join line, `brain-vault join --login L
--team URL --team-fingerprint F --join ID`, with the installed command's full path on a Mac and on Windows, and, for a
computer that has no vault yet, the install line `first.py --expect VERSION:FINGERPRINT`. That pin is the
administrator's own version: the installer compares it with what the person's repository holds before it builds anything,
so the person types neither the address nor the version back, and another version is refused with what to do. Then it
waits: it answers their request, shows the four words to compare with the
words they send back, enrols the computer and admits the person to their first groups, or to their first templates
once the team has switched (see *Sharing, requests and the switch to templates*). The person pastes the line and is
asked nothing; if it stops, the same line continues and says what was granted so far. The message carries the pin on
a Mac only: on Windows its install line still asks for the address and the version, until a fresh Windows account has
tried the pinned one. On a Mac the join stops and starts
the tray itself (2.5.0). For a person already in the
team store the words are in the Allow window, and the new computer keeps what the person already has: an
invitation never adds an existing person to a template without a request and that window. The fingerprint and the four words are not secrets, so a message app carries
them; the person's passphrase and recovery words never leave their own windows. Both ends must finish
within the enrolment's ten minutes once the request is written, the comparison of the words included;
an expired request is replaced by a new one (with new words where a words window is shown). `invite` answers only the request it chose
for that login: if the request changes between choosing and answering, the attempt is let go. A run
stopped between enrolment and admission is finished by running `invite` again.

Before a computer is enrolled (from 0.8.0), the words window and the terminal name the person's login
and the computer's name. When the person is already in the team (from 2.3.0), one Allow window takes the place of
the typed login: it names the person and whether they are an administrator, their computers in the team store
now, the new computer, the team store, and what it will read (their templates and the number of credentials
shared with them directly), with the four words to compare in it. Refuse is the default; Allow works only once the
window has the focus and the pointer has moved over it, after a moment. Refuse, Enter, Escape or closing the window enrols nothing.
Just before the commit the store checks again that the request has not expired and that what the computer
would get has not changed; if it has, nothing is enrolled. `invite`, `enrol-approve`, `add-computer` and the
admin page all ask this way; the admin page opens the window on this computer and shows no button for it.

A colleague's second computer (until stage 2b) joins the team store through an invitation, as their first
did, with two lines pasted on the new computer. On their first computer they run `brain-vault add-computer`
and paste its line on the new computer first: that enrols it in their personal store. An administrator then
runs `brain-vault invite --login L --template T` and sends the message it prints; the colleague pastes it on the new
computer, which is asked nothing. The administrator compares the words the new computer shows in their Allow
window, with no typed login. One click for a colleague's second computer comes with stage 2b. While the
invitation has not happened, `brain-vault add-computer --forget COMPUTER` on the first computer gives the
new computer up (above).

The rehearsal (rehearsal/README.md) is not part of a person's setup: it tests a new version of the
store's code with throwaway secrets, and whoever changes that code runs it on that commit before the
first real cut-over with it. A person setting up a computer on code already rehearsed does not.

### The cut-over

The move to the store is one run, not entry by entry, in this order (`setup_store.py` runs these
steps):

1. With the store off, start the Vault Agent and unlock it on the old vault.
2. Switch the store on. Do not restart the agent: it still serves the old vault, for the migration
   only.
3. `python migrate_to_store.py --dry-run` lists the entry and field names.
4. `python migrate_to_store.py` takes the migration lock beside the vault (`<vault>.migration.lock`,
   naming its process and start time), makes a verified backup, copies every entry and reads each back.
   A verified sign-in has its tokens removed from the old vault and is named in the migration marker
   (`<vault>.migrated.json`). A sign-in that fails its read-back has its store copy removed in the same
   run; the vault entry stays as it was, the run names it and exits non-zero. Nothing is served from two
   places.
5. Restart the Vault Agent so it serves the store. A sign-in the run reported as not moved is then
   signed in again in the browser; the sign-ins it moved need nothing.

What fails closed: the agent's scrub, its two static restores and its marker operation, and its opening of the old
vault with the store on, need a live migration lock; an absent, unreadable or stale lock (its process
gone, or older than six hours) refuses, and a second migration cannot take a held lock. The legacy
paths refuse every sign-in named in the marker, store on or off.

Rollback goes the same way round. With the store off, start the Vault Agent on the old vault and unlock
it. Switch the store on without restarting the agent. Run `python migrate_to_store.py rollback --dry-run`,
then `python migrate_to_store.py rollback`, then switch the store off; the agent then serves the old
vault. The rollback also runs under the lock. It restores static secrets only, from the store's current
value, and clears the marker. It walks every static entry of the store, so an entry or field created
after the migration comes back too, a static field under a migrated sign-in's name included. Its order:
the ordinary static fields, then the fields under a migrated sign-in's name (an agent operation that
takes only names the marker holds and leaves the marker as it is), then, only when every restore
succeeded, the marker is cleared as its last step. It never clears the marker early and never scrubs a
restored value, so a failure or a stop leaves the marker exactly as it was. The store
keeps each static field's kind (text or JSON) beside its value, and the rollback restores each field
at that kind and nothing else. It names each entry it restored and each it could not (a field with no
recorded kind, a token, or a sign-in the store still holds under that name); one it could not ends
with exit code 5 and the marker kept, so it can be run again. A field with no recorded kind occurs
only in a store made before kinds were kept: store that entry again, then run the rollback again. It never
writes a token out of the store, so every migrated sign-in needs a browser sign-in after a rollback.

### Recovery and replacing a sign-in

- `brain_secrets.py recovery-package [--team]` writes the personal or the team recovery package now. If
  the folder cannot be written it warns, records the upkeep error and exits 1.
- `brain_secrets.py restore [--team] --package FILE --target FOLDER` recovers a store into a new or empty
  folder. The recovery words are typed only into the masked window; the package's age is reported. Wrong
  words, a damaged package, a non-empty target or a cancelled window write nothing.
- `brain_secrets.py replace-signin ENTRY [--field F] [--group G] [--even-if-working]` ends an uncertain
  sign-in. It runs only on the sign-in's refresher, by an administrator of the repository, and only when
  the last refresh is uncertain unless `--even-if-working` is given. The shared settings are kept in an
  encrypted hand-over file beside the journal, one commit deletes the sign-in and retires both ids, and
  the next browser sign-in under the same name gets the kept settings. A failed commit or push leaves
  the sign-in as it was; `status` reports a hand-over file whose sign-in was never completed.
  A team sign-in whose refresher is not an administrator is ended by deleting that one sign-in. On
  the refresher, with the last refresh uncertain, the command changes nothing and exits 3: the sign-in
  stays blocked there, because its uncertain journal record refuses every refresh, offline, from a stale
  copy and across restarts. The message names the administrator's step: delete the sign-in on their own
  computer with `brain_secrets.py delete --entry E --field F --group G` (one commit retiring the ids of
  that sign-in's oauth and grant objects; the entry's plain fields and its other sign-ins stay), sign in
  again in the browser there and hand the new sign-in back with `handover-release` and
  `handover-accept`. No settings are carried over that way; choose them again when signing in. On that
  refresher `--even-if-working` is refused: a working sign-in moves to an administrator by the
  cooperative handover. An administrator who is not the refresher is refused, and the message names the
  same `delete --field` command. The old refresher's next operation discards its record of the exact
  retired grant; a refresh answer that arrives after the deletion is never published and never retried.
- `brain_secrets.py delete --entry E [--field F] [--group G]` asks for the entry name to be typed again.
  With `--field` it deletes exactly the sign-in `E` holds under `F`, by an administrator only, in the same
  one commit `replace-signin` makes; a field that names no sign-in is refused and nothing is written.
  Without `--field` it deletes the whole entry: its plain fields and every sign-in under it, and the
  prompt says so when the entry holds both.
- `brain_secrets.py unfinished [--team] [--apply ID | --discard ID]` lists the pending writes kept on this
  computer by write id, entry and time, never a value. Every typed value (`put`, plain or grant fields, and
  the agent's `set_text` and `set_json` of a static or grant field) is kept in one encrypted pending-write
  record, written after the change is verified and before its local commit; it is removed once the write is
  confirmed. A crash or a failed push keeps it, and the next operation writes it again when every object it
  was built on is unchanged, removes it when the store already holds that very write, and otherwise marks it
  held: `--apply ID` writes the kept values over the present ones, `--discard ID` removes them (type the id
  to confirm). A typed value is recorded whatever its field is called; a browser sign-in, the migration, a
  refresh and a settings save make no record, so a provider's token answer never enters one. A refused
  commit is named by a fixed rule code and the commit id, never by text from the commit.

### A failed refresh

Every token-endpoint call goes through `token_endpoint.post_token`, a new connection each time, never
retried. A failure is one of three sorts:

| Sort | When | What happens |
|---|---|---|
| Not sent | the connection, proxy tunnel or TLS handshake failed before any byte of the request | the journal record is removed; the next attempt refreshes normally |
| Refused | the provider answered HTTP 400 or 401 with an OAuth error body | the record is removed; `invalid_grant` raises the connector's sign-in-needed error, and a browser sign-in is allowed |
| Uncertain | anything else after the request was written: a time-out, a reset, HTTP 5xx, any other 4xx including 429, an unreadable answer | the record stays `calling` and the sign-in is blocked, never retried with the old token; end it with `replace-signin` |

### Share one of your own logins

A member may share their own login to a provider's web pages (their user on Meta Business Suite, Google
Ads, HighLevel or a WordPress admin, kept in their personal store) with another member, without an
administrator:

```powershell
python shared/skills/manage-credentials/scripts/brain_secrets.py share --entry "Ads login" --with OTHERLOGIN
```

The entry is sealed to every computer the other member has in the team policy and written as a share
file of the team repository, signed by the sharer's computer. The other member lists what is waiting
with `share-accept` and takes one with `share-accept --file PATH [--as NAME]`, which writes it into
their personal store and removes the file. A shared login cannot be taken back once read: to end it,
change its password at the provider. An entry the team credential relay holds is refused: the team's
app credentials are given to a person or a template only through the relay, by an administrator or by an
administrator's approval of a request. From 1.4.0 the admin page no longer offers this copy: a credential
is shared from the page by moving it to the team vault or the relay (Move screen) and sharing it there, so
nobody else's personal vault holds a copy. Shares already waiting are listed at the top of the receiver's
Credentials screen, with one **Accept**.

## The team credential relay

Shared app credentials (OAuth clients and grants, developer tokens, the Meta System User token, the
WordPress application passwords) are held by the team credential relay, a small service of the team's
own (repository `brain-relay`), and used through it, so no member's computer ever holds one. The design
is the owner's `team-credential-relay.md`; the brain's side is `scripts/team_relay/`.

- Each computer has a relay signing key in the same keychain as its store keys. `relay-enrol` makes it
  and writes an enrolment (a public key, signed by the computer's store key); an administrator adds it
  with `relay-admit --enrolment FILE` (or `relay-admit --this-computer` on their own).
- The relay document `relay.json` lives in the private repository `brain-team-relay`, checked out
  beside the team store's clone. It names the relay's address and public key, the relay's
  administrators, each computer's relay key, and each credential's record: who may use it (before the switch, groups; after it, an owner, co-managers, people and templates),
  its hosts, its allowed and denied method-and-path patterns, the ids a path may name, and whether it is
  relayed. `relay-init` writes the first one; `relay-record --credential C --file RECORD.json` sets a
  record, checked at the relay before it is pushed.
- A credential enters only fresh and only at the relay: `relay-put` for fields typed into the masked
  window (sealed to the relay's key on this computer), `relay-connect` for a browser sign-in at the relay
  itself. The relay tests it, then `relay-revoke` revokes the old grant at the provider and shows it
  dead, the store's copy is deleted with `delete --entry E --field F`, and `relay-serve` starts serving.
  Until then connectors keep using the store's copy; after it, `gads.py connect` and the like refuse.
- Moving a rotating sign-in from a personal store into the relay is the handover (from 1.0.0,
  `handover start`; `relay-move` is another name for it). It stops the old refresher before anything is
  sent, so a crash between the steps never leaves two refreshers: see *Moving credentials and handing a
  sign-in over*.
- Joining is one command for a new member: `setup_store.py --join` (from the invitation message), once
  the computer is enrolled and admitted, also accepts the read-only invitation to `brain-team-relay`,
  clones it, makes the relay key and leaves its enrolment in the team repository; the administrator's
  `invite` adds it to relay.json and sends that invitation itself: read only where the repository belongs
  to an organisation, write where it belongs to a person (GitHub allows nothing else there; the relay
  still takes only relay.json commits an administrator signed).
- Before the switch to templates, the assignment ticks are on the Groups screen of the credential admin
  page (see *The credential admin page* below); `relay-page` is kept as another name for `admin-page` and
  opens the same page. A tick gives a person a credential (through the credential's own group), a group a
  credential, or a person a group; each is signed here and pushed, and the relay serves it within a
  minute, with nothing to do on the person's side. After the switch there are no groups: see *Sharing,
  requests and the switch to templates*. Every change to relay.json – a tick, an admission, a `relay-*` command – is one step under a
  lock on the clone: pull, check against what GitHub holds, sign, push; it counts as made only when
  GitHub's branch holds it, and a version that did not land is dropped from the clone. An enrolment or a
  relay.json that does not verify is never signed or taken as admission.
- `relay-status`, `relay-log`, `relay-disable`/`relay-enable` (`--credential` or `--person`, at once)
  and `relay-delete` are the administrator's tools; `relay-admit --waiting LOGIN/COMPUTER` admits the
  relay key that a joining computer's setup left, after a manual `enrol-approve --team`; `relay-keygen` makes the relay's own key, writes its
  recovery file sealed to the personal recovery key and sets it in Railway. `relay-status` first names
  the relay's version and commit (`relay 0.7.0 (abc123def456)`); a relay that names none is 0.5.3 or
  older, and a command that needs a newer relay refuses it with "deploy brain-relay first".
- A change to relay.json right after a team policy change (`template`, then `relay-record` at once)
  waits for the relay to pull the new policy: when the relay answers that it does not hold the policy
  the change names yet, its status is asked every 5 seconds for up to 90 seconds, the change is checked
  once more and written only when that check passes. Any other refusal stops the change at once, and
  nothing is written.
- **When the relay refuses every call with `policy-invalid` after a bad relay.json or policy version.**
  `relay-status` still answers while the relay is invalid (nothing else does) and names the last
  served commits: `policy_commit` for `policy.json` in `brain-team-secrets`, `relay_commit` for
  `relay.json` in `brain-team-relay`. The relay verifies every version of each file on the branch, so a
  bad version stays bad whatever is committed after it, a revert or a commit restoring the file
  included: only a fully valid history heals. An administrator therefore resets the branch of the
  repository that moved to its served commit, `git push --force origin <served-commit>:main` in that
  clone (administrator only), and then makes the corrective version with the usual command. The served
  commit stays on the branch, as its head: only versions the relay never served are removed. A reset to
  any commit older than the served one is refused by the relay (it never goes back behind what it
  served), and no invalid version is skipped. A relay restarted while invalid has no served pair to
  show; read the served commits before restarting it. This recovery also applies to a version signed by a key that
  the newest team policy no longer holds as an administrator's (`not-newest-admin`).
- A per-person credential (Google Workspace) shares one client, and each member connects their own
  account, used for their own brain's calls only. The administrator enters the client with `relay-put`,
  shares it as usual, and names the one account each person may connect with
  `relay-account --credential C --person L --account ADDRESS`. The member then runs
  `relay-signin --credential C`: after the notice of what the relay's operator could read (typed yes),
  the browser opens a one-time address, the member signs in, and the relay refuses any other account
  than the one named. `relay-signout --credential C` revokes the member's own grant at the provider;
  `relay-revoke-grant --credential C --person L` is the administrator's; `relay-disable --person L` also
  stops a sign-in. A person removed from the team policy loses their grants at the relay a day later.
  The admin page shows who has connected. A person's own grant is theirs alone: managing the client gives
  no right to use another person's grant.

A connector in relay mode (`google-ads-access` first) passes the method, URL, headers, body and a token
selector to `team_relay/client.py`; the relay adds the credential and filters the answer. When the relay
cannot be reached, every relayed call fails at once and names the relay's address.

## Sharing, requests and the switch to templates

From 0.9.0 a team shares credentials by person and by template, not by group. This needs relay 0.7.0 or
later; the relay must be updated first. In plain words:

- **Every credential has an owner**, and the owner may name co-managers. Access comes from four places: the
  owner and co-managers, people the credential is shared with directly, the people of any template
  attached to it, and every administrator. A **template** is a named list of people, such as "Google";
  attaching one to a credential hands its future members to the administrators: whoever they add to the
  template gets the credential, and the page says so and lists who is affected before you confirm. A
  template can be renamed or retired, never reused.
- **Looking up a credential** goes through a list kept for each person, so a credential shared with one
  person directly is found by that person with no template at all.
- **Asking and approving.** An owner or co-manager who wants to share, unshare, add a co-manager, move
  ownership, change a person's account, register a new static credential or delete one makes a
  **request** (`brain_secrets.py request make ...`, or the Requests screen). It is signed by their
  computer and lasts at most seven days. An administrator sees exactly what would change, line by line,
  before and after, and approves or declines (`request approve`, `request decline`). A request that no
  longer matches what the team now holds is refused as stale; the requester makes a new one. A transfer
  also needs the new owner's acceptance (`request accept`). An administrator's own change applies at
  once, with the same checks. Hosts and paths of a relay credential (`relay-record`) and sign-ins
  stay administrator-only; an administrator creates a shared sign-in, as before.
- **Suspend and revoke.** `suspend --login L` stops a person using or managing credentials at once, for
  all of them or for named ones (`--cid`), until an administrator runs it again with `--clear`.
  `revoke --login L --cid C` removes all of one person's access to one credential. Removing one way of
  getting access (a direct share or a template) and removing all access are two actions with two
  previews. Removing a person from the team removes them everywhere; a credential they owned passes to
  the administrator who removed them, and the provider secrets to change are listed.
- **Switching from groups to templates** is one short, announced window, done once by an administrator:
  1. **Announce.** The page writes the message to send: the time, and "update the skill first, change
     nothing".
  2. **The gate** (`migrate-templates gate`, or the Migration screen). It checks that this computer runs
     this skill version or later and that `relay-status` shows relay 0.7.0 or later. It stops here if
     not. Other computers need no acknowledgement: one on an older version refuses the new documents
     and cannot read or write the team's vault until it is updated.
  3. **Compare** (`migrate-templates compare`). It builds the new documents in memory and lists every
     difference in who can read, who can call through the relay and which account each person needs,
     using the same functions the relay uses. You accept each difference; a lost access is shown in red.
  4. **Publish** (`migrate-templates publish`). The team policy goes first, then the relay document. If
     anything moved meanwhile, the push is refused and you start again at compare.
  5. **Finish only.** If the first step landed and the relay document did not, the relay refuses every
     call (`migration-incomplete`) and never serves an older state. The one action is **Finish**
     (`migrate-templates finish`). **The migration cannot be undone.** There is no undo; groups do not
     come back. Correct anything afterwards with a new change made by the ordinary tools.
  Each credential's owner becomes the administrator who migrates, each group becomes a template of the
  same name, a person ticked on one credential becomes a direct share, and sign-in grants and
  refreshers stay as they were.

## Moving credentials and handing a sign-in over

From 1.0.0 a credential can move between your own vault, the team vault and the relay, and a
sign-in that rotates can be handed over to the relay. **This needs relay 0.8.0 or later.** Update the
relay first: on an older relay, or while the relay reports `migration-incomplete`, every move to or from
the relay and every handover is switched off, and the page and the commands say why. Moves between your
vault and the team vault do not touch the relay.

**The rule of every move (2.0.0): copy, check, switch, stop.** A move copies the credential to its new
home, checks that the new copy works, switches to it and stops. It never removes the old copy: that stays
where it was until you delete it yourself with an ordinary delete (`brain_secrets.py delete --entry NAME`,
or `relay-delete --credential NAME` for the relay), once you are sure the new copy is right. The finished
move says which command removes the old copy, and says so too when the old copy changed after it was
copied. If the computer or the page stops half way, nothing is lost: the move stays open and shows where
it stopped, and you carry on from that step (`move resume`) or drop it (`move drop`), which removes only
the new copy this move made, and only before the switch. A move that a 1.4.0 computer left half done
finishes without removing anything, and withdraws the delete request it had written for an administrator.

**Deleting a copy after a move.** When you delete either copy on the computer that ran the move, and the
other copy does not work at that moment (not verified yet, deleted, or not serving at the relay), the
delete warns you that the credential would be left nowhere and asks you to type `DELETE ANYWAY`. On the
page the relay's delete asks the same. Another computer has no record of the move and does not warn.

**Moving one credential (`move start`, `move resume`).** In plain words:

- **Your vault to the team vault.** The team copy is made from yours and checked; an administrator
  approves it (a request, unless you are one). Yours stays until you delete it.
- **Your vault or the team vault to the relay.** The value is sealed on this computer and sent to the
  relay, which tests it and then serves it. The old copy stays until you delete it.
- **The relay to a vault.** The relay never gives a value back. You type or sign in again in the new
  home and the page tests it there. The relay's copy stays until you delete it (`relay-delete`). A
  sign-in the whole team shares cannot leave the relay.
- **The team vault to your own vault.** This is a relocation, not privacy: others may already hold the
  old value. The page says so and offers to change it at the provider before it shows the credential as
  yours alone.

```powershell
cd <brain-root>   # the folder holding CONTRACT.md (brain_root in /memory/OWNER.md)
python shared/skills/manage-credentials/scripts/brain_secrets.py move start --name NAME --to personal|team|relay [--from HOME] [--credential RELAY-RECORD] [--private] [--group G] [--secret FIELD ...]
python shared/skills/manage-credentials/scripts/brain_secrets.py move resume --operation ID
python shared/skills/manage-credentials/scripts/brain_secrets.py move drop --operation ID
```

**Handing a sign-in over (`handover start`, `resume`, `recover`).** A sign-in that rotates (HighLevel
today) is moved to the relay so that the relay is its one and only refresher. At every moment at most one
side may refresh it:

1. `handover start --credential C --entry E` is used first. It stops this computer refreshing, packs the
   latest token, sends it to the relay, lets the relay test it, and only then switches the relay on and
   removes the old copy. `relay-move` is now the same command under the old name.
2. `handover resume --operation ID` is used when the page or the computer stopped in the middle: it
   carries on from the step recorded, and never sends the token again once the relay has it.
3. `handover recover --operation ID` is used only when the relay says the token may be lost (an answer
   that was never confirmed, or a test that failed after the provider rotated). The old computer stays
   stopped. The client details are sent again and you sign in once more with `relay-connect`; nothing is
   handed back.

The only time the old computer is started again by itself is when the relay shows the token was never
stored. Anything else needs an administrator's typed step. While a handover is half done the health
screen shows the sign-in as stopped on this computer, on purpose.

**Google Ads and Google Workspace sign-ins are not moved.** Their provider keeps the same refresh token
for ever, so a move would leave two live copies. The page and the command refuse and say: "This provider
keeps its refresh token, so a move would leave two live copies. Sign in again at the relay, test it, then
sign out here." Sign in again at the new home with `relay-connect` (a Workspace person signs in for their
own account), test it, and then sign out of the old one.

**Private credentials on the relay.** You may keep a credential private and still have the relay hold it
(`move start --to relay --private`, or the choice in step 2 of Add on the page). The trade-off, shown beside
the choice: the relay's operator can read it, and it refreshes centrally, so every one of your computers
can use it without holding it; in your personal vault only your computers ever hold it, and that stays
the default. A private credential:

- can be used only by your own computers, and by no one else, administrators included. Administrators see
  its name and health and may delete it, but never use it or read its value;
- has no sharing, co-managers or templates, now or later, and cannot be handed to another owner; to share
  it, create a new credential and delete the private one;
- cannot lose its owner: removing you from the team is refused until each private credential of yours is
  deleted;
- is cut off when you are suspended as a person (`relay-disable --person`, or the suspend on the page):
  your computers are refused and nobody else gains a way to use it.

**The page's Move screen.** The Move screen lists this computer's open moves and handovers, each with its
stage and only the button for the next step. Choose a credential, then where it should go; the page shows
what will happen, the privacy note where it applies, the refusal text for a provider that keeps its token,
and the private choice. It reads the relay's state again before each step, so a change made by someone
else is shown, not overwritten. Every button runs the command above with the same checks.

## The credential admin page

From 0.8.0 one local web page lets a person look after the team's credentials without an AI beside
them. It is a thin front end: every button runs one of the commands above, unchanged, with the same
checks, questions and failures as in a terminal, no stronger and no weaker. Open it on your own
computer:

```powershell
cd <brain-root>   # the folder holding CONTRACT.md (brain_root in /memory/OWNER.md)
python shared/skills/manage-credentials/scripts/brain_secrets.py admin-page
```

`brain_secrets.py relay-page` is another name for the same command. The page runs on this computer
only (127.0.0.1) and is never put on Railway or any other server.

**What it shows.** An overview (counts per home and kind, relay credentials that have ended or are
uncertain first, computers waiting, the running job, store status, skill version); one table of every
credential across the personal store, the team groups and the relay, with its kind, home, field names,
who may use it, who refreshes it and its health (`serving`, `ended`, `uncertain`, `disabled on this
computer` or `unknown`); people, with their templates, computers and per-person sign-ins; from 0.9.0 the
Templates and Requests screens; this computer's store health; and a help screen. From 1.4.0 the Groups and
Migration screens are gone (a team still on groups migrates with `migrate-templates` on the command line),
everything that already exists is chosen from a list rather than typed, the page says "type" for what it
called "kind", a Mac or Linux computer is shown `python3` command lines, and logins shared with you wait
at the top of Credentials. From 1.0.0 there is also the Move screen, and a
relay credential's last refresh time comes from the relay (relay 0.8.0), shown as unknown only where it gives none.
No secret value ever reaches the page, the address bar or a log: values are typed only into the masked
window that opens on this computer.

**What it runs.** Adding a credential step by step (kind, home, name and fields, who may use it);
`put`, `delete` (type the name to confirm), `replace-signin`, `handover-release`, `handover-accept`,
`supersede`, `share`, `share-accept`, `unfinished`, `grant-scan`, `recovery-package`, `add-computer`; the relay's `relay-put`,
`relay-record`, `relay-connect`, `relay-test`, `relay-disable` and `relay-enable`, `relay-account`,
`relay-signin` and `relay-signout`, `relay-log`; and for people `invite`, approving a waiting computer
(then `team-admit` and `relay-admit --waiting`), `team-admit` and `team-remove`, which
lists the provider secrets to change. From 0.9.0 the page also runs `template`, `request`, `suspend` and
`revoke` and the migration (next section); `team-groups` is gone and says so. A command's own
question appears on the page, and its answer is checked exactly as in a terminal. One job runs at a
time. **Cancel** acts only while a job waits for you on the page or in a window, as Ctrl+C at that
question would; while `invite` waits for the other person's computer it cannot be cancelled, and a
cancelled `invite` leaves the invitations already sent in effect. The page shows only what this
computer's identity allows; a person who is not an administrator sees their own store, sign-ins, shares
and computers.

**What stays on the command line, and why.** These have no button; the help screen shows the exact
command to copy:

- `relay-revoke`, which revokes the old sign-in at Google before the relay hears of it, so no "only if it
  is still the one I saw" check can guard it. From 0.9.0 `relay-delete`,
  `relay-serve` and `relay-revoke-grant` are on the page: each carries the credential's id, its
  incarnation and revision (and for a delete the complete list of sign-ins the page showed), and the
  relay refuses before it contacts the provider when any of it has changed.
- `relay-move`, which is now `handover start`: the Move screen runs it (see *Moving credentials and
  handing a sign-in over*).
- Commands not listed above, such as `restore`, the relay's set-up commands (`relay-init`,
  `relay-keygen`, `relay-enrol`) and the setup and migration scripts: they are run rarely, or once per
  computer, and stay in the terminal.

**The address works once and cannot be bookmarked.** The command opens your browser at an address
carrying a one-time code, spent on the first visit; a bookmark or a second tab gets nothing. On macOS
and Linux a small file in the private runtime folder opens it instead and is deleted after the first
visit or after 60 seconds. To open the page again, stop the command (Ctrl+C) and run it again. The page
also stops after 10 minutes with no mouse or keyboard use, unless a job is running.

**The start-up proof, and when it refuses.** Before it loads any key, the command checks that nobody
else on this computer can change what it is about to run: Python and its folders, the skill, the store
configuration, the runtime folder, each store clone, and Git, GitHub's `gh` and SSH. On macOS and Linux a
tool found through a link (Homebrew installs `gh` as one) runs from the file the link names, and the proof
checks that file, its folder and the real folder holding the link; a link that leads nowhere is refused
(1.4.0). It then writes its
own Git and SSH settings and checks each clone's settings against a short list. When something fails it
does not start: it prints "The credential admin page does not start:" with one line per problem, each
naming the path or setting and its repair (for example, removing another user's right to change a
folder, or a setting the clone should not have). Make each repair, or ask an administrator to, then run
the command again. When it refuses, no key has been loaded and no credential touched. Your Git name and e-mail must be
set in your global Git settings.

## The brain-vault command (2.2.0, 2.3.0)

One short command for this skill, `brain-vault`, in any terminal:

- `brain-vault version` prints the skill's version; `brain-vault <script>.py <args>` runs one of `start.py`'s cli commands (for example `brain-vault vault_credentials.py get ENTRY`).
- `brain-vault check`, `brain-vault join` and `brain-vault add-computer` are the one-command join (design `credential-one-command-join.md`); a verb this version does not have yet says "<verb> is not built in this version." and exits 2.
- `brain-vault join --login L --team URL --team-fingerprint F --join ID` (2.3.0) is the colleague's one line that `invite` prints: the GitHub login must be `L`, nothing is asked, and a stopped join continues from the same line; the join is recorded on that computer only (`enrolment/join-<ID>.json`, no secret).
- Update the computer that approves before the computer that joins: an older approver never answers a request carrying a join id, so `brain-vault join` says so; every older computer still reads both stores. A 2.1.x approver likewise never answers a 2.2.0 join request.
- **Windows.** Every switch writes `brain-vault.cmd` in the installed root (`scripts/install/launcher.py`). It names the current copy's Python and `start.py` by absolute path, never a bare `python`, and exits 2 with one sentence when either is missing. Started from a checkout, `scripts/brain_vault.py` forwards the command to the installed copy as an argument list and returns its exit code; a layout that cannot be given exits 2 and nothing runs from the checkout. The checkout refusal of a key-opening script names the `brain-vault` line, and the long `start.py` line too while `brain-vault.cmd` does not exist yet.
- **macOS** (2.4.0). Every switch writes `<root>/brain-vault`, a POSIX script (mode 0700) that runs the copy's Python with `-I -S -B` under an explicit environment (`env -i`: `HOME`, `TMPDIR`, the locale, `TERM`, `SSH_AUTH_SOCK`, and `PATH` from `runtime/tool-path`), so nothing of the terminal's `PYTHON*`, `TCL_*` or `DYLD_*` reaches the copy. The checkout's `scripts/brain-vault` hands every command to that launcher once `current.json` exists, and exits 2 with one sentence when the launcher is missing (nothing runs from the checkout); without a copy it runs `brain_vault.py` with `python3`. `brain-vault check --fix` links `/usr/local/bin/brain-vault` to the launcher when that folder is writable, else it prints the `sudo mkdir -p /usr/local/bin && sudo ln -sf ...` line to run by hand; `check` never runs `sudo`. `check --fix` also admits the tools again, records `runtime/tool-path` and rewrites the login item when it differs ("Login item current").

## The installed copy (1.1.0 Windows, 2.4.0 macOS)

From 1.1.0 the code that holds or opens a key runs only from an installed copy in
`%USERPROFILE%\.portable-ai-brain\vault\`, a folder only the owner, SYSTEM and Administrators can change
(design `/memory/projects/brain-development/designs/credential-admin-stage-4.md`); on a Mac from 2.4.0 in
`~/.portable-ai-brain/vault/`, mode 0700, owned by the user and proved so at every start. The checkout is
source only.

- **First install, once per computer:** run `scripts/install/first.py` from the checkout. It proves the checkout,
  builds the copy with its own Python and moves the configuration, the legacy vault data and the three clones
  into the root. Afterwards remove `PORTABLE_VAULT_PATH`: the installed copy refuses it.
- **Every start** goes through the root's `start.py` (`tray`, `agent`, `page`, `cli`, `install`, `rollback`,
  `status`), run by the copy's own Python with `-I -B`; it verifies every file against its manifest first. A
  command that opens a key, started from the checkout, refuses and names the installed command to use
  (`& '<root>\python\<v>\python.exe' -I -B '<root>\start.py' cli <script> <arguments>`);
  `BRAIN_VAULT_FROM_CHECKOUT=1` allows it for development, with a warning line.
- **Updates** (2.3.0): when the copy has fetched a newer version, the tray runs `start.py install --commit <sha>
  --ask-now`, and the installer itself shows a window with the version, commit, author, date and changed files:
  **Install now** installs it at once, with no typed version, and the Vault restarts on it; **Later** (also Escape,
  Enter or closing; the default) asks again a day later, remembered in `update-reminder.json` beside `tray.log`. A
  newer version is asked about at once. The window belongs to the installer, so no caller can answer it for the
  owner. *Install update…* in the tray menu, the admin page and `start.py install` still ask for the typed version
  (`start.py install --commit <sha>` for a commit on any branch of `origin`). A new copy has two minutes to start;
  one that does not is not switched to, a window says so, and the update is offered again a day later.
  *Go back to <previous>* (`start.py rollback`) needs the typed confirmation.
- **When a start refuses,** the message names the step that gets out of it, who runs it and with which Python
  (the recovery table, `scripts/install/recovery.py`).
- **On a Mac** (2.4.0): `python3.13 scripts/install/first.py --repository <brain repository>` once from the
  checkout (CPython 3.13: `brew install python@3.13`), then the join line; the join line does not install the
  copy. The copy's Python is a `python-build-standalone` CPython 3.13 pinned by URL and SHA-256 in
  `scripts/install/python-pins.json` (`--python-archive <file>` installs from a file already downloaded), run
  with `-I -S -B`. Its packages are the exact set of `requirements-darwin.txt`, installed with
  `--require-hashes` from the committed lock of the chip, `requirements-darwin-arm64.lock` or `-x86_64.lock` (2.5.3).
  When the person's own Python lacks what the installer needs, `first.py` fetches it from the same lock into a folder of
  that run (`scripts/install/packages.py`), so nobody builds an environment by hand. Outside
  the root, a folder of the `admin` group writable by that group (a Homebrew folder) passes the proof for
  the tools and the checkout only; inside the root nothing is relaxed. The login item is the LaunchAgent
  plist with `PATH` from `runtime/tool-path`, rewritten by every switch and rollback. Before 2.4.0 is called
  released for the Mac, `MAC-ACCEPTANCE.md` is run once on a real Mac and its result pasted back.

## Change the recovery passphrase

```powershell
python shared/skills/manage-credentials/scripts/vault_credentials.py change-passphrase
```

This authenticates with the current passphrase, then re-encrypts the vault with a fresh salt and the new passphrase. Historical copies remain decryptable with the old passphrase until destroyed; rotate provider credentials after suspected disclosure.

## Portability and recovery

- Copy or synchronise `credentials.vault` separately from Git, only while no process is using it.
- Keep one verified offline backup of the encrypted file and store the passphrase separately.
- Use one active OAuth refresh writer for each credential set across all devices.
- Do not merge vault files. If two devices write independently, choose the authoritative complete copy.
- Per-login interactive unlock into the Vault Agent is the approved workstation model. Unattended unlock after reboot requires a separately accepted design.
- The vault file data lock is short-lived around each read/write; it is not a session lease. Agent singleton state lives under `%USERPROFILE%\.portable-ai-brain\vault-agent\`.

## Version

The skill's version is `metadata.version` above, and nowhere else (`SMART-RULE-0026`); it was
raised to 1.0.0, the first released version, with the moves and the sign-in handover, and to 1.1.0 with the
protected installed copy (Stage 4, Windows), and to 2.4.0 with the installed copy on macOS (a new install
path: the pinned Python, the login item, the menu-bar tray, `brain-vault` inside the copy), and to 2.5.0 with the
pinned install line, the one invitation message and no passphrase question for a person who has no passphrase vault.
`python scripts/skill_version.py` prints it, and
`--verbose` adds the commit, the branch and whether the checkout has changes; `brain_secrets.py
--version` and `setup_store.py --version` print the same, and `setup_store.py` names it first, so a
person reports which version they ran. Every change to a file of the skill raises the version in the
same commit (a fix the last number, a new command or behaviour the middle one, a change people must
act on the middle one, named as breaking in the commit), then `python
scripts/skill_version.py --record` writes the version and the files' fingerprint into
`VERSION-LEDGER.json`; `tests/test_skill_version.py` fails while the two disagree.

## Outputs

- one authenticated encrypted vault file
- temporary environment variables for mapped static fields only
- non-secret success or failure messages
- no plaintext repository output

## Failure and repository behaviour

- Fail closed on a missing vault, wrong passphrase, altered ciphertext, unsupported parameters, malformed fields, unavailable cryptography dependency, or locked/unavailable agent when broker access is required.
- Do not fall back to a plaintext file or another provider automatically.
- Do not retry an uncertain OAuth write without reconciling the authoritative vault copy.
- Update the non-secret credential registry and project state only when aliases or lifecycle status change.
- Append significant policy, recovery, rotation, or integrity events to the project log without secret material.
- Create a task for reauthorisation, suspected disclosure, lost passphrase, corrupted vault, or rotation conflict.
