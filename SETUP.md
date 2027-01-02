---
id: brain-setup-guide
title: Guided Setup for a New Brain
type: guide
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-09-23T13:00:00+10:00
updated: 2027-01-02T20:41:36+10:00
owner: brain-owner
skill_refs:
  - /shared/skills/manage-credentials
  - /shared/skills/repository-preflight
template_refs:
  - /shared/templates/memory-skeleton
  - /shared/templates/host-pointers
---

# Guided setup for a new brain

Read `/CONTRACT.md` first. This file is written for the **AI agent** that sets a person up. The
agent follows it as a resumable interview: it runs every check it can itself, asks the person
only what it cannot find out, and hands the person the few steps that must stay in human hands.
Until `/memory/OWNER.md` exists the person is called "the person"; afterwards they are "the
owner" (CONTRACT §3.6).

Steps are in the order they must happen. Each step has a stable ID (`A` to `H`, with numbered
sub-steps) that the progress record uses. Setup runs through every step to the end of H
(section 1.5).

## 1. Conventions for the agent

### 1.1 How to ask

Every question carries a suggested answer (`SMART-RULE-0010`). When several answers are valid,
number them and mark one as recommended, so the person can reply "yes" or a number. They may
always answer something else. Multi-select questions accept a list such as `1, 3, 7`. In
voice mode, ask one question at a time.

The form used below:

> **Ask:** the question
> 1. option (recommended)
> 2. option
>
> **Suggested reply:** `1`

Ask only what you cannot detect. Run the detection first and offer what you found as the
suggestion.

### 1.2 Who does what

Each step splits the work into **Agent does** and **You do** (addressed to the person). The
agent never takes over a "You do" item, even when the host would let it. These stay with the
person without exception:

1. **Writing down the recovery words** (D.1), which the vault shows once in its own window. They never appear in
   chat, in a file, in a command argument or in an environment variable (`/shared/skills/manage-credentials/`).
2. **Pasting a secret.** Client secrets, API tokens and the ABR GUID are pasted only into the
   masked window of `vault_credentials.py put-entry --window`, which the agent opens, or into
   the hidden prompt of `put-entry` in the person's own terminal. If a secret is pasted into chat
   by mistake, stop, tell the person it must be rotated at the provider, and do not store or
   repeat it.
3. **Registering an application** at an external provider (Google Cloud, Xero, HighLevel,
   Railway, ABR) and accepting that provider's terms.
4. **Approving an OAuth consent screen** and signing in to a provider.
5. **Approving the GitHub sign-in** in the browser (the agent starts it and shows the one-time
   code, B1), and signing in to the AI host.
6. **Anything that needs administrator rights on Windows:** creating the Dev Drive in Settings
   and the one PowerShell paste "as administrator" of A.5 and A.6. The agent prepares the paste,
   and checks the result afterwards.

The agent may show the **last four characters** of a stored secret for confirmation, never more.

### 1.3 Safety floor during setup

- Before a command that installs software, creates a repository, creates a scheduled task or
  changes host settings, say what it changes and wait for a yes. These are side effects on the
  person's machine or accounts.
- Before creating a GitHub repository, confirm the named GitHub account for that operation
  (CONTRACT §10.5); the person may have several.
- Give every shell command with an explicit `cd` first (`SMART-RULE-0006`). Before
  `/memory/OWNER.md` exists, use the chosen brain root; afterwards read `brain_root` from it.
- Run every setup command in the shared checkout, never in a session copy: setup scripts find
  the brain from their own location, so the vault, login items and scheduled tasks would point at
  the copy. `setup_guard.py` (section 2.2) checks this.
- Never write owner content into the mechanics repository (CONTRACT §3.4). Everything about the
  person goes under `/memory/`.

### 1.4 Shells

Command blocks in this guide are **PowerShell** unless marked `bash` (a backtick continues a
line, `$env:NAME = "value"` sets a variable). In bash (macOS, Linux, or Git Bash on Windows) end
a continued line with `\` instead, and set a variable for one command with
`NAME=value python ...`.

**Git Bash on Windows rewrites any argument that starts with `/` into a Windows path**, so a
repository-root argument such as `/memory/projects/contacts` reaches the script as
`C:/Program Files/Git/memory/projects/contacts`. This applies to every command in this guide
and to every later session. In Git Bash, put `MSYS_NO_PATHCONV=1` in front of any command that
passes a `/memory/...` or other `/`-path argument, for example
`MSYS_NO_PATHCONV=1 python shared/skills/tasks/scripts/tasks.py new --title "..." --project /memory/projects/<node>`.
It is harmless on macOS and Linux. `tasks.py` refuses a rewritten `--project` value, and the
tasks, CRM and owner-board scripts name `MSYS_NO_PATHCONV` when a path they were given looks
rewritten.

### 1.5 Setup runs to the end

Setup ends only when step H is done, or when the person says in so many words that they want to
stop now ("stop", "that's enough for today"). Nothing else ends it:

- An answer of "none", "not now", "later" or "skip" to any step closes **that step only**: mark
  its row `skipped` and go straight on to the next step in this guide. In step C, choosing no
  skills skips D and goes on to E.
- A step waiting on the person (`waiting_on_owner`, for example a provider registration they
  will finish later) does not hold up the steps after it: record it, tell them in one line, and
  go on. Come back to it when they say it is done, or at the next resume.
- "You can add this later" in a question means a later resume can add more, not that setup stops
  here.

After each step, say in one line which step comes next and start it in the same reply. Before
the final report, check the `## Setup` table: every row for this machine is `done`, `skipped`,
`waiting_on_owner` or `blocked`, and E, F, G and H each have a row.

### 1.6 Everything happens in the chat

The person answers questions in the chat, clicks through provider pages in the browser and
types secrets into the vault's masked window. They never copy a command into a terminal, except
the one administrator paste each of A.5 and A.6 on Windows, which an agent cannot run. The
agent runs every other command itself; where this guide shows a command block, it is the
agent's unless the guide says the person pastes it.

- **One yes for the plan.** After step A, list everything setup will install, create or change
  on this machine and account (the repositories of B, the vault packages and sign-in start-up of
  D.1, the host files and settings of E and F, the scheduled task of G.2), and ask once. A
  later action outside that list gets its own question (section 1.3).
- **Work settings early.** Once the smarts are in place (B3), offer E and F straight away, so the
  rest of setup runs with fewer permission prompts; record their rows then.
- **When the host asks.** A host may show its own approval prompt before the agent runs a
  command or changes a host file. Say in one line what the prompt is for, and ask the person to
  allow it there; that click is theirs.
- **Fallback.** Only when a step cannot run from the agent (no window can open, the host refuses
  the command outright) give the person that one command, with its `cd`, and say why.

## 2. Resuming

### 2.1 The progress record

