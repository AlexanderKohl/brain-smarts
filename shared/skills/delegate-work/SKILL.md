---
id: skill-delegate-work
title: Delegate Work
type: skill
schema_version: 0.2
contract: /CONTRACT.md
status: active
scope: shared
script_paths:
  - /shared/skills/delegate-work/scripts/delegation.py
  - /shared/skills/delegate-work/scripts/results.py
  - /shared/skills/delegate-work/scripts/full_run.py
  - /shared/skills/delegate-work/scripts/machine_check.py
  - /shared/skills/delegate-work/scripts/processor_load.py
  - /shared/skills/delegate-work/scripts/cards.py
  - /shared/skills/delegate-work/scripts/packet_text.py
  - /shared/skills/delegate-work/scripts/slices.py
  - /shared/skills/delegate-work/scripts/waves.py
  - /shared/skills/delegate-work/scripts/run_metrics.py
  - /shared/skills/delegate-work/scripts/test_shards.py
  - /shared/skills/delegate-work/scripts/test_shards_local.py
  - /shared/skills/delegate-work/scripts/test_shards_read.py
created: 2026-09-15T07:45:00+10:00
updated: 2026-12-15T09:58:34+10:00
owner: brain-owner
project_refs:
  - /memory/projects/brain-development
---

# Delegate Work

Read `/CONTRACT.md` first. The behavioural rule for delegation is `SMART-RULE-0024` in root
`/RULES.md`. This skill supplies the operating detail and may not
weaken that rule.

## Purpose

Let one agent (the **conductor**) hand bounded, independent pieces of work to one or more
**worker** agents that run in parallel, and get back compressed results it can route under the
contract, without copying its conversation into every worker, without any worker committing or
touching Git, and without two workers changing the same file (`SMART-RULE-0024`, `SMART-RULE-0038`).

The design principle: share state through the brain, share work through packets, share large
outputs through artifacts, share only summaries through agent messages.

## What this skill is not

- Not a queue, scheduler or worker registry. The brain has no runtime. The host's own subagent
  facility is the dispatch mechanism; this skill standardises what is dispatched and returned.
- Not a task system. Packets and results are ephemeral instrumentation under `/temp/`. Work
  that must outlive the session is an ordinary `/memory/tasks/` record with `waiting_on` and
  `next_review` (CONTRACT section 9.1).
- Not cross-session or asynchronous. A run starts and ends inside one conductor session. Work
  that crosses sessions moves through **cards** (task records with a `team`), not through runs;
  see *Team threads and the scrum master* below.

## Independent review suggestions

Every conductor applies `SMART-RULE-0016` at worthwhile stage boundaries, including research, marketing, scoping, design and implementation. Before dispatching an independent review, use `/shared/skills/product-development/references/multi-model-review.md` for the stage-specific brief, owner approval, one-reviewer requirement and bounded clarification procedure. A sole agent coordinating work has the same duty to suggest a useful review. Read the canonical project record first so a new conductor preserves prior approvals, declines, scope and unresolved questions.

Independent review does not require parallel execution. A reviewer performs a bounded initial pass and returns findings; the conductor relays evidence and the authorised clarification exchange, including questions to an author worker where relevant. Workers do not debate directly with siblings or delegate further. Use a different underlying model from the author rather than blindly inheriting the conductor's model. Preserve packet permissions, provider/data restrictions and existing write boundaries; a review approval is not permission to merge, release or take unrelated external actions.

## The independence test

Delegate only when all four hold, and write the reason in one line in `--why-parallel`:

1. one clear outcome per packet
2. executable without talking to sibling workers
3. consumable by the conductor as a summary plus artifacts, not a transcript
4. parallel execution buys latency or quality that justifies the extra tokens
   (`SMART-RULE-0003`)

Good candidates: independent research branches, alternative approaches, large-document
analysis split by section, codebase exploration by area, independent reviews. Keep with one
agent: tightly coupled reasoning, sequential implementation, anything needing constant shared
state.

## Allowed operations

- create a run folder and its manifest under `/temp/delegation/runs/`
- create work packets and pending result skeletons inside that run
- print the one-line dispatch prompt for a packet
- validate a worker's result record
- print a synthesis summary of a run
- close a run, recording the host and whether packets actually ran in parallel
- refuse a run or packet past the context guard or after a compaction, and clear a compaction
  marker once the handover checkpoint is committed (`checkpoint-done`)
- create, check, record the paper check of and print briefs from a development card; record the
  conductor's answers to a worker's questions (`answer`)

The script writes only inside `/temp/delegation/runs/`, `/temp/delegation/cards/` and `/temp/conductor/compacted/`. Workers write only their result file
and artifacts inside the run folder unless a packet explicitly widens `writes`.

## Required inputs

- repository root, discovered upward from the current directory by finding `CONTRACT.md`, or
  `--root`
- for a run: a title and the one-line reason parallel work beats sequential work
- for a packet: a title, an objective, context references as repository-root paths, and the
  four control fields with their defaults: `context_mode: isolated`, `writes: none`,
  `external: none`, `model: inherit`

## Data sources

- `/CONTRACT.md` section 1 (bootstrap tiers), 5 and 6 (routing), 9 (tasks), 10.4 and 10.5
  (external data and target confirmation)
- root `/RULES.md`: `SMART-RULE-0003`, `SMART-RULE-0005`, `SMART-RULE-0014`, `SMART-RULE-0016`,
  `SMART-RULE-0019`, `SMART-RULE-0021`
- the templates in `templates/`
- the host notes in `hosts/`

## Scripts or commands

