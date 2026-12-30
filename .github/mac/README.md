---
id: mac-rehearsal
title: The Mac rehearsal
type: process_reference
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-12-31T09:00:00+10:00
updated: 2026-12-31T09:00:00+10:00
owner: brain-owner
---

# The Mac rehearsal

Read `/CONTRACT.md` first. `.github/workflows/mac.yml` runs this on a real macOS computer at GitHub, on every push
to `main` that touches the credential skill and on request. It holds no secret and joins no team.

- `install.sh` does what a new person does: it makes a throwaway brain, runs `first.py`, starts the vault, and
  checks what stands on the screen, the installed command, the lock file and the login item.
- `windows.py` opens every window of the vault, alone and as the second window of one program, and measures that its
  words are drawn and that it leaves the screen when it is closed. `window_child.py` is the program it watches.

What it cannot show: a join (it needs a person at two computers), the Keychain's questions and a Google sign-in.
The reason it exists: the first real Mac install met three faults that this finds in minutes.
