---
id: PROPOSAL-refuse-utc-time-under-a-local-offset
title: The preflight refuses a new timestamp that is UTC time under a local offset
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: draft
owner: brain-owner
created: 2026-12-31T14:19:34+10:00
updated: 2026-12-31T14:19:34+10:00
rule_id: null
accepted_by: null
accepted_at: null
implemented_at: null
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /shared/skills/repository-preflight/SKILL.md
---

# The preflight refuses a new timestamp that is UTC time under a local offset

Read `/CONTRACT.md` first.

## Plain-language summary

Agents sometimes write the time in UTC and label it with the owner's own offset, so a record looks
hours older than it is. Today the check catches only times in the future. With this change a commit
that adds such a time is refused, and the message gives the right time. Nothing changes for the owner.

## Current problem

On Windows, the shell some agents use ignores a named time zone and prints UTC. An agent then adds
the owner's offset by hand. East of Greenwich the result lies in the past, so the check for times
ahead of the clock lets it through. West of Greenwich it lies in the future and is refused already.

Measured on 2026-12-31 in one owner's brain (offset +10:00), in the non-merge commits since 15 November:
94 new stamps in 43 commits were exactly this far behind their commit, within minutes. The recorded advice on
how to read the clock did not end it.

## Current wording

`/shared/skills/repository-preflight/SKILL.md`, *Failure behaviour*: the bullet **timestamps ahead of
the clock (CONTRACT §8.2)**, which stays as it is. No bullet covers a time in the past.

## Proposed wording or exact diff

One bullet added directly after it:

```markdown
- **UTC time under a local offset (CONTRACT §8.2):** fail when a `created` or `updated` value, or a log-entry heading in a `LOG.md`, that is new or changed against the last commit carries an offset ahead of UTC and lies behind the clock by that offset, from 5 minutes less to 30 minutes more: it is the UTC clock labelled with a local offset. The error gives the time it should be. Stamps already committed, templates and raw evidence are not checked
```

## Reason

The owner was first offered a wider check: refuse every changed `updated` time that is hours behind the
clock. The same measurement found 55 other new stamps more than three hours behind, not one mistake
with one cause: work committed late, or records brought in with their own dates. The narrow check meets
the mistake that recurs and leaves those alone.

## Scope and behavioural consequences

- **Agents:** a commit with such a stamp fails and names the file, the field and the right time.
- **The owner:** nothing to do.
- **Code:** `scripts/preflight.py` and `tests/test_timestamps.py` follow after acceptance.

## Risks and conflicts

- A true stamp is refused when the work was finished exactly that many hours before the commit. The
  agent stamps it again; the harm is one repeated commit.
- An agent that commits more than 30 minutes after writing the wrong stamp is not caught.
- Other rules on the subject: CONTRACT §8.2 says a stamp is read from the clock; this enforces it and
  changes no word of it. The worker brief digests §8.2 and stays true.

## Migration

None. Stamps already committed stay as they are.

## Rollback

Revert the commit that applies it.

## Validation

Tests for a UTC stamp under an eastern offset (refused), the same stamp already committed (passes), a
stamp one hour old (passes), a `Z` stamp (passes) and a log heading (refused). Then the repository
preflight, and the measurement above repeated over the same commits.

## Acceptance

Not yet requested. The question: "Do you accept `PROPOSAL-refuse-utc-time-under-a-local-offset`?"

## Implementation record

None.