```bash
cd <brain-root>   # the folder holding CONTRACT.md (brain_root in /memory/OWNER.md)

# 0. read your context size from the host (see hosts/); every dispatch states it
# 1. open a run (max four workers, depth one; up to eight with --plan); refused from 75 % of the window
#    or after a compaction
python shared/skills/delegate-work/scripts/delegation.py new-run \
  --title "Audit skills, tasks and transcripts" \
  --why-parallel "three read-only audits with no shared state" \
  --parent TASK-2026-0999 --context-tokens 131000
#    a run an approved build plan has split may hold up to eight workers: add --plan PATH
#    --max-workers N (1 to 8); RUN.md then records plan: <repository-root path>
#    a measured trial run: add --trial-workers N --trial-reason TEXT (never with --plan);
#    RUN.md then records trial: {workers, reason}
#    every new-run measures this machine (see "The machine check" below) and refuses more workers
#    than it can carry; --owner-override REASON proceeds and records the reason

# 2. one packet per worker; defaults are isolated, read-only, no external access;
#    refused from 90 % of the window or after a compaction
python shared/skills/delegate-work/scripts/delegation.py new-packet \
  --run RUN-20990101-090000 --title "Audit SKILL.md sections" \
  --objective "Check every /shared/skills/*/SKILL.md for the CONTRACT section 10.2 headings." \
  --context /CONTRACT.md --context /shared/skills/README.md \
  --acceptance "one row per skill naming each missing section" --context-tokens 133000
#    a packet that changes code (--check-level small, ordinary or whole-build) also takes
#    --test-command "<the project's affected-tests command, worker mode and base included>"
#    at ordinary or whole-build also --card PATH [--card-role build|test-writer]
#    [--tests-first RUN/PACKET] [--card-slice S<n> --card-wave N], or --no-card REASON
#    (see "Development cards"); next-wave writes the slice packets

# development cards (see "Development cards")
python shared/skills/delegate-work/scripts/delegation.py new-card --title T --run RUN [--parent ID]
python shared/skills/delegate-work/scripts/delegation.py check-card --card PATH
python shared/skills/delegate-work/scripts/delegation.py paper-check --card PATH --model NAME \
  --verdict pass|fail --result PATH
python shared/skills/delegate-work/scripts/delegation.py card-brief --card PATH --for paper|review
python shared/skills/delegate-work/scripts/delegation.py next-wave --run RUN --card PATH \
  [--tests-first RUN/PACKET] [--done S<n> ...] [--dry-run] --context-tokens N

# a worker's result with status question: record the answers, then resume that worker
python shared/skills/delegate-work/scripts/delegation.py answer --run RUN --packet W01 \
  --answer "1=TEXT" [--answer ...] [--owner-override REASON]

# 3. hand each packet to the host's subagent facility (see hosts/)
python shared/skills/delegate-work/scripts/delegation.py dispatch-prompt \
  --run RUN-20990101-090000 --packet W01

# 4. after the workers report
python shared/skills/delegate-work/scripts/delegation.py validate-result --run RUN-20990101-090000
python shared/skills/delegate-work/scripts/delegation.py check-writes --run RUN-20990101-090000 \
  [--mine /memory/projects/example/LOG.md]
python shared/skills/delegate-work/scripts/delegation.py summarise --run RUN-20990101-090000
python shared/skills/delegate-work/scripts/delegation.py close-run \
  --run RUN-20990101-090000 --status synthesised --host "Claude Code" --parallel yes \
  --context-tokens 162000

# after a compaction, once the handover checkpoint is committed (the hook prints the id)
python shared/skills/delegate-work/scripts/delegation.py checkpoint-done --session <session_id>

# the conductor's full suite, one run per machine (a worker never starts one)
python shared/skills/delegate-work/scripts/full_run.py run --repo <project-repo> [--name LABEL]   [--timeout 3600] [--poll 2] -- <full-suite command...>
python shared/skills/delegate-work/scripts/full_run.py latest --repo <project-repo>

# the suite in shards
python shared/skills/delegate-work/scripts/test_shards.py run --shard K --shards N
python shared/skills/delegate-work/scripts/test_shards_local.py [--remainder]
python shared/skills/delegate-work/scripts/test_shards_read.py --commit SHA

# the computer-wide processor load (SMART-RULE-0037)
python shared/skills/delegate-work/scripts/processor_load.py read [--dir DIR] [--no-start]

# tests
python -m unittest discover -s shared/skills/delegate-work/scripts/tests
```

The script uses only the Python standard library.

## The machine check

`new-run` (through `scripts/machine_check.py`) measures free memory and logical processors (Windows: `GlobalMemoryStatusEx`; POSIX:
`MemAvailable` in `/proc/meminfo`, else `os.sysconf`), reads `agent_session_cost_mb` from the
`machines` row of `/memory/OWNER.md` whose `hostname` matches this computer (case-insensitive,
domain ignored), and applies `SMART-RULE-0037`'s formula. A run whose `max_workers` (the
default, `--max-workers`, `--plan` or `--trial-workers`) exceeds the result is refused with the
figures: free MB, MB kept back, MB per session, the number by memory, logical processors, the
number by processors, and the number allowed. RUN.md records them as `machine:` (`hostname`,
`free_mb`, `margin_mb`, `session_cost_mb`, `logical_processors`, `by_memory`, `by_processors`,
`allowed`, `tight`). A computer with no recorded cost, or memory that cannot be measured, is
refused more than one worker. `--owner-override REASON` proceeds and records `owner_override`.

Before any of `new-run`, `next-wave` and `test_shards_local.py` starts work, it reads the computer's processor load from `scripts/processor_load.py`: one sampler per computer, started on demand, keeps a one-minute average in a per-user temp folder (`BRAIN_MACHINE_DIR` overrides it); a reading older than ten seconds is replaced by a five-second sample. Work starts only below 75 % busy; otherwise the script waits, printing the figures every 30 s, for up to 10 minutes, then refuses naming the figures. `--owner-override REASON` (`--override` for the shards) starts without waiting. A computer whose load cannot be measured prints a warning and goes on. RUN.md's `machine:` records `processor_busy_percent`, `processor_window_seconds`, `processor_waited_seconds` and `processor_unmeasured`.

## The full-run lock

