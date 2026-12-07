---
id: PROPOSAL-delete-merged-branches
title: A merged branch is deleted by whoever merged it
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
created: 2026-12-07T20:12:58+10:00
updated: 2026-12-07T20:17:39+10:00
owner: brain-owner
rule_id: SMART-RULE-0052
accepted_by: brain-owner
accepted_at: 2026-12-07T20:17:39+10:00
implemented_at: 2026-12-07T20:17:39+10:00
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /RULES.md
---

# A merged branch is deleted by whoever merged it

Read `/CONTRACT.md` first. Accepted by the owner on 7 December 2026 as `SMART-RULE-0052`.

## Plain-language summary

Today a branch is deleted only when the brain's own session that made it finishes, and only if it
belongs to this computer's Git user. A collaborator who merges with another tool, or a branch merged
by someone other than its author, leaves the branch on the remote for good, and the weekly cleanup
can only list it. With this rule, whoever merges a branch deletes it once the merge has been pushed,
and a project repository whose pushes go through a hook does the same in the hook, so it happens
whichever person or tool pushed.

## Proposed wording (new rule in `/RULES.md`, numbered at acceptance)

```markdown
## SMART-RULE-NNNN – A merged branch is deleted by whoever merged it

- When a branch has been merged and the push that carries the merge has landed on the remote, the
  agent or person who merged it deletes the branch, on the remote and locally, in the same unit of
  work. Never before that push has landed: until then the branch may be the only copy of the work.
- Long-lived branches are never deleted this way: `main`, a project's working branch and release
  branches as its rules or joining manifest name them, and any branch the project's rules list as
  kept.
- The author's branch is deleted too when someone else merged it. Its commits are on the branch it
  was merged into, so a new branch from there loses nothing.
- A project repository whose pushes run through a hook does the same in the hook: at each checked
  push to its working branch, it deletes the remote branches whose tips the remote working branch
  already contains, whoever made them, except the long-lived ones, and prints what it deleted. So
  the rule holds for every person and tool that pushes, not only the brain's own sessions.
- The weekly cleanup still lists merged branches that remain, as a check that the rule is working.
```

## Reason

The owner's weekly cleanup of 7 December 2026 found a project repository with dozens of merged
branches on its remote, nearly all of one collaborator who merges through another tool. The brain's
session finish removes only its own user's branches, so nothing ever removed these. The owner's
instruction the same day: every brain looks after its own cleanup as it goes; when a branch is merged
and pushed, the branch is deleted.

## Scope and consequences

- Every agent that merges a branch, in every repository of the brain.
- A project repository with a checked push hook gains a step in that hook; its first run removes the
  merged branches already there.
- Nothing changes for branches that are not yet merged.

## Risks and conflicts

- A branch someone still meant to build on disappears from the remote. Its commits are all on the
  working branch, so a new branch from there continues the work; a local copy is unaffected until
  its owner prunes.
- A long-lived branch missing from the kept list would be deleted once merged. Mitigation: the hook
  reads the kept list from the project's rules or joining manifest and never deletes the working
  branch or `main`; a deleted branch can be pushed again from any clone.
- No conflict found with `SMART-RULE-0009`, `SMART-RULE-0038` or `SMART-RULE-0048`.

## Migration

1. Add the rule to `/RULES.md` and its index; regenerate the core and rule packs.
2. The project repository with the checked push hook: add the deletion step to its hook, with a test,
   under that repository's own rules (its own change, reported separately).
3. Session finish already deletes its own merged remote branches; no change there.

## Rollback

Revert the `/RULES.md` commit and the hook commit. A deleted branch is restored by pushing it again
from any clone that still has it.

## Validation

Repository preflight on the mechanics; the hook's own tests in the project repository, including one
showing that the working branch, `main` and an unmerged branch survive.