Once the memory exists (step B4), progress lives under `## Setup` in `/memory/STATE.md`. A
per-owner step (B1a, B3, B3a, B4, B5, C, and D's skill choices) has one row; a per-machine step
(A, B2, B7, D vault and connections, E, F, G, H) has one row for each computer, named in `Machine`.
Keep rows in setup order (the order a reader follows), replace a row when its status changes,
and put history in `/memory/LOG.md`.

```markdown
## Setup

Guide: `/SETUP.md`. Rows are in setup order. Status: `pending`, `in_progress`, `waiting_on_owner`,
`done`, `skipped`, `blocked`.

| Step | Status | Machine | Updated | Note |
|---|---|---|---|---|
| A prerequisites | done | EXAMPLE-LAPTOP | 2026-10-01T09:12:00+10:00 | git 2.51, Python 3.12, gh 2.80, Claude Code |
| B3 smarts repository | done | EXAMPLE-LAPTOP | 2026-10-01T09:20:00+10:00 | origin = own private copy; upstream push disabled |
| D xero-access | waiting_on_owner | EXAMPLE-LAPTOP | 2026-10-01T10:05:00+10:00 | owner registering the Xero app |
```

`Machine` is the computer's name (`hostname`): prerequisites, the vault, host wiring and
settings are per machine, while the repositories and skill choices are per owner.

### 2.2 Resume procedure

1. Find the brain root (walk up to `CONTRACT.md`). If none is found, start at step A.
   When one is found, run `python shared/skills/repository-preflight/scripts/setup_guard.py` from
   it first. It refuses a session copy (a linked worktree under the sessions folder,
   `SMART-RULE-0038`): anything set up from one points at that copy and breaks when it is removed.
   On a refusal, stop and run setup from the shared checkout the message names.
2. If `/memory/STATE.md` has a `## Setup` section, continue from the first row that is not
   `done` or `skipped` on this machine. For a new machine, run the per-machine steps (A, B2, B7,
   D vault and connections, E, F, G, H) and skip the per-owner ones already `done`.
3. If memory does not exist yet, ask B1a first: on another computer of an existing brain the
   memory is cloned, not made. Otherwise detect progress with each step's **Done when** check below,
   then continue from the first step that fails its check. Record the detected results as soon
   as step B4 creates `/memory/STATE.md`.
4. Tell the person in one line where you are resuming, then carry on.

## 3. Step A – Prerequisites

**Done when:** every check below passes on this machine.

**Agent does:** runs each check itself and reports one line per tool. For each missing or too
old tool, offers the install command, runs it after a yes, and checks again. A new terminal is
often needed before a freshly installed tool is on `PATH`; say so when a check still fails.

Rows are in install order: the later tools depend on the earlier ones.

| Tool | Minimum | Check |
|---|---|---|
| Git | any 2.x | `git --version` |
| Python | 3.11 | `python --version` (Windows: also `py -3 --version`) |
| GitHub CLI | any 2.x | `gh --version` |
| The AI host | current | Claude Code CLI: `claude --version`; Claude Code desktop: present if this session runs in it (the desktop app ships no `claude` command, so a failing `claude --version` there is not a gap); Codex: `codex --version`; Cursor: `cursor --version` or the app's About box; ChatGPT: not a setup host – it cannot run the brain's scripts, so on a ChatGPT plan set up through Codex, which uses the same plan (`/shared/skills/delegate-work/hosts/chatgpt.md`) |

### A.1 Windows (first)

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.12 -e
winget install --id GitHub.cli -e
```

Host, one of (install commands change between releases – `verify against current host docs`):

```powershell
irm https://claude.ai/install.ps1 | iex        # Claude Code, native installer
npm install -g @openai/codex                   # Codex CLI (needs Node.js: winget install --id OpenJS.NodeJS.LTS -e)
winget install --id Anysphere.Cursor -e        # Cursor
```

ChatGPT has no install step here: on the web or a phone it is an answer-only host, and its
desktop app writes the brain only once someone has confirmed it runs `python` and `git` in the
brain root (`/shared/skills/delegate-work/hosts/chatgpt.md`). Install Codex for brain work on a
ChatGPT plan.

Windows notes:

- If `python` opens the Microsoft Store, the Store alias is shadowing the real install. Ask the
  person to turn off **Settings → Apps → Advanced app settings → App execution aliases →
  python.exe / python3.exe**, or use `py -3` in every command.
- The vault tray (`vault_tray.py`) needs `pythonw`, which the python.org and winget installs
  provide.

### A.2 macOS

```bash
brew install git python@3.12 gh
curl -fsSL https://claude.ai/install.sh | bash   # Claude Code – verify against current host docs
brew install --cask cursor                        # Cursor, if chosen
npm install -g @openai/codex                      # Codex, if chosen (needs node: brew install node)
```

Without Homebrew, install it first from https://brew.sh (the person runs the installer; it asks
for their macOS password).

### A.3 Linux (Debian or Ubuntu)

```bash
sudo apt update && sudo apt install -y git python3 python3-venv python3-pip
```

The GitHub CLI comes from GitHub's own package repository (see https://cli.github.com, "Linux
installation"). `sudo` asks for the person's password: the person runs these commands, the agent
does not.

### A.4 Python packages

Installed per skill in step D, never globally ahead of need. If the person prefers a virtual
environment, create it at `<brain_root>/.venv` (already ignored by Git) and use its `python`
in every command.

### A.5 A Dev Drive for the code folder (Windows 11)

**Done when:** on Windows 11, `C:\dev` lives on a Dev Drive, or the person chose not to have one.
Skipped on Windows 10 (no Dev Drive there), macOS and Linux. Its own row, `A.5 dev drive`, per
machine.

**Why:** a Dev Drive is a separate drive made for code. Builds, tests and Git, which read and write
many small files, run faster on it, and the antivirus checks it more lightly. Doing it now, while
`C:\dev` holds only the brain, makes the move take seconds; later it takes much longer.

**Agent does:** checks the Windows version (`[Environment]::OSVersion.Version.Build` is 22621 or
higher on Windows 11) and whether `C:\dev` already points to a Dev Drive:

```powershell
cd C:\; $d = Get-Item C:\dev -Force; if ($d.LinkType -eq 'Junction') { $t = @($d.Target)[0]; "C:\dev points to $t, file system " + (Get-Volume -DriveLetter $t[0]).FileSystemType } else { 'C:\dev is an ordinary folder' }
```

`ReFS` there means it is done. Otherwise the agent measures the code folder
(`(Get-ChildItem C:\dev -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1GB`)
and suggests a size of about three times that, and never less than 50 GB, the smallest Dev Drive
Windows makes (`verify against current host docs`). For example, a 40 GB code folder gets 120 GB.

> **Ask:** Put your code folder on a Dev Drive? It makes builds and tests faster.
> 1. Yes, about `<size>` GB (recommended)
> 2. No, keep `C:\dev` as it is
>
> **Suggested reply:** `1`

**You do**, for option 1, in Windows Settings:

1. **Settings > System > Storage > Advanced storage settings > Disks and volumes > Create dev
   drive**, then **Create new VHD**.
2. Name `DevDrive`, location `C:\DevDrive`, the size the agent suggested, format **VHDX**, type
   **Dynamically expanding**. Partition style **GPT**.
3. Label `dev`, the next free drive letter, format **Dev Drive** (ReFS). Tell the agent the letter.

**Good to know:** the Dev Drive is one file, `C:\DevDrive\DevDrive.vhdx`, on your C: drive. It grows
as you add files, up to the size you chose, and it does not shrink by itself when you delete them.
So archive finished projects off it, and delete build output (folders such as `node_modules`,
`.next`, `dist` and `build`) inside it rather than letting it pile up.

**Moving `C:\dev` onto it.** Not yet tried on a real computer: the agent says so before the
person runs it. `C:\dev` is copied with its rights to the new drive, the old folder is renamed, and
`C:\dev` becomes a pointer (a junction) to the new place, so every path stays the same. Nothing may
have a file open in `C:\dev` meanwhile, so the agent first tells the person to:

1. Close every AI host session, this one included, and quit the vault tray if it runs
   (right-click the icon, **Quit**).
2. Open PowerShell with **Run as administrator** (Start, type `PowerShell`, right-click it).
3. Paste this one block, with the drive letter the agent filled in (`D:` here). It stops at the
   first step that fails and says which; a failed step after the rename puts the old folder back:

```powershell
cd "C:\"; $new = 'D:\dev'; $code = "C:\dev"; $old = "C:\old-dev"; try { robocopy $code $new /MIR /COPYALL /DCOPY:DAT /R:1 /W:1 /NFL /NDL /NP; if ($LASTEXITCODE -ge 8) { throw "step 1 (copy): robocopy exit code $LASTEXITCODE" }; try { Rename-Item $code $old -ErrorAction Stop } catch { throw "step 2 (rename): $($_.Exception.Message). Close every program using $code and paste again." }; try { New-Item -ItemType Junction -Path $code -Target $new -ErrorAction Stop | Out-Null } catch { Rename-Item $old $code; throw "step 3 (junction): $($_.Exception.Message). The old folder is back." }; if (-not (Test-Path (Join-Path $code 'brain\CONTRACT.md'))) { throw "step 4 (check): the brain is not found through the junction" }; Write-Host "Done: $code now points to $new. The old folder is $old." } catch { Write-Host "FAILED at $_" }
```

4. Open the AI host again in `C:\dev\brain` and paste the seed prompt (`/SEED_PROMPT.md`): setup
   resumes here.

**Agent does** after the move: runs `git status` in the brain root and in each repository under
`C:\dev`, and the repository preflight, to check that everything came across. When all is well,
`C:\old-dev` stays for a week as the way back; once the memory exists (B4) the agent makes a
reminder dated a week after the move to delete it, and until then it notes the date in the
`A.5 dev drive` row. To go back instead: close every session, remove the junction
(`cmd /c rmdir C:\dev`, which deletes only the pointer) and rename `C:\old-dev` to `C:\dev`.

On a computer that has been in use a while the steps are the same; the copy takes longer, and the
person must close every agent session, the vault tray and every editor first.

### A.6 Folder rights for the code folder and Python

**Done when:** on Windows, `folder_rights.ps1` in list mode prints `Nothing to change`; on macOS and
Linux, `stat -f %Lp ~/dev` (macOS) or `stat -c %a ~/dev` (Linux) prints `700`. Its own row,
`A.6 folder rights`, per machine. Do it after A.5 (the move copies the old rights) and before any
project, secret or vault goes on the computer (D.1).

**Why:** a folder made directly under `C:\`, such as `C:\dev` or `C:\Python313`, lets every account
that signs in to the computer change it. Some agent sandboxes (Codex among them) also add a write
entry for themselves on each folder they work in. The Vault Agent later runs code from these
folders with your secrets, so only your own account, SYSTEM and Administrators may change them;
every account may still read them.

**Agent does:** runs the check itself, which changes nothing, and tells the person how many things
it would change:

```powershell
cd "C:\dev\brain"; powershell -NoProfile -ExecutionPolicy Bypass -File shared\skills\manage-credentials\scripts\folder_rights.ps1 -EnsureUsersRead
```

It checks `C:\dev` (following the junction of A.5) and every `C:\Python*` folder; the skill
(`/shared/skills/manage-credentials/`, *Protect the folders the Vault Agent runs from*) says what
each change is.

**You do**, when it lists anything: open PowerShell with **Run as administrator** and paste this
one block. It says which step failed, if one does:

```powershell
cd "C:\dev\brain"; powershell -NoProfile -ExecutionPolicy Bypass -File shared\skills\manage-credentials\scripts\folder_rights.ps1 -EnsureUsersRead -Apply; if ($LASTEXITCODE -ne 0) { Write-Host "Folder rights NOT set: see the FAILED line above." }
```

**Agent does** next: runs the check again; `done` when it prints `Nothing to change`.

**macOS and Linux:** no Dev Drive and no administrator step. The code folder sits in the person's
own home folder, and the agent makes it theirs alone: `chmod 700 ~/dev`. Python installed by
Homebrew or the system package manager already cannot be changed by other accounts.

## 4. Step B – Your repositories

The brain is four layers (CONTRACT §3.4). The person gets:

- **Smarts** – their own private copy of the mechanics repository, with the original kept as
  the `upstream` remote so improvements can be pulled in. Checked out at the brain root.
- **Skill library** – their own private copy of the skill library, with the original kept as
  `upstream`; or, when the original cannot be read, an empty library of their own made from
  `/shared/templates/library-skeleton/`, with no `upstream` until the upstream maintainer grants access.
  Checked out at `<brain_root>/library/`.
- **Memory** – a new private repository made from `/shared/templates/memory-skeleton/`,
  checked out at `<brain_root>/memory/`.
- **Project repositories** – later, one per large body of work, as siblings under
  `project_repos_root` (CONTRACT §7.1, §16). None is needed to finish setup.

### B1. GitHub sign-in

**Done when:** `gh auth status` reports a signed-in account.

**Agent does**, when `gh auth status` reports no account: starts the sign-in itself, in the
background, so nothing waits on a terminal:

```powershell
gh auth login --web --hostname github.com --git-protocol https --skip-ssh-key
```

Without a terminal, `gh` prints a one-time code and `https://github.com/login/device` and waits
for the browser. Show both in the chat; when the command ends, run `gh auth status` again.

**You do:** open the link, sign in to GitHub, enter the code and approve.

Fallback: when the background run prints no code, the person runs `gh auth login` in their own
terminal (GitHub.com, HTTPS, "Login with a web browser").

**Agent does** next: runs `gh auth status` and `gh api user --jq .login` to learn the account name.
If more than one account is signed in, ask which one owns the brain:

> **Ask:** Which GitHub account should own your brain repositories?
> 1. `<detected active account>` (recommended)
> 2. `<other detected account>`
>
> **Suggested reply:** `1`

### B1a. A new brain, or this brain on another computer?

**Done when:** the person has answered, and for another computer all three of their repositories
are checked out – the smarts at the brain root, the library at `library/`, the memory at
`memory/` – each with `origin` at the person's own repository, `upstream` added where step 1
below says, and `git config core.hooksPath` printing `.githooks` in the brain root.

**Agent does:** looks for an existing brain under the account (read-only):

```powershell
gh repo view <github_account>/brain-memory --json name
gh repo view <github_account>/brain-smarts --json name
gh repo view <github_account>/brain-skills --json name
```

None found: a new brain – continue with B2. Only some found (an earlier setup stopped before
B4): resume that setup – keep what exists, and at B3, B3a or B4 clone the existing repository
instead of creating it. `brain-memory` found: ask –

> **Ask:** Your account already has a brain (`brain-smarts`, `brain-skills`, `brain-memory`). Is
> this another computer for that same brain?
> 1. Yes – check out all three here (recommended)
> 2. No – set up a new, separate brain (its repositories need other names; say which)
>
> **Suggested reply:** `1`

For option 1 (Windows shown; on macOS and Linux use `~/dev/brain` and forward slashes). When the
brain root was already cloned by the seed prompt, keep it and point it at the person's own copy
instead of cloning it again:

```powershell
New-Item -ItemType Directory -Force C:\dev | Out-Null
cd C:\dev
if (Test-Path brain\CONTRACT.md) {
  cd C:\dev\brain
  git remote set-url origin https://github.com/<github_account>/brain-smarts.git
  git fetch origin
  git checkout -B main origin/main
} else {
  git clone https://github.com/<github_account>/brain-smarts.git brain
  cd C:\dev\brain
}
git config core.hooksPath .githooks
if (-not (Test-Path library)) { git clone https://github.com/<github_account>/brain-skills.git library }
if (-not (Test-Path memory)) { git clone https://github.com/<github_account>/brain-memory.git memory }
```

macOS and Linux: the same steps with `[ -e library ] || git clone …` and `[ -e memory ] || git clone …`.

`git checkout -B main origin/main` discards nothing of the person's: a fresh seed-prompt clone has
no work of its own. Then:

1. **Upstream remotes.** When `/memory/skills/skill-exchange/config/settings.json` names
   `upstreams` (written in B4), add each as `upstream` with push disabled – in the brain root for
   `smarts`, in `library/` for `library`:
   `git remote add upstream <address>` then `git remote set-url --push upstream DISABLED`. A brain
   whose owner maintains the originals has none, and a library made from the skeleton (B3a) has
   none until its owner adds one; skip what is not named.
2. **The vault follows the person.** On this computer the agent installs it as D.1 says; then, on the computer that
   already has it, the person runs `brain-vault add-computer` and pastes the line it prints here. Both screens show
   the same four words. Nothing is signed in to or typed again.
3. **This computer's folders.** `brain_root` and `project_repos_root` in `/memory/OWNER.md` are the
   first computer's. When this computer's differ, say so in its B1a row and use the real folders
   here for every `cd`; do not change `OWNER.md` for it.
4. **Resume** with section 2.2: the per-owner steps are already `done` in `/memory/STATE.md`; run
   the per-machine steps (A, B2, B7, D vault and connections, E, F, G, H) on this computer and add a
   `## Setup` row for each with this computer's name.

### B2. Git identity

**Done when:** `git config --global user.name` and `git config --global user.email` both print a
value.

**Agent does:** if either is empty, suggest the name from `gh api user --jq .name` and GitHub's
private no-reply address (`<id>+<login>@users.noreply.github.com`, from
`gh api user --jq .id`), and set them after a yes.

> **Ask:** Use these for your commits?
> 1. Name `<detected name>`, email GitHub no-reply address (recommended – keeps your real
>    address out of commit history)
> 2. Name `<detected name>`, a different email you give me
>
> **Suggested reply:** `1`

### B3. Your smarts repository

**Done when:** the brain root holds `CONTRACT.md`, `git remote -v` there shows `origin` pointing
at the person's own repository and `upstream` at the original, and
`git config core.hooksPath` prints `.githooks`.

> **Ask:** How should your copy of the smarts be made?
> 1. Private copy with the original as `upstream` (recommended – works when the original is
>    private, keeps shared history so `git merge upstream/main` stays simple)
> 2. GitHub fork (only possible when the original allows forking; a fork of a private
>    repository disappears if your access to the original is removed)
> 3. "Use this template" (only when the original is marked as a template; starts a fresh
>    history, so every later update from the original needs
>    `--allow-unrelated-histories` and manual conflict work)
>
> **Suggested reply:** `1`

The brain lives where the seed prompt cloned it (`C:\dev\brain` on Windows, `~/dev/brain` on
macOS and Linux, unless the person chose another folder then).

**Agent does**, for option 1 after confirming the GitHub account (Windows shown; on macOS and
Linux use `mkdir -p ~/dev && cd ~/dev`, `[ -e brain/CONTRACT.md ] || git clone …` and forward
slashes). A checkout the seed prompt already made is kept, not cloned again:

```powershell
New-Item -ItemType Directory -Force C:\dev | Out-Null
cd C:\dev
if (-not (Test-Path brain\CONTRACT.md)) { git clone <SMARTS_REPO_URL> brain }
cd C:\dev\brain
git remote rename origin upstream
git remote set-url --push upstream DISABLED
gh repo create <github_account>/brain-smarts --private --source . --remote origin --push
git config core.hooksPath .githooks
```

`set-url --push upstream DISABLED` makes an accidental push to the original fail instead of
landing. The pre-commit hook refuses any `memory/` path and a commit that mixes governance with
other files.

For option 2: `gh repo fork <SMARTS_REPO_URL> --clone --remote` (the GitHub CLI names the
original `upstream` itself), then the same `set-url --push` and `core.hooksPath` lines. For
option 3: the person clicks **Use this template** on the original's GitHub page, chooses
**Private**, and the agent clones the new repository and adds `upstream` by hand.

### B3b. Switch on the brain's commit checks

Once the smarts (and, when you have them, the library and memory) are in place, run from the brain root:

```bash
python shared/skills/repository-preflight/scripts/hooks.py install
```

It points each repository at its own `.githooks/` folder. Before every commit Git then runs the brain's preflight for that repository alone. It also writes the host hooks into `.claude/settings.json` (other settings there are kept), so the session start now syncs and checks upstream on its own: each new or resumed session brings the brain repositories up to date with `origin` (fast-forward only; anything else is reported, never merged) and, on the skill-exchange cadence, says how many upstream commits are waiting and how many touch governance. Upstream is never merged by the hook; that stays your decision. A repository cloned on its own still commits: its hook finds no brain above it and steps aside with a note. Session copies switch it on themselves.

### B3a. Your skill library

**Done when:** `<brain_root>/library/skills/README.md` exists, and `git remote -v` in
`<brain_root>/library/` shows `origin` pointing at the person's own repository, and `upstream`
at the original when the original could be read. A library made from the skeleton (**Empty
library** below) has no `upstream` until the upstream maintainer grants read access.

**Agent does:** the original library sits beside the original smarts under the same account and
is named `brain-skills`, so its address is the smarts' `upstream` address with the last part
replaced – whichever form the address takes (`https://…/`, `git@…:`, or a folder path with `\`
or `/`):

```powershell
cd C:\dev\brain
$library = (git remote get-url upstream) -replace '[^/\\:]+?(\.git)?[/\\]?$', 'brain-skills.git'
git ls-remote $library HEAD
```

macOS and Linux:
`library=$(git remote get-url upstream | sed -E 's#[^/\\:]+(\.git)?[/\\]?$#brain-skills.git#'); git ls-remote "$library" HEAD`.

When `ls-remote` answers, use that address (**Original readable** below).

When it is refused – the usual reason: the original library is private and the person has no
read access to it – the setup does not stop and does not ask for access. Tell the person, in
one line, that the skill library of the person who shared the smarts was not readable, so they
start with an empty library of their own; they can ask that person for read access later and
add the original as `upstream` then (`SMART-RULE-0032`; the skeleton's `README.md` carries the
commands). Then make the library from the skeleton (**Empty library** below) and go on with B3b.

When the smarts have no `upstream` (B3 option 3), there is no address to derive; ask –

> **Ask:** Where is the skill library that goes with these smarts?
> 1. An address you give me – the person who shared the smarts will have it
> 2. Start with an empty library of your own; skills can be written or merged in later
>
> **Suggested reply:** `1`

**Original readable** – the same way as B3 option 1 (on macOS and Linux use forward slashes):

```powershell
cd C:\dev\brain
git clone $library library
cd C:\dev\brain\library
git remote rename origin upstream
git remote set-url --push upstream DISABLED
gh repo create <github_account>/brain-skills --private --source . --remote origin --push
```

**Empty library** – the clone was refused, or the person chose option 2. Copy the skeleton and
make it the person's own repository, with `origin` and no `upstream`:

```powershell
cd C:\dev\brain
if (-not (Test-Path library)) { Copy-Item -Recurse shared\templates\library-skeleton library }
cd C:\dev\brain\library
git init -b main
```

macOS and Linux: `cd ~/dev/brain && [ -e library ] || cp -R shared/templates/library-skeleton library`,
then `cd library && git init -b main`.

In `library/README.md` and `library/skills/README.md`, drop the `template-` prefix from each
`id` and set `created` and `updated` to the current time, read from the clock as in B4 step 3;
in `library/repository-manifest.json` set `created`, `updated` and `validated_at` the same way
(step H rewrites it). Then commit, with the two trailers the commit-message hook requires
(`SMART-RULE-0009`), and create the private repository the same way as the memory in B4:

```powershell
cd C:\dev\brain\library
git add -A
git commit -m "Empty skill library from the skeleton" -m "Tool: <host>`nCo-Authored-By: <model> <no-reply address>"
gh repo create <github_account>/brain-skills --private --source . --remote origin --push
```

macOS and Linux: the same, with `-m $'Tool: <host>\nCo-Authored-By: <model> <no-reply address>'`.

Record the row `B3a skill library | done | ... | from the skeleton; no upstream` in `## Setup`
(section 2.1). B4 step 6 then records no library upstream, and step H commits the library's
manifest instead of restoring it.

The mechanics repository ignores `library/`, as it ignores `memory/`: each is its own repository.

### B4. Your memory repository

**Done when:** `<brain_root>/memory/OWNER.md` exists with no upper-case placeholder left in its
front matter, and `<brain_root>/memory/` is its own Git repository with an `origin` remote.

**Agent does:**

1. Copy the skeleton, only if `memory/` does not exist yet (a resumed setup must not copy the
   skeleton into an existing memory):

   ```powershell
   cd C:\dev\brain
   if (-not (Test-Path memory)) { Copy-Item -Recurse shared\templates\memory-skeleton memory }
   ```

   macOS and Linux: `cd ~/dev/brain && [ -e memory ] || cp -R shared/templates/memory-skeleton memory`.
2. Run the owner-profile interview (B5) and write the answers into `memory/OWNER.md`.
3. In every file under `memory/`: replace `OWNER_SHORT_NAME`, remove the `template-` prefix
   from each `id`, and set `created`, `updated` and the first `LOG.md` heading to the current
   time in the owner's timezone (CONTRACT §8.2), read from the clock at that moment –
   PowerShell `Get-Date -Format "yyyy-MM-ddTHH:mm:sszzz"`, macOS and Linux `date +%FT%T%z` (then
   put a colon in the offset). In Git Bash on Windows do not use `TZ=<Area/City> date`: without
   the zone database it silently prints UTC. **Exception** for the templates that are
   copied again for every new record – the files in `memory/tasks/templates/`, and later the
   two `memory/projects/contacts/*/_TEMPLATE.md` files of the contact register (D.3): leave their
   `YYYY-...` timestamps and other upper-case placeholders as shipped, because each copy is
   filled when a task, contact or persona is made. Their `id` still loses its `template-` prefix:
   an id may exist only once across both repositories, and the skeleton keeps the original. The
   next task number is not stored in any file: `tasks.py` reserves it on the memory's remote, and
   the first one of a year starts above every number it finds.
   In `memory/projects/brain-development/data/learning/index.md`, replace `FIRST_DIGEST_DUE` with
   the time seven days from now, in the same format: the first weekly learning digest is due then
   (`/shared/skills/learning-maintenance/`), and the daily due check (G.2) reads it from the
   phrase `next is due <timestamp>`, reporting the digest state as unreadable while it is missing.
4. Add the `## Setup` section to `memory/STATE.md` (section 2.1) with every step detected so far.
5. Copy `/shared/templates/host-pointers/memory-root.AGENTS.template.md` to
   `memory/AGENTS.md`; in the copy, drop the `template-` prefix from its `id`, delete the
   `install_to` line, and set `created` and `updated` to the current time. List it in
   `memory/README.md` Navigation (step E explains why).
6. Record where the originals are, so another computer of this brain can find them (B1a):
   write `/memory/skills/skill-exchange/config/settings.json` as
   `{"upstreams": {"library": "<library upstream address>", "smarts": "<smarts upstream address>"}}`
   from `git remote get-url upstream` in the brain root and in `library/`; leave out any that has
   no `upstream`. When at least one upstream was recorded, ask once: "Follow the original
   automatically? 1. Yes: each session start merges the changes its maintainer has accepted, rules
   included, and tells you what came in (suggested). 2. No: you are told what changed and decide
   each time." Record the answer in the same file as `"follow_upstream": true` or `false`. Add `skill-exchange/` to the Folders of `/memory/skills/README.md` ("the owner's
   settings for skill exchange, including where the original repositories are").
7. Run the validator from the brain root and fix every error in memory. Two warnings are expected
   here and go away at step 8 and in H: memory is not yet its own Git repository, and its
   manifest is missing. An error in a file of the smarts or the library is not the person's to
   fix: mark the row `blocked`, tell the person, and report it to whoever shared the smarts.

   ```powershell
   cd C:\dev\brain
   python shared/skills/repository-preflight/scripts/preflight.py --root .
   ```

8. After confirming the GitHub account, create the repository and the first commit:

   ```powershell
   cd C:\dev\brain\memory
   git init -b main
   git add -A
   git commit -m "Memory created from the skeleton" -m "Tool: <host>`nCo-Authored-By: <model> <no-reply address>"
   gh repo create <github_account>/brain-memory --private --source . --remote origin --push
   ```

   `git add -A` is safe here only because the folder is brand new and holds nothing else; from
   now on stage named paths only (`SMART-RULE-0009`).

### B5. Owner profile interview

Fill every field of `/memory/OWNER.md` front matter (CONTRACT §3.6). Detect first, then ask
once, showing all detected values together; the person corrects any line.

| Field | Detect with | Suggested answer |
|---|---|---|
| `brain_root` | the folder chosen in B3 | that folder, absolute |
| `default_host` | the host running this setup | for example `Claude Code desktop` or `Codex CLI` |
| `github_account` | `gh api user --jq .login` | the account confirmed in B1 |
| `owner_name` | `gh api user --jq .name` | the detected name |
| `owner_short_name` | first word of `owner_name` | that word |
| `project_repos_root` | parent folder of `brain_root` | for example `C:\dev` |
| `timezone` | Windows: see below; macOS and Linux: `readlink /etc/localtime` | IANA zone with its offset, and the summer offset where the zone has one, for example `Australia/Brisbane (+10:00)` or `Europe/London (+00:00, +01:00 in summer)` |

Rows are alphabetical by field.

Windows timezone detection, in one PowerShell call (it prints the Windows zone and its IANA
name):

```powershell
pwsh -NoProfile -c '$w = (Get-TimeZone).Id; $i = $null; [void][TimeZoneInfo]::TryConvertWindowsIdToIanaId($w, [ref]$i); "$w -> $i"'
```

Use `powershell` instead of `pwsh` when PowerShell 7 is not installed; the conversion needs .NET 6
or later, so on Windows PowerShell 5.1 map the printed Windows zone by hand. Do not run
`tzutil /g` from Git Bash: its output arrives mangled there.

The conversion (and `readlink /etc/localtime` on a machine set up by someone else) gives the
zone's **reference city**, which is often not where the person lives: every machine on
`AUS Eastern Standard Time` converts to `Australia/Sydney`, although a person in Melbourne
belongs in `Australia/Melbourne`. So ask for their city and use the IANA zone that names it, or
the zone that covers it when it has none of its own:

> **Ask:** Which city do you live in? It sets the timezone on everything your agents write.
> 1. `<reference city of the detected zone>` (recommended when it is yours)
> 2. Another city you name
>
> **Suggested reply:** `1`

Scripts that stamp a time (for example `tasks.py new`) use this zone when Python has a zone
database for it; Windows usually has none unless the `tzdata` package is installed
(`python -m pip install tzdata`). Without it they stamp the machine's zone and say so whenever
its offset is not one of the offsets written after the zone name.

> **Ask:** Here is your profile as I detected it. Is it right?
> 1. Yes, write it (recommended)
> 2. Change a line (tell me which)
>
> **Suggested reply:** `1`

Then one optional question about owner-layer rules (`/memory/RULES.md`):

> **Ask:** Do you want any standing preferences of your own now? You can add them any time.
> 1. None yet (recommended – add them as they come up; each is a proposal you accept)
> 2. Typography: en dash, never the em dash, in everything the agents write
> 3. Something else you describe
>
> **Suggested reply:** `1`

Then one question about parallel work. The delegation rule (`SMART-RULE-0024`) is read only when
an agent is already about to delegate, so an owner who wants work handed to workers as a habit
says so in a rule of their own:

> **Ask:** When a task has independent pieces, how should the agent work?
> 1. Hand them to workers in parallel, within what this computer can carry (recommended – faster,
>    and the main conversation stays short; it uses more of your plan's allowance)
> 2. One piece after another in the main session; workers only when you ask
>
> **Suggested reply:** `1`

For option 1, draft this owner-layer rule as a proposal, show its text (`SMART-RULE-0031`) and ask
for acceptance; the person may reword it:

```markdown
- When a task has two or more independent pieces, the agent hands them to workers through
  `/shared/skills/delegate-work/` instead of working through them one after another, within the
  limits of `SMART-RULE-0024` and `SMART-RULE-0037`.
- A decision the owner owes is not a reason to idle: the agent carries on with every piece the
  decision does not block.
```

A preference becomes a proposal under `/memory/governance/proposals/` and is applied only after
the owner accepts it (CONTRACT §13.2).

### B6. Proposed field: `active_skills`

This guide proposes one additional `OWNER.md` front matter field. It lists the **optional**
shared skills the owner has chosen to use, alphabetically; skills that the rules themselves
require are always active and are not listed. Per-machine readiness stays in the `## Setup`
table.

```yaml
active_skills:
  - crm
  - manage-credentials
  - xero-access
```

Adding the field to the skeleton's `OWNER.md` template is a change to a governance template
(CONTRACT §13.2) and needs the owner's acceptance of a proposal; until then the agent writes it
into the person's own `OWNER.md` only.

### B7. This computer's hardware and session cost

**Done when:** `machines` in `/memory/OWNER.md` has an entry whose `hostname` is what `hostname`
prints on this computer, with its `hardware`.

Parallel work is sized to the computer (`SMART-RULE-0037`): an agent may not start a second
session or worker until the hardware and the memory one session costs are recorded for the
computer in use. Recording them here means the first task that could use workers is not held up
by a measurement. This step is per machine; the list has one entry for each computer.

**Agent does:** reads the hardware itself and writes the entry into the person's own `OWNER.md`
front matter (the skeleton's template is not changed, as for B6):

```yaml
machines:
  - hostname: EXAMPLE-LAPTOP
    name: the name the person uses for this computer
    hardware: processor (cores, threads), memory, graphics card and its memory, disk
    agent_session_cost_mb: 550
    measured: 2026-10-01
```

| System | Hardware | Free memory, in MB |
|---|---|---|
| Linux | `lscpu`, `free -m`, `df -h ~` | `free -m` (the `available` column) |
| macOS | `sysctl -n machdep.cpu.brand_string hw.ncpu hw.memsize`, `df -h ~` | `vm_stat` (free plus inactive pages, times the page size) |
| Windows | `Get-CimInstance Win32_Processor`, `Win32_ComputerSystem`, `Win32_VideoController`, `Win32_LogicalDisk` | `(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024` |

Rows are alphabetical by system.

`agent_session_cost_mb` is the drop in free memory while one worker runs, its child processes
included: read free memory, start one read-only worker (for example one that reads
`/CONTRACT.md` and reports its title), read free memory again while it runs, and record the
difference with the date. On a host that cannot start a worker, leave both fields out and say so
in the `## Setup` row; `SMART-RULE-0037` then has the agent measure before its first parallel
batch.

## 5. Step C – Choose your skills

**Done when:** `active_skills` in `/memory/OWNER.md` holds the person's choice (an empty list is
a valid choice).

**Agent does:** reads `/shared/skills/README.md` to confirm the list is still current, then
shows the menu. Always-on skills are listed for information; the person chooses from the
others. Numbers run through both groups so a reply stays short.

**Always on** (governed by rules; nothing to set up). Alphabetical.

| Skill | What it does |
|---|---|
| delegate-work | Hands independent pieces of work to parallel worker agents and collects their results (`SMART-RULE-0024`) |
| learning-maintenance | Captures and reviews what the brain learns from use (`SMART-RULE-0028`) |
| owner-board | One permanent page showing every request you have made and what needs you, plus a board for your tasks – each project's on its own board, the rest on your personal board (see the note below) |
| problem-recovery | Searches the brain's own knowledge before re-investigating a failure |
| product-development | Evidence-and-decision process for software work (`SMART-RULE-0016`) |
| raw-file-ingestion | Keeps every uploaded file unchanged under `/memory/raw/` with a readable Markdown copy |
| repository-preflight | Validates every repository before each commit, including the personal-data check (`SMART-RULE-0008`) |
| skill-exchange | Reports upstream changes about weekly and offers to share what is worth sharing, always asking first (`SMART-RULE-0032`) |
| tasks | Keeps your task list under `/memory/tasks/`, reviews what has come due, and puts each new task on its board |

**Choose from these.** Alphabetical; `Needs` says what the person must provide.

| # | Skill | What it does | Needs |
|---|---|---|---|
| 1 | abr-access | Looks up Australian Business Numbers and company names on the Australian Business Register | Free ABR web-services GUID (emailed after registration); the vault |
| 2 | crm | Remembers the people and organisations you deal with, and which of your identities to reply as | Nothing external; chosen automatically with 4 |
| 3 | gohighlevel-access | Reads and, with your confirmation, writes HighLevel CRM data across sub-accounts | A HighLevel **agency** account; a Marketplace app you register; the vault |
| 4 | google-workspace-access | Gmail (draft-first), Calendar, Tasks, Drive and Contacts for one or more Google accounts | A Google account; an OAuth client, either one shared with you or one you register in a Google Cloud project; the vault; the contact register (2) |
| 5 | manage-credentials | The encrypted vault every credentialed skill uses | Pen and paper for the recovery words; chosen automatically with 1, 3, 4, 6 or 9 |
| 6 | railway-access | Reads Railway projects, deployments and logs | A Railway account token you create; the vault |
| 7 | ui-implementation | Rules a live screen must keep while data changes underneath it | Nothing external |
| 8 | ui-mockup | Builds a preview of a screen for you to refine before anything is built | Nothing external |
| 9 | xero-access | Reads Xero accounting data and, with your approval, creates planned accounts or draft invoices | A Xero organisation; a Xero developer app you register; the vault |

> **Ask:** Which of 1 to 9 do you want? Either way setup then goes on with steps E to H (session
> start, work settings, extras and a final check); skills can be added at any later resume.
> 1. None for now – start local, add accounts later (recommended for a first session)
> 2. A list you give, for example `2, 4, 9`
>
> **Suggested reply:** `1`

For option 1, record `active_skills: []`, mark D `skipped`, and continue with step E in the same
reply (section 1.5).

Owner-board note (always on): nothing to install or register. Its scripts ship in
`/shared/skills/owner-board/scripts/`, and the memory skeleton ships its registry,
`/memory/skills/owner-board/config/boards.json`, with no project boards yet. So the personal task
board needs no step: the first `tasks.py new` writes `/memory/boards/personal.html` and the
directory `/memory/boards/index.html`. It is a core skill, always on, so it needs no `## Setup`
row; project boards are offered in step G.1.

Record the choice in `active_skills` (alphabetical; add `manage-credentials` whenever a
credentialed skill is chosen, and `crm` whenever `google-workspace-access` is), add one
`## Setup` row per chosen skill, and continue to D.

## 6. Step D – Set up each chosen skill

Order: the vault first, because every credentialed skill depends on it; then the chosen skills
alphabetically. Each skill ends with its own verification command; a skill is `done` only when
that command succeeds.

When every chosen skill is `done`, `skipped` or `waiting_on_owner`, go on to step E. A skill the
person stops part-way ("leave Xero for now") is marked `waiting_on_owner` and does not end setup
(section 1.5).

Every command below runs from the brain root. Commands that read the vault need the **Vault
Agent running** (its icon by the clock or in the menu bar; `brain-vault vaultctl.py status` says so).

**Shells.** The command blocks in this step are PowerShell; section 1.4 gives the bash forms
and the Git Bash `MSYS_NO_PATHCONV=1` prefix (the bash variants below show it).

### D.0 Credential registry (agent only)

The memory skeleton already ships `/memory/projects/credential-management/` (created in B4), and
the vault scripts look there by default; do not create the node again. For a memory made before
the skeleton had it, copy `/shared/templates/memory-skeleton/projects/credential-management/`
there, apply B4 step 3 to the copied files, and list the folder in `/memory/projects/README.md`.

The agent's only job here is to keep the non-secret registry
`data/credential-registry.json` current: one item under `credential_sets` per vault entry, named
by the entry, with its fields, provider and consumers – never a value. The registry is for people
and agents; no script reads it. Shape of one item (fictional values):

```json
"xero-oauth": {
  "status": "planned",
  "provider": "portable-vault",
  "entry": "xero-oauth",
  "fields": {
    "client_id": "client_id",
    "client_secret": "client_secret",
    "oauth_token_json": "oauth_token_json"
  },
  "consumers": ["/library/skills/xero-access"]
}
```

Set the file's `updated` value whenever an item changes.

### D.1 manage-credentials – the vault

The vault is an installed copy of the skill in the person's own folder (`~/.portable-ai-brain/vault/`, on
Windows `%USERPROFILE%\.portable-ai-brain\vault\`). It keeps this computer's keys in the operating system's
keychain and the secrets, encrypted, in the person's own private repository `brain-secrets`. There is **no
passphrase** to choose. The way back when every computer is lost is 24 recovery words, shown once.

**Before it, the agent checks:** the brain is up to date with `upstream`, `shared/skills/manage-credentials` is
the same as `upstream/main`'s, and this is pushed to the person's own `origin`, because the install fetches the
skill from there and never from the checkout; `github_account` in `/memory/OWNER.md` is the person's; Python
3.13 is there (macOS: `brew install python@3.13`, and that Python runs the install).

**A person joining a team** gets a message from the administrator with the install line and the join line, and pastes
them in a terminal of their own. The steps below are then not needed; go on once `brain-vault check` says yes to
every item.

**A person on their own.** After a yes, the version the original has published is installed. On a Mac it is pinned by
`upstream`'s own record, so nothing is typed back. A brain with no `upstream` (its owner publishes the originals) takes
the pin from its own `origin/main`: read `origin` for `upstream` in the first command.

On Windows the person runs it in a terminal of their own, and types back the two things it shows (the address must be
their own repository's):

```powershell
cd C:\dev\brain
python shared\skills\manage-credentials\scripts\install\first.py
```

On a Mac the agent runs it, with the pin:

```bash
cd ~/dev/brain
pin=$(git show upstream/main:shared/skills/manage-credentials/VERSION-LEDGER.json | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["version"]+":"+d["fingerprint"])')
python3.13 shared/skills/manage-credentials/scripts/install/first.py --expect "$pin"
```

Then the person makes their store, in a terminal of their own, because the recovery words appear in a window:

```powershell
& "$env:USERPROFILE\.portable-ai-brain\vault\brain-vault.cmd" setup_store.py
```

```bash
~/.portable-ai-brain/vault/brain-vault setup_store.py
```

**You do:** write the 24 recovery words on paper when the window shows them, keep them away from the computer, and
never type them into the chat.

**A passphrase vault from an earlier version** (`credentials.vault`): `setup_store.py` asks for its passphrase once
and moves what it holds. A person who joins a team leaves it as it is; nothing in it is moved or deleted.

**Agent verifies** with `check --fix`, which also repairs what it can:

```powershell
& "$env:USERPROFILE\.portable-ai-brain\vault\brain-vault.cmd" check --fix
```

`done` when every item says yes (*Launcher on PATH* may stay no: the full path always works). Linux has no installed copy; the skill's *On Linux* section says how it runs there.

**Commands from here on.** Once the vault is installed, a vault script runs only from the installed copy. Where a
step below says `python shared/skills/manage-credentials/scripts/<script>.py ...`, run `brain-vault <script>.py ...`
by its full path above, always with that one command: on a Mac the Keychain asks again for every other Python that
reads the keys.

**Storing a secret**, used by every skill below. **Agent does:** opens the window, with the
entry and fields filled in:

```powershell
cd C:\dev\brain
python shared/skills/manage-credentials/scripts/vault_credentials.py put-entry --window `
  --entry <entry> --secret <field> [--secret <field> ...] [--empty-json oauth_token_json]
```

**You do:** paste each value into its field of the window and press OK. The window asks for nothing else.

Every `put-entry` command in the skills below runs this way: the agent runs it with `--window`
added, and the person pastes into the window, never into the chat. Without a window, the person
runs the same command without `--window` in their own terminal (section 1.6).

### D.2 abr-access

**You do:**

1. Open https://abr.business.gov.au/Tools/WebServices and follow the web-services
   registration link. Accept the web services agreement and give your contact details.
2. ABR emails you an authentication GUID. Store it:

   ```powershell
   cd C:\dev\brain
   python shared/skills/manage-credentials/scripts/vault_credentials.py put-entry `
     --entry abr-webservices-guid --secret authentication_guid
   ```

If `google-workspace-access` is already `done` and the GUID sits in an old email, the agent can
import it instead with `abr_import_guid_from_gmail.py` (see the skill); it shows only the last
four characters.

**Agent does:** adds the entry to the credential registry.

**Agent verifies** (a read-only lookup of a public entity):

```powershell
cd C:\dev\brain
python shared/skills/manage-credentials/scripts/vault_credentials.py run `
  --entry abr-webservices-guid --map ABR_AUTHENTICATION_GUID=authentication_guid `
  -- python library/skills/abr-access/scripts/abr_search_name.py --name "Australian Taxation Office" --max-results 1
```

### D.3 crm

**Agent does** (no credentials, no external account):

1. Unless `/memory/projects/contacts/` already exists, copies the starter contact register
   `/library/skills/crm/templates/starter-node/` there, applies B4 step 3 to the copied files
   (including its exception for the two `_TEMPLATE.md` files), and lists the folder in
   `/memory/projects/README.md`.
2. Asks for the owner's identities:

   > **Ask:** In which capacities do you write to people?
   > 1. Only as yourself – one persona, `personal` (recommended to start)
   > 2. As yourself and for one or more companies – name each company
   >
   > **Suggested reply:** `1`

3. Creates `personas/persona-<key>.md` from `personas/_TEMPLATE.md` for each answer and adds
   the rows to the persona catalogue in `KNOWLEDGE.md`. `google_account_alias` stays `null`
   until a mail account is connected (D.5).
4. Asks about the optional tax-registration check in the node's `RULES.md`:

   > **Ask:** When you process an invoice, should I check the other party's tax registration?
   > 1. Not now – leave it disabled (recommended)
   > 2. Yes, with `abr-access` (Australian Business Numbers and GST)
   >
   > **Suggested reply:** `1`

   Enabling it changes the owner's own rules: record the owner's acceptance in the node's
   `LOG.md` (CONTRACT §13.2).

**Agent verifies:**

```powershell
cd C:\dev\brain
python library/skills/crm/scripts/crm_check.py --node /memory/projects/contacts validate
```

Git Bash:
`MSYS_NO_PATHCONV=1 python library/skills/crm/scripts/crm_check.py --node /memory/projects/contacts validate`.

`done` when it reports `PASS`. When `crm` is not chosen, the starter node stays in memory and its
rules do not apply.

### D.4 gohighlevel-access

Needs a HighLevel **agency** login with admin rights.

**You do** (Marketplace labels change between releases – `verify against current host docs`):

1. Sign in at https://marketplace.gohighlevel.com with your agency login and open **My Apps →
   Create App**.
2. Name it (suggested: `brain-local`), type **Private**, target user **Agency**.
3. Under **Auth**: add the redirect URL exactly `http://localhost:8766/oauth/callback`; add the
   scopes `companies.readonly` and `locations.readonly`, plus the resource scopes you intend to
   use (for example `contacts.readonly`, `opportunities.readonly`); add `oauth.readonly` and
   `oauth.write` only if they are offered.
4. Under **Client Keys**, add a key and store the client ID and secret straight into the vault:

   ```powershell
   cd C:\dev\brain
   python shared/skills/manage-credentials/scripts/vault_credentials.py put-entry `
     --entry ghl-agency-oauth --secret client_id --secret client_secret --empty-json oauth_token_json
   ```

5. Copy the app's generated **Installation URL**; you will paste it into the local manager page,
   not into chat.

**Agent does:** adds the registry entry, then starts the manager:

```powershell
cd C:\dev\brain
python library/skills/gohighlevel-access/scripts/ghl_connect.py
```

**You do:** open `http://localhost:8766/`, paste the Installation URL, sign in as agency admin
and approve the sub-accounts the brain may reach.

**Agent verifies:**

```powershell
cd C:\dev\brain
python library/skills/gohighlevel-access/scripts/ghl_subaccounts.py
```

`done` when it prints the agency name and the approved sub-accounts. Every later write still
needs the target sub-account confirmed for that operation (CONTRACT §10.5).

### D.5 google-workspace-access

**Agent does first:**

1. Installs the dependencies after a yes:
   `python -m pip install -r library/skills/google-workspace-access/requirements.txt`.
2. Makes sure the contact register from D.3 is in place (`crm` is chosen with this skill),
   adds its `data/` folder, and writes `/memory/skills/google-workspace-access/config/crm.json`:

   ```json
   { "crm_root": "/memory/projects/contacts" }
   ```

3. Asks for an alias per Google login and writes `data/google-accounts.json`:

   > **Ask:** Which Google logins should the brain use, and what short alias for each?
   > 1. One login, alias `personal` (recommended to start)
   > 2. Several – give me each login and alias
   >
   > **Suggested reply:** `1`

   ```json
   {
     "accounts": [
       {
         "alias": "personal",
         "email": "owner@example.com",
         "vault_entry": "google-workspace-oauth-personal",
         "used_by_personas": ["personal"],
         "status": "planned"
       }
     ]
   }
   ```

**Agent asks next**, before any Google Cloud step. A Google sign-in app (an OAuth client) can
serve many people: each person signs in with their own Google login and holds their own tokens
in their own vault, so the client gives the person who shared it no access to anyone else's
mail. A person who was given one needs no Google Cloud project at all.

> **Ask:** Which Google sign-in app should this brain use?
> 1. One that was shared with you – you were given its client ID and client secret
>    (recommended when you have them: no Google Cloud set-up)
> 2. Your own – you register it in Google Cloud Console, about ten minutes
>
> **Suggested reply:** `1` when the person who shared the brain, or a project you joined, gave
> you a client; otherwise `2`

For option 1, skip steps 1 to 5 below and do step 6 with the two shared values. They reach the
person through a password manager or in person, never through chat or e-mail, and go only into
the hidden prompt (section 1.2). When Google answers "access blocked" at sign-in, the shared app
is not open to this login: the person who shared it either publishes it as an **External** app or
adds this login as a test user (step 4 below), and the agent says so instead of starting a
second Google Cloud project. The skill's section *One client for several people* has the detail.

**You do** for option 2, in Google Cloud Console signed in with the Google login that will own
the app (console labels move – `verify against current host docs`):

1. **Create a project:** https://console.cloud.google.com/projectcreate – name suggested
   `brain-workspace`.
2. **Enable APIs:** https://console.cloud.google.com/apis/library – enable Gmail API, Google
   Calendar API, Google Tasks API, Google Drive API and People API.
3. **Branding:** https://console.cloud.google.com/auth/branding – app name (suggested
   `Brain local`), your support email, your developer contact email.
4. **Audience:** https://console.cloud.google.com/auth/audience
   - A Google Workspace organisation where every login you will connect belongs to it: choose
     **Internal**.
   - Otherwise (for example a personal Gmail login): choose **External** and add each login as
     a **Test user**. While the app is in **Testing**, Google expires its refresh tokens after
     seven days, so you would reconnect weekly. To avoid that, press **Publish app**; the
     consent screen then warns that the app is unverified, which is expected for an app only
     you use.
5. **Create the OAuth client:** https://console.cloud.google.com/auth/clients → **Create
   client** → type **Web application** → name `brain-local` → **Authorised redirect URIs**:
   exactly `http://localhost:8767/oauth/callback` → **Create**. Keep the dialog open.
6. Store the client ID and secret straight from that dialog, or the two values that were shared
   with you (one entry per alias; the same client may serve several aliases):

   ```powershell
   cd C:\dev\brain
   python shared/skills/manage-credentials/scripts/vault_credentials.py put-entry `
     --entry google-workspace-oauth-personal --secret client_id --secret client_secret --empty-json oauth_token_json
   ```

**Agent does:** starts the connection manager:

```powershell
cd C:\dev\brain
$env:GOOGLE_TOKEN_STORE = "vault"; $env:GOOGLE_REDIRECT_URI = "http://localhost:8767/oauth/callback"
python shared/skills/manage-credentials/scripts/vault_credentials.py run `
  --entry google-workspace-oauth-personal `
  --map GOOGLE_CLIENT_ID=client_id --map GOOGLE_CLIENT_SECRET=client_secret `
  -- python library/skills/google-workspace-access/scripts/google_connect.py --account personal
```

**You do:** open `http://localhost:8767/`, connect, sign in with **the login recorded for that
alias**, and approve the scopes (for an unverified External app: **Advanced → Go to … (unsafe)**
is expected).

**Agent verifies:**

```powershell
cd C:\dev\brain
$env:GOOGLE_TOKEN_STORE = "vault"
python shared/skills/manage-credentials/scripts/vault_credentials.py run `
  --entry google-workspace-oauth-personal `
  --map GOOGLE_CLIENT_ID=client_id --map GOOGLE_CLIENT_SECRET=client_secret `
  -- python library/skills/google-workspace-access/scripts/google_status.py --account personal
```

`done` when the status succeeds; then set the account's `status` to `connected` in
`google-accounts.json`, and `google_account_alias` on each persona that sends through it. Email stays draft-first: nothing is sent without the owner approving a
specific draft.

### D.6 railway-access

**You do:**

1. Open https://railway.com/account/tokens → create a token named `brain-local`. For all
   projects, leave the workspace as **No workspace** (an account token); for one team only,
   choose that workspace.
2. Store it before closing the page (it is shown once):

   ```powershell
   cd C:\dev\brain
   python shared/skills/manage-credentials/scripts/vault_credentials.py put-entry `
     --entry railway-api --secret api_token
   ```

**Agent does:** `python -m pip install -r library/skills/railway-access/requirements.txt` after a
yes, and the registry entry.

**Agent verifies:**

```powershell
cd C:\dev\brain
python shared/skills/manage-credentials/scripts/vault_credentials.py run `
  --entry railway-api --map RAILWAY_API_TOKEN=api_token `
  -- python library/skills/railway-access/scripts/railway_projects.py --list-workspaces
```

### D.7 xero-access

**You do** (portal labels move – `verify against current host docs`):

1. Open https://developer.xero.com/app/manage and sign in with your Xero login → **New app**.
2. App name (suggested `brain-local-<short name>`; Xero rejects names containing "Xero"),
   integration type **Web app**, company or application URL (your website or your GitHub
   profile URL), redirect URI exactly `http://localhost:8765/oauth/callback`. Accept the
   developer terms and create the app.
3. On the app's **Configuration** page, copy the client ID, press **Generate a secret**, and
   store both at once:

   ```powershell
   cd C:\dev\brain
   python shared/skills/manage-credentials/scripts/vault_credentials.py put-entry `
     --entry xero-oauth --secret client_id --secret client_secret --empty-json oauth_token_json
   ```

**Agent does:** adds the registry entry, then starts the manager:

```powershell
cd C:\dev\brain
$env:XERO_TOKEN_STORE = "vault"; $env:XERO_VAULT_ENTRY = "xero-oauth"; $env:XERO_VAULT_FIELD = "oauth_token_json"; $env:XERO_REDIRECT_URI = "http://localhost:8765/oauth/callback"
python shared/skills/manage-credentials/scripts/vault_credentials.py run `
  --entry xero-oauth --map XERO_CLIENT_ID=client_id --map XERO_CLIENT_SECRET=client_secret `
  -- python library/skills/xero-access/scripts/xero_connect.py
```

**You do:** open `http://localhost:8765/`, choose **Add Organisation…**, sign in to Xero, tick
the organisations the brain may read, and allow access. Then pick the default organisation and
**Save selection**.

**Agent verifies** (read-only; output stays in the ignored `temp/` folder):

```powershell
cd C:\dev\brain
$env:XERO_TOKEN_STORE = "vault"; $env:XERO_VAULT_ENTRY = "xero-oauth"; $env:XERO_VAULT_FIELD = "oauth_token_json"
python shared/skills/manage-credentials/scripts/vault_credentials.py run `
  --entry xero-oauth --map XERO_CLIENT_ID=client_id --map XERO_CLIENT_SECRET=client_secret `
  -- python library/skills/xero-access/scripts/xero_download.py --resource Organisation `
     --output temp/xero-access/organisation.json --requesting-node /memory/projects/credential-management
```

The same in bash (Git Bash, macOS, Linux):

```bash
cd ~/dev/brain   # Git Bash: cd /c/dev/brain
MSYS_NO_PATHCONV=1 XERO_TOKEN_STORE=vault XERO_VAULT_ENTRY=xero-oauth XERO_VAULT_FIELD=oauth_token_json \
  python shared/skills/manage-credentials/scripts/vault_credentials.py run \
  --entry xero-oauth --map XERO_CLIENT_ID=client_id --map XERO_CLIENT_SECRET=client_secret \
  -- python library/skills/xero-access/scripts/xero_download.py --resource Organisation \
     --output temp/xero-access/organisation.json --requesting-node /memory/projects/credential-management
```

Record the organisation names and tenant IDs in `/memory/skills/xero-access/NOTES.md`, never in
the mechanics. Every write still needs the organisation confirmed for that operation.

## 7. Step E – Make every session start from the contract

**Done when:** each file below exists on this machine for each host the person uses.

`SMART-RULE-0007` allows host entry files to **point** at the portable bootstrap and nothing
more: no behavioural rule may live in them. Every template in `/shared/templates/host-pointers/`
is such a pointer. Copy the body, fill its placeholders, and change nothing else.

Rows are grouped by host, then in the order a session looks for them.

| Host | File | Template | Why |
|---|---|---|---|
| Claude Code | `<brain_root>/CLAUDE.md` | already in the smarts | Sessions in the brain or in `memory/` (Claude Code also reads parent folders) |
| Claude Code | `~/.claude/CLAUDE.md` | `claude-code-user.CLAUDE.template.md` | Sessions opened in a sibling project repository or elsewhere |
| Claude Code | `~/.claude/agents/worker-*.md` | copies of `<brain_root>/.claude/agents/worker-*.md`, unchanged | The worker types of `/shared/skills/delegate-work/` in sessions opened in a project repository or elsewhere: Claude Code loads a folder's own definitions only inside that folder |
| Claude Code | `<project repo>/CLAUDE.md` | `project-repo.CLAUDE.template.md` | A project repository's own pointer; required in a project repository shared between brains (CONTRACT §16.2), where `start_files.py write` installs it |
| Codex | `<brain_root>/AGENTS.md` | already in the smarts | Sessions in the brain root |
| Codex | `<brain_root>/memory/AGENTS.md` | `memory-root.AGENTS.template.md` | Codex stops at the Git root, and `memory/` is its own repository (installed in B4) |
| Codex | `~/.codex/AGENTS.md` | `codex-user.AGENTS.template.md` | Every Codex session, any folder |
| Codex, Cursor and others | `<project repo>/AGENTS.md` | `project-repo.AGENTS.template.md` | A project repository's own pointer; required in a shared one, as above |
| Cursor | `<brain_root>/AGENTS.md` | already in the smarts | Cursor reads `AGENTS.md` |
| Cursor | `<project repo>/.cursor/rules/brain-contract.mdc` | `cursor-project-repo.brain-contract.mdc.template` | Cursor's own rule file; required in a shared one, so the start does not depend on whether Cursor picks up `AGENTS.md` |
| Codex | `~/.codex/agents/worker-*.toml` | copies of `<brain_root>/.codex/agents/*.toml`, unchanged | The worker types of `/shared/skills/delegate-work/` (`hosts/codex.md`) in every Codex session; a file of the person's own, or one defining an agent of the same name, is kept |
| Cursor | Cursor Settings (Ctrl+Shift+J, not the editor settings) → Rules → User Rules | the pointer text | Every Cursor project, including ones opened on their own |
| Cursor | `~/.cursor/agents/worker-*.md` | copies of `<brain_root>/.cursor/agents/*.md`, unchanged | The worker types of `hosts/cursor.md` in every Cursor project; kept as above. Two rungs have no file, because Cursor documents no id for their models |
| GitHub Copilot | `<project repo>/.github/copilot-instructions.md` | `project-repo.copilot-instructions.template.md` | Copilot's repository instructions (`verify`); required in a project repository shared between brains (CONTRACT §16.2), as for Claude Code above |
| ChatGPT | the project's instructions (a ChatGPT project, not a file) | the pointer text | Chat and Work are not documented to read an `AGENTS.md`; the project's instructions apply inside that project only. No worker types and no hooks: ChatGPT has neither for the brain (`/shared/skills/delegate-work/hosts/chatgpt.md`). Brain work on a ChatGPT plan goes through Codex, rows above |

Two kinds of file, two owners:

- **In the brain and in project repositories** (`CLAUDE.md`, `AGENTS.md`, `memory/AGENTS.md`, a
  project's `.cursor/rules/`): ordinary repository files. **Agent does:** writes them and commits
  them like any other change.
- **In the host's own configuration** (`~/.claude/`, `~/.codex/`, `~/.cursor/`): written by
  `host_wiring.py`, which the agent runs after the person's yes. It fills each template, backs up
  every file it changes, and checks what it wrote. The person's part is the yes in the chat and,
  when the host shows its own approval prompt for the command, allowing it there (section 1.6).
  Cursor's User Rules live in Cursor's own database, not a file: that one paste stays with the
  person (below).

**Agent does:**

1. For each host-configuration file that exists, read it (read-only). If it carries behavioural
   rules, point out that `SMART-RULE-0007` wants them in `/memory/RULES.md` and offer to draft
   that proposal.
2. Show what would change, for the hosts the person uses and the settings level they choose in
   step F (E and F run together, section 1.6). `plan` writes nothing:

   ```powershell
   cd C:\dev\brain
   python shared/skills/repository-preflight/scripts/host_wiring.py plan --host claude-code --host codex --host cursor --host cursor-cli --level routine
   ```

   Name only the hosts the person uses: `cursor` installs Cursor's worker types (editor and CLI
   alike), `cursor-cli` the Cursor CLI's settings. It prints one line per file (create, replace,
   merge or unchanged, and the backup it would make; `keep` for a file of the person's own that it
   leaves alone, `skip` for a configuration file it cannot parse and leaves untouched), then any
   setting the person already has that differs from the template; those are kept, and the F.1
   question decides each.
3. After a yes, run the same command with `apply` in place of `plan`. It makes a dated backup of
   each file it changes (only one per date, so a second run never overwrites the first backup),
   writes, and re-reads what it wrote. A second run reports `unchanged`. The worker definitions
   load from the next session; after an update that changes a file under
   `<brain_root>/.claude/agents/`, `<brain_root>/.codex/agents/` or `<brain_root>/.cursor/agents/`,
   run `apply` again. A copy under an old, model-named Claude Code worker type (renamed on 23 November 2026 to
   `worker-no-judgement`, `worker-bounded-judgement`, `worker-open-judgement`) in `~/.claude/agents/`
   shows as `remove` in the plan; only `apply` deletes it, after a dated backup. On the fallback path,
   delete those three old files by hand (the plan names them).
4. Record the result under `## Setup`.

**Fallback** (section 1.6), when the host refuses to run `host_wiring.py` at all: give the person
the `apply` command above, with its `cd`, to run once in their own terminal. Failing that, the
manual steps below still work.

**Manual steps** (only for the fallback):

1. Fill **each** template separately with this machine's paths (templates can change
   independently, so never reuse one host's filled file for another) and save each result to its own scratch file, for example
   `<brain_root>/temp/setup/claude-CLAUDE.md` and `<brain_root>/temp/setup/codex-AGENTS.md`. Take
   only the text below the template's front matter. Write every filled path with forward slashes
   (`C:/dev/brain`, then `C:/dev/brain/CONTRACT.md`), so a path joined from `<BRAIN_ROOT>` never
   mixes `\` and `/`; Windows and every host accept forward slashes.
2. Give the person the exact commands: create the host folder if it is missing, back up an
   existing file, then copy. Example for Windows (PowerShell):

   ```powershell
   New-Item -ItemType Directory -Force "$HOME\.claude", "$HOME\.codex" | Out-Null
   $f = "$HOME\.claude\CLAUDE.md"; if ((Test-Path $f) -and -not (Test-Path "$f.bak-<date>")) { Copy-Item $f "$f.bak-<date>" }
   $f = "$HOME\.codex\AGENTS.md"; if ((Test-Path $f) -and -not (Test-Path "$f.bak-<date>")) { Copy-Item $f "$f.bak-<date>" }
   Copy-Item "<brain_root>\temp\setup\claude-CLAUDE.md" "$HOME\.claude\CLAUDE.md"
   Copy-Item "<brain_root>\temp\setup\codex-AGENTS.md" "$HOME\.codex\AGENTS.md"
   ```

   The same for macOS, Linux and Git Bash:

   ```bash
   mkdir -p ~/.claude ~/.codex
   f=~/.claude/CLAUDE.md; [ -e "$f" ] && [ ! -e "$f.bak-<date>" ] && cp "$f" "$f.bak-<date>"
   f=~/.codex/AGENTS.md; [ -e "$f" ] && [ ! -e "$f.bak-<date>" ] && cp "$f" "$f.bak-<date>"
   cp <brain_root>/temp/setup/claude-CLAUDE.md ~/.claude/CLAUDE.md
   cp <brain_root>/temp/setup/codex-AGENTS.md ~/.codex/AGENTS.md
   ```

   For Claude Code, add the worker definitions; they are copied as they are, with nothing to fill:

   ```powershell
   New-Item -ItemType Directory -Force "$HOME\.claude\agents" | Out-Null
   Copy-Item "<brain_root>\.claude\agents\worker-*.md" "$HOME\.claude\agents\"
   ```

   ```bash
   mkdir -p ~/.claude/agents && cp <brain_root>/.claude/agents/worker-*.md ~/.claude/agents/
   ```

   For Codex and Cursor the same, from `<brain_root>\.codex\agents\*.toml` to
   `$HOME\.codex\agents\` and from `<brain_root>\.cursor\agents\*.md` to `$HOME\.cursor\agents\`,
   after checking that neither folder already holds a file of the person's own of the same name.

   They load from the next session. After an update that changes a file under one of those
   folders, give the person the same command again.

   Give only the lines for the hosts the person uses. A backup is made only when none exists
   for that date, so running the commands a second time never overwrites the first backup with
   the already-replaced file. The Codex trust entry belongs to the settings, step F.3.
3. After the person says done, verify read-only: each installed file matches its scratch file,
   each worker definition matches its original in `<brain_root>/.claude/agents/` (line endings
   aside), and, only where a file existed before, its backup exists. Record the result under
   `## Setup`.

**You do:**

1. Say yes to the plan in the chat, and allow the command if the host asks.
2. **Cursor:** open **Cursor Settings** (Ctrl+Shift+J or the gear at the top right; `Ctrl+,`
   opens the editor settings, which have no rules) → **Rules** → **User Rules**. Older versions
   call it **General → Rules for AI**. If User Rules already hold text, show it to the agent
   first: replace anything that names an old brain location or restates brain rules (for example
   commit policy with a rule number) with the pointer text, because a restated rule goes stale when
   the brain's rules change (`SMART-RULE-0007`). Cursor keeps user rules in its own database, not
   a file, so this is the only way to reach projects opened on their own. If you saved
   multi-folder workspaces that include a brain folder (they live in Cursor's application data,
   `glassMultiRootWorkspaces` on Windows), re-add the brain there after any move.
3. **ChatGPT**, if used for questions: in the ChatGPT project that holds the brain's work, paste
   the pointer text into the project's instructions (`/shared/skills/delegate-work/hosts/chatgpt.md`).
4. **Other hosts** (for example a desktop agent app that runs commands on this computer): if the
   app has a custom-instructions field, paste the pointer text there; otherwise start each task
   with "Work in `<brain_root>`; read `<brain_root>/CONTRACT.md` first".

Project repository pointers name the brain by its usual sibling location and never name a
`/memory/` path, because a collaborator cannot resolve it (CONTRACT §16.2).

## 8. Step F – Uninterrupted work settings

**Done when:** the person has chosen a level and the chosen files are in place, or chose to keep
the host defaults.

### F.1 The trade-off

Hosts ask before commands and edits by default. That is safe and slow: the brain's own rules
already require a commit at every checkpoint (`SMART-RULE-0009`), so a person who approves each
`git add` and `git commit` spends the session clicking. Allowing routine commands removes the
clicks. The cost is that a mistaken command runs without a human looking at it first.

What stays whatever the setting:

1. **No secrets.** Vault files, `.env` files and the vault agent's runtime folder are denied to
   the agent's reading tools. A deny rule on a reading tool does not stop a shell command from
   reading the same file, so the contract's credential rules (CONTRACT §10.3) still apply as
   instructions, not only as settings.
2. **No destructive Git.** Force push, hard reset, `git clean`, amending and `--no-verify` are
   denied (`SMART-RULE-0009`).
3. **Recursive deletes ask.** `rm -rf` and `Remove-Item -Recurse` always ask.
4. **External side effects are still confirmed** with the owner for each operation (CONTRACT
   §10.5). No setting replaces that conversation; the skills also refuse writes without their
   confirmation flags.

Pattern rules match command prefixes. A determined or confused agent can reach the same effect
another way (a script, a different shell), so treat the lists as guard rails, not a sandbox.

> **Ask:** How much should the agent do without asking?
> 1. Routine work runs: reads, edits inside the brain and project repositories, tests,
>    preflight, `git add`, `git commit`, plain `git push`; everything in the deny and ask lists
>    still stops (recommended)
> 2. Edits run, every command asks (the host's "accept edits" level)
> 3. Keep the host defaults
>
> **Suggested reply:** `1`

**Who installs these files:** `host_wiring.py`, run by the agent together with step E: the chosen
level is its `--level` (`routine` for option 1, `edits` for 2, `defaults` for 3). It merges each
template into the person's file as described below, backs it up first and checks that the result
parses. The person's part is the yes, and allowing the command where the host asks (section
1.6). The manual merge below is the fallback only.

**Merging a JSON settings file** (Claude Code, Cursor CLI), as `host_wiring.py` does it; by hand,
only for the fallback. It reads the person's existing file (or starts empty when there is none), adds every
template entry to the `permissions` lists without duplicates, keeps any value the person already
set (for example their own `defaultMode`), and writes the result to a scratch file; it never
touches the host's own file:

```powershell
cd C:\dev\brain
python -c "import json,os,sys; e,t,o=sys.argv[1:]; a=json.load(open(e)) if os.path.exists(e) else {}; b=json.load(open(t)); p=a.setdefault('permissions',{}); [p.__setitem__(k,sorted(set(p.get(k,[]))|set(v))) if isinstance(v,list) else p.setdefault(k,v) for k,v in b.get('permissions',{}).items()]; [a.setdefault(k,v) for k,v in b.items() if k!='permissions']; json.dump(a,open(o,'w'),indent=2)" "$HOME\.claude\settings.json" temp\setup\claude-user-settings.json temp\setup\claude-user-settings.merged.json
```

The three arguments are the existing file, the filled template and the output. In bash use
`~/.claude/settings.json` and forward slashes; the command is otherwise the same. Show the
person the merged file, then give them the step E backup-then-copy commands for it.

The merge never replaces a value the person already has. When their file already sets
`defaultMode` (or any other single value the template also sets) to something else, the merged
file keeps theirs; say so and ask:

> **Ask:** Your settings already use `defaultMode: "<their value>"`; the template suggests
> `"acceptEdits"`. Which should stay?
> 1. Keep yours (recommended – it is what you chose)
> 2. Use `acceptEdits` – I change that one value in your settings file after `apply`
>
> **Suggested reply:** `1`

### F.2 Claude Code

The smarts' `.gitignore` ignores `.claude/`, so a committed project `settings.json` is not
possible without changing that; this guide recommends local files instead, which suit
per-machine choices anyway.

| File | Template | Holds |
|---|---|---|
| `~/.claude/settings.json` (merge) | `claude-code.user-settings.template.json` | The deny and ask lists and the default mode – they then apply in every folder, including project repositories |
| `<brain_root>/.claude/settings.local.json` | `claude-code.settings.local.template.json` | The allow list for routine work in the brain |
| `<project repo>/.claude/settings.local.json` | the same template | The allow list in each project repository |

Rows are in the order Claude Code applies them, broadest first.

Confirmed from working settings files: the `permissions` object with `allow` and `deny` lists,
rule forms `Bash(git add *)`, `PowerShell(...)`, `Read(//c/abs/path/**)` and
`WebFetch(domain:...)`. From the host's documentation, not re-checked offline (`verify
against current host docs`): the `ask` list, `defaultMode` values (`default`, `acceptEdits`,
`plan`, `bypassPermissions`, and in recent versions an automatic mode), `~` in path rules, and
precedence deny > ask > allow.

Modes: **accept edits** (`defaultMode: "acceptEdits"`, or Shift+Tab in a session) lets edits run
and asks for commands not on the allow list. It is the recommended default. **Bypass
permissions** skips every prompt, including the ask list, and is not recommended for a brain
that holds credentials. An automatic mode, where offered, lets the host decide per action; if
the person uses it, the deny list still applies (`verify`).

### F.3 Codex

Merge `codex.config.template.toml` into `~/.codex/config.toml`. TOML has no merge command: a
top-level key (`approval_policy = ...`, `sandbox_mode = ...`) must sit **above the first
`[table]` line** of the file, or TOML reads it as part of that table; a `[table]` section goes at
the end. When the file already sets a key or table, change its value there instead of adding it
a second time (TOML refuses duplicates). `host_wiring.py --host codex` follows these rules and
always adds the brain root's trust entry when it is missing, at every level. By hand, for the
fallback only: write the merged file to `<brain_root>/temp/setup/codex-config.toml` and use the
step E backup-then-copy commands for it.

The trust entry alone, by hand (fallback only); the check makes a second run harmless:

```powershell
New-Item -ItemType Directory -Force "$HOME\.codex" | Out-Null
$f = "$HOME\.codex\config.toml"
if (-not ((Test-Path $f) -and (Select-String -Quiet -SimpleMatch "[projects.'<brain_root>']" $f))) {
  Add-Content $f "`n[projects.'<brain_root>']`ntrust_level = `"trusted`""
}
```

```bash
mkdir -p ~/.codex
grep -qF "[projects.'<brain_root>']" ~/.codex/config.toml 2>/dev/null || \
  printf "\n[projects.'%s']\ntrust_level = \"trusted\"\n" '<brain_root>' >> ~/.codex/config.toml
```

Write `<brain_root>` in the form Codex itself records (on Windows the backslash path, for
example `C:\dev\brain`; single quotes keep the backslashes literal). **Agent verifies** that the
file still parses:
`python -c "import tomllib; tomllib.load(open(r'<path>','rb'))"`.

Confirmed from a working file:
`[projects.'<path>'] trust_level = "trusted"` and `[windows] sandbox = "unelevated"`. From the
host's documentation, not re-checked offline (`verify against current host docs`):
`approval_policy` (`untrusted`, `on-failure`, `on-request`, `never`), `sandbox_mode`
(`read-only`, `workspace-write`, `danger-full-access`) and the `[sandbox_workspace_write]`
table (`writable_roots`, `network_access`).

At the `routine` and `edits` levels the same merge also writes what the delegation skill needs
(`/shared/skills/delegate-work/hosts/codex.md`): `[agents] max_concurrent_threads_per_session = 4`,
`[features] hooks = true`, and the brain's `PreCompact` and `SessionStart` hooks as
`[[hooks.<event>]]` tables, each running `hooks.py` by its absolute path. A hook the file already
runs is not added twice, and a value the person set is kept and reported.

Recommended: `approval_policy = "on-request"` with `sandbox_mode = "workspace-write"`: the agent
works inside the brain and project repositories without asking, and asks to leave the sandbox.
Codex has no per-command deny list in this file; the safety floor there is the sandbox plus the
contract's instructions.

The Vault Agent broker may be unreadable from inside the sandbox; the vault skill documents the
recovery (run the consumer outside the sandbox after approval). Expect one approval per
credentialed command.

### F.4 Cursor

- **Editor:** Cursor Settings → Agents → Auto-run: choose **Use allowlist** and add the commands
  from `claude-code.settings.local.template.json`'s `allow` list written as plain command
  prefixes (`git status`, `git add`, `git commit`, `python shared/skills/repository-preflight/scripts/preflight.py`).
  Keep file-deletion, dotfile and external-file protection on. Setting names move between
  releases (`verify against current host docs`).
- **Cursor CLI:** merge `cursor-cli.cli-config.template.json` into `~/.cursor/cli-config.json`.
  Confirmed from a working file: `permissions.allow` and `permissions.deny` lists with
  `Shell(<command>)` entries, and `approvalMode: "allowlist"`. `Read(...)` and `Write(...)`
  entries are from the host's documentation (`verify`).
- **Hooks:** none are written for Cursor. Its hook input and replies do not match what the brain's
  `hooks.py` reads and prints, and no event follows a compaction
  (`/shared/skills/delegate-work/hosts/cursor.md`, *Compaction hooks*).

### F.5 ChatGPT

Nothing to install. ChatGPT keeps its permissions in its own app, offers no hooks the brain can
use, and on the web or a phone cannot reach this computer. On a ChatGPT plan the settings that
apply to brain work are Codex's, F.3 (`/shared/skills/delegate-work/hosts/chatgpt.md`).

## 9. Step G – Optional extras

Offer each; each is `skipped` unless the person says yes.

> **Ask:** Which extras do you want?
> 1. A project board (recommended when you already have a project – see G.1)
> 2. The daily due check (recommended on every computer – see G.2)
> 3. Another scheduled task (see G.3)
> 4. None now
>
> **Suggested reply:** `1 and 2` when the person named a project, otherwise `2`

Show the person only the suggestion that applies to them.

### G.1 Owner board

A board per project node at
`/memory/projects/<node>/status/status.html`, the personal task board at
`/memory/boards/personal.html` (every task no project board holds), and the directory at
`/memory/boards/index.html`, which the owner bookmarks once. The personal board and the
directory already come from the skeleton's registry (step C); this step adds the first project
board.

> **Ask:** Which work should get the first board?
> 1. The brain itself – node `/memory/projects/brain-development`, board id `brain`, label
>    `My brain` (recommended – setup and every later improvement land there)
> 2. A project you name
> 3. None yet – the personal board is enough for now
>
> **Suggested reply:** `1`

The agent makes the board by following **Making a board** in
`/shared/skills/owner-board/SKILL.md`: copy `/shared/skills/owner-board/templates/board.template.json`
to `<node>/status/board.json` and fill it, create `cards/` and `events/` beside it, list `status/` in the node's
`README.md`, and add one entry to the `boards` list in
`/memory/skills/owner-board/config/boards.json`. For option 1 the entry is:

```json
{ "id": "brain", "label": "My brain", "status": "projects/brain-development/status",
  "blurb": "Setting up the brain and every later improvement" }
```

Then build it:

```powershell
cd C:\dev\brain
python shared/skills/owner-board/scripts/build_status.py --board brain
```

**Done when:** that command prints `wrote ...status.html` and `wrote ...index.html`, and the
owner has opened and bookmarked `/memory/boards/index.html`.

### G.2 Daily due check

A small script checks every morning, with no AI model and no AI host, what needs the owner: tasks
whose review date or deadline has come, blocked tasks, the weekly learning review when it is due,
a failing brain check, and whether this computer's copies are behind GitHub. It writes the list to
`/temp/due.md` and shows a desktop notification when anything needs attention. It changes nothing
the repositories track. The contract forbids claiming future follow-up unless a scheduler is
actually configured (CONTRACT §14); this is that scheduler. It is per machine: register it on each
computer the owner works on.

The operating system's own scheduler runs it daily at 07:00, and a run missed while the computer
was off or asleep starts when it is next on:

| System | Scheduler it uses | Notification |
|---|---|---|
| Windows | Task Scheduler, task `BrainScheduledReview`, start when available | tray notification |
| macOS | launchd agent `local.brain.scheduled-review` in `~/Library/LaunchAgents/` | Notification Centre |
| Linux with systemd | user timer `brain-scheduled-review.timer`, persistent | `notify-send` |
| Linux without systemd | cron; a run missed while off is skipped, and the notification may not reach the desktop | the report only |

Register it from the brain root. It always registers the shared checkout named as `brain_root` in
`/memory/OWNER.md`, never a session copy:

```bash
cd <brain_root>
python shared/skills/tasks/scripts/scheduled_review.py --register
```

Then prove it once: run `python shared/skills/tasks/scripts/scheduled_review.py`, confirm that
`/temp/due.md` was written and a notification appeared, and check the registration with
`--status`. `--unregister` removes it.

**Done when:** `--status` shows the daily run on this computer, a manual run wrote `/temp/due.md`,
and the owner saw the notification. Record the row `G daily due check` with the scheduler in
`Note`, and the schedule in `/memory/STATE.md`.

### G.3 Other scheduled tasks

Candidates, alphabetical:

- **Google local sync worker** (`google_sync_ctl.py worker`), when `google-workspace-access`
  local sync is wanted – runs under `vault_credentials.py run`, so the Vault Agent must be
  unlocked.
- **Vault Agent tray at sign-in** – created in D.1 when a skill that needs the vault was chosen;
  otherwise not needed yet.

Record each configured schedule in `/memory/STATE.md` so the next session knows it exists.

## 10. Step H – Final validation and tour

**Done when:** preflight passes on every repository, the memory has a pushed commit, the smarts
and library working trees are clean, and the tour (H.1) is given or declined.

**Agent does:**

1. Set every `## Setup` row to its final status and append one `LOG.md` entry naming the
   chosen skills, the host wiring and the settings level.
2. Validate every repository in one pass and write the manifests:

   ```powershell
   cd C:\dev\brain
   python shared/skills/repository-preflight/scripts/preflight.py --root .
   python shared/skills/repository-preflight/scripts/preflight.py --root . --write-manifest
   ```

3. Commit the memory, staging named paths only, with a subject that says what changed and the
   host and model in the `Tool:` and `Co-Authored-By:` trailers (`SMART-RULE-0009`), and leave the
   smarts clean:

   **Memory.** List what setup changed, check that no secret or vault file is among it, then
   stage exactly the paths that list shows – no path from an example, because `git add` stops
   with "pathspec did not match" on a path that does not exist or did not change:

   ```powershell
   cd C:\dev\brain\memory
   git status --short
   git add -- <each path git status listed, for example OWNER.md STATE.md LOG.md>
   git commit -m "Setup complete" -m "Tool: <host>`nCo-Authored-By: <model> <no-reply address>"
   git push
   ```

   **Smarts.** Setup makes no smarts commit. Nothing about the person goes there, and the only
   change the validator leaves in the smarts is its own `repository-manifest.json` (new
   timestamps), which would conflict with the next update from `upstream`. Put it back:

   The library's manifest is the same case:

   ```powershell
   cd C:\dev\brain
   git restore repository-manifest.json
   git -C library restore repository-manifest.json
   git status --short
   git -C library status --short
   ```

   Both `git status --short` should now print nothing; if either lists anything else, show it to
   the person before going on.

   A library made from the skeleton (B3a) has no `upstream`, so its manifest is the person's
   own: instead of restoring it, stage `repository-manifest.json` in `library/`, commit it there
   with the two trailers, and push to `origin`.
4. Report the memory commit hash and its push status, and that the smarts and library are
   clean (`SMART-RULE-0014`).

### H.1 The tour

The tour happens in the chat, after the commits, and the owner chooses how deep it goes. It is
optional: "no tour" marks it `skipped`, and any later session gives it on "show me around".

> **Ask:** Setup is done. Would you like a tour?
> 1. The quick one – two minutes: the five things to try first (recommended)
> 2. Quick, then where your projects stand – what is open, waiting on you or due
> 3. The full tour – both of those, then a closer look at each area you pick
> 4. No tour now
>
> **Suggested reply:** `1`, or `2` when the person joined existing projects

Give each part as a short chat message, end it with "more, or stop here?", and go on only on
"more". Show, do not lecture: where a part says *try*, offer to do it with them now.

**Part 1 – Quick tour** (options 1 to 3). In this order, the order the owner will meet them:

1. **Ask anything, in plain words.** The agent works from the brain: "what's on my plate this
   week?", "draft a reply to …", "what do we know about …".
2. **Tasks.** *Try:* "remind me to renew the domain by Friday" – it lands in
   `/memory/tasks/open/` and on the personal board, `/memory/boards/index.html` (bookmark it).
3. **Files.** *Try:* drop a file in the chat – it is kept unchanged under `/memory/raw/` with a
   readable copy in `/memory/sources/`.
4. **Preferences.** "From now on …" becomes a rule proposal you accept before it applies.
5. **Coming back.** "Resume setup" adds a skill or finishes a skipped step; "show me around"
   repeats this tour; "what changed?" reports improvements from the original brain and asks
   before merging them (`SMART-RULE-0032`).

**Part 2 – Where your projects stand** (options 2 and 3). Read, do not guess: the brain-wide
`/memory/STATE.md`; each project node's `STATE.md` under `/memory/projects/`, and for a project
in its own repository its `brain/STATE.md` (CONTRACT §16); open tasks with `tasks.py`; and the
boards in `/memory/boards/`. Then give one short block per project, most active first: what it
is, where it stands, the next step, and anything waiting on the owner. End with the boards'
link. A new brain with no projects yet says so in one line and offers to start one ("tell me
about a piece of work you want tracked").

**Part 3 – Closer look** (option 3). Offer the areas as a numbered list, alphabetical, and go
into the ones the owner picks, one at a time:

1. **Accounts and skills** – which skills are on (`active_skills`), what each can do, and how to
   connect another.
2. **Boards** – the personal board, project boards and how cards move.
3. **Improvements** – how upstream changes arrive, what `follow_upstream` does, and how an
   improvement of their own can be offered back without personal data.
4. **Rules** – the owner's own rules in `/memory/RULES.md`, how a rule is proposed and accepted,
   and that every decision stays theirs.
5. **Working in parallel** – workers, what they cost, and the machine limits recorded in B7.

Record the depth given in the `H` row's note (`tour: quick`, `tour: projects`, `tour: full` or
`tour: skipped`).

## 11. Items to verify against current host and provider documentation

Collected from the steps above so they can be checked in one pass. Alphabetical.

- Claude Code: `ask` list, `defaultMode` values, `~` in path rules, rule precedence, the
  automatic mode, and the native installer command.
- ChatGPT: whether desktop Work runs `python` and `git` in the brain root, and whether project
  instructions override the global custom instructions.
- Codex: `approval_policy`, `sandbox_mode`, `[sandbox_workspace_write]`, the install command, and
  the worker types' model ids (`/shared/skills/delegate-work/hosts/codex.md`).
- Cursor: Auto-run allowlist setting names, whether `AGENTS.md` is read in every project, the
  `.cursor/rules/*.mdc` front matter (`alwaysApply`), CLI `Read(...)`/`Write(...)` entries, the
  worker types' model ids, and how Cursor treats the brain's metadata fields in an agent file.
- Google Cloud Console page paths (Google Auth Platform) and the seven-day refresh-token limit in
  Testing.
- HighLevel Marketplace labels (Private app, Client Keys, Installation URL).
- Vault Agent on macOS and Linux (tray and console agent), and non-Windows logon start-up.
- Xero developer portal labels and app-name restrictions.