`full_run.py run` takes a lock file in a per-user folder under the system temp folder (or
`--state-dir`), keyed by the repository's absolute path. The lock records `run_id`, `pid`,
`started`, `commit` (`git rev-parse HEAD`) and `tree` (a hash of HEAD, `git status --porcelain`
and `git diff HEAD`). The command (one argument runs through the shell; several run as an
argument list) writes its output to a file in that folder. The result, printed as JSON and kept
as `latest.json` and `results/<run_id>.json`, holds `repo`, `name`, `command`, `pid`, `commit`,
`tree`, `started`, `finished`, `exit_code`, `summary` (the last 200 lines) and `output_file`.

A caller that finds the lock held waits (`--poll`, `--timeout`) and prints that run's result
with `shared_with_caller: true`, `caller_tree` and `same_tree`. A lock whose process is gone is
taken over with a warning. Exit codes: the command's own when this caller ran it or the shared
run covered the same tree; `125` for a shared result of a different tree (never a pass for the
caller's change); `124` when the wait timed out. `full_run.py latest` prints the last result,
with `same_tree` against the caller's tree, and runs nothing (exit `1` when there is none).

## The test shards

Runner and computer:
[`references/test-shards.md`](references/test-shards.md).

## Packet fields

| Field | Values | Meaning |
|---|---|---|
| `context_mode` | `isolated` (default), `fork` | Fresh context from the packet, or inherit the conductor's context. Fork needs `--fork-reason`. |
| `writes` | `none` (default), `worktree`, `paths` | No repository writes; writes only in an isolated worktree or branch; writes only to the listed `write_paths`. |
| `check_level` | `none`, `small`, `ordinary`, `whole-build` | The checks the worker runs (`SMART-RULE-0024`; the owner layer defines the levels). `--check-level` is required unless `writes` is `none`, when it is `none`. At every level the worker tests with the project's affected-tests command only; the full suite is the conductor's (`SMART-RULE-0049`). The result keeps `check_level` as the packet names it and reports a bigger change in `level_raise`; `validate-result` fails a changed level and shows `level_raise` as a warning for the conductor to decide. |
| `test_command` | text | The worker's exact affected-tests command, worker mode and comparison base included (`--test-command`). Required when `check_level` is `small`, `ordinary` or `whole-build`; written into the packet's Check level section and its worker instructions. Absent at `none`. |
| `external` | `none` (default), `read`, `write` | No credentials or external systems; read-only with provenance; side effects only against `external_target`, which must be an owner-confirmed target under CONTRACT section 10.5. |
| `model` | `inherit` (default) or a name | Honoured only where the host allows a model choice. The result records what actually ran. `--model-reason` is required on every packet, `inherit` included (7 Nov 2026). |
| `max_tool_calls`, `max_output_words` | integers | Soft budgets the worker is told to respect. |
| `context_refs` | repository-root paths | What the worker reads. References, never copied prose. Each must exist. |
| `card`, `card_hash`, `card_role` | path, hash, `build` or `test-writer` | Written by `--card` at `ordinary` or `whole-build`: the frozen development card, its `checked_hash`, and the role (`--card-role`, default `build`). |
| `no_card_reason` | text | Written by `--no-card REASON` instead of a card: the conductor's reason in words. |
| `tests_first`, `tests_first_hash` | path, hash | Written by `--tests-first RUN/PACKET` on a build packet from an examples-first card: the test-writer result and its file hash. |
| `--fact LABEL=COMMAND` | repeatable | Runs the command at packet time and pastes its output into the packet. A packet quotes only facts the conductor verified by a command in the same session; a count typed from memory is a hint, and the packet says so. |

Budget: a run holds at most four packets (`max_workers`, `SMART-RULE-0024`). A run opened with `--plan PATH --max-workers N` may hold up to eight, when `PATH` names an approved build plan that gives each packet its own write paths, no two packets sharing one, and fixes every interface between the packets; the conductor approves the plan before the run opens, RUN.md records it as `plan:`, and `close-run` and `summarise` print it. The machine limit of `SMART-RULE-0037` still applies, and the lower number wins. A development card whose Slices pass `check-card` is such a plan (`--plan <card>`): five to eight only for a card whose slices all have `waits: none`; a card with waits runs inside four. `--trial-workers N --trial-reason TEXT` stays, unchanged (five to eight today), as the mechanism for a measured trial beyond eight, which `SMART-RULE-0024` asks for before eight is raised (such a trial also raises its cap); it may not be combined with `--plan`, and `close-run` and `summarise` print its `trial` fields.

### Choosing a worker's model and effort

**The conductor chooses a model and an effort for every packet from what that packet needs, and
writes the choice and a one-line reason on the packet** (`--model`, `--effort`, `--model-reason`).
No kind of work is tied to one model. `new-packet` refuses a packet without `--model-reason`, so the
choice cannot be skipped by habit (owner, 7 Nov 2026, after a day of packets sent to one pinned
worker type ran a model's weekly allowance to 100 % and stopped three workers mid-edit).

It weighs, in this order:

1. **What a wrong result costs.** Rework only; something a person sees; stored data, money,
   security or production.
2. **How much judgement the packet leaves.** None: the files, the change and the acceptance are
   spelled out. Bounded: one area, a few reasonable choices. Open: design, trade-offs, research
   that must weigh evidence.
3. **How much the worker must read.** A large reading load favours the model that is cheapest per
   token at the quality the first two need.
4. **The allowance left.** The conductor reads the host's usage before dispatching (the host note
   says how). A model past 75 % of its period's allowance is chosen only when no other fits, and
   the reason says so.

The ladder, lowest first; the host note maps it to model names:

| Packet | Model and effort |
|---|---|
| no judgement, rework only | the cheapest model that writes code reliably; low or medium effort |
| bounded judgement, or a person sees the result | the current Opus-class model; medium effort |
| open judgement, or data, money, security or production | the Opus-class model at high effort, or the conductor's own model and effort (`inherit`) |
| open judgement where a specialised model is known to do better, and its allowance is healthy | that model; the reason names why |

A worker type is named for its rung, not for a model: `worker-no-judgement`,
`worker-bounded-judgement` and `worker-open-judgement`, the same on every host (owner, 23 Nov 2026), so a
packet never has to change when it moves to another host. The host note maps each name to a model.

**Effort rises before the model does:** the next step up for a packet is the same model at a
higher effort, then the next model. A worker that comes back weak is resumed or re-run one step up
the ladder, and the run's log says so. Repeated step-ups for one kind of packet are a learning
(`SMART-RULE-0028`) and move that kind's default up the ladder.

The reason for weighing cost first is arithmetic: a worker that misreads a packet costs a full
re-run plus the conductor's merge time, which is more than the saving on the first run. The
result records what actually ran, so a packet that named one model and a worker that reports
another shows up at validation.

A read-only packet lets the worker use the scoped bootstrap tier from CONTRACT section 1. A
packet that allows writes names the worker brief (`templates/worker-brief.template.md`, with the
owner's values filled in by the conductor) and tells the worker to use the worker bootstrap
tier: the brief, the packet, and the `RULES.md` of each node its write paths touch.

### Check sets for unreviewed work

`SMART-RULE-0051` decides when a model must pass a check set before it does a kind of work whose
results are not each reviewed. The ladder above stays the choice for reviewed packets; a check set
is the entry test for work that runs without that review.

- **Where a set lives.** `/shared/skills/delegate-work/checks/<kind>/`, one folder per kind of work:
  the invented examples with their right answers, the pass marks, and the set's version. Examples
  hold only invented data (`SMART-RULE-0008`). The first set is built when the owner first wants a
  kind of work handed to an unreviewed model; until then the folder does not exist.
- **How a model is marked.** A script in this skill's `scripts/` runs the set against the model on
  the computer where it will work and marks the answers itself: the harmful wrong answer (one
  that deletes, replaces or closes something true, or breaks what passed before) is allowed at
  most once; other wrong answers count against the plain pass mark.
- **Where a result goes.** `/memory/skills/delegate-work/data/model-checks.json`: one entry per
  model, computer (`hostname`), kind and set version, with the date, the marks and what the model
  may now do unreviewed. A result for another set version or another computer is not reused.
- **How a set grows.** When review finds a mistake of a kind the set did not catch, an invented
  example of that mistake is added, the version is raised, and the models that use that kind are
  marked again.

## Development cards

A **development card** is the frozen specification a build packet at check level `ordinary` or
`whole-build` is made from. It is the approved plan `SMART-RULE-0024` asks for: `new-packet
--card` puts it first in `context_refs` and records its hash, so the worker builds what was
checked and nothing later. A card of `SMART-RULE-0043` (a task record with a `team`) is a **task
card**; the two are different things.

Who writes what:

- the conductor writes the intent: the outcome, for whom, and what must not change;
- the design worker (`design-worker`) writes the card from it and runs `check-card` until PASS;
- another model checks it on paper, from `card-brief --for paper`; the conductor records the
  verdict with `paper-check`;
- for a risky card (`examples_first: true`), a test writer (`test-writer`) turns its examples into
  failing tests before any build packet.

The normal order:

1. `new-run` (design), `new-card`, then a `none` packet for the design worker with the card as
   its write path; the worker runs `check-card` until PASS;
2. the conductor runs `check-card` (idempotent) and `card-brief --for paper`, sends a review
   packet to another model, and records `paper-check --verdict pass`;
3. examples-first only: in a run of its own, `next-wave` writes the test-writer packet with the
   test paths of the card's Slices; the worker, `validate-result`;
4. `new-run` (build) with `--max-workers` equal to the slices, then `next-wave --run RUN --card
   PATH [--tests-first RUN/PACKET]` writes each ready wave and prints its dispatch lines; run it
   again as each wave validates, until `all <n> slices done`. The Slices grammar, `project_root`, checks, waves
   and `next-wave`'s order are in `references/slices.md`;
5. the workers, with `question`, `answer` and resume at most twice; `validate-result` checks the
   frozen hashes and the Definition of Done;
6. `card-brief --for review`, the review of the diff, the merge.

An edit to a card after its packet was written fails that packet's `validate-result`; the
conductor re-creates the packet or reverts the edit. The one recorded exception is `--no-card
REASON`: the conductor says in words why this build at `ordinary` or `whole-build` has no card,
and the packet keeps the reason for review.

## Outputs

- `RUN.md`: run manifest with the reason for parallel work and, after synthesis, what was
  routed where; after `close-run`, `parallel_metrics` (packets, widest wave, elapsed minutes),
  which `summarise` prints
- `WNN.md`: one packet per worker; a slice packet also carries `card_slice` and `card_wave`
- `WNN.result.md`: the worker's report with `status`, `host`, `model`, `changed_paths`,
  `validation`, `artifacts`, and the sections Summary, Conclusion, Verified, Assumed or
  unverified, Negative findings, Sources, Facts to route, Open questions, Suggested tasks;
  a card-bound result also has `## Definition of Done`. `status` may be `question`; `answer` adds
  `rounds` (absent means 0) and, past two rounds, `owner_override`
- `/temp/delegation/cards/CARD-<YYYYMMDD>-<HHMMSS>-<slug>.md`: a development card
- artifacts the worker wrote inside the run folder
- the `summarise` output the conductor uses for synthesis

## Conductor obligations after the workers report

1. Run `validate-result`. Treat a failing result as a failed worker, not as data. When any
   packet wrote (`writes: paths`), run `check-writes` too, before making your own changes or
   naming them with `--mine`, and review each worker's diff before staging it: workers of one
   run share the conductor's copy and branch (`SMART-RULE-0038`), so a stray change is found
   from Git, not only from the worker's report.
2. Treat every worker claim as unverified until checked against the file or system it cites
   (CONTRACT section 13.1). Spot-check at least one verified fact per worker.

   For a packet that produced a screen, the check is **against the artefact it was given**,
   not against its description: open the mockup and the built page together. A report that
   says it followed the spec is not evidence that it matches what the owner approved.
3. Route each durable outcome under CONTRACT sections 5 and 6: knowledge to the owning
   `KNOWLEDGE.md`, state to `STATE.md`, outstanding work to `/memory/tasks/`.
4. Write one `LOG.md` entry in the owning node naming the run, the host, whether the packets ran
   in parallel, which results were accepted or rejected, and where outcomes were routed.
5. Commit under `SMART-RULE-0014` and `SMART-RULE-0009`. Workers never commit.
6. **Update the parent task's status word, on the same pass.** A packet's parent task is named
   at `new-run --parent`. If that record still says `ready` after a packet against it has landed,
   the word is a lie and the next reader believes it. Set it to `in_progress`, write on the record
   what landed and at which version, and check the row in `/memory/tasks/STATE.md` says the same. See
   **A status word is written when work starts and never when it finishes** below.
7. Close the run with `close-run`. Delete the run folder when nothing in it is still referenced,
   or leave it; `/temp/` is gitignored and safe to delete.

## A packet that builds a screen names the artefact, never a description of it

Rationale: a page built from packets that describe the approved design in prose, instead of
naming it, is each worker's inference from sentences, and it can look nothing like the
design. The cause is in the packets, not the code.

The failure is not that the workers are careless. **A description of a screen is lossy in
a way a description of a rule is not.** *One table, labels once* is true of a dozen layouts
and the owner approved exactly one of them. Handing a worker the sentence and not the file
is handing over the lossy copy and keeping the original. When several packets build one
page that way, what ships is several people's reading of a description of a picture, and
the first person to notice is the owner.

**So the card's Screen states section names, for each state a person sees, the artefact it must
match by path** (a mockup from `/library/skills/ui-mockup/`, under the gitignored
`temp/ui-mockup/`, so the packet must carry the path), and the packet carries the card. The
artefact is the target and the prose the commentary; where they disagree the approved artefact
wins and the worker says so. The deliverable is the list of every difference between artefact
and built page, and the packet states which harness measures the page, writing one when none
exists: a page with no harness is a page whose only check is the owner.

## Permissions

- read access to the repository
- write access only under `/temp/delegation/runs/` and `/temp/delegation/cards/`
- no Git operations, no credentials, no external systems

## What a packet must ask for, when a fix has already failed once

Rationale: when fixes ship against a symptom before anybody has looked at the evidence, each
fix is one more theory, and the symptom can survive all of them.

- **Forbid the third theory.** When a symptom has survived a fix, the packet says so and requires
  **evidence before a change**: what the code saw, in the words it will print, in the place the owner
  can read it. A worker that refutes the conductor's diagnosis and stops has finished the job; say
  that in the packet, so refuting is not read as failing.
- **Require the cost measured on the user's own data, what was not seen working, and what nobody
  hopes for:** a card-bound result answers these as Definition of Done items D7 and D8; a packet
  without a card asks for them in its acceptance, naming the capture.

## Failure behaviour

- `new-run`, `new-packet` and `close-run` refuse to run without exactly one of
  `--context-tokens N` and `--context-unknown REASON`. `new-run` is refused from 75 % of the context
  window (drain), `new-packet` from 90 % (stop), and both while a compaction marker younger than
  24 hours exists under `/temp/conductor/compacted/` in the session copy or in the shared
  checkout named by `brain_root` in `/memory/OWNER.md`, unless `--session ID` names this thread
  and no marker carries that id. `--owner-override REASON` passes every check and is recorded
  on the run and the packet. A marker whose time cannot be read blocks on its file's age.
- `new-run` refuses `--plan` naming no file (`error: --plan names no file: <path>`), more than
  eight workers with `--plan` (the message names `SMART-RULE-0024` and the trial option), and
  `--plan` combined with `--trial-workers`. Without `--plan`, more than four is refused as before.
- `new-packet` refuses a packet beyond the run's `max_workers` (a fifth, unless the run names a
  plan or a trial), a fork without a reason, a `paths` write mode without
  paths, a `paths` packet naming a file (or a folder around a file) another packet of the run
  already names, an external write without a confirmed target, a context reference that
  does not exist, and a packet at check level `small`, `ordinary` or `whole-build` without
  `--test-command`.
- `new-run` refuses more workers than the machine check allows, naming the figures, and more
  than one worker on a computer with no recorded session cost (see *The machine check*).
- `validate-result` fails on a pending status, a missing section, a missing `host` or `model`,
  changed paths under a `writes: none` packet, changed paths without validation results, a
  changed path that does not exist or lies outside its `write_paths` under a `writes: paths` packet, an artifact written as a path that does not exist (a branch,
  a commit or a URL is free text and is not checked), a `blocked` result with no question, and
  any secret-shaped content.
- `check-writes` fails when Git shows a file in the brain's repositories changed since the run
  started (`new-run` records what was already changed) that no `writes: paths` packet and no
  `--mine` path names. Git cannot say which worker made it; the conductor finds out.
- A `writes: worktree` packet almost always works in **another repository**, so its changed
  paths belong to that repository and cannot be resolved here. The validator says so as a
  warning rather than an error: reporting real files as missing teaches the conductor to read
  past the validator, which is worse than the noise it was trying to prevent. A
  worker may list either form; absolute paths resolve and read plainly in a report.
- A worker asks the conductor through a result with `status: question`: numbered questions under
  Open questions, each with a `Proposed answer:` line. `validate-result` announces it (`QUESTION`
  line, exit 0) only when the result is otherwise valid. The conductor answers from the card, the
  design worker or another result, runs `answer` (the answers go under `## Answers` in the packet,
  the result returns to `pending`, the resume prompt is printed) and resumes the same worker. At
  most two rounds; then the question goes to the owner or the packet is rewritten
  (`--owner-override REASON` continues). `answer` refuses a result not asking, a missing packet or
  result, an `--answer` that is not `N=TEXT`, a question answered twice, an unknown or unanswered
  question and an invalid `rounds`. A decision only the owner can take – a target, a tenant, a
  permission – is `status: blocked` with the question; workers never guess (`SMART-RULE-0021`).
- `new-packet` at `ordinary` or `whole-build` refuses a packet without exactly one of `--card` and
  `--no-card`, a blank `--no-card` reason, `--card-role` or `--tests-first` without `--card`, and
  a card that has not passed `check-card` and `paper-check` at its current hash. The hash covers
  the body and the steering fields `check_level`, `examples_first`, `risk_areas` and
  `design_model`. A build packet from an examples-first card needs `--tests-first RUN/PACKET`
  naming, inside the runs folder, a test-writer packet of the same card and hash whose result
  validates, is `completed`, and changed at least one path outside its run folder, all inside its
  write paths. At `none` and `small`, `--card` and `--no-card` are refused.
- `paper-check` refuses the card's own `design_model` as reviewer, a card changed since
  `check-card`, and a `--result` naming no file. `check-card` clears a paper check whose hash no
  longer matches, with a warning. Card and `answer` writes replace a file whole or leave it as it
  was.
- `validate-result` on a completed card-bound result fails an unticked Definition of Done item, an
  item without evidence, and `[-]` (not applicable) anywhere but D2 of a packet without
  `tests_first`; and a card or `tests_first` result changed or missing since the packet.
- `check-card` fails Slices outside the fixed form (findings K16 to K30): prose, a faulty block,
  slices sharing or nesting a write path, unknown or cyclic waits, an interface used without a
  wait or a Contract id, a changed Surface file no slice writes, more slices than a run holds. A
  passing card prints its waves before PASS. `next-wave` refuses a closed run, a card
  `cards.prepare` refuses, slice findings, an unknown `--done`, a run holding the card at another
  hash, too small a budget (naming the `--max-workers` to open with) and an incomplete packet; a
  refused `new-packet` stops the wave and keeps the packets already written. `new-run --plan
  <card>` refuses an unchecked, changed or failing card, and more than four workers when its
  slices wait. Every message is in `references/slices.md`.
- On a host with no parallel subagent facility, the conductor runs packets in sequence in its
  own session and records `parallel: no`. It never claims parallel execution that did not happen.

## Logging behaviour

The script does not edit activity logs. The conductor records the run in the owning node's
`LOG.md` as described above. Worker transcripts are captured by the host and, if a transcript logger is in use, by that
logger.

## State, knowledge and task update behaviour

The script updates nothing outside the run folder and `/temp/delegation/cards/`, where `new-card`,
`check-card` and `paper-check` write development cards. The conductor routes outcomes. A worker's
`Suggested tasks` become `/memory/tasks/` records only when the conductor decides they represent
outstanding work under CONTRACT section 9.3.

### A status word is written when work starts and never when it finishes

Rationale: records go stale in bulk, and **one stale word can make a second thread report a
track as never picked up when nearly all of its increments have shipped**. What an audit of
stale records typically finds:

- a task says `ready` after many increments have landed across several versions
- a task says `ready` after its first items have shipped
- a task says `ready` with increments landed and a packet in flight
- open tasks exist that are in no index, so nobody reading the index can see them

These are not four mistakes; they are one habit. **Dispatching is vivid and closing is not**, so
the record gets written at the moment attention is highest and never again. A rule saying
*remember to update it* would be the same habit with a sentence attached.

**So it is checked mechanically, not remembered.** The owner board's
`/shared/skills/owner-board/scripts/reconcile.py` (check 10) reads every board track's parent task and says so when a track has landed work or a card in
flight while its record still says `ready`, or when a track's task is missing from the index. It
runs on every board regeneration, so the conductor cannot choose not to run it.

**The general form, for any node:** where work is tracked in two places – a task record and
whatever shows progress – something must compare them on a schedule nobody sets. It is the
familiar shape of *two lists that must agree with nothing keeping them in step*, one of the most
reliable defects any codebase produces.

### What the audit also fixed, and what it says about handovers

A design thread that writes records – a specification, a task record – without contract front
matter leaves them failing `preflight.py`, and the same break tends to recur on other records
it touches. **A thread that writes records and never runs the
validator hands its errors to whoever runs it next.** Run `preflight.py --write-manifest` before
handing work over, not only before committing.

## Lessons from trial runs

- **Git Bash rewrites leading-slash arguments** (`/CONTRACT.md` becomes a path under the Git
  installation). Prefix the command with `MSYS_NO_PATHCONV=1` or run the script from
  PowerShell.
- **A run refuses a write path an earlier packet of the same run named**, even after that worker
  has finished, and a folder path overlaps every file under it. Open a new run for the next
  batch, and give parallel workers their own test folders, moving the tests together after review.
- **Set the tool-call budget on a build packet** from the card's Slices (`tool_calls`; the default of 15 suits
  a read-only question; about 35 calls per module built with fail-first tests).
