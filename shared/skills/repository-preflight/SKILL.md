---
id: skill-repository-preflight
title: Repository Preflight
type: skill
schema_version: 0.2
contract: /CONTRACT.md
status: active
scope: shared
script_paths:
  - /shared/skills/repository-preflight/scripts/preflight.py
  - /shared/skills/repository-preflight/tests/test_preflight.py
  - /shared/skills/repository-preflight/scripts/conflict_markers.py
  - /shared/skills/repository-preflight/tests/test_conflict_markers.py
  - /shared/skills/repository-preflight/scripts/file_sizes.py
  - /shared/skills/repository-preflight/tests/test_file_sizes.py
  - /shared/skills/repository-preflight/scripts/session.py
  - /shared/skills/repository-preflight/tests/test_session.py
  - /shared/skills/repository-preflight/scripts/tests/test_session_refresh.py
  - /shared/skills/repository-preflight/scripts/preflight_tasks.py
  - /shared/skills/repository-preflight/tests/test_task_stores.py
  - /shared/skills/repository-preflight/scripts/hooks.py
  - /shared/skills/repository-preflight/scripts/stamp.py
  - /shared/skills/repository-preflight/tests/test_project_hook.py
  - /shared/skills/repository-preflight/scripts/ci_status.py
  - /shared/skills/repository-preflight/tests/test_ci_status.py
  - /shared/skills/repository-preflight/scripts/checks_b.py
  - /shared/skills/repository-preflight/tests/test_learning_views_check.py
  - /shared/skills/repository-preflight/scripts/recall.py
  - /shared/skills/repository-preflight/tests/test_recall.py
created: 2026-08-04T23:16:08+10:00
updated: 2027-01-02T20:40:14+10:00
owner: brain-owner
---

# Repository Preflight

## Purpose

Validate Portable AI Brain repository invariants reproducibly before a substantive update is reported complete.

The validator runs from the brain root, the mechanics repository. When the owner's memory repository is checked out at `/memory/` (CONTRACT §3.5), it validates that too, in the same pass: repository-root paths beginning `/memory/` resolve into the memory checkout, and Git change state is read from each repository separately. A missing memory checkout is a warning, not an error, so the mechanics can be validated on their own. A brain kept in one repository, without a separate memory (tasks at `/tasks/`, raw files at `/raw/`), also validates.

It checks every task store (CONTRACT §9): `/memory/tasks/`, the `tasks/` folder of every memory node, and the `brain/tasks/` of every pointer node's repository that is checked out. A repository's store is checked from the brain root too, its failures reported as warnings, because the repository runs its own check: `--project <repository|path>` validates one project repository instead – the Markdown in its `brain/` and its task store, every failure an error – and `hooks.py project-hook <checkout>` installs the pre-commit block that runs it there.

## Allowed operations

- read repository Markdown, metadata and Git change state
- validate contract and proposal governance
- print human-readable or JSON results
- replace `/repository-manifest.json` and, when memory is present, `/memory/repository-manifest.json` only when `--write-manifest` is explicitly supplied

The skill must not modify any other repository file.

## Required inputs

- brain root, supplied with `--root` or discovered by moving upward from the current directory (a path inside `/memory/` finds the root above it)
- optional `--write-manifest`
- optional `--json`

## Data sources

- `/CONTRACT.md`
- Markdown YAML front matter in every repository
- proposals under `/governance/proposals/` and `/memory/governance/proposals/`
- `/memory/tasks/` (or `/tasks/` in a brain without a separate memory)
- Git tracked and untracked change state of each repository when Git is available
- current directory structure of every repository

## Script

```bash
python shared/skills/repository-preflight/scripts/preflight.py --root .
python shared/skills/repository-preflight/scripts/preflight.py --root . --write-manifest
python shared/skills/repository-preflight/scripts/preflight.py --root <brain root> --project <repository|path>
python shared/skills/repository-preflight/scripts/hooks.py project-hook <project checkout>
python -m unittest discover -s shared/skills/repository-preflight/tests -v
python -m unittest discover -s shared/skills/repository-preflight/scripts/tests -v
```

The tests build fictional two-repository brains in temporary folders and need `git` for the governance cases, the unmerged-path case and the project hook.

The script uses only the Python standard library. `preflight.py` runs the checks; the basics they
share (`preflight_base.py`), the reference checks (`preflight_references.py`), protected governance
(`preflight_governance.py`), the manifests and the personal-data check (`preflight_manifest.py`),
the task stores and raw stores (`preflight_tasks.py`), the file-size check (`file_sizes.py`)
and the conflict-marker check (`conflict_markers.py`)
are modules of their own.

**Task stores.** `preflight_tasks.py` runs the tasks skill's own record and store checks
(`task_check.check_store` over `task_stores.stores()`, `/shared/skills/tasks/`), so `tasks.py check`
and the preflight never disagree, and adds what needs Git or belongs to the preflight: a path Git
reports as unmerged in a store, a conflict marker in a store file that is not a record (`STATE.md`,
a README), and a `waiting` or `scheduled` task without `next_review`. Messages about a repository's
store begin with its pointer node's path, so they go to the memory manifest and no project name
reaches the mechanics manifest; a repository not checked out is a warning. A brain kept in one
repository keeps the `/tasks/STATE.md` listing check.

