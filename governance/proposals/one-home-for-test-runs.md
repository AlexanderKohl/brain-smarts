---
id: PROPOSAL-one-home-for-test-runs
title: One home for who runs which tests, and when
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
owner: brain-owner
created: 2026-12-06T08:01:56+10:00
updated: 2026-12-06T08:05:42+10:00
rule_id: SMART-RULE-0049
accepted_by: brain-owner
accepted_at: 2026-12-06T08:05:00+10:00
implemented_at: 2026-12-06T08:05:42+10:00
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /RULES.md
  - /memory/RULES.md
  - /shared/templates/governance-proposal.template.md
  - /shared/skills/delegate-work/SKILL.md
  - /shared/skills/delegate-work/scripts/delegation.py
  - /shared/skills/delegate-work/templates/worker-brief.template.md
---

# One home for who runs which tests, and when

Read `/CONTRACT.md` first. This proposal amends `SMART-RULE-0024`, `SMART-RULE-0048` and
`SMART-RULE-0049` in `/RULES.md`, `MEMORY-RULE-0015` in `/memory/RULES.md`, and the governance
proposal template, keeping every rule's identifier (CONTRACT §13.2). It supersedes amendment A1 of
`PROPOSAL-check-level-in-the-packet`, which is withdrawn in its favour. It is stored here, in the
highest layer it touches, and lists every target in `target_files`.

## Summary in plain language

- **For the owner:** the question "who runs which tests, and when" is answered in one rule,
  `SMART-RULE-0049`, instead of four. The other rules point to it. Your own rule keeps only your
  choices: what counts as small, ordinary or a whole build, which reviewer, and the release rhythm.
  Workers never run the full suite; the conductor runs it once per batch and before a release.
- **For agents:** to know what to test, read `SMART-RULE-0049`. A proposal that changes a rule
  first searches every layer's rule files for other rules that decide the same thing, and names
  them.

## Current problem

One decision – which tests a worker runs, which the conductor runs, and when the full suite runs –
is written in four rules across two layers:

| Rule | What it decides about tests |
|---|---|
| `SMART-RULE-0024` | what a worker runs (a bullet accepted on 6 December 2026, held because it contradicts the owner layer) |
| `SMART-RULE-0048` | what the conductor runs before a push |
| `SMART-RULE-0049` | the affected-tests command, the rerun of a failed test, the rolling push |
| `MEMORY-RULE-0015` | the tests at each level, the release run, and since 5 December who runs the full suite |

Written at different times, they drifted. On 5 December the owner layer decided that builders run
only the tests they touch; on 6 December a mechanics proposal, drafted without that amendment in
view, had whole-build workers run the full suite. Nothing compared the two until the second was
being applied. `SMART-RULE-0007` keeps one text per rule, but nothing keeps one home per decision.

A project's own rules can restate the same decision too; one project's pre-merge checklist rule
still asks for the full unit suite before every push.

## Current wording

`SMART-RULE-0024` – no bullet about checks. The held bullet of `PROPOSAL-check-level-in-the-packet`
reads:

> - **The check level travels in the packet.** A packet that changes code names its check level –
>   `small`, `ordinary` or `whole-build`, as the owner layer defines them, or `whole-build` where it
>   defines none – chosen by the conductor when it writes the packet (`delegation.py new-packet
>   --check-level`); a packet that changes no code says `none`. The worker runs the checks of that
>   level and no more: for `small` and `ordinary`, the project's affected-tests command
>   (`SMART-RULE-0049`); for `whole-build`, the full suite. A worker whose change turns out bigger
>   than its level – more lines than the level allows, or a new path for a secret, a permission or
>   an outside write – does not raise the level itself: it finishes the change, runs the checks of
>   its own level, and reports `level_raise` with the reason. The conductor decides.

`SMART-RULE-0048`, fourth bullet:

> - Every packet that changes code carries the pre-merge checklist: the project's affected-tests
>   command, the code map check, the build, the version and release-note checks, unique migration
>   names, and a safe fallback when a read fails. The worker runs it at its packet's check level
>   (`SMART-RULE-0024`). The conductor runs it again on the merged tree before each push, with the
>   affected tests of every change merged since the last full pass, and runs the full unit suite on
>   the merged batch once before that push, unless the project's CI runs the full suite on the push
>   itself (then the conductor reads CI's result instead, `SMART-RULE-0049`). When the batch's full
>   suite fails, the conductor reruns each merged branch's affected tests to find the branch that
>   broke it, takes that branch out of the batch and pushes the rest. A push goes only after the
>   checks pass, and CI results are read after each push, before the next merge.

`SMART-RULE-0049` – no bullet on who runs which tests.

`MEMORY-RULE-0015`, the levels, the release bullet and the 5 December bullet:

> - A change is checked at one of three levels, chosen by the conductor when it writes the work
>   packet, carried in the packet (`SMART-RULE-0024`), and named in the worker's report:
>   1. **Small** – a fix, a fallback, wording, a version bump: under about 50 changed lines, with no
>      new path for a secret, a permission or an outside write. Its own targeted tests only; no
>      outside review and no full suite. It merges at once.
>   2. **Ordinary** – a feature or a larger fix: targeted tests and one Grok round through the Cursor
>      CLI. A second round only when the first found something real.
>   3. **Whole build** – a new system, or a new credential, permission or security design: Gemini
>      Argon through the Cursor CLI, as many rounds as the findings need; the full suite runs as the
>      bullet "Who runs the full suite, and when" says.
> - Before a release to production, the full suite and one review of everything merged since the last
>   release run together, overnight when they are long. A failure there is fixed before the release.
> - **Who runs the full suite, and when.** A builder (a worker or any agent making the change) runs
>   only the tests its change touches. The conductor runs the full suite once, on a quiet machine
>   with no other test run in progress, before each commit of a whole build, and never starts two
>   full runs at once. A failure in the full run is read before it is rerun, as a test that fails now
>   and then is read (`learning-brain-a-test-that-fails-now-and-then-is-read-before-it-is-rerun`).
>   This changes who runs the full suite and when; the release run above is unchanged.

The proposal template's `## Risks and conflicts` heading has no guidance under it.

## Proposed wording

### `SMART-RULE-0049` – the one home: one bullet added before the rerun bullet

- **Who runs which tests, and when.** This bullet is the one place this decision is written; other
  rules point here.
  - A worker, or any agent making a change, runs only the project's affected-tests command (next
    bullet but one), at every check level. It never runs the full suite.
  - The conductor runs the full suite once on the merged batch before each push, on a quiet
    machine with no other test run in progress, and never starts two full runs at once. When the
    project's CI runs the full suite on the push itself, the conductor reads CI's result instead.
    A change the owner layer counts as a whole build is committed only after a full run that
    includes it has passed.
  - A failure in the full run is read before anything is rerun. When the batch's full suite fails,
    the conductor reruns each merged branch's affected tests to find the branch that broke it,
    takes that branch out of the batch and pushes the rest.
  - Before a release to production, the full suite runs on the release tree, with whatever review
    the owner layer asks for at release. A failure there is fixed before the release.

In the index of `/RULES.md` and in the pack table, the *Applies when* of `SMART-RULE-0049` and of
`/rules/software-checks.md` gains, at the start: "deciding which tests to run, as a worker or a
conductor;".

### `SMART-RULE-0024` – one bullet added at the end (the held bullet, shortened)

- **The check level travels in the packet.** A packet that changes code names its check level –
  `small`, `ordinary` or `whole-build`, as the owner layer defines them, or `whole-build` where it
  defines none – chosen by the conductor when it writes the packet (`delegation.py new-packet
  --check-level`); a packet that changes no code says `none`. The worker tests as `SMART-RULE-0049`
  says; the level decides the review and the rest of the checklist. A worker whose change turns out
  bigger than its level – more lines than the level allows, or a new path for a secret, a
  permission or an outside write – does not raise the level itself: it finishes the change, checks
  it at its own level, and reports `level_raise` with the reason. The conductor decides.

### `SMART-RULE-0048` – fourth bullet replaced

- Every packet that changes code carries the pre-merge checklist: the tests `SMART-RULE-0049`
  names, the code map check, the build, the version and release-note checks, unique migration
  names, and a safe fallback when a read fails. The conductor runs the checklist again on the
  merged tree before each push, with the tests `SMART-RULE-0049` gives the conductor. A push goes
  only after the checks pass, and CI results are read after each push, before the next merge.

### `MEMORY-RULE-0015` – tests removed from the levels; the 5 December bullet moves to `SMART-RULE-0049`

- A change is checked at one of three levels, chosen by the conductor when it writes the work
  packet, carried in the packet (`SMART-RULE-0024`), and named in the worker's report. Which tests
  each agent runs, at every level, is `SMART-RULE-0049`; the levels decide the review:
  1. **Small** – a fix, a fallback, wording, a version bump: under about 50 changed lines, with no
     new path for a secret, a permission or an outside write. No outside review. It merges at once.
  2. **Ordinary** – a feature or a larger fix: one Grok round through the Cursor CLI. A second
     round only when the first found something real.
  3. **Whole build** – a new system, or a new credential, permission or security design: Gemini
     Argon through the Cursor CLI, as many rounds as the findings need.
- Before a release to production, one review of everything merged since the last release runs with
  the release's full suite (`SMART-RULE-0049`), overnight when they are long.