- **Do not put counts in acceptance criteria unless verified at packet time.** An expected
  count typed from memory is often stale. Workers can handle it, but a stale number invites a
  worker to force the data to fit.
- **Acceptance criteria drive result size.** A packet that demands quoted evidence for every
  finding will exceed an 800-word soft budget. Raise `--max-output-words` when the acceptance
  criteria require quotation, or ask for an artifact file plus a short result.
- **Workers cannot see the model name reliably.** Record the host's completion report.
- **Measure from the host's completion report** unless a transcript logger is in use that
  attributes subagent turns for that host.
- **Packet text passed through a shell loses dollar figures.** Bash expands `$2` in "$25m", so
  the worker reads "5m". Pass the objective and facts as a list of arguments from a Python
  script that calls `delegation.main([...])`, never through a shell command line (as of
  2026-11-03). Source: STATE-HISTORY.md, entry "Conductor checkpoint of 3 November 2026, 12:56".
- **Parallel workers share one host scratch folder.** A log or output file named only for its
  content (`test.log`) is overwritten by the next worker; name it per worker (`W02-test.log`), or
  keep it in the run folder as the worker brief says (as of 2026-10-27). Source:
  STATE-HISTORY.md, entry "Checkpoint of 27 October 2026, 08:50".

## Lessons for the conductor role