**`--project <repository|path>`.** The repository is named by the remote's name a pointer node
gives, this brain's clone folder name, or a checkout path; a checkout no pointer names is checked
under its `origin` remote's name. It validates the front matter, contract reference and timestamps
of the Markdown in `brain/` (skipping `brain/raw/` and what the repository's Git ignores) and the
task store, and nothing of the brain itself. `--write-manifest` does not go with it. Without
`--root` and with no brain above the current folder, `$BRAIN_ROOT` names the brain.

**`hooks.py project-hook <checkout>`.** Adds one block, once, to the `pre-commit` hook, and one to the
`post-commit` hook, in the folder Git uses for the repository's hooks (`core.hooksPath` when set), first after the shebang,
keeping any lines already there. At each commit the block finds the brain (`$BRAIN_ROOT`, else a
`brain/` folder beside the repository), writes the times in its `brain/` folder (`scripts/project_hook.py`,
`stamp.py staged`) and runs `preflight.py --project` on the repository, refusing
the commit when it fails; without a brain or a Python 3.9 or later it says it skipped, so a
collaborator without a brain commits as before. `--times-only` installs a block that writes the times
and checks nothing, for a repository whose own rules decide its checks: it never refuses a commit.

## Starting from the latest

`scripts/sync.py` (`SMART-RULE-0034`) is run at the start of every session, before anything is
read: for the mechanics, the library, the memory and any `--also` project repository it fetches
`origin` and fast-forwards a branch that is only behind.

A brain repository in the shared checkout whose history has diverged, with no uncommitted changes
in tracked files, is merged without asking the owner: `session.py`'s merge starts a copy whose
branch begins at the local commit, merges `origin` into it (a merge commit; a conflicting generated
file is taken from `origin` and rebuilt), runs preflight, pushes, and fast-forwards the shared
checkout to the result. The shared checkout is never merged into. A conflict in a hand-written
file, a failed preflight or a push refused three times stops it: the copy is kept with the merge
in progress (`session.py list` shows it), the shared checkout is unchanged, and the report names
the copy and the files. `--no-merge` only reports.

A branch with uncommitted changes, a diverged project repository (`--also`, whose own merge
routine applies), a diverged session copy (merged by `session.py finish`) and an unreachable
`origin` are reported and left untouched. It never rebases, resets, stashes, discards or forces a
push. Exit code 1 means a repository needs attention.

**Following upstream (`SMART-RULE-0032`).** When the owner's setting `follow_upstream` in
`/memory/skills/skill-exchange/config/settings.json` is true and the mechanics or the library has an
`upstream` remote, `sync.py` (after every brain repository is current, and not with `--no-merge`) and
the session-start hook merge `upstream/main` through `scripts/upstream_merge.py`: a session copy of its
own begins at the shared checkout's commit, `upstream/main` is merged in with the routine above (a
merge commit when the histories differ; a conflicting hand-written file stops and leaves the merge in
the copy), the merge is appended to `/memory/governance/upstream-merges.md` (upstream commit, files
changed, `contract_version` before and after, protected-governance files) in the copy's memory, and
`session.py finish` runs the preflight, pushes to `origin` and fast-forwards the shared checkout. One
summary line per merge is printed; the hook adds skill-exchange's digest of what came in. The hook
merges only while at least `MERGE_SECONDS` of its budget is left, otherwise it says the merge is
pending and gives the `sync.py` command. When the setting is absent and an `upstream` exists, the hook
gives the SETUP B4 question to ask the owner once; when it is false or absent nothing is merged.
The preflight's protected-governance check is unchanged: a merge that brings protected governance
after the upstream proposal's window has closed stops at the preflight and pushes nothing.

## One working copy per session

`scripts/session.py` implements `SMART-RULE-0038`. A session that will write runs it after
`sync.py` and then works only in the copy it prints:

```bash
python shared/skills/repository-preflight/scripts/session.py start <name>
python shared/skills/repository-preflight/scripts/session.py finish <name> [--keep] [--foreground] [--answered]
python shared/skills/repository-preflight/scripts/session.py list
python shared/skills/repository-preflight/scripts/background.py list
```

- `finish` runs in the background when the command runs in a thread for which the per-prompt hook
  has run in this brain (the hook leaves a note per thread in `/temp/background/prompted/`): it
  refuses at once what it can refuse at once (no copy, uncommitted changes), starts the same finish
  as a process of its own and returns (`scripts/background.py`). The job's record and output are in
  `/temp/background/` of the shared checkout. The per-prompt hook (`hooks.py context-check`)
  reports a job that failed, once, to whichever thread prompts next, with its errors, the end of
  its output and the command that repeats it. A job that is still running is named only to the
  thread that started it; a job that ended well says nothing. While it runs, the pre-commit hook
  refuses a commit in that copy, in every thread.
- `finish --foreground` waits for the merge, the checks and the pushes. `SMART-RULE-0009` says when
  an agent uses it: when the reply says that something is released or ready to pull, and when the
  owner asks. A thread with a single prompt and nobody there, such as a scheduled agent run in the
  brain folder, uses it too: it has no next prompt at which a failed job could be reported. Where
  the per-prompt hook has not run for the thread – a terminal, a scheduled script, a
  host whose per-prompt hook the brain does not wire – the script waits without the flag and says
  so in one line, because nothing there would report a failed job. Today the brain wires the
  per-prompt hook for Claude Code only (`CONTEXT_CHECK_EVENT` in `scripts/hooks.py`): in the brain
  folder's settings, and in the user-level settings where the owner installed that template
  (`/shared/templates/host-pointers/claude-code.user-settings.template.json`). A Claude Code thread
  opened in another folder without that template, and every other host, finish in the foreground.
  `--background` is still accepted and starts the job in every case.
