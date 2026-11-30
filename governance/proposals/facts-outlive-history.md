---
id: PROPOSAL-facts-outlive-history
title: Facts outlive the history they were written in
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
owner: brain-owner
created: 2026-11-30T16:35:39+10:00
updated: 2026-11-30T18:38:04+10:00
rule_id: null
accepted_by: brain-owner
accepted_at: 2026-11-30T17:14:38+10:00
implemented_at: 2026-11-30T18:38:04+10:00
previous_contract_version: 3.9.0
new_contract_version: 3.9.0
target_files:
  - /RULES-CORE.md
  - /RULES.md
  - /rules/node-files.md
---

# Facts outlive the history they were written in

Read `/CONTRACT.md` first. This proposal amends `SMART-RULE-0003` and `SMART-RULE-0019`; both keep
their identifiers (CONTRACT §13.2). The contract is not changed. It repairs a loss that
`PROPOSAL-short-state` and `PROPOSAL-knowledge-by-subject` caused together and that neither named
as a risk.

## Plain-language summary

1. **Facts are filed before history is archived.** Before a handover entry moves out of a state
   file, the agent files what in it is still true – access, scripts, quirks, decisions, negative
   findings, where things live – in the knowledge that owns it, and marks the entry with where the
   facts went. The command that moves entries refuses one without that mark.
2. **Search before saying no.** Before an agent tells the owner that something cannot be done or
   is not known, asks the owner for a fact, or hands the owner a step to do by hand, it searches
   the brain with one command that covers the memory, the skill library and every node's
   knowledge, state, history and handover files. It says so when the search found nothing.
3. **The search is one command.** `recall.py` is written for this: it does not depend on a search
   tool's ignore rules, and it reads the history and handover files that no bootstrap names.
4. **Recall is tested before the next change to what a session reads.** A small set of questions
   with known answers is run on a fresh session, so a proposal that shortens reading shows its
   cost in recall before it is accepted.

## Current problem

Since 24 November 2026 a state file holds one short entry per live thread and a node may keep its
knowledge by subject. Both were measured for reading load. Neither was measured for recall, and
together they removed facts from every session's reach:

- **Standing facts lived in handover entries.** An entry written at a checkpoint held the position
  and, beside it, what the thread had learnt: which outside system the brain can reach and how,
  which script does a recurring job, what the owner had decided. `SMART-RULE-0019` already asks
  for such facts to go to `KNOWLEDGE.md` at a checkpoint; in practice many stayed in the entry.
  When the entries moved to `STATE-HISTORY.md`, the facts moved with them.
- **Nothing reads the history.** The rule says no bootstrap names the history or the handover
  files. Measured on 30 November 2026 in the owner's brain: of 43 sessions started since the
  change, none opened a history file or a handover file, and 9 % opened a knowledge subject file.
- **Search did not reach them either.** The memory and the skill library are separate
  repositories inside the mechanics' working tree and are listed in its ignore file, so search
  tools that honour it skipped both. That was corrected on 30 November 2026 with an `.ignore`
  file, but nothing tells a session to search before it answers.
- **The owner pays.** In the week after the change the owner had to tell a session twice that it
  holds API access to a hosting platform. Before the change that node's state file named the
  platform 21 times; after it, not once, and all 21 mentions were in the history file. The access
  skill and its credential entry existed throughout.

## Current wording and exact diff

### 1. `/RULES.md` – `SMART-RULE-0003`, new third bullet

Current:

> (nothing: this is new text)

Proposed:

> - **Reading less is never knowing less.** Before telling the owner that something cannot be done, that the agent has no access, or that a fact is not known, and before asking the owner for a fact or handing the owner a step to do by hand, the agent searches the brain for it: `python shared/skills/repository-preflight/scripts/recall.py <terms>` searches the memory, the skill library and every node's knowledge, state, history and handover files, in the brain and in the project repositories, in one command. When the search finds the answer, the agent uses it and does not ask; when it finds nothing, the reply says so in a line.

Why: `SMART-RULE-0003` is the rule that tells a session to read little, so the duty that balances
it belongs beside it, in the core every writing session reads. The trigger is the moment of
harm: an answer of "no", "unknown" or "please do it yourself" that the brain could have
prevented.

### 2. `/RULES.md` – `SMART-RULE-0019`, the bullet "A state file holds the position, not its history" (only the changed part is shown)

Current:

> what is replaced or removed moves, unchanged, to `STATE-HISTORY.md` beside the state file (`state.py history`). Detail that only

Proposed:

