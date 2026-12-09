---
id: PROPOSAL-test-runs-worker-mode-and-shared-full-run
title: Workers' test command can never start the full suite; one full run per machine, its result shared with every caller
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
accepted_by: brain-owner
accepted_at: 2026-12-09T18:47:22+10:00
implemented_at: 2026-12-09T18:50:05+10:00
owner: brain-owner
rule_id: SMART-RULE-0049
amends:
  - SMART-RULE-0049
  - SMART-RULE-0037
created: 2026-12-09T18:22:56+10:00
updated: 2026-12-09T18:50:05+10:00
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /RULES.md
  - /rules/conducting.md
  - /rules/software-checks.md
  - /shared/skills/delegate-work/SKILL.md
  - /shared/skills/delegate-work/scripts/delegation.py
  - /shared/skills/delegate-work/scripts/full_run.py
---

# Workers' test command can never start the full suite; one full run per machine, its result shared

Read `/CONTRACT.md` first. This proposal amends `SMART-RULE-0049` (who runs which tests) and
`SMART-RULE-0037` (sizing parallel work), keeping both identifiers. It changes no contract wording.

## Plain-language summary

- **A worker can no longer start the full test suite, even by following the tool.** The project's
  affected-tests command gets a worker mode. Where it would fall back to the full suite (a
  migration, a new file, a base it cannot compare), it runs the tests it could map, says why the
  full suite is needed, and stops with its own exit code. The conductor then runs the full suite
  once on the merged batch.
- **Uncommitted work is compared properly.** A base equal to the branch's own latest commit
  compares the uncommitted changes instead of falling back to the full suite.
- **One full run per machine, and its result goes to everyone who asked.** The full suite runs
  through a machine-wide lock. A caller that asks while a run is going waits for it and receives
  its result (with the commit it covered) instead of starting a second run, and judges from it
  how the result affects its own change.
- **Nobody types the test command into a packet.** The delegation script writes the worker's
  exact command, worker mode and comparison base included, into every packet that changes code.
- **The machine check before parallel work is done by the script.** Opening a run with several
  workers measures free memory against the recorded cost of a session and refuses more workers
  than the machine can carry, instead of relying on the conductor to remember.

## Reason

On 9 December 2026 six workers each started the full suite at once (about 80 test processes) and
the computer's free memory fell to 0.1 GB. The rule already said that a worker never runs the
full suite and that the conductor never starts two full runs at once. Three things let it break:
the affected-tests command falls back to the full suite when it cannot map a change, so a worker
following the rule still ran everything; the conductor's packets gave a comparison base equal to
the branch's own latest commit, which the command answers with a full run; and nothing on the
machine stopped a second full run. The owner asked for the rule to be hardened so that it holds
by construction, and for a finished full run's result to reach every caller that was waiting.

## Current and proposed wording

### SMART-RULE-0049, bullet "Who runs which tests, and when"

Current:

> - A worker, or any agent making a change, runs only the project's affected-tests command (next
>   bullet but one), at every check level. It never runs the full suite.
> - The conductor runs the full suite once on the merged batch before each push, on a quiet
>   machine with no other test run in progress, and never starts two full runs at once. When the
>   project's CI runs the full suite on the push itself, the conductor reads CI's result instead.
>   A change the owner layer counts as a whole build is committed only after a full run that
>   includes it has passed.

Proposed:

> - A worker, or any agent making a change, runs only the project's affected-tests command (next
>   bullet but one) in its worker mode, at every check level. In worker mode the command never
>   runs the full suite: where it would fall back to it, it runs the tests it could map, names why
>   the full suite is needed, and exits with its own exit code, and the worker reports that to its
>   conductor. The worker's exact command, worker mode and comparison base included, is written
>   into its packet by the delegation script, never typed by the conductor.
> - The conductor runs the full suite once on the merged batch before each push, on a quiet
>   machine with no other test run in progress. Every full run goes through the machine's
>   full-run lock (`/shared/skills/delegate-work/scripts/full_run.py`): one full run per machine
>   at a time. A full run asked for while one is in progress waits for it and receives its result
>   instead of starting another; the result names the commit and tree it covered, so each caller
>   judges whether its change was covered and how the result affects it, and asks for a new run
>   only when its change was not covered. When the project's CI runs the full suite on the push
>   itself, the conductor reads CI's result instead. A change the owner layer counts as a whole
>   build is committed only after a full run that includes it has passed.

The two bullets after these ("A failure in the full run is read before anything is rerun" and
"Before a release to production") are unchanged.

### SMART-RULE-0049, bullet "One command for the tests a change can reach"

Added after its second sentence:

> It compares the whole working tree, committed and uncommitted, with the comparison base; a base
> equal to the branch's latest commit compares the uncommitted changes and is never by itself a
> reason for the full suite. It has a worker mode, as the bullet above says.

### SMART-RULE-0037, bullet "What the machine can carry"

Added at the end:

> The delegation script does this when a run opens: it measures free memory and the logical
> processors, reads the session cost recorded for the computer in use, and refuses a run, or a
> packet past the number, that the machine cannot carry, naming the figures. A test run is a
> load of its own and is not covered by a session's recorded cost; the full-run lock of
> `SMART-RULE-0049` keeps full runs to one per machine.

## Scope and consequences

- Every code project's affected-tests command gains a worker mode and the base rule; the owner's
  first project adopts it with this proposal. A project whose command
  has no worker mode yet records that as remaining work in its state (as `SMART-RULE-0049`'s first
  bullet already asks).
- The conductor's full runs go through `full_run.py`. A worker that receives "full suite needed"
  reports it; it may read the latest full result for the same tree through `full_run.py --latest`
  but never starts one.
- `delegation.py new-packet` gains `--test-command`, written into the packet's checklist; a code
  packet without it is refused. `new-run` measures the machine and refuses past capacity.

## Risks and conflicts

- A worker in worker mode now finishes with some tests unrun; the conductor's full run covers
  them before the push, as today. The risk is a later discovery of a failure, not a missed one.
- A waiting caller receives a result for a tree that may not contain its change; the result names
  its tree so the caller can tell. Callers must not treat a run of another tree as a pass.
- A stale lock after a crash: the lock records the process id and start time, and a lock whose
  process is gone is taken over with a warning.

## Migration

None for data. Conductors pass `--test-command` from now on; existing open packets are unaffected.

## Rollback

Revert the rule wording to the current text above and remove `full_run.py`, the worker mode and
the two `delegation.py` checks in one commit each; nothing else depends on them.

## Planned validation

- `full_run.py`: tests for one run at a time, a second caller receiving the first run's result,
  the tree named in the result, a stale lock taken over, and a failing run's result shared too.
- The first project's affected-tests command with `--worker`: tests that a fallback reason never runs the full
  suite and exits with its code; a base equal to HEAD with uncommitted changes maps those changes.
- `delegation.py`: a code packet without `--test-command` is refused; `new-run` refuses past the
  machine's capacity with the figures, on a measured fixture.
- The repository preflight passes; `core.py build` regenerates the rule packs.