- **`finish` asks first (`SMART-RULE-0036`).** A finish of a copy that holds a commit its base does
  not, run without `--answered`, prints the lines of `scripts/rule_review.py` and stops with exit
  code 3: nothing is merged and no background job is started, so the copy still takes commits. The
  agent answers, commits in the copy what an answer needs, and runs the same command with
  `--answered`, which finishes as this section describes. Every finish of a session that wrote is
  therefore two commands. Nothing is asked inside the background job, of a copy without a commit
  of its own, where there is no copy, or in a brain without a memory, where a yes could not be
  recorded. The command `start` prints for a copy another thread left carries `--answered`,
  because that thread cannot be asked. What is printed:
  - **Three questions.** Did a rule cost time and change nothing in the result? Did the agent do
    by itself what a rule demands, so that the rule added nothing? Can a newer model or tool do
    something better than the brain does it now? A yes is a learning record with `rule_candidate:`
    in its front matter (`SMART-RULE-0028`, `/shared/skills/learning-maintenance/`), committed in
    the copy with the rebuilt learning views before the second command, and one line to the owner
    in the reply that names the rule or the way, what it cost and how likely that is again, high,
    medium or low impact, and what the agent suggests (`SMART-RULE-0028`). One such line per reply
    in all, a model line included; three times no says nothing. The agent never changes the rule
    itself.
  - **The two terms of the rule.** *A hard limit* is a rule whose breach a script refuses, or a
    rule that says "never" about credentials, money, personal data, a write to an outside system
    or a deletion. *The rule test* is the owner's evaluation harness: scenarios that fresh agents
    run against the rules. No agent suggests dropping a hard limit before the rule test has a
    result for it.
  - **A model the rule test has not run on.** The step reads the `Co-Authored-By` trailers of the
    commits the copy holds and its base does not, and names each model that is in no list of
    `/memory/skills/repository-preflight/config/rule-test-models.json`: `tested`, `offered` and
    `declined` (each entry a model and a date) and `ignore` (co-authors that are not models).
    `harness` in that file says where the owner keeps the rule test, and `ready` whether it can
    run today. The agent writes the model under `offered`, commits that in the copy and tells the
    owner; it offers a run only when `ready` is true, and otherwise says that the rule test must
    be brought up to date first. Names are compared without the address, without a bracketed
    suffix and without regard to case. The list is read from the copy and from the base branch as
    last fetched, `ready` from the copy's own list when that list says true or false, else from
    the base branch; a missing or unreadable list counts as empty, and the line says so.
  - **What this step does not see.** A tool that writes no `Co-Authored-By` trailer, a thread that
    works only in a project repository, and a thread that only answers.

- `start` also prints one line, beginning `waiting:`, for every other session copy whose commits
  have waited more than twelve hours to reach `main`, with the command that merges and pushes
  them (it carries `--answered`): the work a closed or archived thread left behind is found by the
  next one that starts, which runs that command without asking the owner (`SMART-RULE-0009`).

- `start`, also when it reopens a copy, lists the long state and knowledge files, those of project
  repositories included, once the weekly cleanup (below) is more than two days overdue. Nothing else
  looks at a project repository's files, so a missed week would let one grow unseen. The agent
  shortens a file listed as `over` with `state.py`, or tells the owner why it cannot. It stops
  nothing, and prints nothing while the cleanup is on time.

- `start` makes `<sessions folder>/<name>/`: a worktree of the mechanics on branch
  `session/<name>` from the latest `origin`, with `library/` and `memory/` inside it as worktrees
  of those repositories on the same branch. The sessions folder is `<brain root>-sessions` beside
  the shared checkout, unless `--sessions` or a `sessions_root` field in `/memory/OWNER.md` names
  another. A name already used as a branch or folder is refused.
- `finish` refuses a copy with uncommitted changes, then refreshes the generated views before
  anything is merged: for every git project in `/memory/skills/release-notes/config/release-notes.json`
  it runs `release_notes.py fix`, `link <project>` and `build` (`/shared/skills/release-notes/`),
  rebuilds every board with `build_status.py --all --no-fetch` (`/shared/skills/owner-board/`),
  and commits the regenerated brain files in the copy so the finish carries them. A note
  repaired in a project repository is left there as a change: the repository and files that
  need a commit and push are printed under their own heading, and `finish` never commits or
  pushes a project repository. What `reconcile.py` finds adrift on each board is printed under
  its own heading, never a stop. A missing configuration, a missing script or a generator that
  fails is said in the output and the finish goes on; nothing in the refresh refuses it. Then,
  in each repository, it merges `origin/main` into the session branch. A conflict in a generated file – every file the refresh
  regenerates: the board directory and the task pages under `boards/` (the owner's pages of
  repository boards one folder down included), each memory board's `status.html` and
  `state.json`, and the release-notes pages – is resolved by taking `main`'s version and rerunning its generator; any other conflict stops
  `finish` with the merge in progress, for the session to reconcile. It runs preflight on the
  copy, pushes `HEAD:main` (never forced; a push refused because `origin` moved on is merged,
  checked and pushed again, up to three attempts in all, then reported), fast-forwards the shared
  checkout with `sync.py`, and removes each worktree and its
  branch only once `main` contains it. `--keep` merges and pushes but keeps the copy for the next
  unit of work.
- `start <name>` with the name of an open copy reopens it: a unit of work that waited for the owner
  goes on in the same copy (`SMART-RULE-0009`, `SMART-RULE-0038`). It merges `origin/main` into
  each repository's branch first, as `finish` does, and prints the path with "(reopened)". It
  refuses while a background finish of that copy runs, and refuses a folder of that name that is
  not the copy.
- `list` shows every session copy, the commits not yet in `main` and its uncommitted files, so
  work left by a session that ended is found and finished rather than lost.
- **A failed check says why.** The pre-commit hook, `finish` and the report of a background finish all
  pass a failing preflight on through `scripts/check_output.py`: every `ERROR` line whole, and the
  warnings only counted. `finish` passes on all that a hook said when it refused a commit, not its
  last line.
- **A commit that passes shows one warning.** When the preflight passes, the pre-commit hook prints
  nothing, except the warning that new knowledge is marked `unverified` (*Failure behaviour*,
  knowledge claims): it prints that line after the words "the commit is not refused", and the commit
  is made. Every other warning is printed by `preflight.py` alone.
- Append-only logs merge by union (`LOG.md merge=union` in `.gitattributes`), so two sessions'
  entries both survive.