> what is replaced or removed moves, unchanged, to `STATE-HISTORY.md` beside the state file (`state.py history`). Before an entry moves, the agent files what in it stays true: access to an outside system and how it is used, a script or command that does a recurring job, a quirk established by experiment, a decision of the owner, a negative finding, and where a thing lives. Each goes to its canonical home (CONTRACT §5 and §6) – the owning node's knowledge, the access skill's notes (`SMART-RULE-0013`), or a proposal when it is a preference of the owner – and the entry gets a last line `Facts filed: <paths>`, or `Facts filed: none`. `state.py history` refuses to move an entry without that line. Detail that only

Why: The checkpoint bullet of the same rule already says durable facts go to `KNOWLEDGE.md`. This
sentence puts a check at the last moment a fact can still be seen: the move to a file nobody
reads.

## Measured

- `/RULES-CORE.md`: 25,315 characters today; about 25,950 with bullet 1, under the 28,000 a host
  shows whole.
- `/rules/node-files.md`: 17,212 characters today; about 17,800 with change 2.

## Alternative considered: bring the long files back

Restoring the long state and knowledge files would not restore what was lost. Measured on the 159
sessions started in the 30 days before the change: the sessions that opened the three largest
files took in a median of 21 % to 28 % of each, and none took in 80 % or more, because a host
cuts a long read. What a session knew was the top of each file, by position, not the facts that
mattered. Restoring them would return that top quarter at about 15,000 tokens a read, the files
would grow again, and the facts below the cut would stay unseen as before.

## Reason

A brain exists so that the owner does not repeat himself (CONTRACT §2: preserve durable
knowledge). Reading less is worth having only when what is no longer read can still be found.

## Scope and behavioural consequences

- Every agent in every host, at two moments: before a "no", an "unknown", a question for a fact
  or a manual step for the owner; and before moving a handover entry to the history.
- A checkpoint that replaces an entry takes a little longer, because its facts are filed first.
- A reply that says something cannot be done names the search that found nothing.

## Risks and conflicts

- **A search on every refusal costs tokens.** `recall.py` prints matching lines with their file
  and heading, shortest first, capped; `SMART-RULE-0047` shortens the rest. One search costs less
  than one reminder from the owner.
- **`Facts filed: none` becomes a habit.** The line is cheap to write. The recall test below is
  what shows it: a fact that was filed nowhere fails its question.
- **An entry moved by hand skips the check.** `state.py history` is the only command the rule
  names; an agent that edits the file by hand breaks the rule visibly, in the diff.
- **No conflict** with `SMART-RULE-0005`: that rule orders an internal lookup before an external
  one; this one says when a lookup is owed at all.

## Migration

After acceptance, as ordinary changes (CONTRACT §13.1) in the same piece of work:

1. `recall.py` with tests, in `/shared/skills/repository-preflight/scripts/`: terms in, matching
   lines out with file and nearest heading; reads the mechanics, `/library/`, `/memory/` and the
   `brain/` folder of each project repository the memory points to; includes `STATE-HISTORY.md`
   and `HANDOVER-*.md`; ignores no folder because a search tool would.
2. `state.py history` refuses an entry without a `Facts filed:` line, with tests; entries already
   in a history file are not touched.
3. The recall questions: a file of questions with known answers in the owner's memory, run by
   the evaluation harness on a fresh session, and named in the planned validation of any later
   proposal that changes what a session reads.
4. The core files and the rule packs are regenerated (`core.py build`).

The one-off recovery of standing facts from the existing history and handover files is done
separately and needs no acceptance: it files facts in knowledge and changes no rule.

## Rollback

Remove the bullet from `SMART-RULE-0003` and the three sentences from `SMART-RULE-0019`, restore
`state.py history`, and regenerate the core. `recall.py` and facts already filed stay valid.

## Validation

The wording applied by script and compared with this file; `core.py check`; the tests of
`recall.py` and `state.py`; the full preflight. Then the recall questions on a fresh session,
before and after: the share answered without asking the owner is the measure.

## Acceptance

Accepted by the owner on 30 November 2026, answering the direct question that named this proposal, after the plain-language summary and the exact wording of both amendments had been shown in the same reply. The owner's record of it is kept in the owner's memory.

## Implementation record

Applied by script on 30 November 2026 from the wording in this file: the third bullet of `SMART-RULE-0003` and the three sentences in `SMART-RULE-0019`. The core files and the rule packs were regenerated, `recall.py` and the facts-filed check of `state.py history` were built with their tests in the same piece of work, and the full preflight passed. The contract stays 3.9.0.
