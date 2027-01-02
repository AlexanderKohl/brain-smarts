---
id: PROPOSAL-hook-and-finish-repairs
title: Hook and finish repairs, and long command output on a host that cuts it itself
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: draft
owner: brain-owner
created: 2027-01-02T20:40:14+10:00
updated: 2027-01-02T20:40:14+10:00
rule_id: null
accepted_by: null
accepted_at: null
implemented_at: null
target_files:
  - /RULES.md
  - /shared/skills/command-output/SKILL.md
  - /shared/skills/repository-preflight/SKILL.md
  - /shared/skills/repository-preflight/hooks/events.json
  - /shared/skills/repository-preflight/scripts/background.py
  - /shared/skills/repository-preflight/scripts/hook_errors.py
  - /shared/skills/repository-preflight/scripts/hooks.py
  - /shared/skills/repository-preflight/scripts/session.py
  - /shared/skills/repository-preflight/scripts/shared_sync.py
  - /shared/skills/repository-preflight/scripts/sync.py
  - /shared/skills/repository-preflight/tests/test_background.py
  - /shared/skills/repository-preflight/tests/test_compaction_hooks.py
  - /shared/skills/repository-preflight/tests/test_errors_first.py
  - /shared/skills/repository-preflight/tests/test_session.py
  - /shared/skills/repository-preflight/tests/test_session_generated.py
  - /shared/skills/repository-preflight/tests/test_startup_sync.py
  - /shared/skills/repository-preflight/tests/test_sync.py
---

# Hook and finish repairs, and long command output on a host that cuts it itself

## Plain-language summary

A hook is a small script that the AI tool runs by itself at a fixed moment: when a thread starts,
when the owner sends a message (a prompt), or after a command has run. A thread is one
conversation with an agent. What will be different for the owner and for agents:

1. **Long command output (`SMART-RULE-0047`).** The brain has a small program that shortens the
   long output of a command before the agent reads it. On a tool that does this itself – it shows
   only the start of a very long output and keeps the whole of it in a file – an agent no longer
   has to send its commands through that program. Claude Code is such a tool. The owner may then
   switch the brain's own shortening hook (the after-command hook) off there. With it off, output
   that is shorter than the tool's own cut reaches the agent whole (in the month measured: 46
   outputs, about 115,000 tokens), and after a long test run or build the agent reads the end of
   the file the tool names before it reports the result.
2. **The error line at the first message of a new thread goes.** Nothing was wrong: the hook
   looked for the tool's record of the conversation before the tool had written it.
3. **A finish no longer stops on a clash in a list of tasks.** The finish is the step that merges
   a session's work and pushes it. When two sessions changed the same list of tasks – a list the
   brain writes by itself – the finish now writes that one list again and goes on. The two
   learning views join the files it writes again. Two tests now find such self-written Markdown
   files by themselves instead of trusting a list kept by hand; self-written HTML and JSON pages
   carry no mark, and are still found only by that list.
4. **The finish runs in the background without being told to**, so the reply does not wait for
   it – but only where a failure would be reported: in a thread in which the hook that runs at
   every message (the per-prompt hook) has run. That is the brain folder, and any other folder on
   a computer where the owner installed the brain's user-level settings. Everywhere else the
   finish waits and says why. `--foreground` makes it wait in every case. `--background` stays
   accepted, so the sentence of `SMART-RULE-0009` that names it stays true. That rule says when to
   wait and does not name `--foreground`: an agent that leaves the flag out in order to wait, as
   until now, starts a background finish in such a thread, and learns of `--foreground` from the
   line that finish prints. A scheduled run in the brain folder finishes with `--foreground`.
5. **"Finish still running" is told only to the thread that started that finish**, not to every
   thread.