- **A runner pass is the full run** of its commit (`test_shards_read.py`).

- **Facts are computed, not remembered.** Use `--fact` for every count or identifier the
  objective relies on. A stale number in a packet is the conductor's error, not the worker's.
- **The word budget is advice.** `validate-result` warns when a body exceeds it and never
  fails on it; acceptance criteria that demand evidence per item decide the size.
- **Prefer a script file over inline shell arguments.** Long objectives with apostrophes and
  leading-slash paths break Git Bash on Windows; a small Python script that calls
  `delegation.main([...])` does not.
- **Write product files with their own line endings.** A patch that rewrites a whole file
  with the platform default produces a merge conflict on every line for the next session.
  Open with `newline=''` or patch line by line.
- **Resolve a `package.json` conflict by merging the `scripts` object, never by taking a
  side.** The conflict is almost always the one `version` line, and every way of taking a
  whole side - `--ours`, `--theirs`, a regex that keeps one half - takes the whole file with
  it. **Taking a side silently deletes a worker's script entry**, and it is found only when
  someone runs a command that no longer exists. After
  resolving, assert that every script every parent of the merge had is still present.
- **Merge a worker branch into the trunk with `--no-ff`, always.** A worker merges the
  trunk before pushing, so its tip is often a merge commit; merging that fast-forward makes
  **the branch's line the trunk's first-parent line**, and every version the trunk carried
  between the branch point and now falls off it. That silently rewrites what the trunk is
  recorded as having shipped: real builds become versions the trunk never carried, and a
  guard that checks cited versions then forces a worker to reword comments that were
  **true**. A check reading a corrupted
  history is worse than no check, because it argues. `--no-ff` costs one commit and keeps
  the trunk's line the trunk's.
