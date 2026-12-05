---
id: PROPOSAL-check-level-in-the-packet
title: The check level travels in the packet; affected tests per change, the full suite once per batch
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
owner: brain-owner
created: 2026-12-06T07:29:09+10:00
updated: 2026-12-06T08:05:42+10:00
rule_id: SMART-RULE-0048
accepted_by: brain-owner
accepted_at: 2026-12-06T07:40:00+10:00
implemented_at: 2026-12-06T08:05:42+10:00
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /RULES.md
  - /memory/RULES.md
  - /shared/skills/delegate-work/SKILL.md
  - /shared/skills/delegate-work/scripts/delegation.py
  - /shared/skills/delegate-work/scripts/results.py
  - /shared/skills/delegate-work/templates/packet.template.md
  - /shared/skills/delegate-work/templates/worker-brief.template.md
---

# The check level travels in the packet; affected tests per change, the full suite once per batch

Read `/CONTRACT.md` first. This proposal amends three numbered rules in place and keeps their
identifiers (CONTRACT §13.2): `SMART-RULE-0024` and `SMART-RULE-0048` in `/RULES.md`, the new
bullet of `SMART-RULE-0049` in `/RULES.md`, and `MEMORY-RULE-0015` in `/memory/RULES.md`. It also
changes the delegate-work skill so that the rules are carried out by the tooling, not remembered.
It is stored here, in the highest layer it touches, and lists every target in `target_files`.

## Summary in plain language

- **For the owner:** the rule that matches checking to the size of a change starts to work in
  practice. Workers run only the tests their change can reach; the full suite runs once per
  batch of merged work, not once per worker and again per push. A batch that fails is narrowed
  down to the branch that broke it. Nothing is tested less before a release.
- **For agents:** every packet that changes code names its check level (small, ordinary or whole
  build), set by the conductor. The worker runs that level's checks and no more, using the
  project's affected-tests command. A worker that finds its change is bigger than its level stops
  and says so. The conductor runs the full suite on the merged batch before a push, unless CI runs
  it on that push, and runs it and one review before every release to production.

## Current problem

The owner's time analysis of one week (30 November to 6 December 2026) measured every test run in
every session and worker transcript:

- 636 full-suite runs and 1,527 targeted runs. Full-suite runs went *up* after the owner adopted
  checking matched to the size of the change on 1 December, from about 35 a day before to 171 and
  231 a day by the end of the week.
- About two thirds of the full runs were made by workers in one project, each round reporting the
  whole backend suite, rather than leaving it to a release check.
- Testing was the largest single kind of AI work that week: about 45 of 108 measured work hours,
  41 %.

Three gaps explain it:

1. **The level never reaches the worker.** `MEMORY-RULE-0015` says the agent chooses a level, but
   a packet has no field for it and the worker brief does not mention it. A worker that is not told
   does the safe-looking thing and runs everything.
2. **`SMART-RULE-0048` asks for the full suite before every push.** Its pre-merge checklist bullet
   names "the full unit suite" on every push, and with the rolling push of `SMART-RULE-0049` a busy
   conductor pushes many times a day. The "pre-merge checklist" that every code packet is to carry
   is not written down anywhere, so each conductor makes up its own.
3. **No project has a command for "the tests this change can reach".** Without one, a worker that
   wants to test less must guess which files to run, and guessing wrong is worse than running
   everything, so it runs everything.

## How larger teams handle it

The method below is standard in software teams that run many changes a day:

- **Test-impact analysis** ("affected" tests): build tools such as Bazel, Nx and Gradle work out
  from the changed files and the dependency graph which tests can be affected, and run only those
  on each change. When they cannot tell, they run everything.
- **A merge queue** (GitHub's merge queue, Bors, Uber's SubmitQueue): approved changes are batched,
  the full suite runs once on the batch, and only a failed batch is split to find the change that
  broke it.
- **Review and checks sized to risk**: small changes get a fast path; changes to security,
  permissions and data get the expensive one.

The brain already has the third (`MEMORY-RULE-0015`) and half of the second (the rolling push).
This proposal adds the first and the missing half of the second, and makes the packet carry the
level so the third is applied.

## Current wording

`SMART-RULE-0024` – no bullet about checks.

`SMART-RULE-0048`, fourth bullet:

> - Every packet that changes code carries the pre-merge checklist. The conductor runs it again on
>   the merged tree before every push: the full unit suite, the code map check, the build, the
>   version and release-note checks, unique migration names, and a safe fallback when a read fails.
>   A push goes only after the checks pass, and CI results are read after each push, before the next
>   merge.

`SMART-RULE-0049` – no bullet about affected tests.

`MEMORY-RULE-0015`, first bullet:

> - A change is checked at one of three levels, chosen by the agent before it starts checking and
>   named in its report:

## Proposed wording

### `SMART-RULE-0024` – one bullet added at the end

- **The check level travels in the packet.** A packet that changes code names its check level –
  `small`, `ordinary` or `whole-build`, as the owner layer defines them, or `whole-build` where it
  defines none – chosen by the conductor when it writes the packet (`delegation.py new-packet
  --check-level`); a packet that changes no code says `none`. The worker runs the checks of that
  level and no more: for `small` and `ordinary`, the project's affected-tests command
  (`SMART-RULE-0049`); for `whole-build`, the full suite. A worker whose change turns out bigger
  than its level – more lines than the level allows, or a new path for a secret, a permission or
  an outside write – does not raise the level itself: it finishes the change, runs the checks of
  its own level, and reports `level_raise` with the reason. The conductor decides.

### `SMART-RULE-0048` – fourth bullet replaced

