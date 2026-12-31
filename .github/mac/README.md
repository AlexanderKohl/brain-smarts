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
to `main`, or to a branch `ci-check/...`, that touches the credential skill, and on request. It holds no secret and joins
no team. `.github/workflows/windows.yml` does the install from nothing on a real Windows computer the same way
(`.github/windows/install.ps1`).

- `install.sh` does what a new person does: it makes a throwaway brain, runs `first.py`, starts the vault, and
  checks what stands on the screen, the installed command, the lock file and the login item. It runs twice: from a person's
  own brain, and from nothing (`MODE=line`: the one line as the page writes it, `line.py`, pasted twice, with an older
  commit than the original's newest, beside an earlier vault's folder that must stay as it was). It stops before the join.
- `windows.py` opens every window of the vault, alone and as the second window of one program, and measures that its
  words are drawn and that it leaves the screen when it is closed. `window_child.py` is the program it watches.

What it cannot show: a join (it needs a person at two computers), the Keychain's questions and a Google sign-in.
The reason it exists: the first real Mac install met three faults that this finds in minutes.