The bullet "Who runs the full suite, and when" is removed; its content is the first three
sub-bullets of the new `SMART-RULE-0049` bullet. Its learning reference moves with it as "a failure
in the full run is read before anything is rerun". The remaining bullets of `MEMORY-RULE-0015`
(findings recorded, reviews one at a time, the brief in a file, the amendment notes) are unchanged,
and one amendment note is added: "Amended 6 December 2026: which tests each agent runs moved to
`SMART-RULE-0049` (`PROPOSAL-one-home-for-test-runs`)."

### Proposal template – guidance under `## Risks and conflicts`

> Name every other rule, in every layer and in the project repositories the change reaches, that
> decides the same thing, found by searching the rule files for the subject's words; say for each
> how this change agrees with it, or which of them it changes. A decision has one home: when two
> rules decide it, the proposal moves it to one and makes the other point there.

### delegate-work (not protected governance; changed in the same commit)

- `delegation.py`: the worker instruction for every level says "run only the project's
  affected-tests command (`SMART-RULE-0049`), never the full suite"; the `whole-build` text that
  deferred to the owner layer goes.
- The worker brief's checks paragraph drops "At small and ordinary": the affected-tests command at
  every level.

## Reason

Four rules answering one question drifted within a day, and the drift was found only by chance,
while applying a change. One home makes the disagreement impossible rather than merely unlikely,
and the template guidance makes the search part of drafting every proposal, so the next decision
split across rules is found before it is accepted. The mechanics keep the generic mechanism (who
runs what, when); the owner layer keeps the owner's own choices (thresholds, reviewers, release
rhythm), as CONTRACT §3.4 asks.

## Scope and behavioural consequences

- Every conductor and worker that changes code.
- Behaviour is the same as the owner layer's 5 December bullet plus the batch run of
  `SMART-RULE-0048`: workers run affected tests only; the conductor runs the full suite once per
  batch, before a whole build's commit and before a release.
- `SMART-RULE-0049`'s *Applies when* gains "deciding which tests to run", so its pack is read by
  any agent about to test.
- An agent drafting a proposal searches the rule files before writing `## Risks and conflicts`.

## Risks and conflicts

Rules that decide the same thing, found by searching every layer's rule files for "full suite",
"affected tests", "targeted tests" and "tests its change":

- `SMART-RULE-0024`, `SMART-RULE-0048`, `SMART-RULE-0049`, `MEMORY-RULE-0015`: changed here to one
  home.
- `SMART-RULE-0047` (long command output): mentions test runs, decides only how their output is
  shortened. Unchanged; no conflict.
- `SMART-RULE-0037` (sizing parallel work): mentions isolated test runs as read-only workers.
  Unchanged; no conflict.
- One project repository's pre-merge checklist rule asks for the full unit suite before every
  push. A project rule may be stricter than the brain's, so it is not a conflict, but it keeps that
  project's cost where it was. It changes only through that repository's own proposal; the owner's
  memory records it as a follow-up task.

Other risks: a worker never runs the full suite, so a fault only the full suite finds is found at
the conductor's batch run, later than today for a whole build. The batch run before each push and
the run before a whole build's commit bound how late.

## Migration

1. Apply the four wordings, the template guidance and the delegate-work changes in one change, and
   rebuild the core files and packs.
2. Record in `/memory/governance/proposals/check-level-in-the-packet-acceptance.md` that amendment
   A1 is withdrawn in favour of this proposal.
3. A follow-up task in the owner's memory: offer the project whose rule restates the full suite
   before every push a proposal in its own repository that points its checklist at
   `SMART-RULE-0049`.

## Rollback

Restore the wordings quoted under *Current wording*, remove the template guidance and the
`SMART-RULE-0049` bullet, and rebuild the core files and packs. The held `SMART-RULE-0024` bullet
then waits again for amendment A1.

## Validation

- `core.py build`, the repository preflight and the delegate-work tests.
- A search of `/RULES.md` and `/memory/RULES.md` for "full suite" finds it decided only in
  `SMART-RULE-0049`; every other hit points there or is the owner's release review.
- The re-run of the time analysis on 20 December 2026 (`PROPOSAL-check-level-in-the-packet`)
  shows no full-suite runs by workers in projects that have an affected-tests command.

## Acceptance

The owner accepted the proposal on 6 December 2026, answering "Yes, accept" to "Do you accept
`PROPOSAL-one-home-for-test-runs` as worded above?", which quoted every new and changed wording.

## Implementation record

Applied on 6 December 2026, as worded: the `SMART-RULE-0049` bullet and the *Applies when* of the
rule and its pack, the `SMART-RULE-0024` bullet, the `SMART-RULE-0048` bullet, `MEMORY-RULE-0015`,
the proposal template's guidance, and the delegate-work instruction, brief and skill text (80 tests
pass). Core files and packs rebuilt; the repository preflight passes.
