---
id: PROPOSAL-processor-load-before-starting-work
title: Processor load is checked, computer-wide, before any work starts
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
owner: brain-owner
created: 2026-12-15T07:23:34+10:00
updated: 2026-12-15T10:20:20+10:00
rule_id: SMART-RULE-0037
accepted_by: brain-owner
accepted_at: 2026-12-15T08:02:28+10:00
implemented_at: 2026-12-15T08:02:28+10:00
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /RULES.md
  - /rules/conducting.md
  - /shared/skills/delegate-work/scripts/machine_check.py
  - /shared/skills/delegate-work/scripts/waves.py
  - /shared/skills/delegate-work/scripts/test_shards_local.py
---

# Processor load is checked, computer-wide, before any work starts

Read `/CONTRACT.md` first.

## Current problem

`SMART-RULE-0037` sizes parallel work by free memory and by a count of processors (one session per
two logical processors). It never measures how busy the processors are. On a computer where several
threads each start workers, test runs and builds, the processors can sit near 100 % for long
stretches: each thread checks only at its own start and only its own work, so the count holds for
each thread and fails for the computer.

The one place that samples processor load, `test_shards_local.py`, reads Linux's `/proc/stat`; on
Windows it takes no sample.

The owner asked for the load to stay under 90 % apart from short bursts, and chose (15 December 2026)
to hold new work back rather than slow or pause work already running.

## Current wording

`SMART-RULE-0037`, second bullet (in `/RULES.md` and, generated, `/rules/conducting.md`):

> - **What the machine can carry:** measure free memory before any worker starts (the baseline), keep back 20 % of it for the owner's own work (at least 300 MB), and divide the rest by the measured memory one session actually costs, taken as the drop in free memory per running session including its child processes. Allow at most one session per two logical processors, and always at least one, with a warning when even one is tight. Before starting each further session, start it only when free memory stays above the kept-back margin plus one session's cost and the system memory load is below 90 %; otherwise wait for a running one to finish. Record the measured cost with the machine's hardware in `/memory/OWNER.md` and re-measure it after each batch. The delegation script does this when a run opens: it measures free memory and the logical processors, reads the session cost recorded for the computer in use, and refuses a run, or a packet past the number, that the machine cannot carry, naming the figures. A test run is a load of its own and is not covered by a session's recorded cost; the full-run lock of `SMART-RULE-0049` keeps full runs to one per machine.

## Proposed wording or exact diff

The second bullet gains a processor condition, and one bullet follows it:

```diff
-  Before starting each further session, start it only when free memory stays above the kept-back margin plus one session's cost and the system memory load is below 90 %; otherwise wait for a running one to finish.
+  Before starting each further session, start it only when free memory stays above the kept-back margin plus one session's cost, the system memory load is below 90 % and the processors' average load over the last minute is below 75 %; otherwise wait until all three hold.
```

```diff
+- **One check for the whole computer.** The memory and processor check covers every agent session,
+  worker, test run and build that a brain script starts, from any thread, so that the processors
+  stay below 90 % apart from bursts shorter than a minute. Work that would start while the check
+  fails waits and starts once it passes, naming the figures while it waits. Work already running is
+  neither slowed nor paused by the check.
```

## Reason

The owner waits mainly for workers to finish, so running work keeps its full speed: nothing is
lowered in priority or paused. What changes is when new work starts. A start threshold of 75 % over
the last minute leaves room for the work being started, so the sustained load stays under 90 %; a
burst under a minute does not hold anything back.

## Scope and behavioural consequences

- Every thread on the computer: before a worker, a test run or a build that a brain script starts,
  the script reads one shared processor reading for the computer and waits while it is 75 % or more.
- Batches may take longer to start on a busy computer; each waits with the figures shown, as the
  memory check already does.
- Build plan, for a development card: one processor sampler for the computer (Windows
  `GetSystemTimes`, POSIX `/proc/stat`), started on demand by the first script that needs it, writing
  a one-minute average to a file under `/temp/machine/`, and stopping when no work has asked for a
  few minutes; `machine_check`, `waves` and `test_shards_local` read that file. A reading older than
  ten seconds, or none, is taken afresh by a five-second sample. Commands an agent types by hand are
  not covered.

## Risks and conflicts

- `SMART-RULE-0049` (fast checks, the full-run lock): agrees. The lock still keeps full runs to one
  per computer; the processor check adds a start condition, not a second lock.
- `SMART-RULE-0024` (delegation) and the integration budget: unchanged; the machine side is the lower
  of memory and processors, as now.
- `MEMORY-RULE-0013` (where work runs): unchanged by this proposal. Its own proposal,
  `PROPOSAL-cloud-for-work-that-will-run-there`, lets work wait for the cloud instead of the computer
  when the check says wait.
- Risk: a background program of the owner's (a game, a video export) holds the load over 75 % and
  work waits for it. That is the intended effect; the waiting line names the load so the owner sees
  why.

## Migration

None. The rule changes in `/RULES.md`; `/rules/conducting.md` is regenerated by `core.py build`.

## Rollback

Restore the second bullet's sentence and remove the new bullet; regenerate the packs; revert the
script changes.

## Validation

The repository preflight; the delegate-work tests, with new tests for the sampler file (fresh,
stale, missing), the 75 % start threshold and the waiting line; one real run of two workers on a
busy computer, recording the load seen at each start.

## Acceptance

Accepted on 15 December 2026: "Accept both", in answer to "Do you accept both, PROPOSAL-processor-load-before-starting-work and PROPOSAL-cloud-for-work-that-will-run-there, as worded above?", which followed the full before-and-after wording.

## Implementation record

The rule wording was applied to `/RULES.md` on 15 December 2026, word for word, and the packs regenerated. The scripts that carry the check out (the computer-wide processor sampler read by `machine_check`, `waves` and `test_shards_local`) were built on 15 December 2026 from a development card (four slices; four paper checks, the first three failing with 4, 4 and 1 findings) and committed as `3ae98d0` and `1775475`: `processor_load.py` keeps one one-minute reading per computer in a per-user temp folder, not `/temp/machine/` as the proposal first said, so that every session copy shares one sampler. A real run on a computer held at 100 % waited 130 s and started once the one-minute average fell below 75 %.