- Every packet that changes code carries the pre-merge checklist: the project's affected-tests
  command, the code map check, the build, the version and release-note checks, unique migration
  names, and a safe fallback when a read fails. The worker runs it at its packet's check level
  (`SMART-RULE-0024`). The conductor runs it again on the merged tree before each push, with the
  affected tests of every change merged since the last full pass, and runs the full unit suite on
  the merged batch once before that push, unless the project's CI runs the full suite on the push
  itself (then the conductor reads CI's result instead, `SMART-RULE-0049`). When the batch's full
  suite fails, the conductor reruns each merged branch's affected tests to find the branch that
  broke it, takes that branch out of the batch and pushes the rest. A push goes only after the
  checks pass, and CI results are read after each push, before the next merge.

### `SMART-RULE-0049` – one bullet added after the rerun bullet

- **One command for the tests a change can reach.** Every code project has one command that runs
  the tests a change can affect: it reads the changed files against the comparison base, maps
  them to tests through the project's import graph or a naming convention the project writes
  down, and prints which tests it chose and why. When the mapping cannot tell – a configuration,
  lockfile, migration, shared test helper or build file changed, or a file maps to no test – it
  runs the full suite and says so. A check fails when a source file maps to no test and is not
  listed as deliberately untested. Workers and conductors use this command for every check below
  the full suite, never a list of test files picked by hand.

### `MEMORY-RULE-0015` – first bullet amended

- A change is checked at one of three levels, chosen by the conductor when it writes the work
  packet, carried in the packet (`SMART-RULE-0024`), and named in the worker's report:

(The three levels, the release check and the remaining bullets are unchanged. In level 1 and 2,
"targeted tests" means the project's affected-tests command of `SMART-RULE-0049`.)

### delegate-work skill (not protected governance; listed so the change is reviewed together)

- `delegation.py new-packet` gains `--check-level {none,small,ordinary,whole-build}`, required
  when `--writes` is not `none`; it is written into the packet's front matter and into the worker
  instructions. `validate` refuses a result from a code packet that does not name its level, and
  shows `level_raise` to the conductor.
- `templates/packet.template.md` gains a `## Check level` section.
- `templates/worker-brief.template.md`, the code paragraph, gains one sentence citing
  `SMART-RULE-0024` and `SMART-RULE-0049`: run the checks of your packet's level with the
  project's affected-tests command; run the full suite only at `whole-build`; report
  `level_raise` instead of checking more.
- `SKILL.md` documents the option, and its tests cover the required option, the refusal and the
  `level_raise` report.

## Reason

The owner adopted checking matched to the size of a change on 1 December 2026 because a 20-line
fix waited more than 20 minutes on a review round and the full suite. A week later the measured
transcripts show the rule changed little: the level is chosen nowhere a worker can see it,
another rule still asks for the full suite before every push, and no project can say which tests a
change reaches. Rules that depend on each agent remembering them have not held; these changes put
the level in the packet and the choice of tests in a command.

## Scope and behavioural consequences

- Every conductor and worker that changes code, in every project.
- Workers run fewer and shorter checks; the full suite runs about once per push batch instead of
  once per worker and once per push. Before a release to production nothing changes: the full
  suite and one review still run together (`MEMORY-RULE-0015`).
- Each code project needs an affected-tests command. As with the rest of `SMART-RULE-0049`, a new
  project builds it in and an existing one adds it when it is next changed. Until a project has
  one, its workers run the full suite at every level and the conductor notes the gap.

## Risks and conflicts

- **A missed dependency.** The mapping can miss a test a change affects; the bug is then found at
  the batch's full suite, in CI or at the release check rather than by the worker. The command's
  fall-back to the full suite when unsure, and the batch run before each push, limit how far it
  travels.
- **A failed batch costs more than one failed change.** Finding the guilty branch takes one rerun
  of affected tests per branch in the batch. Batches are small under the rolling push.
- **Conflict with `SMART-RULE-0049`'s "avoid duplicate checks" bullet:** none; skipping the local
  full suite when CI runs it on the push is that bullet applied.
- **Owner-layer level definitions:** another owner's brain without `MEMORY-RULE-0015` gets
  `whole-build` for every code packet, which is today's behaviour.

## Migration

1. delegate-work: the option, templates, brief and tests, in one commit with the rule changes.
2. The owner layer names the first project to adopt the affected-tests command: the one whose
   workers ran the most full suites in the measured week. Its conductor builds the command as an
   ordinary packet under `SMART-RULE-0016`, with an approved plan.
3. Other code projects add the command when next changed.

## Rollback

Restore the four wordings above, remove `--check-level` (or make it optional with `whole-build` as
the default) and rebuild the core files and rule packs.

## Validation

- `core.py build`, the repository preflight and the delegate-work tests.
- After two weeks of use, the same transcript analysis that found the problem is run again and
  compared with the week of 30 November: full-suite runs by workers, test hours, failed batches,
  and bugs found at the release check or in CI that a worker's affected tests missed. The target is
  at least four in five fewer full-suite runs by workers and a third fewer test hours, with no rise
  in bugs reaching the release check. The result is recorded in the owner's memory under the
  brain-development node.

## Acceptance

The owner accepted the proposal on 6 December 2026, answering "Yes, accept" to "Do you accept
`PROPOSAL-check-level-in-the-packet` as worded above?", which quoted every new and changed
wording. The proposal amends `SMART-RULE-0024`, `SMART-RULE-0048`, `SMART-RULE-0049` and
`MEMORY-RULE-0015` in place; `rule_id` names the rule whose wording changes most.

## Implementation record

Applied on 6 December 2026: the `SMART-RULE-0048` bullet and the `SMART-RULE-0049` bullet in
`/RULES.md`, the first bullet of `MEMORY-RULE-0015` in `/memory/RULES.md`, and the delegate-work
option, templates, worker brief, skill text and tests (79 tests pass).

Held: the `SMART-RULE-0024` bullet. While applying it, the owner layer was found to have gained,
on 5 December 2026, a bullet of `MEMORY-RULE-0015` ("Who runs the full suite, and when") that the
draft did not take into account: a builder runs only the tests its change touches, and the
conductor runs the full suite once. The accepted bullet tells a worker at `whole-build` to run the
full suite, which contradicts it. Under CONTRACT section 13.2 the bullet waits for the owner's
answer to amendment A1 below; the tooling already tells a `whole-build` worker to run the checks
that `SMART-RULE-0024` and the owner layer name, so it is right under either answer.

## Amendment A1 – the full suite is the conductor's at every level

Withdrawn on 6 December 2026 in favour of `PROPOSAL-one-home-for-test-runs`, which the owner
accepted and which applied the held `SMART-RULE-0024` bullet in a shortened form that points to
`SMART-RULE-0049`. With that, this proposal is fully implemented.

Proposed: in the `SMART-RULE-0024` bullet, the sentence

> The worker runs the checks of that level and no more: for `small` and `ordinary`, the project's
> affected-tests command (`SMART-RULE-0049`); for `whole-build`, the full suite.

becomes

> The worker runs the checks of that level and no more: at every level, the project's
> affected-tests command (`SMART-RULE-0049`); the full suite is the conductor's, on the merged
> tree (`SMART-RULE-0048`). A whole build differs in its review and in the conductor's full run
> before its commit, not in what the worker runs.

Reason: it agrees with the owner layer's 5 December bullet and with the batch run of
`SMART-RULE-0048`, and it removes the last case in which a worker runs the full suite, which the
measured week showed was the main cost. Not yet accepted.