- The commit-message hook (`hooks.py commit-msg`, in all three repositories) refuses a commit, other
  than a merge, whose message lacks a `Tool:` or a `Co-Authored-By:` trailer (`SMART-RULE-0009`);
  in the mechanics and the library it also refuses personal data (`SMART-RULE-0008`).
- **The commit writes the time** (CONTRACT §8.2, `scripts/stamp.py`). The pre-commit hook sets
  `updated` in each changed Markdown file and replaces `{{now}}` where a timestamp stands, before the
  checks run; the post-commit hook then brings Git's index up to date after a commit of named files.
  A changed `updated` no more than an hour old is kept, so a script's own time and a commit tried again
  stand. Left alone: a commit that finishes a merge, a cherry-pick, a revert or a step of a rebase; a file only moved; a
  generated file, a template and raw evidence; and a file in a folder with a `VERSION-LEDGER.json`,
  whose fingerprint a new time would break: there the agent takes the time from `stamp.py now`. A task
  record's `updated` is the time of its newest History entry, as the tasks skill requires. When a merge
  conflicts only in an `updated` line, `session.py` keeps the later time.
  `python shared/skills/repository-preflight/scripts/stamp.py now` prints the time for use before a commit.
- After a change to `/CONTRACT.md` or `/RULES.md` the first commit is refused, because the hook gives
  the source a new time and the generated core then differs: run `core.py build` and commit again.
- The pre-commit hook (`hooks.py pre-commit`) refuses a commit on `main` in a repository's own
  working tree – the shared checkout – and names `session.py start`. A linked worktree (a session
  copy) or any other branch passes. `BRAIN_SHARED_CHECKOUT=1` lets a host that cannot work in a
  separate folder, or the owner by hand, commit there on purpose.
- The session start syncs and checks upstream on its own. `hooks.py session-start` runs as the
  host's `SessionStart` hook with matchers `startup` and `resume`: it syncs every brain repository
  the way `sync.py --no-merge` does (fast-forward when only behind; divergence, uncommitted changes
  and an unreachable `origin` are reported, never acted on). Where the sync runs depends on the
  host:
  - On a host whose settings also hold the per-prompt hook (Claude Code today), the command carries
    `--background-sync`, which `hooks.py host-settings` writes: the hook starts the sync as a
    background job and does not wait for it (`scripts/shared_sync.py`, record
    `/temp/background/sync-shared-checkout.json`). The per-prompt hook passes on what the job
    found: a repository that needs attention, once, at the next prompt of any thread, with what
    `SMART-RULE-0034` asks for each case; a fast-forward or commits not pushed, once, to the thread
    that started the job, which then reads again any brain file it read before that prompt. A
    notice about a repository that needs attention may name a fast-forward too: its thread reads
    again then, though the notice does not say so. While the job runs the hook says nothing about
    it. News its thread has not heard when another thread starts is kept for that thread. A start
    while the job of another thread still runs starts no second job.
  - On a host that runs the session-start hook but has no per-prompt hook (Codex today), and when
    the owner follows upstream (that merge needs the repositories current), the sync stays inside
    the hook, within the budget, and its lines are in the first reply.

  Every fetch of `origin` in this skill goes through `sync.fetch`, which tries again when another
  fetch of the same repository held a lock, so the job and a thread's own `session.py start` do not
  fail each other. After the reminders the hook prints one line for each date-bound field of the
  owner profile whose date has passed: a front-matter field of `/memory/OWNER.md` whose name ends
  in `_until` (`sync.py`, which prints the same lines on a host without hooks). Within about 20 seconds,
  when the mechanics or the library has an `upstream` remote and the skill-exchange cadence says a
  check is due (`check_every_days`, default seven; recorded as `last_checked` in
  `/memory/skills/skill-exchange/state.json`), it fetches `upstream` and reports how many upstream
  commits are not in `HEAD`, how many touch protected governance paths, and the command to review
  them. It never merges upstream (`SMART-RULE-0032`). Alongside, within the same budget,
  `scripts/ci_status.py` asks `gh run list --branch <branch> --limit 1` for the latest GitHub
  Actions run of the current branch of each brain repository with a GitHub `origin`, and of the
  project repository holding the session's working folder (`cwd` in the hook input) when it is
  another Git repository with a GitHub `origin`. It says one line per repository only when that
  run completed and failed (failure, timed out or startup failure): workflow name, short sha and
  url. A passed, running or cancelled run, no run, `gh` not installed or not signed in, and a call
  that does not answer within its short timeout (eight seconds, never past the budget; the calls
  run in parallel) all leave it silent. It prints its message as
  `hookSpecificOutput.additionalContext`, telling the agent to pass it to the owner in its first
  reply, prints nothing when all is current, and always exits 0: an error becomes one line of the
  message. `hooks.py install` writes `.claude/settings.json` too, keeping its other keys.
- A hook failure is counted, and one that repeats asks for a task. A failure of the session start,
  the context check, the background report or a compaction hook becomes one line and is counted in
  `/temp/hook-errors/<date>.json` (`scripts/hook_errors.py`). A repeated failure of the context
  check is printed once a day and counted after that. A failure of the session start, of the
  background report or of a compaction hook is printed every time, because something the thread
  needs was not done, and is counted too. A printed line for a failure counted five times or
  more, or on two days or more, of the last seven also asks the agent to open one task for the
  repair, unless one is open, and to tell the owner; no script opens the task. For the context
  check that is the day's first line, so it asks on day two. `hook_errors.py list` prints the
  week's counts and exits 1 when there are any, so an owner may add it to the morning jobs.