- **Name the build a live run depends on.** A worker cannot see what the owner loaded; the
  packet for a live run states the `dist` path and commit the owner is to load.
- **Never remove a worktree that holds a junction with `--force`.** A junction to the main checkout's `node_modules` is followed by the removal and empties the main checkout (recoverable only by reinstalling, for example with `npm ci`). Delete the junction first, then remove the worktree; better, have workers use `npm ci` in their worktree instead of a junction.
- **Code can go to a worker in an isolated worktree** (`writes: worktree`). The conductor
  stays responsive when it dispatches and merges rather than implements; keep its own turns
  short.

## Research and design threads: clarify, then hand back

A thread that researches or designs something is **not** a
conductor and does not dispatch. Its job ends with a **decided** specification, and it hands
that to the conductor. Whether it then also builds the thing is a separate instruction the
owner gives; what it must never do is hand over an undecided one.

**Every open decision is settled with the owner before the handover, not after it.** A
conductor that has to stop and ask has either already dispatched work against a guess, or is
sitting idle waiting on an answer the design thread could have had an hour earlier. Worse, the
owner ends up answering the same question twice, to two agents, from two framings, which is how
a decision drifts without anybody noticing.

**Asking.** Ask all decisions at once, at the end, in the format of a card's Open questions
(numbered, each with `Recommended:`; `SMART-RULE-0010`).

