---
id: PROPOSAL-one-topic-one-unit-of-work
title: One topic is one unit of work; its copy stays open while it waits for the owner
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
owner: brain-owner
created: 2026-12-06T08:35:41+10:00
updated: 2026-12-06T08:43:34+10:00
rule_id: SMART-RULE-0009
accepted_by: brain-owner
accepted_at: 2026-12-06T08:38:00+10:00
implemented_at: 2026-12-06T08:43:34+10:00
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /RULES.md
  - /shared/skills/repository-preflight/SKILL.md
  - /shared/skills/repository-preflight/scripts/session.py
  - /shared/skills/repository-preflight/tests/test_session.py
---

# One topic is one unit of work; its copy stays open while it waits for the owner

Read `/CONTRACT.md` first. This proposal adds one bullet to `SMART-RULE-0009` and rewords one
bullet of `SMART-RULE-0038` in `/RULES.md`, keeping both identifiers (CONTRACT §13.2), and changes
`session.py start` so that it reopens an open session copy.

## Summary in plain language

- **For the owner:** a topic that goes back and forth with you – a draft, your revision, your
  acceptance, the change applied – uses one working copy from start to finish. Each pause for your
  answer is committed locally in a second or two; the merge and push run once, when the topic is
  done. The roughly 30 seconds of copy setup and merge per reply goes.
- **For agents:** a unit of work is a topic, not a turn. Pausing for the owner commits and keeps
  the copy. `session.py start <name>` with the name of the topic's open copy reopens it.

## Current problem

"Unit of work" is used by `SMART-RULE-0009` and `SMART-RULE-0038` but defined nowhere. Agents read
it as "one turn": on 6 December 2026 one proposal took three rounds of new copy, commit and
background merge (draft, revision, acceptance), about 30 seconds each, while the owner waited.
`session.py start` also refuses a copy that exists ("finish that session or choose another name"),
so reusing one is not possible today.

## Current wording

`SMART-RULE-0009` uses "unit of work" in its sixth and seventh bullets without defining it, and its
third bullet already asks for a commit "before pausing for owner input or approval".

`SMART-RULE-0038`, fifth bullet:

> - Merge back at every unit of work (`SMART-RULE-0009`): bring the branch up to date with
>   `origin/main`, resolve any conflict, validate, push to `main`, and fast-forward the shared
>   checkout. `session.py finish` does this and removes the worktrees once their branches are
>   merged. With `--background` it does so after the reply, as `SMART-RULE-0009` allows. A conflict
>   is reconciled as `SMART-RULE-0034` says, never overwritten.

## Proposed wording

### `SMART-RULE-0009` – one bullet added before "Treat commit and push as separate decisions"

- **A unit of work is one topic.** It ends when its change is applied and nothing more is asked
  about it, when the owner turns to another topic, or when the thread hands over or stops. A pause
  for the owner's answer – a proposal awaiting acceptance, a question, a draft to review – does not
  end it: the agent commits locally, as the third bullet asks, and keeps its session copy for the
  next turn. This is the one place the term is defined; other rules use it in this sense.

### `SMART-RULE-0038` – fifth bullet reworded

- Merge back at the end of every unit of work (`SMART-RULE-0009`): bring the branch up to date with
  `origin/main`, resolve any conflict, validate, push to `main`, and fast-forward the shared
  checkout. `session.py finish` does this and removes the worktrees once their branches are
  merged. With `--background` it does so after the reply, as `SMART-RULE-0009` allows. While a unit
  of work waits for the owner, its copy stays open: `session.py start <name>` with the name of that
  copy reopens it, bringing it up to date with `origin/main` first. A conflict is reconciled as
  `SMART-RULE-0034` says, never overwritten.

### `session.py start` (not protected governance; changed with the rules)

- When the copy `<name>` exists and its branch is this copy's own, `start` reopens it instead of
  refusing: it merges `origin/main` into each repository's branch (the same automatic resolution
  `finish` uses for generated files; any other conflict stops with the merge in progress), prints
  the copy's path, and runs no new worktree or hook setup.
- It refuses, as today, when a background `finish` of that copy is still running, and says so.
- The skill's text under *Session copies* says the same, and tests cover reopening, the merge from
  `origin/main`, and the refusal while a finish runs.

## Reason

The owner timed the cost of a turn-sized unit of work on 6 December 2026, and asked: "how do we
implement that?" when told that one copy per topic would have saved two rounds of setup and merge.
The commit at each pause keeps today's safety (the work is on disk in Git, and the next session
finds it); only the merge and push, which another session needs only once the topic is done, move
to the end.

## Scope and behavioural consequences

- Every agent writing to a brain repository.
- Fewer, larger merges: one per topic instead of one per turn.
- While a topic waits, other sessions do not see its commits on `main`. A draft proposal awaiting
  acceptance gains nothing from being on `main` sooner.

## Risks and conflicts

Rules that decide the same thing, found by searching `/CONTRACT.md`, `/RULES.md`,
`/memory/RULES.md` and the preflight skill for "unit of work", "merge back", "hands over" and
"left behind":

- `SMART-RULE-0009`, third bullet (commit before pausing for owner input): kept; the new bullet
  relies on it.
- `SMART-RULE-0009`, sixth bullet (push when the unit of work finishes, and before the thread hands
  over or stops): agrees, with "unit of work" now defined.
- `SMART-RULE-0009`, seventh bullet (finish in the background once a unit of work is committed),
  and the answer-first bullet: agree; the finish runs at the end of the topic, after the answer.
- `SMART-RULE-0009`, bullet "Committed work a thread left behind is found by the next one": the
  safety net for a topic whose thread stops before it ends. A copy that waits for the owner longer
  than twelve hours is merged by the next session that starts; its commits each passed the checks,
  so merging a waiting draft is harmless.
- `SMART-RULE-0034` (start from the latest): agrees; reopening brings the copy up to date with
  `origin/main` first.
- `SMART-RULE-0028` (suggest at the end of a unit of work): unchanged in practice; the end of a
  topic is the natural checkpoint.
- The preflight skill's `finish --keep` ("keeps the copy for the next unit of work"): unchanged;
  `--keep` merges and keeps, the new reopen keeps without merging.

Risk: the longer a copy stays open, the further it drifts from `main`; reopening merges
`origin/main` each time, so drift is at most one turn.

## Migration

None. Copies made before the change are reopened the same way.

## Rollback

Remove the `SMART-RULE-0009` bullet, restore the `SMART-RULE-0038` wording quoted above, and
restore `start`'s refusal; rebuild the core files.

## Validation

`core.py build`, the repository preflight and the preflight skill's tests. In use: this proposal
is the first trial – drafted, accepted and applied in the one copy `one-topic-one-unit`, committed
locally at each pause and merged once at the end.

## Acceptance

The owner accepted the proposal on 6 December 2026, answering "Yes, accept" to "Do you accept
`PROPOSAL-one-topic-one-unit-of-work` as worded above?", which quoted both wordings.

## Implementation record

Applied on 6 December 2026, as worded: the `SMART-RULE-0009` bullet, the `SMART-RULE-0038` bullet,
`session.py start` reopening an open copy (tests: reopen keeps the work, merges newer `main`, waits
for a running finish, refuses a folder that is not the copy), and the skill's text. The trial held:
the proposal was drafted, accepted and applied in the one copy `one-topic-one-unit`, committed
locally at the pause for the owner's answer, and merged once at the end.