- A compaction is a missed handover checkpoint (`SMART-RULE-0019`, amendment proposed in
  `PROPOSAL-conductor-stays-small`). `hooks.py pre-compact` runs as the host's `PreCompact` hook:
  it writes a marker `<brain_root>/temp/conductor/compacted/<session_id>.json` (session, time,
  cwd, trigger), repeats the handover reminder, and closes dispatching until
  `delegation.py checkpoint-done --session <id>` has been run. `hooks.py post-compact` runs as the
  `SessionStart` hook with matcher `compact`: it tells the thread when it was compacted, that it
  must re-read `/CONTRACT.md`, `/RULES.md`, `/memory/RULES.md` and the owning node's `## Handover`
  before anything else, write and commit the checkpoint and start no new worker until then, and
  lists the markers still present. Both fire only on a compaction, never on a light session.
  Regenerate `.claude/settings.json` with `hooks.py host-settings` (or `hooks.py install`) after
  changing `hooks/events.json`; the file is git-ignored, so each checkout the owner opens sessions in
  regenerates its own. Each generated hook runs its script through a small loader
  (`hooks.host_command`): when the script is not there – a session copy removed, a brain moved –
  it prints one warning and exits 0, because a host reads exit 2 (Python's own exit for a missing
  script) as a block that stops compaction or every prompt.

## Keeping state files short

A node's `STATE.md` says what is true now (CONTRACT §4). `scripts/state.py` moves what a later
checkpoint superseded out of it, unchanged, so that no agent reads a long file to tidy it:

```bash
python shared/skills/repository-preflight/scripts/state.py list <STATE.md>
python shared/skills/repository-preflight/scripts/state.py history <STATE.md> --keep 1,3
python shared/skills/repository-preflight/scripts/state.py history <STATE.md> --section "<heading>"
python shared/skills/repository-preflight/scripts/state.py detail <STATE.md> --entry 1 --name <thread>
python shared/skills/repository-preflight/scripts/state.py subjects <KNOWLEDGE.md or STATE.md> --plan <plan.json> [--dry-run]
python shared/skills/repository-preflight/scripts/state.py check [--knowledge] [paths]
python shared/skills/repository-preflight/scripts/state.py since <STATE.md> [--from <date or commit>] [--repo <repository>]
```

- `list` numbers the entries under `## Handover` with their sizes. An entry is a `### ` heading and
  what follows it; in a section without such headings, a paragraph that opens in bold; in a section
  with neither, a top-level bullet that opens in bold.
- `history` moves the entries not kept (`--keep`), or those named (`--move`, `--move-matching`), to
  `STATE-HISTORY.md` beside the state file, appended under the time of the move, and leaves one line
  in the section saying where they went. Nothing is rewritten and nothing is deleted. An entry moves
  only once its facts are filed (`SMART-RULE-0019`): its last non-empty line, a list marker and bold
  markers aside, is `Facts filed: <paths>` or `Facts filed: none`, written after what in it stays
  true has gone to its knowledge. When an entry to be moved lacks that line, or has nothing after the
  colon, nothing moves and nothing is written: the command names each such entry by number and
  heading, says what the line must look like, and exits 1. File the facts, add the line and run it
  again. A bold facts line never opens an entry of its own, and the pointer line an earlier move left
  does not count as an entry's last line. Entries already in a history file are never checked. With
  `--section` it moves a whole `## ` or `### ` section that is history, from anywhere in the file;
  repeat the option for several; a section moved so is not checked for a facts line.
- `subjects` keeps a node's knowledge by subject (CONTRACT §4). The plan names, for each subject, a
  file name, a title, one line saying what the file holds, and the headings of the sections that
  belong to it: `{"subjects": [{"name": "pricing", "title": "Pricing", "holds": "how a quote is
  priced", "sections": ["Price lists", "Margins"]}]}`. Each section moves unchanged to
  `knowledge/<name>.md` beside the file, and `KNOWLEDGE.md` gains a `## Subjects` list with one line
  per subject file. A section is named by its heading's whole text, or by the start of it when no
  other heading starts so; an unclear name changes nothing. Given a `STATE.md`, it moves sections that
  are durable facts and leaves a line saying where they went. A new `knowledge/` folder is then named
  in the node's `README.md` by hand.
- `detail` moves one entry's body to `HANDOVER-<thread>.md` beside the state file and leaves the
  entry's first line with a pointer to it.
- `check` names every node `STATE.md` (or, with `--knowledge`, every `KNOWLEDGE.md`) in the mechanics
  and the memory that is longer than 28,000 characters, largest first, and exits 1 when there is
  one. Given paths, it checks those files instead, which is how a project repository's are checked.
- `since` prints the commits made since the file last changed (or since `--from`), newest first, each
  with the release note it names: what happened since the last checkpoint is in Git, so a checkpoint
  does not have to tell it again. `--repo` reads another repository, for a node whose work is
  committed elsewhere.

## Searching the whole brain

`scripts/recall.py` is the search `SMART-RULE-0003` names: an agent runs it before telling the owner
that something cannot be done or is not known, before asking the owner for a fact, and before handing
the owner a step to do by hand.

```bash
python shared/skills/repository-preflight/scripts/recall.py <term> [<term> ...] [--any] [--max N] [--root PATH] [--raw]
```

- **Where it looks:** the brain root – the mechanics, with `/library/` and `/memory/` inside it – and
  the `brain/` folder of every project repository a pointer node names, listed by the preflight's own
  `repository_checkouts`. It walks the folders itself and honours no ignore file, so the memory and
  the library are searched although `.gitignore` hides them from search tools. It reads `.md`, `.txt`,
  `.json`, `.yaml` and `.yml` files of at most 2,000,000 bytes, history (`STATE-HISTORY.md`) and
  handover (`HANDOVER-*.md`) files included. It always skips `.git`, `node_modules`, `temp`, `dist`,
  `build`, `__pycache__`, `boards/` and any folder holding a `CONTRACT.md` of its own (a session copy
  of the brain), and skips `raw/` folders unless `--raw` is given. An absent memory or library, or a
  project repository not checked out, is said in one line and the rest is searched.