**Recording.** The answers go in the canonical specification, in its own decisions section,
with the date and the word *accepted*. The proposal or artifact is updated to match, so the
drawing and the spec cannot disagree. The conversation is not the record.

**Say what the answers changed.** Some answers confirm the proposal and some replace it. The
conductor will read the spec's own tables and prose, which may still describe the superseded
plan unless it is corrected in the same pass - so correct it, and then say out loud, in the
handover, which decisions changed the design rather than confirming it. This is the part that
is easiest to skip and most expensive to miss.

**A decision the owner deliberately leaves open is flagged, never implicit.** Name it in the
handover, say who decides it and when it has to be decided by. "Raise it if it reads wrong once
built" is a legitimate answer; silence is not.

**The task record is the machine-readable signal**, and a conductor should be able to tell from
`/memory/tasks/` alone whether something is dispatchable:

| The design thread is | `status` | `waiting_on` |
| --- | --- | --- |
| still designing | `in_progress` | `null` |
| waiting on the owner | `waiting` | the decisions, named, with the section that holds them |
| done, and it is the conductor's | `ready` | `null` |

**The handover prompt** names the files and not their contents (the same rule as *Handover
between conductor threads* below): the bootstrap, the specification, the task, the proposal
link, the decided answers in one block so they are not re-asked, the order of increments, the
constraints specific to this work, and what done looks like. It also carries whatever
housekeeping the next thread would otherwise discover the hard way - stale worktrees, merged
branches, the current version.

## The conductor reads results, not sources

The conductor's context is for coordination (`SMART-RULE-0024`, proposed amendment in
`PROPOSAL-conductor-stays-small`). It writes packets, reads result records, routes them, reviews
diffs, merges, writes the shared files and commits. What fills a context is reading sources and
tool output, and the moment a conductor decides a task is "small enough to do myself" it spends
more context on that one detour than on ten dispatches. So:

- a source file, a transcript, a log, a page, a tool's long output: a worker reads it and returns
  a compressed result, however small the job looks;
- the conductor itself reads only packets, results, diffs it is about to stage, and the shared
  files it owns;
- when it does read a source, the run's log entry says which and why, and the context size
  recorded on the run shows what it cost.

A conductor that conducts grows by roughly ten to twenty thousand tokens per worker cycle and
lives for days at a size where its judgement is still good. That, not the guard rail below, is
what keeps a thread alive.

## When to stop dispatching

The guard rail (`SMART-RULE-0019`, proposed amendment): the conductor reads its context size
from the host before every dispatch (hosts/ says how), states it in the dispatch line
(`Dispatching 3 workers · context 131k`), and passes it to the script, which refuses past the
thresholds. The thresholds are in tokens because quality falls with the length of the context,
not with how full the window is; a 1 000 000-token window is headroom, not a budget.

| Context size | What the conductor does |
| --- | --- |
| below 75 % of the window | dispatches normally |
| from 75 % | **drains**: no new run; workers in flight finish; merge their results; checkpoint; handover prompt |
| from 90 % | no new packet and no new stage of its own work until the checkpoint is committed |
| any compaction | a missed checkpoint: re-read the bootstrap files and `## Handover`, checkpoint, commit, `checkpoint-done`, tell the owner |