6. **A new thread no longer waits while the brain fetches the latest version of its files**
   (a start took 7.6 seconds at the median in one owner's brain, and it waited for that fetch).
   This holds on a tool where a later message can report the result (Claude Code today). The fetch
   runs in the background and nothing is said while it runs. If something is wrong, the owner
   hears it at the next message. If the brain's files were brought up to date meanwhile, the
   thread is told once to read again what it had read; the cases in which it is not told are
   named below. On a tool that can only speak at the start of a thread (Codex today) nothing
   changes: the fetch stays inside the start.
7. **A date in the owner profile that has passed is flagged at the start of every thread.**
8. **Every failure of a hook is counted, and one that repeats asks for a task.** A repeated
   failure of the per-prompt hook's check of how full the conversation is gets printed once a
   day, so its request for a task comes on the second day. A failure at the start of a thread, in
   the report on background work, or in the hooks that run when the tool shortens a long
   conversation is printed every time.

Two things the owner should know before the yes:

- **The fetch in the background is not a pure removal of a duplicate.** The always-read rule
  `SMART-RULE-0034` keeps its first sentence: every brain repository is brought up to date at
  the start of a session, before state is read. On a tool where the fetch runs in the background
  the start no longer does that by itself in the first seconds, and an agent that follows the
  sentence to the letter runs the sync itself. News of a repository that is unreachable, has
  diverged or holds changed files comes one message later than today, and a thread may read
  slightly old files until the update lands. It is then told once to read them again. Three gaps stay, in which a thread is not told (*Risks and conflicts*). A second thread
  that starts while the first thread's fetch still runs is not told. When the same fetch also
  finds a repository that needs attention, the update is only one line in that notice: the notice
  goes to whichever thread sends the next message and does not say to read again. And a result
  that arrives in the few milliseconds in which the next thread's start begins a new fetch is
  lost.
- **The agreed prevention "a hook error that repeats opens a task" became "asks the agent to open a
  task".** No script opens it: the agent that reads the line does, and if none does, the count still
  stands in `hook_errors.py list`.

This proposal is applied after `PROPOSAL-knowledge-checked-going-in` and does not need it.
`PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules` is made on top of this one.

One step stays with the owner, after acceptance: removing the hook entry from the user settings.

## What kind of change this is

Read `/CONTRACT.md` first. One rule changes (`SMART-RULE-0047`); everything else is script code and
skill text of the repository preflight skill and the command-output skill, which CONTRACT §13.2 calls
ordinary. It is put to the owner as an exact change set all the same, because in the brain this was
prepared in, one of the owner's own rules asks for that before the preflight skill changes.

## Current problem

Figures from one owner's brain, December 2026:

- The per-prompt hook printed `context-check: could not run (FileNotFoundError ...)` at the first prompt
  of 106 threads. The code opens the thread's transcript without checking that it exists. A test
  existed and expected the error line.
- Four finishes stopped on a conflict in a task store's generated `tasks/STATE.md`. The finish keeps a
  hand-written table of generated files; the task index was not in it. The same kind of gap was
  repaired on 7 November 2026 and came back, because its test checks a hand-written list of examples.
- `SMART-RULE-0009` tells agents to finish in the background; the script's default was the foreground.
- About 300 "finish still running" notices went to whichever thread prompted, its owner or not.
- The session start waited for a fetch of three repositories (median start 7.6 s); 3 of 149 starts had
  anything to fast-forward.
- A date-bound field of the owner profile stayed set two months after its date: the rule said the field
  "is cleared afterwards" and no script read the date.
- The after-command hook ran after about 44,900 shell commands and shortened 46 outputs. The host cuts
  output above about 30,000 characters itself and keeps the whole of it in a file.

## Exact changes

The exact change set is one patch file, stored beside this proposal:
`/governance/proposals/hook-and-finish-repairs.patch`, 17 files, SHA-256
36760d7736aa60c50a7ab3511982430df4b0bfa6a5e1b506f42976b88dde313a. It was made with `git diff` on top
of the change set of `PROPOSAL-knowledge-checked-going-in`, the order in which this round applies
the proposals, and applies with `git apply --index` there and to mechanics commit `eaa9354` as it
is.

The checksum is that of the file as Git stores it, with LF line endings. Where a checkout has
converted the line endings (Windows with `core.autocrlf`), the file there has other bytes and
does not apply; Git's own copy is read instead, for the checksum and for `git apply --index`:
`git show HEAD:governance/proposals/hook-and-finish-repairs.patch`.

Sections 1 and 2 quote the rule text and the skill text in full; sections 3 to 9 say what the code
in the patch does.

### 1. `/RULES.md`, `SMART-RULE-0047`, bullets 1 and 2 (lines 792–798 at mechanics commit `eaa9354`)

Current:

```markdown
- A shell command's long output reaches the model shortened by `/shared/skills/command-output/`:
  its head and tail, every error line, and a last line naming the file that holds the full output.
  Short output, and the output of a command the skill does not recognise, reach the model
  unchanged.
- On a host whose after-command hook is registered (the skill's *Hosts* section), the hook does
  this and the agent does nothing. On any other host, the agent runs a test run, a build, an
  install, or a long `git diff` or `git log` through the skill's wrapper, `run.py`.
```

Proposed:

```markdown
- A shell command's long output reaches the model shortened, with the whole of it kept in a file
  the agent can read; what counts as long is the limit of whatever shortens it there: the host,
  or `/shared/skills/command-output/` through its hook or its wrapper. The skill passes on the
  head and tail, every error line, and a last line naming the file that holds the full output.
  Output under that limit, and the output of a command the skill does not recognise, reach the
  model unchanged.
- What an agent does depends on the host, and the skill's *Hosts* section says which case a host
  is:
  - On a host that itself cuts long output and keeps the whole of it in a file, nothing more is
    required: the agent runs commands as they are, and without the skill's hook output under the
    host's cut reaches the model whole. The owner may still register that hook, to shorten more.
  - On a host whose after-command hook is registered, the hook does the shortening and the agent
    does nothing.
  - On any other host, the agent runs a test run, a build, an install, or a long `git diff` or
    `git log` through the skill's wrapper, `run.py`.
```

The heading, bullets 3 and 4 and the rule's row in the index stay as they are.

### 2. `/shared/skills/command-output/SKILL.md`, new subsection in *Hosts*, before *Registering the hooks*

```markdown
### Hosts that cut long output themselves

`SMART-RULE-0047` requires neither the hook nor the wrapper on a host that itself cuts a long
command output and keeps the whole of it in a file the agent can read. A host is such a host only
when a live run has shown it and it has a row here.

| Host | Cuts output above | Keeps the whole output | Verified |
|---|---|---|---|
| Claude Code | about 30 000 characters | in a file the shortened output names (`persistedOutputPath`) | live, version 2.1.288, 7 October 2026 |

On such a host the hook is the owner's choice. Without it, output between this skill's limits (80
lines or 8 000 characters, and each family's own limit) and the host's cut reaches the model whole:
that is output under the limit in the sense of `SMART-RULE-0047`, not a breach of it, and the
session carries more. In one owner's December 2026 that was 46 outputs of about 44 900 shell
commands, all of them `git diff`, `git log` or test runs, about 115 000 tokens in the month.

Above its cut the host shows only the head. A long test run or build ends with its summary and its
failures, so after one the agent reads the end of the named file before it reports the result; the
whole output is in that file. A host without a row in this subsection's table still needs its
hook or the wrapper.
```

### 3. The first prompt (`hooks.py`, `test_compaction_hooks.py`)

`context_check` returns nothing when the transcript file is not there. The test that expected the error
line now expects no output and no counted failure.

### 4. The task index (`session.py`, `test_session_generated.py`)

- The table `GENERATED` gains `tasks/STATE.md`, rebuilt with `tasks.py state --store /memory/<folder of
  the conflicted file>`: one store, never every store, because a plain `tasks.py state` also writes the
  task indexes of project repositories in their own checkouts.
- The result is checked: `tasks.py state` exits 0 for a store it could not write, so its output must say
  that the index was regenerated or already matches.
- The table also gains the two learning views (`data/learning/board.md`, `data/learning/index.md`),
  which the new test found.
- A conflict left in a file that says it is generated now says so, and says to add it to the table.
- Tests: the real task generator runs on invented records, and whatever it writes must be in the table;
  where a memory is checked out beside the tests, every Markdown file in it that says it is generated
  (`generated_by`, or `type: generated`) must be in the table. The list of example paths stays for HTML
  and JSON pages, which carry no such mark.

### 5. The finish in the background by default (`session.py`, `background.py`, preflight `SKILL.md`)

- The per-prompt hook leaves a note for each thread it runs for, under `/temp/background/prompted/`.
- `session.py finish <name>` with no flag starts the background job when the command runs in a thread
  that has such a note, and never inside a background job: that is, in a thread for which the
  per-prompt hook has run – the brain folder's settings, and the user-level settings where the owner
  installed that template (`/shared/templates/host-pointers/claude-code.user-settings.template.json`).
- Where there is no note – a terminal, a scheduled script, a host whose per-prompt hook the brain
  does not wire, a Claude Code thread opened in another folder on a computer without that template –
  it waits and prints one line saying why. No agent has to remember a flag there.
- A thread with a single prompt and nobody there, such as a scheduled agent run in the brain
  folder, does get a note at its one prompt, and has no next prompt at which a failed job could be
  reported. The preflight skill's text on `--foreground` therefore tells such a run to use it.
- `--foreground` waits in every case: when the reply says that something is released or ready to pull,
  and when the owner asks (`SMART-RULE-0009`). The line the background job prints when it starts says
  so too.
- `--background` stays accepted and starts the job in every case. The always-read sentence of
  `SMART-RULE-0009` ("the agent runs `session.py finish <name> --background` and gives its final
  response") and the sentence of `SMART-RULE-0038` that names the flag therefore stay true after this
  proposal alone. Giving both flags is refused with one line.
- The job's own command carries `--foreground`; the failure notice names that command and no longer says
  "(without --background)".

### 6. "Still running" only to the thread that started the finish (`background.py`, `hooks.py`)

A job's record now names the thread that started it, as the host names it. The per-prompt hook passes
the prompting thread; a running finish is named only when the two match, or when either is unknown. A
running sync (section 7) is named to nobody. A failed job is still told once, to whichever thread
prompts next. The commit check still refuses a
commit beside a running finish in every thread.

### 7. The fetch at session start in the background, where a later prompt reports it (`hooks.py`, new `shared_sync.py`, `background.py`, `sync.py`, preflight `SKILL.md`, `events.json`)

- `hooks.py host-settings` adds `--background-sync` to the session-start command in the settings of a
  host that also gets the per-prompt hook. The session start rewrites those settings itself, so the
  flag arrives at the first start after the change.
- With the flag, the session-start hook starts the sync as a background job and returns. The job
  fast-forwards a repository that is only behind and changes nothing else.
- While the job runs, nothing is said: nothing has to wait for it, and its result is told when it
  has ended. A prompt that comes before the fetch has ended therefore gets no line about it.
- A repository that needs attention (diverged, changed files, unreachable) is told once, at the next
  prompt of any thread, in words of its own: diverged – run `sync.py`, which merges it; changed files
  that are not the agent's – change nothing and tell the owner; unreachable – tell the owner, and work
  on only after the owner agrees (`SMART-RULE-0034`). It is not called a failed job.
- A fast-forward, or commits not pushed yet, found by a job that found no repository that needs
  attention, is told once to the thread that started the job: the shared checkout changed after
  the thread started, and it reads again any brain file it read before that prompt. All threads
  share one record of the sync. When another thread's start begins the next job before the first
  thread has been told, the untold result is moved to a record of that thread's own, so the next
  job does not wipe it and the thread still hears of it.
- A job that fast-forwards one repository and finds another that needs attention is told as a
  repository that needs attention. Its one notice carries every line, the fast-forward among
  them, goes once to whichever thread prompts next and does not say to read again. It is not kept
  for the thread that started the job: when another thread's start begins the next job before any
  prompt, the line about the fast-forward is told to nobody (*Risks and conflicts*). The
  preflight skill's text says what a thread does then: a thread whose notice names a
  fast-forward reads again, though that notice does not say so.
- Without the flag the sync runs inside the hook, as today. That is the case on a host that runs the
  session-start hook but has no per-prompt hook (Codex today), and when the owner follows upstream,
  because that merge needs the repositories current first.
- Every fetch of `origin` in the skill goes through one helper, `sync.fetch`, which tries again, up to
  three times, when another fetch of the same repository held a lock. Without it the background job
  and a thread's own `session.py start` can fail each other.

### 8. A date that has passed (`sync.py`, `hooks.py`)

A front-matter field of `/memory/OWNER.md` whose name ends in `_until` and whose date is before today
gives one line, after the reminders, at every session start and in `sync.py` on a host without hooks:

```text
reminder: `<field>` in /memory/OWNER.md was <date> and has passed; clear or renew it and the fields it bounds, as the rule that defines it says
```

### 9. A hook failure that repeats (new `hook_errors.py`, `hooks.py`)

- A failure of the session start, the context check, the background report or a compaction hook is
  counted in `/temp/hook-errors/<date>.json`.
- A repeated failure of the context check is printed once a day and counted after that.
- A failure of the session start, of the background report or of a compaction hook is printed every
  time, because something the thread needs was not done, and is counted too.
- A printed line for a failure counted five times or more, or on two days or more, of the last seven
  also asks the agent to open one task for the repair, unless one is open, and to tell the owner. No
  script opens the task: a scheduled job cannot commit one in the shared checkout. For the context
  check the printed line is the first of a day, so its request comes on the second day, however
  often it failed on the first.
- `hook_errors.py list` prints the week's counts and exits 1 when there are any, so an owner may add it
  to the morning jobs.

### Sizes

- This proposal alone changes `/RULES-CORE.md` by 0 characters: `core.py` measures 27,495 characters
  before and after, of 28,000. `SMART-RULE-0047` is carried in no rule pack and not in the core; only
  its index row is, and the row is unchanged.
- This proposal alone changes `/CONTRACT-CORE.md` by 0 characters: 19,088 before and after. No rule
  pack changes.
- With all five proposals of this round applied:

  `/RULES-CORE.md` 27,992 characters of 28,000, which leaves 8; `/CONTRACT-CORE.md` 22,417 of
  28,000. Measured with `core.py build` after the five change sets were applied to mechanics
  commit `eaa9354` in the order of this round. This proposal's share of both is 0: the growth is
  +22 and +3,195 from `PROPOSAL-knowledge-checked-going-in`, +475 in `/RULES-CORE.md` from
  `PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules` and +134 in
  `/CONTRACT-CORE.md` from `PROPOSAL-shared-projects-one-start-equal-rights-recent-changes`.

- After the patch `session.py` has 777 lines and `hooks.py` has 787, of the 800 `SMART-RULE-0041`
  allows. Where `PROPOSAL-knowledge-checked-going-in` is applied first, as planned, `hooks.py`
  has 789: that proposal adds two lines to it. With all five proposals applied `session.py` has
  784 and `hooks.py` 789.

## Reason

Each fault was left to someone's memory, or to a check that checked the wrong thing: a test that
expected the error, a list of examples kept by hand, a rule that said "is cleared afterwards", a flag an
agent had to remember. Each repair moves the duty into the script or into a test that finds its own
subjects.

## Scope and behavioural consequences

- **Agents** on a host that cuts long output itself stop wrapping commands. On every other host nothing
  changes for `SMART-RULE-0047`.
- **Without the after-command hook**, output between the skill's limits and the host's cut reaches the
  model whole: in the month measured, 46 outputs, about 115,000 tokens. Above the host's cut the agent
  sees the head only and reads the end of the named file after a long test run or build.
- **A thread that did not start a finish** no longer hears that it is running.
- **The session start** of a host with the per-prompt hook returns without waiting for the fetch. The
  line about a repository that is diverged, changed or unreachable comes at the next prompt instead of
  in the first reply, and until the update lands a thread may read slightly old files. On every other
  host the start is as before.
- **A failure of the context check** is one line a day on a computer, not one per thread. Every other
  hook failure is printed as before, and counted.
- **A hook failure that repeats** gives a line that asks the agent to open a task. Nothing opens one
  by itself.

## Risks and conflicts

- **Order.** This proposal is applied after `PROPOSAL-knowledge-checked-going-in` and does not need
  it: the patch was exported on top of that proposal's change set, and it also applies to mechanics
  commit `eaa9354` as it is (tried on a fresh clone). Both change the preflight `SKILL.md` and
  `hooks.py`, in different places. If that proposal is not accepted, this one is applied to `main` unchanged.
  `PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules` is made on top of this one: it
  changes `session.py` and three test files this patch changes, and the finish sentence of
  `SMART-RULE-0009`. Part C of `PROPOSAL-shared-projects-one-start-equal-rights-recent-changes` uses
  this proposal's background sync. If this proposal is not accepted, the change set of each of those
  two is made again on `main` and shown again when it differs in more than line numbers.
- `SMART-RULE-0009` and `SMART-RULE-0038` name `--background`. They are unchanged and stay true: the flag
  is accepted. `SMART-RULE-0009` says when to finish in the foreground and not how; until now leaving
  out `--background` did it, and now `--foreground` does. The script covers the gap in two ways: it
  waits by itself wherever nothing would report a failure, and the line a background finish prints says
  that a reply about a release needs `--foreground`. This proposal does not reword `SMART-RULE-0009`.
- `SMART-RULE-0034` says every brain repository is brought up to date at the start of a session, before
  state is read. It is unchanged. A session that writes is still current before its first write:
  `session.py start` fetches and branches from the latest `origin`. A host without the per-prompt hook
  syncs inside the start, as before. On a host with it, a thread may read the shared checkout a few
  seconds before the background fast-forward lands; it is then told once to read again, also when
  another thread starts before its next prompt (section 7). Three cases are not covered, and a
  thread in one of them may go on with files it read before the update:
  - A second thread that starts while the first thread's job still runs starts no job and is not
    told of that fast-forward.
  - A job that fast-forwards one repository and finds another that needs attention ends as
    "needs attention". Its one notice goes to whichever thread prompts next, names the
    fast-forward in one line and does not say to read again, not even to the thread that started
    the job. That thread hears nothing when another thread prompted first, and nobody hears of the
    fast-forward when another thread's start begins the next job before any prompt.
  - A job that ends in the moment between the next start's look for an untold result and its
    writing of the new record is overwritten untold. That moment is a few milliseconds (1.4 at
    the median of 200 tries on Windows).

  These are the places where behaviour is looser than the rule's first sentence.
- `SMART-RULE-0034` also says a computer that cannot reach `origin` says so, and works on only after
  the owner agrees. On a host with the per-prompt hook it says so at the next prompt instead of in the
  first reply, with that sentence; `session.py start` refuses at once when it cannot fetch. On a host
  without that hook it says so in the first reply, as before.
- A thread with a single prompt, such as a scheduled agent run in the brain folder, has no next
  prompt. A repository that needs attention, found by its background sync, and a finish of its own
  that failed in the background are told to the next thread that prompts, not to that run. Such a
  run therefore finishes with `session.py finish --foreground`, as the preflight skill's text now
  says, and its own `session.py start` still refuses when it cannot fetch. A scheduled script, which
  has no prompt at all, waits by itself.
- Two fetches of one repository at the same moment: without the retry, the loser of two fetches that
  both find something new ends with "cannot lock ref" (8 of 8 rounds in a test repository). With
  `sync.fetch` both end well. The fetch of `upstream` does not go through the helper; it runs inside the
  hook, after the sync, as before.
- CONTRACT §14 says the session start prints the reminders that have come due. Unchanged; the date lines
  follow them and begin with `reminder:` too.
- An owner-layer rule that defines a date-bound profile field may now name this flag as its mechanism.
  That is a change to the owner layer, proposed there.
- `SMART-RULE-0041`: `hooks.py` stands at 787 and `session.py` at 777 of 800 lines. The sync, the
  failure count and the thread note are in other modules for that reason. A later addition to either
  file has 13 and 23 lines of room; with all five proposals of this round applied (`hooks.py` 789,
  `session.py` 784) it has 11 and 16.
- The user-level settings template holds the per-prompt hook and no session-start hook. A Claude Code
  thread opened outside the brain folder on a computer with that template therefore finishes in the
  background, and its start is as before.
- A thread whose host identifier changes when it is resumed is not told "still running" and finishes in
  the foreground until its next prompt. The commit check still refuses its commit, and the finish
  command itself told the thread when it started.
- The test that reads the memory's own files runs only where the skill's tests run beside a memory. The
  CI workflow has no memory, so it is skipped there, and a finish runs the preflight, not the tests. A
  new generated Markdown file can therefore still go unnoticed until someone runs the tests on the
  owner's computer. An owner may add that one test to the morning jobs (Migration, step 4).
- HTML and JSON pages carry no mark that says they are generated, so a new one is still found only by
  the list of examples. A conflict in a hand-written `STATE.md` of a node still stops a finish.
- No script opens the task for a repeating hook failure. If no agent acts on the sentence, the count
  still stands in `hook_errors.py list`.
- The date of a profile field is compared with the computer's own date, not with the date in the
  owner's home zone. While the computer is set to another zone the line can come some hours early
  or late. It is left as it is here and noted for the build as an ordinary change.
- The preflight skill's bullet on `finish --foreground` says "`SMART-RULE-0009` says when an agent
  uses it". The rule says when to finish in the foreground and does not name the flag; the bullet
  is left as it is, because the proposal built on this one changes the lines beside it.

## Migration

1. Apply the patch in one commit, after `PROPOSAL-knowledge-checked-going-in` where that one is
   accepted. The rule and the code go together; nothing is rebuilt.
2. The host settings are rewritten by the next session start, or at once with `hooks.py host-settings`.
   Until then the sync stays inside the session start.
3. The owner then removes the after-command hook entry from the user settings, if wanted. The order
   matters: with the hook gone and the rule unchanged, every agent would have to use the wrapper.
4. Optional, in the owner's memory: morning jobs that run `hook_errors.py list` and the test class
   `FoundNotListedTests` of `test_session_generated.py`.

## Rollback

Revert the commit and run `hooks.py host-settings`, which writes the session-start command without the
flag. A record written meanwhile under `/temp/background/` or `/temp/hook-errors/` is local scratch and
can be deleted. If the owner has unregistered the hook, the owner registers it again with
`hook.py settings <host>`, or agents use the wrapper as the rule then says.

## Validation

Run on clones of the mechanics at commit `eaa9354`, outside every brain repository, on Windows,
Python 3.13:

- The patch applies with `git apply --index` to a fresh clone of that commit, and the result is the
  tree the tests below ran on. The patch of record was exported on top of the change set of
  `PROPOSAL-knowledge-checked-going-in` and applies there too.
- The seven test files the patch changes, each run by itself on the patched tree: 126 tests, all
  passed, one skipped (`test_background.py` 18, `test_compaction_hooks.py` 32, `test_errors_first.py` 8,
  `test_session.py` 27, `test_session_generated.py` 8 with the skip, `test_startup_sync.py` 20,
  `test_sync.py` 13). Two of the tests in `test_startup_sync.py` are new with the last change to the
  patch: while the sync runs nothing is said, not even to the thread that started it; and a
  fast-forward its thread has not heard of survives the start of another thread. Both fail on the
  code as it was before that change. The skipped test is the check of the memory's own generated files, because the
  clone has no memory beside it.
- The six test files under the skill's `scripts/tests/`: `Ran 41 tests`, `OK`.
- The skill's whole test folder (`python -m unittest discover -s
  shared/skills/repository-preflight/tests`, 36 test files) was run once on the patch as first
  drafted, on 1 January 2027, against `main` as it stood then: `Ran 447 tests in 997.966s`,
  `OK (skipped=1)`. Since then `main` changed no file of this skill, and the patch changed twice:
  three sentences of text; then, on 2 January 2027, the two repairs to the background sync in
  `background.py` and `shared_sync.py` with their two tests, and three sentences of skill text;
  and last, after the outside review, wording only: two bullets of `SMART-RULE-0047`, one sentence
  of the command-output skill, two passages of the preflight skill and the note of one hook
  event. The whole folder was not run again for this proposal alone. It was run once on 2 January 2027 on a
  clone with all five proposals of this round applied as they now stand (39 test files):
  `Ran 489 tests in 855.299s`, `OK (skipped=1)`.
- `core.py check` exits 0 on the patched tree, and `core.py build` writes both core files and every
  rule pack with the text they have now: 27,495 and 19,088 characters.
- With this file and the patch put into `/governance/proposals/` of a patched clone, the preflight
  says nothing about either of them. Its one error there is the expected one: `/RULES.md` changed
  and no proposal is accepted yet.
- Two fetches at once, tried on 1 January 2027: 8 of 8 rounds had a failed fetch without the retry;
  with it, none in the test.
- The three cases of the background sync that *Risks and conflicts* names as not covered were
  reproduced on the patched code on 2 January 2027, with job records written by hand. A second
  thread that starts while the first thread's job runs starts no job and is told nothing. A
  result with a fast-forward and a repository that needs attention reaches the thread that
  prompts next without the sentence on reading again, and the other thread is then told nothing;
  when another thread's start comes before any prompt, no notice holds the line about the
  fast-forward. A result written between the two steps of the next start is gone. Of the three,
  the patch's tests hold only the first (in `test_startup_sync.py`: a second thread's start
  begins no second job and that thread is told nothing).
- The check of the memory's own generated files was run by hand, read-only, against one owner's
  memory on 1 January 2027: 22 Markdown files say they are generated; none is missing from the table
  after the change, all 22 were missing before.
- Not proven: that a host passes the hook's text to the model; the behaviour on macOS and Linux; the
  learning views' rebuild inside a real finish (their table entries are checked as patterns only);
  that the thread identifier in a hook's input equals the one a thread's own commands see on every
  host (where they differ, the finish waits).

## Acceptance

Not yet requested. The question to ask: "Do you accept PROPOSAL-hook-and-finish-repairs: the new wording
of SMART-RULE-0047 and the change set in `/governance/proposals/hook-and-finish-repairs.patch`, SHA-256
36760d7736aa60c50a7ab3511982430df4b0bfa6a5e1b506f42976b88dde313a?" Silence, approval of adjacent work or general agreement is not acceptance.

## Implementation record

Not applied.
