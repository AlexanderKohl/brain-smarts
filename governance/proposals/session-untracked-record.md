---
id: PROPOSAL-session-untracked-record
title: A session copy keeps its untracked record when a second session starts in it
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: proposed
owner: brain-owner
created: 2026-12-12T05:20:00+10:00
updated: 2026-12-12T05:20:00+10:00
rule_id: SMART-RULE-0038
previous_contract_version: unchanged
new_contract_version: unchanged
branch: proposal/session-untracked-record
target_files:
  - /shared/skills/repository-preflight/SKILL.md
  - /shared/skills/repository-preflight/scripts/hooks.py
  - /shared/skills/repository-preflight/scripts/session.py
  - /shared/skills/repository-preflight/tests/test_session.py
  - /shared/skills/repository-preflight/tests/test_startup_sync.py
---

# A session copy keeps its untracked record when a second session starts in it

Read `/CONTRACT.md` first.

## Summary

The pre-commit hook refuses to commit a file that was already untracked when the session began, so
that one session never sweeps up another's files. It learns which files those are from a record that
every session start rewrites. When a reviewer or a subagent starts as a second session in the same
session copy, its start rewrites the record and lists the files the copy's own session has just made;
that session's next commit of them is refused.

After this change:

- **In a session copy**, the record is written once, when `session.py start` makes the copy (or by
  the first session start in a copy that has none). A later session started in the copy keeps it.
  The copy's own session can commit the files it made, whoever else started in the copy.
- **In the shared checkout**, nothing changes: every new session takes a new record, and a file left
  there by an earlier session is still refused.
- **For the owner:** no more clearing stale lines from the record by hand.
- The guard is written into the preflight skill's *Failure behaviour* section, where the
  validator's refusals are stated, since it was not there before.

## Current problem

`hooks.py session_start` writes `brain-session-untracked.txt` in each repository's Git directory at
every start whose source is not `resume`. A session copy is a linked worktree, so it has a Git
directory of its own, and the record belongs to that copy alone. A reviewer or subagent started in
the copy is a new session to the host (`startup`), so its start rewrites the record and lists the
files the copy's session made minutes earlier. Twice (29 November and 12 December 2026) the guard
refused such files, and the owner agreed each time to clear the stale lines by hand.

A second gap has the same effect: a session that began in the shared checkout and then made its copy
with `session.py start` has no record in the copy at all, so the first session start inside the
copy, a reviewer's, writes one that lists the session's files.

Reproduced on 12 December 2026 in a session copy: a start, a new file, a second start with source
`startup`, then `hooks.py pre-commit` with the file staged refused it with exit 1.

## Current wording

The preflight skill's *Failure behaviour* section does not state the guard. The code
(`hooks.py session_start`):

```python
    if source != "resume":
        for repo in repositories(root):
            untracked = [l[3:] for l in git(repo, "status", "--porcelain", "--untracked-files=all").splitlines()
                         if l.startswith("??")]
            (git_dir(repo) / UNTRACKED).write_text("\n".join(untracked), encoding="utf-8")
```

## Proposed wording

A new bullet in `/shared/skills/repository-preflight/SKILL.md`, *Failure behaviour*, before the
bullet on templates:

> - **files another session left (`SMART-RULE-0038`):** the pre-commit hook refuses a commit that
>   stages a file listed in the repository's untracked record (`brain-session-untracked.txt` in its
>   Git directory), and names the files. A session's start writes the record with every file then
>   untracked: in the shared checkout at every new session, never at a resume; in a session copy
>   once, when `session.py start` makes the copy (or at the first session start in a copy that has
>   none). A later session started in a session copy – a reviewer or a subagent – keeps the record,
>   so the files the copy's own session made are never refused as another session's

`SMART-RULE-0038` in `/RULES.md` is unchanged.

## Design

The exact diff is the commit on `proposal/session-untracked-record` that follows this proposal. In
short:

- `hooks.py`: a new `linked_worktree(repo)` (the repository's Git directory differs from its common
  one) and `snapshot_untracked(repo, source)`, which writes the record unless the source is `resume`
  or the repository is a linked worktree that already has a record. `session_start` calls it for
  each repository. `shared_checkout_refusal` uses `linked_worktree` instead of its own copy of the
  same test; its behaviour is unchanged.
- `session.py start`: after making the worktrees, calls `hooks.snapshot_untracked` for each, so a
  new copy always has its record from its first moment. Reopening a copy keeps its record.
- Tests, written first and failing on today's code:
  - `test_startup_sync.py`, `test_a_second_session_in_a_session_copy_keeps_the_copys_snapshot`:
    a linked worktree, a start, a new file, a second `startup` start; the file must not be in the
    record. Fails today.
  - `test_session.py`, `test_start_takes_each_repositorys_untracked_snapshot_once`: each
    repository of a new copy has an empty record. Fails today.
  - `test_startup_sync.py`, `test_a_new_session_in_the_shared_checkout_takes_a_new_snapshot`: the
    guard's purpose is kept; a file left in the shared checkout before a new session is recorded.
    Passes before and after.

Considered and not chosen: keying the record to a session identifier (the host's `session_id` is
not passed to every start, and a subagent's differs from its parent's, so it would not tell them
apart); never letting the record grow (a shared-checkout session would then miss files another
session left after it).

## Reason

`SMART-RULE-0038` gives each session its own copy, so the only sessions that start inside a copy
are that session's own reviewers and subagents, whose files are the session's too. The record's
job is to protect another session's files; in a copy there are none to protect after its creation.

## Scope and behavioural consequences

- Session copies made by `session.py start`, and any other linked worktree of a brain repository.
- A worktree that already has a stale record from an older version keeps it: the record is not
  rewritten there any more. A copy started before this change and still open may hold such a
  record; it goes when the copy is finished and removed.
- The shared checkout and a host working there with `BRAIN_SHARED_CHECKOUT=1`: unchanged.

## Risks and conflicts

- **A file another session left inside someone's session copy** is no longer refused after the
  copy's record is written. Only that copy's own sessions work in it (`SMART-RULE-0038`), so no other
  session leaves files there.
- **A stale record in an open copy** (see Scope): cleared by hand once, as today, or by finishing
  the copy.
- **Conflicts:** none with an active rule.

## Migration

None. Copies made after the change get their record from `session.py start`.

## Rollback

Revert the implementation commit: the record is again rewritten at every non-resume start, and the
*Failure behaviour* bullet goes.

## Validation

- The two new tests fail on today's code and pass with the fix; the shared-checkout test passes
  on both.
- `test_hooks.py`, `test_robust_hooks.py`, `test_session.py`, `test_startup_sync.py` and
  `test_wrong_folder.py` pass with the fix.
- The repository preflight passes on the proposal branch, with the protected-file warning for
  `SKILL.md` that an open proposal brings.

## Acceptance

Awaiting the owner's acceptance.
