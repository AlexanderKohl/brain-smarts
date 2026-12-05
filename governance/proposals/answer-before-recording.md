---
id: PROPOSAL-answer-before-recording
title: The answer comes first; the records follow
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
owner: brain-owner
created: 2026-12-06T08:20:00+10:00
updated: 2026-12-06T08:32:53+10:00
rule_id: SMART-RULE-0009
accepted_by: brain-owner
accepted_at: 2026-12-06T08:32:00+10:00
implemented_at: 2026-12-06T08:32:53+10:00
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /RULES.md
---

# The answer comes first; the records follow

Read `/CONTRACT.md` first. This proposal adds one bullet to `SMART-RULE-0009` (Logical checkpoint
commits) in `/RULES.md`, directly after its bullet "In a brain repository the reply does not wait
for the push". It is an additive amendment and keeps the rule's identifier (CONTRACT §13.2).

## Summary in plain language

- **For the owner:** when the answer is already known, it arrives first, in seconds. The work that
  records it – a session copy, a task or note, the boards, the checks and commit, the merge and push
  – runs after it in the same turn,
  and the turn ends with one line saying where it was recorded and the Git status. Nothing that is
  recorded or committed today is dropped; only the order changes.
- **For agents:** write the answer as the turn's first message, then do the recording work, then close
  with the recording line and the Git line. When the answer depends on the work – a test result, a
  link to a file just made, a message sent – the work comes first, as today.

## Current problem

On 6 December 2026 the owner timed a one-line acknowledgement: 45 seconds from his message to the
reply. About 11 seconds were the agent's own thinking and writing; about 30 were recording work before
it – 15 seconds to start a session copy, 15 to add a task note, rebuild the boards, pass the commit
check and start the background merge. The answer was known in the first few seconds. The owner:
"Is there any way to give me a reply first and then do the background tasks for finishing the job
off? Why do I have to wait for these admin tasks to finish?"

`SMART-RULE-0009` already lets the reply go before the push. Nothing lets it go before the commit,
and `SMART-RULE-0014`'s "do not send the final response until every … change is committed" is read
as "the answer waits for the recording work", because agents put the answer in the final message.

## Current wording

`SMART-RULE-0009`, seventh bullet (unchanged):

> - **In a brain repository the reply does not wait for the push.** Once a unit of work in the
>   mechanics, the skill library or the memory is committed, the agent runs `session.py finish
>   <name> --background` and gives its final response; the merge, the checks and the pushes run on
>   in a process of their own. […]

No bullet speaks of the order of the answer and the recording.

## Proposed wording

One bullet added to `SMART-RULE-0009`, directly after the seventh:

- **The answer comes first; the records follow.** When the agent already knows its answer to the
  owner, it sends that answer as the turn's first message. Only then does it do the work that
  records it in the brain: starting a session copy; writing or updating a task, a note, a log,
  state or knowledge entry, or a rule file; rebuilding the task boards; running the checks and
  committing; and starting the merge and push in the background (`session.py finish
  --background`). The turn ends with one closing line naming what was recorded and where, then the
  Git line of `SMART-RULE-0014`; a step that failed is named there and repaired at once. The first
  message never says the records are written. An answer that reports the outcome of work – a
  result, a check, a link to a file just made, a message sent – comes after that work, as before.
  Only the order changes: what is recorded and committed is the same.

Revised on 6 December 2026 at the owner's request: "calling it bookkeeping is confusing, be clearer
what the actions are that will happen later". The bullet now names each action.

## Reason

The owner's measured wait was two-thirds recording work that the answer did not depend on. A turn's
text reaches the owner as soon as it is written, so an answer written first is read in seconds,
and the owner can move on or type the next message while the recording work finishes. The
alternatives – a single background command for the whole recording, or skipping the session copy
for small notes – save the same seconds at the cost of new tooling or a change to
`SMART-RULE-0038`; this change needs neither.

## Scope and behavioural consequences

- Every agent replying to the owner in a turn that writes to a repository, in every host.
- The owner sees the answer early and a short closing line later; the turn's spinner still runs
  until the recording work ends.
- No change to what is recorded, checked, committed or pushed.

## Risks and conflicts

Rules that decide the same thing, found by searching `/CONTRACT.md`, `/RULES.md` and
`/memory/RULES.md` for "final response", "final reply", "before the reply" and "the reply":

- `SMART-RULE-0014` (Git exit check): the Git check and the Git line belong to the final response.
  Agrees: the closing line is that final response, and the commit still precedes it.
- `SMART-RULE-0009`, seventh bullet (reply does not wait for the push): agrees; this bullet takes
  the same step one stage earlier.
- `SMART-RULE-0010` (communication efficiency): "Do not narrate process before acting … put status
  only in the final reply". Agrees: the first message is the answer, not narration, and the status
  goes in the closing line.
- `SMART-RULE-0031` (show the text of every rule): a reply that applies a rule quotes its text.
  Applying a rule is work whose outcome the reply reports, so that reply comes after the work.
- `MEMORY-RULE-0018` (documents go to Google Drive, the reply gives the link): the link is the
  outcome of the work, so that reply comes after it, under the exception in the bullet.
- CONTRACT §14 step 13 (report work, tasks, commit hashes and push status): reported in the
  closing line.

Risk: a recording step can fail after the owner has read the answer. The closing line names the
failure and the agent repairs it in the same turn, so it is not lost; the per-prompt hook already
reports a failed background finish at the next prompt.

## Migration

None. Agents follow the bullet from their next turn.

## Rollback

Remove the bullet from `/RULES.md` and rebuild the core files.

## Validation

`core.py build` and the repository preflight. In use: the next few acknowledgements that write a
record show the answer as the first message within about ten seconds, and a closing line with the
Git status.

## Acceptance

The owner accepted the revised bullet on 6 December 2026: "accept the revised version", answering
"Do you accept `PROPOSAL-answer-before-recording` with the reworded bullet?", which quoted it.

## Implementation record

Applied on 6 December 2026: the bullet added to `SMART-RULE-0009` in `/RULES.md` after its seventh
bullet, as quoted under *Proposed wording*; core files and packs rebuilt; the preflight passes.
