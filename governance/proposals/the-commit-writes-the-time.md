---
id: PROPOSAL-the-commit-writes-the-time
title: The commit writes the time, and agents no longer type one
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
owner: brain-owner
created: 2026-12-31T15:52:39+10:00
updated: 2026-12-31T16:52:39+10:00
rule_id: null
accepted_by: brain-owner
accepted_at: 2026-12-31T16:12:30+10:00
implemented_at: 2026-12-31T16:52:39+10:00
previous_contract_version: 3.10.0
new_contract_version: 3.11.0
target_files:
  - /CONTRACT.md
  - /CONTRACT-CORE.md
  - /rules/node-files.md
  - /shared/skills/repository-preflight/SKILL.md
  - /shared/skills/delegate-work/templates/worker-brief.template.md
---

# The commit writes the time, and agents no longer type one

Read `/CONTRACT.md` first. This replaces the draft `PROPOSAL-refuse-utc-time-under-a-local-offset`,
which was never accepted: it would have refused one kind of wrong time and left agents typing them.

## Plain-language summary

1. **Git's commit step sets `updated`** in every changed Markdown file, from the computer's clock, in
   the owner's home zone. It works the same for every AI tool, because Git runs it, not the agent.
2. **Agents write `{{now}}`** wherever else the present time belongs: `created`, an acceptance time, a
   log heading, a History entry. The same step replaces it with the time.
3. **The preflight refuses a new typed `created` or log heading that is off**: more than five minutes
   ahead, as today, or more than an hour behind, unless it is marked as the time of a past event.

The owner has nothing to do.

## Current problem

About 18,500 times written since September 2026 were compared with the commits that hold them, in one
owner's brain (offset +10:00):

| | Sep | Oct | Nov | Dec |
|---|---|---|---|---|
| More than five minutes ahead of the clock | 1,149 | 0 | 0 | 0 |
| UTC time labelled with the local offset | 20 | 11 | 27 | 67 |

The first kind ended when the preflight began to refuse it, on 23 September. The second had only
written advice on how to read the clock, and grew. Besides, `updated` was not touched in 4,491 of 11,685
changes to an existing Markdown file (38 %; some of those are generated files or need no new time).

## Exact changes

### 1. CONTRACT §8.2, three bullets replaced

Current:

```markdown
- Set `updated` to the time of the latest substantive content or metadata change.
- Take a new timestamp from the system clock at the moment of writing – the command's or the script's own clock, never a remembered or rounded time. A timestamp is never later than the moment it was written; the repository preflight validator fails on one more than five minutes ahead of the time it runs.
- Use the timezone of the event when known; otherwise use UTC.
```

Proposed:

```markdown
- `updated` is the time of the latest change, and the commit writes it: the pre-commit hook of every brain repository, and of a project repository that has the brain's hook, sets it in each changed Markdown file from the system clock, in the owner's home zone (`timezone` in `/memory/OWNER.md`). An agent does not type it. A script that writes a record may set it from its own clock; the hook keeps a changed `updated` that is no more than an hour old and not ahead of the clock.
- Wherever else the present time belongs – `created`, an acceptance time, a log entry heading, a History entry – an agent writes `{{now}}`, and the hook replaces it with the time of the commit. It is replaced only where a timestamp stands: as a whole front matter value, in a heading, or at the start of a list item; never in code. Where no hook runs, or the time is needed before the commit, it comes from `stamp.py now` (`/shared/skills/repository-preflight/`), never from memory or from a shell's `date`.
- A timestamp typed by hand is only for something that happened earlier, in the timezone of the event when known; otherwise in UTC. A log entry heading for such an event has ` (event)` directly after the timestamp, and a new file whose `created` comes from elsewhere says from where in `created_from`. The repository preflight validator fails on a timestamp more than five minutes ahead of the time it runs, and on a new `created` or log entry heading more than an hour behind it without that mark.
```

### 2. CONTRACT §8.4, last sentence

Current: `Update the `updated` timestamp whenever substantive content or metadata changes.`

Proposed: `The commit sets `updated` whenever a file changes (section 8.2).`

### 3. CONTRACT §13.1, step 6

Current: `6. update `updated``

Proposed: `6. leave `updated` to the commit, and write `{{now}}` for any other present time (section 8.2)`

### 4. Preflight `SKILL.md`, *Failure behaviour*

The bullet **timestamps ahead of the clock (CONTRACT §8.2)** stays. Added directly after it:

```markdown
- **typed times that are off (CONTRACT §8.2):** fail when a `created` value of a new file, or a new log-entry heading in a `LOG.md`, is more than an hour behind the time the validator runs, unless the file has `created_from` or the heading has ` (event)` after its timestamp; the error says to write `{{now}}`. New means against the last commit; a file Git sees as moved is not new. Fail when a commit already holds an unreplaced `{{now}}` where a timestamp stands: the hook did not run. Before the commit, `{{now}}` counts as a valid timestamp. Generated files, templates and raw evidence are not checked
```

### 5. Worker brief, item 2 (it digests §8.2, `SMART-RULE-0007`)

Current:

```text
2. Timestamps (CONTRACT §8.2): ISO 8601 with seconds and the explicit offset, taken from the
   system clock at the moment of writing, never remembered, rounded or invented. created never
   changes after creation; updated is the time of the latest change; a log entry heading is such a
   timestamp. Never a bare date, never a round time such as 12:00:00.
```

Proposed:

```text
2. Timestamps (CONTRACT §8.2): write {{now}} for created, for a log entry heading and wherever
   else the present time belongs; the conductor's commit replaces it with the clock's time. Leave
   updated as it is; in a new file write {{now}} there too. created never changes after creation.
   Type a time only for a past event, marked as §8.2 says. Never a bare date.
```

`/CONTRACT-CORE.md` and `/rules/node-files.md` are rebuilt from the contract, and the contract's version
becomes 3.11.0 (minor: compatible with everything already written).

## Reason

A rule that each agent has to remember failed for four months; the one check that ran by itself ended
its fault at once. A time nobody types cannot be typed wrongly.

## What is built after acceptance

- **`scripts/stamp.py`** in the preflight skill: `now` prints the time in the owner's home zone; `staged`
  stamps the files of a commit. It changes the staged version and, where the working file is the
  same, that file too, so changes left out of the commit stay out.
- **The hooks:** `hooks.py pre-commit` runs `staged` before the preflight. A post-commit step brings Git's
  list of pending changes up to date after a commit of named files; a trial without it left that list out of
  date. A project repository's block runs `staged` on its `brain/` folder.
- **Left alone:** generated files (`generated_by`, or `type: generated`), templates, raw evidence, a file
  moved without a change, and commits that finish a merge.
- **Merging:** when two branches differ only in an `updated` line, `session.py` keeps the later time.
- **Preflight and tests**, and the handover step in the delegate-work skill, which now explains how to
  read the clock by hand.

## Scope and behavioural consequences

- **Agents** stop typing the present time. A wrong `updated` is corrected silently; a wrong `created` or
  log heading is refused with the remedy.
- **Every time** is that of the commit, not of the typing. `SMART-RULE-0009` keeps the two within about
  half an hour while work is active.
- **Until the commit**, an open file shows `{{now}}`.

## Risks and conflicts

- **More conflicts on `updated`** when two threads change one file, because the line now changes every
  time. The merge step above settles them in the brain; a project repository's own merge does not.
- **A generated list that repeats a record's time** (a task list, the rule packs) goes out of date when
  the hook restamps its source. The preflight already refuses that and names the command that rebuilds it.
  The hour's allowance keeps this rare for records that scripts write.
- **A wrong computer clock** gives wrong times. Nothing here detects that.
- **A collaborator without the brain** has no hook that stamps; their files are as they are today.
- **Other rules on the subject**, found by searching the rule files: `SMART-RULE-0043` takes `claimed_at` from
  the clock through `tasks.py claim`, which stays; an owner-layer rule on the home time zone agrees with the
  zone used here. No other rule decides it.

## Migration

Times already committed stay. Project repositories that have the brain's hook get its new block, each in
a commit of its own. Nothing else.

## Rollback

Revert the commits. Files stamped in the meantime hold ordinary timestamps and need nothing.

## Validation

- Tests: a file with an old `updated`, an untouched one and one typed as UTC (all stamped); a script's fresh
  time (kept); `{{now}}` in each place it is replaced, and in code and prose (left); a commit of named files;
  a partly staged file; a merge; a generated file; a moved file; each refusal and its mark.
- The repository preflight, and `core.py check`.
- Two weeks after it goes live, the measurement above repeated: no new time in the second row, and
  `updated` current in every changed file that is not exempt.

## Acceptance

The owner accepted on 31 December 2026: "Accept and build it", answering the question that named this
proposal, asked under its full wording.

## Implementation record

Built as described, on the branch `session/commit-time`, with three points found while building:

- **A task record's `updated` is the time of its newest History entry**, not the clock's: the tasks
  skill refuses a later one, as an edit nobody is named for. An entry written with `{{now}}` gives both.
- **A file in a folder that keeps a fingerprint of its files** (`VERSION-LEDGER.json`) is left alone: a
  time written at the commit would break the fingerprint recorded before it.
- **What a merge brings in is not new** to the preflight's check, though it is not in the last commit.
