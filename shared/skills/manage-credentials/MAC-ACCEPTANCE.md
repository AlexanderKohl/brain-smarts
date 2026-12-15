---
id: skill-manage-credentials-mac-acceptance
title: The real-Mac acceptance of the installed copy (2.4.0)
type: checklist
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-12-15T16:45:00+10:00
updated: 2026-12-15T16:45:00+10:00
---

# The real-Mac acceptance of the installed copy

Read `/CONTRACT.md` first. **A brand-new Mac runs `first.py` once from the checkout, then pastes the join line;
the join line does not install the copy.** Neil or Kirilly runs this checklist once, before 2.4.0 is called
released for the Mac, ticks each box whose outcome was seen, and pastes the result back to the owner: every box, the
Mac's chip (`uname -m`) and macOS version (`sw_vers -productVersion`), the Python pin's tag (printed by step 1),
whether the update window of step 8 was Tk or native, and whether the unlock entry of step 4 held the keyboard
focus. Nothing here prints a secret.

Prerequisites: the brain checked out and up to date; Git, `gh` (signed in) and `ssh` on PATH (Homebrew's are
fine: the proof accepts the `admin` group outside the vault); CPython 3.13 (`brew install python@3.13`); the
team invitation line from the owner.

1. [ ] `python3.13 shared/skills/manage-credentials/scripts/install/first.py --repository <brain repository>` from the checkout: it proves the checkout, downloads the pinned Python (prints the tag and the hash), fetches origin, shows the version, asks the two typed answers as on Windows, resolves the Mac's packages from the pinned set (prints every name and version) and installs them with `--require-hashes` (prints the lock's name and the chip), moves the configuration, data and clones, writes the plist and starts the tray. Expected: `Installed <version> in ~/.portable-ai-brain/vault` and a menu-bar icon. Then paste back `~/.portable-ai-brain/vault/versions/<current>/requirements-darwin-<chip>.lock` whole: the owner's agent checks its names and versions against `requirements-darwin.txt` and every hash against the hashes PyPI publishes for that file (the first Mac's resolve is trusted on first use until then), and commits it into the skill as the reviewed lock of that chip; from the next version on, no Mac of that chip resolves anything.
2. [ ] `ls -la ~/.portable-ai-brain/vault`: `drwx------`, every file `-rw-------` or `-rwx------`, owner you; `ls -le ~/.portable-ai-brain/vault` shows no `+` (no extended access list) on any entry.
3. [ ] `~/.portable-ai-brain/vault/brain-vault version` prints 2.4.0; `brain-vault check` (after `--fix` linked it, or after the printed `sudo mkdir -p /usr/local/bin && sudo ln -sf ...` line) prints every item yes, "Login item current" included.
4. [ ] The tray menu holds Unlock…, Lock, Status…, Open the admin page…, Install update…, Go back to …, Check for updates, Quit. Status… opens a native dialog in front of other windows naming the running version, with no "wants to control" consent prompt (if one appears, note it: that is a defect). While that dialog is still open: the menu opens, Check for updates runs, and Quit quits the tray (the dialog stays until dismissed). Start the tray again with step 5's `launchctl bootstrap` line. Then the unlock window, started from the menu: on a Mac in vault mode (store off; the owner names a throwaway vault for the test, else write "unlock from menu: not tested, store mode" and go on to step 5), choose Unlock… with another app in front: the window comes to the front, the first key you press appears as a dot in its entry and not in the other app, the menu still opens while the window is up, and a wrong passphrase shows an error dialog. Then, from Terminal, `~/.portable-ai-brain/vault/brain-vault vaultctl.py lock` and later `unlock`: within a few seconds the menu's Lock and Unlock… swap their enabled state and the icon colour follows. If the focus check fails, write "unlock window focus: not proved"; the Vault is then not called released for a Mac in vault mode (store mode never shows that window).
5. [ ] Log out and in: the tray is back by itself (`launchctl print gui/$(id -u)/com.portableaibrain.vaultagent` shows the job with `PATH` in its environment); Status… works (no `tools-failing` line in `tray.log` in `~/.cache/PortableAIBrain/vault-agent/`). Then, with Status…'s dialog open, `launchctl bootout gui/$(id -u)/com.portableaibrain.vaultagent`: the icon is gone within ten seconds and `tray.log` ends with the tray's own `tray stopping` line, not a kill (a kill here means SIGTERM reached a thread that does not block it: write "graceful stop: not proved"); `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.portableaibrain.vaultagent.plist` brings it back.
6. [ ] From `shared/skills/manage-credentials`, `python3 tests/run_all.py --pattern test_state_private_posix.py` passes (the macOS proof's real calls, TASK-alec-2026-0365).
7. [ ] Paste the invitation line from the owner: `brain-vault join ...` runs inside the installed copy (its first line names the root), the four words match, and a team credential is read through the relay (`brain-vault check`'s last item yes).
8. [ ] Updates: the owner pushes a 2.4.1 test version; within 15 minutes the update window appears (note Tk or native); Later closes it; Check for updates and Install update… install it (the packages copied from the previous copy, no resolve, since `requirements-darwin.txt` is unchanged); the tray restarts on it; `Go back to 2.4.0…` works, with its typed confirmation.
9. [ ] Change one byte of a file under `versions/<current>/skill/` and run `start.py status` with the copy's Python (`~/.portable-ai-brain/vault/python/<v>/bin/python3.13 -I -S -B ~/.portable-ai-brain/vault/start.py status`): it refuses, names the file and the row. Undo the change.
10. [ ] `chmod g+w ~/.portable-ai-brain/vault/start.py`: the next start refuses with `rights-outside` and the `chmod go-w` line; undo it. `ls -ld /opt/homebrew/bin` (or `/usr/local/bin` on Intel) shows `drwxrwxr-x <you> admin` and the start did not refuse on it.
11. [ ] Admin page: Open the admin page… opens the browser on the page.
12. [ ] Report the lines of `tray.log` that start with `start.py:`, `update` or `dropped link`, if any.