- **What is a hit:** a line holding every term, whatever the case; with `--any`, at least one.
- **Output:** plain text, one block per file: its path from the brain root (a project repository's as
  `<repository>:brain/...`), then per hit the line number, the nearest Markdown heading above it and
  an excerpt of at most 240 characters around the first term found. Files come by kind, the most
  authoritative first – knowledge, skill instructions and notes, rules, `STATE.md`, handover files,
  state history, logs, tasks, everything else – and inside a kind alphabetically by path. At most 40
  hits are shown (`--max`). A file too large or that cannot be read is named in a line near the end
  and never stops the search. The last line gives the hits shown, the hits in all and the files
  searched, and when more exist, suggests adding a term; with none it reads `no match in N files`.
- **Unverified claims:** a hit in a knowledge file whose line, or the heading above it, says
  `unverified` has `UNVERIFIED` before its excerpt, and the last line counts them. It is an aid to
  CONTRACT §5.2, not the safeguard: a status written elsewhere in the file – under a table, in the
  line above – is not seen, so an agent that rests a reply on a claim reads its surroundings.
- **Exit codes:** 0 with hits, 1 with none, 2 on a usage error (no term, an empty term, `--max`
  below 1, no brain root). It writes nothing, uses no network and no credential.

## Cleanup: at every finish, and once a week

What threads leave behind is cleared when it is no longer needed, not checked at every commit.
`scripts/cleanup.py` does both parts, and neither is a gate: it fails no commit or push.

```bash
python shared/skills/repository-preflight/scripts/cleanup.py [--no-fetch]           # the weekly report
python shared/skills/repository-preflight/scripts/cleanup.py --fix all              # the report, clearing what every finish clears
python shared/skills/repository-preflight/scripts/cleanup.py --fix remote-branches --older-than 14
python shared/skills/repository-preflight/scripts/threads.py list                   # the host's threads: archived or live
```

**At every `session.py finish`** the script's `tidy` runs after the pushes, so leftovers do not pile
up. It removes only what is certainly no longer needed, and loses nothing:

- **A session copy whose thread is archived**, when all its work is on `main` and nothing is
  uncommitted. `session.py start` notes which thread started a copy (`/temp/sessions/`), and
  `scripts/threads.py` reads the host's own record of which threads the user has archived. The
  user archiving a thread is what says it is no longer needed; no age limit guesses it.
- **The compaction marker of an archived thread.**
- **An extra working copy of a project repository** that is merged into the working branch, has no
  uncommitted file and whose HEAD has not moved for 6 hours. A link inside it, such as a shared
  `node_modules`, is unlinked first and never followed.
- **A remote branch merged into the working branch** whose last commit this computer's Git user
  wrote, and whose name has a namespace such as `feature/`. Another author's branch is theirs: their
  own brain deletes it the same way. A branch without a namespace may be one a deployment follows
  and is only counted.
- **A local session branch merged into `main`** that no working copy uses.

The finish also prints one line while files wait in `/memory/inbox`: the thread that took a file
from there files it (CONTRACT §11) and removes it from the inbox before it moves on. `session.py
start` prints one line while threads idle for more than 7 days are not archived: the agent says so
once in its first reply and archives, in the host, those the owner says are done.

**Once a week** the agent that meets the repeating reminder naming the script runs the report and
clears what it lists. Its sections, in the order the work is done:

- **Long files:** every `STATE.md` and `KNOWLEDGE.md` over 28,000 characters, or within a tenth of it,
  in the mechanics, the memory and the working branch of each project repository. Cleared with
  `state.py` (above). The preflight fails on a long file in the mechanics and the memory only; a
  project repository's files are kept short here.
- **Stale handovers:** a project repository with commits this week whose handover entry is more than
  14 days older than its latest commit. The thread that works there writes its checkpoint.
- **Session copies:** copies idle for 2 days or more, or left by an archived thread with work that is
  not on `main`. Each says whether its thread is archived, live or not known.
- **Merged session branches, project working copies and remote branches:** what `tidy` would clear,
  and what it leaves: another author's merged remote branches, by count.
- **Project folders:** a project folder far behind its remote, or behind it with uncommitted files.
  The task list and the preflight read that folder, so they read old records until it is current.
- **Inbox:** files waiting in `/memory/inbox`.
- **Threads to archive:** threads idle for more than 7 days that are not archived. The agent asks the
  owner which are done and archives those on their yes.
- **Warnings:** the preflight's warnings counted by kind, with one example each.
- **Leftovers:** compaction markers of archived threads, markers of threads the host does not know,
  and background jobs recorded as failed.
- **Commit reasons:** the share of the week's hand-written commits whose body gives a reason
  (`SMART-RULE-0009`). A figure to watch; nothing to clear.

The agent clears what is its own to clear and safe to undo, and puts the rest to the owner as one
numbered list with a suggested answer each (`SMART-RULE-0010`): another thread's uncommitted files, a
remote branch another person made, and anything in a project repository that a live thread is
working in are never removed without the owner's word.

## Outputs

- pass or fail result
- errors and warnings with repository-root paths
- Markdown-file and identifier counts
- generated manifests when requested: `/repository-manifest.json` holds only mechanics results; `/memory/repository-manifest.json` holds every message that names a `/memory/` path, so owner paths never enter the mechanics repository

## Permissions

- read access to the repository
- write access to the two repository manifests only with `--write-manifest`
- `preflight.py`: read-only Git commands; no commits, staging or configuration changes
- `sync.py`: fast-forwards a branch that is only behind; for a diverged brain repository in the shared checkout, uses `session.py`'s permissions below to merge it in a session copy and push the merge; otherwise read-only Git commands
- `session.py`: makes and removes worktrees and `session/<name>` branches, commits the merge of `origin/main` into a session branch, and pushes a session branch to `main`; never forces a push, and never removes a worktree with unmerged commits or uncommitted changes

