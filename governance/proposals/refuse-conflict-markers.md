---
id: PROPOSAL-refuse-conflict-markers
title: The validator refuses unresolved Git conflict markers
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
created: 2026-12-31T15:52:36+10:00
updated: 2026-12-31T16:33:44+10:00
accepted_by: brain-owner
accepted_at: 2026-12-31T16:33:44+10:00
implemented_at: 2026-12-31T16:33:44+10:00
owner: brain-owner
rule_id: SMART-RULE-0009
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /shared/skills/repository-preflight/SKILL.md
---

# The validator refuses unresolved Git conflict markers

Read `/CONTRACT.md` first.

## Summary

- **For agents:** a commit or a finish fails while a file still holds the markers of an unresolved
  merge. The error names the file and the line.
- **For the owner:** nothing to do.

`SMART-RULE-0009` already forbids committing conflict markers; nothing checked it.

## What changes

One bullet is added to the *Failure behaviour* section of `/shared/skills/repository-preflight/SKILL.md`,
after the bullet on control characters:

```text
- **conflict markers (`SMART-RULE-0009`):** fail when a text file Git tracks or would track in the
  mechanics, the skill library or the memory has a line that begins with an unresolved Git conflict
  marker (seven `<` or seven `>`, then a space); the error names the file, the first such line and how
  many there are. A line of equals signs alone is not one, since it underlines a Markdown heading.
  Raw evidence is not checked
```

The code is `scripts/conflict_markers.py`, called once from `preflight.run()`, with
`tests/test_conflict_markers.py`.

## Reason

`git add` marks a conflicted file as resolved whatever it still holds. A merge committed that way
passed the pre-commit hook and `session.py finish`, and reached `main` with its markers.

## Scope and consequences

The three brain repositories. A project repository's own files are not searched. A document that
shows a marker at the start of a line has to indent or quote it. No contract change.

## Risks and rollback

A search of the three repositories is added to each run. Rollback: revert the commit.

## Validation

Tests: markers in each repository and in any text file; a real conflicted merge marked resolved with
`git add`; lines that only look like markers; raw evidence and scratch left alone. The full validator
suite and the validator on the three repositories.