- `new-run` is refused from 75 % of the window, `new-packet` from 90 % (the window is
  `context_window_tokens` in `/memory/skills/repository-preflight/config/context-guard.json`,
  1 000 000 when unset; every refusal names the window it used), both while a compaction marker
  exists (`/temp/conductor/compacted/<session_id>.json`, written by the host's pre-compaction
  hook). The owner, and only the owner, overrides a refusal for a named run or packet with
  `--owner-override "<reason>"`; the reason is recorded in the run.
- Reaching a threshold is a finding: the conductor was reading sources. Say so in the log entry.
- On a host with no reading, pass `--context-unknown "<reason>"` and drain at the first
  compaction or after the fourth run in the thread, whichever comes first.
- `close-run` records the context size too. The pairs (open, close) on every run are the data
  the thresholds are tuned from; never adjust them by feel.

**Draining**: stop opening runs; let the workers in flight finish; validate, route, merge and
commit their results; write the checkpoint (next section); give the prompt. A worker that cannot
finish in time is left running and named under `## Handover` with its packet and result file;
the successor reads the result file when it appears (a completion notice reaches only the thread
that launched it, so the successor polls the file, not the host).

## Team threads and the scrum master

Trial under `PROPOSAL-conductor-stays-small` (the proposed rule *Work moves between threads
through cards*). Several threads share one body of work through the board, not through runs:

- **The scrum master** is one long-lived thread with a tiny context. It owns the boards,
  priorities and the owner's questions, assigns cards to teams, and watches work in progress.
  It never reads code, dispatches workers or reviews work.
- **A team thread** is a conductor, as this skill describes, for the cards of one team (a
  project or an area). It pulls a card, dispatches the workers it needs, reviews, merges to its
  project's branch and closes the card. It works in its own session copy (`SMART-RULE-0038`).
- **A card** is a task record with a `team`. Taking one: `python shared/skills/tasks/scripts/tasks.py
  claim TASK-2026-NNNN --by "<session name>"` sets `claimed_by`, `claimed_at` and
  `status: in_progress`; commit that record on its own and push. A conflict on that push means
  another thread took it first: pull, drop the claim, take the next card. Leaving one:
  `tasks.py release TASK-2026-NNNN` or completion clears the claim.
- **Work in progress is limited** to `tasks.wip_limit` cards per team (two to start). The board
  shows each team's count against the limit; the scrum master assigns no card past it.
- **Waking a team thread.** A thread acts only on a turn. The scrum master messages it when a
  card of its team becomes ready (on Claude Code desktop, sessions on one machine can message
  each other), or the thread checks the board itself in one short turn every twenty to thirty
  minutes; never faster, and a thread that finds nothing ready writes nothing.
- **Handover inside a team** is the ordinary one below; the cards are the substance. The
  successor claims the team's in-progress cards again under its own session name.
- The `## Handover` of `/memory/projects/brain-development/STATE.md` names the scrum master and
  each live team thread with its team, so a new thread can tell which role is free.

Start with two teams and measure (cards closed per day, context sizes at open and close, merge
conflicts, owner interruptions) before adding a third.

## Handover between conductor threads

The prompt is a pointer; the files are the substance. Ten minutes, not an hour. Drain first
(*When to stop dispatching*): a handover with workers in flight hands the successor a wait it
cannot see.

**Leaving a thread (the conductor):**

1. Read the clock in the owner's home zone (`timezone` in `/memory/OWNER.md`) with Python, for
   example `python -c "from datetime import datetime; from zoneinfo import ZoneInfo;
   print(datetime.now(ZoneInfo('<zone>')).isoformat(timespec='seconds'))"`, never with `date`:
   Git Bash on Windows can ignore `TZ` and print UTC under the home offset. Every stamp comes from it.
2. Update the owning node's `STATE.md` under `## Handover`: active conductor and other live
   sessions, method in one line, what is in flight (runs and packets, pending result files,
   branches, builds and the folder the owner loaded), owner steps outstanding, open
   decisions, and one line per other node pointing at its own `## Handover`.
3. Regenerate `/memory/tasks/STATE.md` if a task changed; run preflight; commit; push.
4. Write the three-line prompt under `## Handover prompt` in
   `/memory/projects/brain-development/STATE.md` and repeat it last in the reply. It names files and
   the next action, nothing else.

**Arriving in a thread (the successor):**

1. Read `/CONTRACT-CORE.md`, `/RULES-CORE.md`, `/memory/OWNER.md`, `/memory/RULES.md`, then the `## Handover` of
   `/memory/projects/brain-development/STATE.md` and the `## Handover` sections it points to. That is
   the whole bootstrap; do not re-derive the position from logs, transcripts or git.
2. Check the live facts the Handover cannot promise: `git log -1` on the branches it names,
   `grep -l "status: open" /temp/delegation/runs/*/RUN.md`, and the session list for a running
   conductor. Ten commands at most.
3. If an active conductor is named for the work you were given, ask the owner which thread
   continues before dispatching anything. Otherwise write yourself into `## Handover` as the
   active conductor and start on the next action.

## After an outage

When the connection to the model drops, every worker in flight stops, and nothing starts it
again: a run left unattended overnight can lose the night. So a conductor that dispatches a run
it will not watch – the owner away, the thread left to finish on its own – first writes into its
`## Handover` entry each packet in flight with its dispatch prompt (`delegation.py
dispatch-prompt` prints it). Whoever resumes, the same thread or a successor, runs
`grep -l "^status: pending" /temp/delegation/runs/<run>/*.result.md` to list the results that
never came back, and dispatches each of those packets again, unchanged. A
scheduled check that does this by itself waits for a second lost run (see *Deferred by design*:
the brain has no scheduler).

## Deferred by design

Recorded so the next reader does not re-propose them without new evidence: a durable queue with
leases and claims, a model and worker registry with cost and health, a scheduler, cost-based
routing, recursion beyond depth one, write-enabled workers outside isolated worktrees, and any
alignment with external agent-to-agent protocols. Each needs a runtime the brain does not have
or a measured trial that has not yet been run. The governing rule is `SMART-RULE-0024` in
`/RULES.md`.