## Failure behaviour

- fail if the contract is missing or malformed
- skip immutable Markdown evidence in every raw store – `/memory/raw/`, the `raw/` folder of every memory node and, with `--project <repository>`, that repository's `brain/raw/` (and `/raw/` in a brain without a separate memory) – while companion source records remain validated
- skip the scratch folder `/temp/` and any Markdown file Git ignores, each asked of the repository that holds it (memory paths of the memory repository)
- fail on missing required Markdown metadata, duplicate IDs, invalid task states, an open task missing from its store's `STATE.md` (`/memory/tasks/STATE.md`) or listed there without its status word (`SMART-RULE-0025`), broken declared references (a `#fragment` after the path must match the start of a Markdown heading in the referenced file; a declared reference in a memory file may name a file in a project repository as `<repository>:brain/<path>` (CONTRACT §16.2): it is resolved in that repository's checkout and fails when the file or anchor is missing there or no pointer node names the repository, it is a warning when the repository is not checked out, and any other value that is not a repository-root path fails), except a closed proposal's `target_files` entry for a file that is gone and is listed, with where its content went, in `/governance/removed-files.md` (a mechanics path) or `/memory/governance/removed-files.md` (a `/memory/` path), a `/memory/` reference that does not resolve while memory is present, a metadata reference in a mechanics file (any `*_ref`, `*_refs`, `evidence` or other reference key) to a `/memory/` path that `/shared/templates/memory-skeleton/` does not provide – another owner's memory would not have it, so the reference belongs in the owner's memory copy of the file (for a knowledge entry `/memory/skills/<skill>/knowledge/<same filename>`), or the target belongs in the skeleton – contract-version mismatch in either manifest, an uncovered protected-governance change in either repository (below), or personal data in a shareable repository (below)
- warn about undocumented immediate folders, unavailable Git state, an absent memory checkout, a memory folder that is not its own repository, `/memory/` references left unchecked because memory is absent, `/library/` references left unchecked because the skill library is absent, a missing memory manifest, a declared reference to a git-ignored file absent from this checkout (a local-only recording or scratch run), and a mechanics file whose `owner` is not `brain-owner` (a tripwire for CONTRACT §3.4, not a personal-data scan)
- **personal data (`SMART-RULE-0008`):** check every file Git tracks or would track in each shareable repository – the mechanics, and the skill library at `/library/` when it is checked out – with `scripts/personal_data.py`. Owner terms are built in memory at run time from `/memory/OWNER.md` (a personal name matches only as written), the owner's own project and system node names (not those the memory skeleton ships) and the optional `/memory/skills/repository-preflight/config/denylist.txt`; patterns find e-mail addresses, telephone numbers (not those reserved for fiction, nor long unbroken counts), UUIDs and absolute user paths. Without memory only the patterns run. Each hit is an error naming file, line and kind; the value is withheld, because errors are written into the committed manifest (`skill_exchange.py scrub <file>` shows it on the console). Generic exemptions are in `config/exemptions.txt`, one per line with its reason; a line without a reason is an error. Owner-specific values never go there. Git failures are reported without their command line, so no machine path reaches a manifest
- **protected governance, coverage per change (CONTRACT §13.2):** protected governance is rule and contract wording: `/CONTRACT.md`; every file named `RULES.md`, `AGENTS.md` or `CLAUDE.md`, wherever it is; every file whose name ends `RULES.template.md`; every file under `/shared/schemas/` or `/shared/templates/` whose name begins `governance-`; `/BOOTSTRAP.md`; and this *Failure behaviour* section. Nothing under a repository's own `governance/` folder is protected, and nor are this skill's scripts, tests, fixtures and other sections, README files, or a path that merely contains the word governance. A protected file counts as changed when it differs from where the repository left `origin/main` (committed but unpushed, staged, unstaged or untracked; the last commit when there is no `origin/main`), so a change is checked at the commit and the push that would make it active, and never again once it is on `origin/main`. A change is also covered when it arrives in a merge of `upstream/main` made while `follow_upstream` is true and that merge's upstream commit and the changed file are recorded in `/memory/governance/upstream-merges.md` (`SMART-RULE-0032`, CONTRACT §13.2). Otherwise a change is covered only by an accepted proposal that lists the file and whose window is open when the check runs: from `accepted_at` until one hour after `implemented_at` (or `reverted_at`), or for seven days after `accepted_at` when it has neither. A later change to the same file needs a proposal of its own. A change that only rewrites the `updated` stamp, line endings or an em dash as a spaced en dash is not substantive and needs none. An `accepted_at` that is not a timestamp with a timezone is an error
- **code files over the size limit (`SMART-RULE-0041`):** in each repository that has adopted the limit
  (a `sizes.json` in its code-map record folder, named by `code-map.config.json`; the mechanics and the
  library keep `.code-map/`), fail when a code file is over 800 lines and not recorded, or a recorded
  file has grown past its recorded size. Files are counted as the code map counts them, with its
  ignored and size-exempt patterns and code extensions; `tests/test_file_sizes.py` fails when those
  lists differ from the code map's. A repository without a record is not checked
- **the core is current (CONTRACT §1, §15):** when `/RULES.md` has an `Applies when` column, fail when a rule or contract-section row has no `Applies when`, when a `SMART-RULE` heading has no index row, when `/CONTRACT-CORE.md`, `/RULES-CORE.md` or a rule pack under `/rules/` differs from what `scripts/core.py build` would write from `/CONTRACT.md` and `/RULES.md`, when a pack names a rule that the index does not list, that has no text in `/RULES.md` or that always applies, when a pack names a contract section that the section table does not list or that always applies, when a pack names fewer than two rules and no contract section, when a file under `/rules/` is generated by no pack, or when any of these files is longer than 28,000 characters (a host shortens longer tool output, so an agent would read only its start)
- **state files are short enough to be read whole (`SMART-RULE-0019`):** fail when a node's `STATE.md` in the mechanics or the memory is longer than 28,000 characters; the error names the file, its size and `scripts/state.py history`, which moves superseded handover entries to the history file beside it. A task store's generated `STATE.md` and a template are not checked. A project repository's `brain/STATE.md` is not checked here; `scripts/state.py check` names it
- **knowledge claims (CONTRACT §5.2, §11.6):** in the memory, fail when a line being added to a `KNOWLEDGE.md` cites a source (a `raw/` or `sources/` path) without an evidence status (`unverified`, or `verified by ...`). Warn, and refuse nothing, when the lines being added to knowledge files hold the word `unverified` more often than the lines being removed from them: a claim is checked before it is written. A line that already said `unverified` and is changed, confirmed, superseded or moved therefore draws no warning; a struck-through line is not counted; while a merge is in progress, a line the merged-in commit already holds is not counted; a line that uses the word in another sense is counted like any other. The pre-commit hook prints this warning with the commit it lets through. A date to review a claim by is not checked: nothing fails and nothing warns because a date has passed
- **knowledge by subject (CONTRACT §4):** the checks on a `KNOWLEDGE.md` cover every Markdown file in a `knowledge/` folder beside one; fail when a `KNOWLEDGE.md` in the mechanics or the memory is longer than 28,000 characters. A project repository's `brain/KNOWLEDGE.md` is not checked here; `scripts/state.py check --knowledge` names it
- **the learning views are current (`SMART-RULE-0028`):** fail when a learning index or board differs from what `/shared/skills/learning-maintenance/scripts/learning_views.py build` would write from the learning records, apart from its derivation stamp.
- **timestamps ahead of the clock (CONTRACT §8.2):** fail when a `created` or `updated` value, or a log-entry heading in a `LOG.md`, is more than five minutes ahead of the time the validator runs (the tolerance allows for slightly different clocks on synced machines); the error says how far ahead. Templates and raw evidence are not checked
- **typed times that are off (CONTRACT §8.2):** fail when a `created` value of a new file, or a new log-entry heading in a `LOG.md`, is more than an hour behind the time the validator runs, unless the file has `created_from` or the heading has ` (event)` after its timestamp; the error says to write `{{now}}`. New means against the last commit; a file Git sees as moved is not new. Fail when a commit already holds an unreplaced `{{now}}` where a timestamp stands: the hook did not run. Before the commit, `{{now}}` counts as a valid timestamp. Generated files, templates and raw evidence are not checked
- **control characters (`SMART-RULE-0028`, learning on Windows paths):** fail when a Markdown file
  checked by the validator holds a control character other than tab, line feed and carriage return
  (U+0000 to U+001F, and U+007F); the error names the file, the line and the character's code, so a
  path such as `C:\dev\brain` written through an escape-reading layer (where `\b` became a
  backspace) is caught at the commit. Raw evidence and `/temp/` are not checked, as above
- **conflict markers (`SMART-RULE-0009`):** fail when a text file Git tracks or would track in the
  mechanics, the skill library or the memory has a line that begins with an unresolved Git conflict
  marker (seven `<` or seven `>`, then a space); the error names the file, the first such line and how
  many there are. A line of equals signs alone is not one, since it underlines a Markdown heading.
  Raw evidence is not checked
- **task stores (CONTRACT §9):** check `/memory/tasks/`, the `tasks/` folder of every node under `/memory/projects/`, and the `brain/tasks/` of every pointer node's repository that is checked out – with `--project <repository>`, that repository's store alone. Fail on a record with missing required metadata or no `author`, an invalid status or one its folder does not hold, an identifier used twice across the stores checked, a record whose first project reference does not name the node that holds it (or, in `/memory/tasks/`, any project reference), a record outside a `completed/` folder whose project references name more than one node (work for several projects is split, CONTRACT §9), a `/memory/` path anywhere in a repository's `brain/tasks/`, a Git conflict marker (a line beginning `<<<<<<< ` or `>>>>>>> `) in a store or a path in one that Git reports as unmerged, a record whose `updated` is later than its newest History entry of the form `- <timestamp> – <author>: <what changed>` (an edit nobody is named for), or a store's `STATE.md` that differs from the one the tasks skill generates. Run from the brain root, a failure in a repository's store is reported as a warning, because that repository runs its own check, except an identifier also used in another store, which fails from the brain root as well; with `--project`, the repository's identifiers are compared with those of every other store the brain can reach
- **the starting point of a project repository shared between brains (CONTRACT §16.2):** with `--project <repository>`, in a repository that carries `brain/JOINING.md`: fail when a file that a row of kind `Pointer – project repository` in `/shared/templates/host-pointers/README.md` installs is missing, does not name `brain/JOINING.md`, names a `/memory/` path or a path on one person's computer (a drive letter, `~/`, `/Users/` or `/home/`), or is longer than a pointer (60 lines, the limit kept for the brain's own pointer files); when none of the first ten lines of the root `README.md` names `brain/JOINING.md`; and when the manifest has no section `Before you change anything`. A pointer or a section whose text differs from this brain's template is a warning, not a failure, because brains on different versions share one repository. Each message names the file and `start_files.py write`. A repository without a manifest is not checked
- treat a file under a `templates/` folder, or named `_TEMPLATE.md` (a CRM node's contact and persona templates), as a template: its `YYYY-...` timestamps and placeholder references are not errors
- never repair content silently

## Logging behaviour

The script does not edit activity logs. The calling agent records significant validation-driven changes under the owning node.

## Repository updates

With `--write-manifest`, replace each repository's manifest atomically, with LF line endings on every platform, with its layer, the current contract version, validation time, that repository's counts, errors and warnings. Otherwise make no repository update.

Validation does not itself update state, knowledge or tasks. The calling agent must route any discovered durable issue under the contract.
