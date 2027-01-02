---
id: PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules
title: Any thread may speak to the owner, delegation gets lighter, and the brain raises a rule that no longer earns its place
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: draft
owner: brain-owner
created: 2027-01-02T20:40:14+10:00
updated: 2027-01-02T20:40:14+10:00
rule_id: null
accepted_by: null
accepted_at: null
implemented_at: null
target_files:
  - /.claude/agents/design-worker.md
  - /.claude/agents/test-writer.md
  - /RULES-CORE.md
  - /RULES.md
  - /rules/conducting.md
  - /rules/node-files.md
  - /rules/software-checks.md
  - /shared/skills/README.md
  - /shared/skills/delegate-work/SKILL.md
  - /shared/skills/delegate-work/references/slices.md
  - /shared/skills/delegate-work/scripts/cards.py
  - /shared/skills/delegate-work/scripts/delegation.py
  - /shared/skills/delegate-work/scripts/packet_text.py
  - /shared/skills/delegate-work/scripts/tests/test_no_paper_check.py
  - /shared/skills/delegate-work/scripts/tests/test_slice_docs.py
  - /shared/skills/delegate-work/scripts/waves.py
  - /shared/skills/delegate-work/templates/worker-brief.template.md
  - /shared/skills/learning-maintenance/SKILL.md
  - /shared/skills/learning-maintenance/scripts/learning_views.py
  - /shared/skills/learning-maintenance/scripts/tests/test_learning_views.py
  - /shared/skills/owner-board/SKILL.md
  - /shared/skills/product-feedback/SKILL.md
  - /shared/skills/repository-preflight/SKILL.md
  - /shared/skills/repository-preflight/scripts/cleanup.py
  - /shared/skills/repository-preflight/scripts/rule_review.py
  - /shared/skills/repository-preflight/scripts/session.py
  - /shared/skills/repository-preflight/tests/test_background.py
  - /shared/skills/repository-preflight/tests/test_errors_first.py
  - /shared/skills/repository-preflight/tests/test_finish_questions.py
  - /shared/skills/repository-preflight/tests/test_rule_review.py
  - /shared/skills/repository-preflight/tests/test_session.py
  - /shared/templates/memory-skeleton/projects/README.md
  - /shared/templates/memory-skeleton/projects/brain-development/STATE.md
---

# Any thread may speak to the owner, delegation gets lighter, and the brain raises a rule that no longer earns its place

## Plain-language summary

What will be different for the owner and for agents:

1. **One conductor per area ends.** `SMART-RULE-0048` is retired. Any thread may talk to the owner,
   a thread that another thread started included. No thread asks "which thread continues" any more,
   and the register of live conductors is no longer kept. Three things stay, under other rules:
   what one thread learns that another needs goes into a file first; no other session is started
   unless the owner asks for one in words; the checklist before a push stays whole.
2. **Delegation gets lighter.**
   - A single worker needs no written packet (the written order a worker gets: its task, the
     paths it may write and how its change is checked): the prompt says that it is a worker,
     which paths it may write and how its change is checked. Every limit on workers still holds
     for it: it does not commit, uses no credentials and touches no outside system.
   - **A packet becomes optional for a single worker only.** Two or more workers at once still
     get packets, because each needs its write paths fixed in writing, so that no two change the
     same file. This is narrower than the words "packets become optional"; the wider reading is
     the owner's to choose (second choice below).
   - The paper check of a development card becomes optional. A development card is the written
     design a build starts from; its paper check is a second model reading it before anything is
     built. **What that gives up:** in the brain's own trials that reading found most of a
     design's faults before any code was written. A card whose current text was checked and
     failed is still refused: what is lifted is a check that was not made, not one that failed. A card built without the check is still checked for form, still frozen at the
     moment its packets are written, still built tests first when it touches stored data, logins,
     money, credentials or personal data, and each packet says why the check was skipped. These
     checks are made by the script when a packet is written. A single worker started without a
     packet is bound by the same rules, but no script enforces them for it.
   - The delegation skill stops telling a conductor to plan waves (groups of packets started
     together). Cards, the ladder of models for workers, the two worker roles that serve a card
     (the design worker and the test writer) and what workers may not do stay as they are.
3. **The brain raises a rule that no longer earns its place.** Three working parts, not a sentence:
   - A finish of a session that wrote to the brain first prints three questions and merges
     nothing until the agent runs it again and says it has answered them. The copy is still open
     then, so a yes is written down and travels with the same finish. The script checks that the
     agent says so, not the answers.
   - The same step names a model that made the session's commits and that the rule test has never
     run on.
   - The weekly review lists the candidates with their evidence.

   The agent writes at most one such line per reply and never changes a rule itself.

What the owner should know before the yes:

- **Every finish becomes two commands.** The first asks and stops; the second, with `--answered`,
  finishes. Nobody asked for this step. It is there because a question that waits to be noticed is
  not answered, and because the finish may run in the background, where nobody reads what it
  prints. The other way is to ask only in the weekly review (first choice below).
- **Who is asked.** Only a session that writes to the brain's own repositories. Work that stays in
  a project repository is not asked, and neither is a thread that only answers, nor a brain that
  has no memory, where a yes could not be recorded.
- **Which models are seen.** Only tools that write a `Co-Authored-By` trailer into their commits.
  A tool that writes none is never seen.
- **The rule test cannot run today** in the brain this was prepared in. The rule test (the owner's
  evaluation harness) is the set of scenarios that fresh agents run against the rules; there it
  has not been brought up to the current contract. So "as the AI models change" is for now one
  line, once for each model, that the model is untested; no run is offered.
- **Nothing suggests dropping a hard limit until the rule test has run.** A hard limit is a rule
  whose breach a script refuses, or a rule that says "never" about credentials, money, personal
  data, a write to an outside system or a deletion.
- **Order.** This proposal is applied after `PROPOSAL-hook-and-finish-repairs`, and its code is
  made on top of that one's. If that one is not accepted, this proposal's code is made again on
  `main` and shown again.

Three choices for the owner go with this proposal:

1. The finish asks in two steps, as written here (suggested), or the three questions are asked
   only in the weekly review.
2. A packet is optional for a single worker only, as written here (suggested), or for any number
   of workers.
3. The paper check is optional for every card, as written here (suggested), or stays required
   for a card that is built examples first: one that touches stored data, logins or permissions,
   money, credentials or personal data.

## What kind of change this is

Read `/CONTRACT.md` first. This proposal retires `SMART-RULE-0048` and amends `SMART-RULE-0009`,
`SMART-RULE-0014`, `SMART-RULE-0019`, `SMART-RULE-0024`, `SMART-RULE-0036` and `SMART-RULE-0049` in
`/RULES.md`. The contract does not change, and no contract version is named. It supersedes
`PROPOSAL-one-conductor-per-area` and the part of `PROPOSAL-promote-owner-rules` that created
`SMART-RULE-0048`. The code and skill text that go with the rules are ordinary changes under
CONTRACT §13.2; they are put to the owner in the same exact change set, because the amended
`SMART-RULE-0036` names what the code does. No owner-layer file is a target: the one line of an
owner layer that points to `SMART-RULE-0048` is carried by the owner-layer half of
`PROPOSAL-decide-do-list`.

## Current problem

Figures from one owner's brain, from a review made there on 31 December 2026:

- **The rule no longer matches how that owner works.** `SMART-RULE-0048` gives each area one
  conductor thread as the owner's only conversation. On 30 and 31 December 2026, 43 threads were
  started there, each with a prompt from the owner; none asked which thread continues, and the
  register the rule asks for was last written on 30 November 2026. No script reads the rule or its
  two owner-profile fields.
- **Delegation asks for paperwork that most runs did not need.** Of 581 delegation runs there,
  405 held one packet (70 %) and 201 were never closed (35 %).
- **A rule that waits to be noticed does not fire.** In a trial in that brain on 7 November 2026,
  0 of 3 fresh agents recorded a fault they had worked round, though each had read the rules
  whole. So a sentence that says "suggest changes" would not be acted on.
- **A model change went unnoticed.** The rule test last ran there on 7 November 2026. A model
  first seen in the commit trailers on 22 December 2026 has never been tested.

In the mechanics themselves: the delegation skill's normal order sends every build through
`next-wave`, whose reference file (`references/slices.md`) runs to 3,220 words.

## Exact changes

The exact change set is one patch file, stored beside this proposal:
`/governance/proposals/any-thread-may-speak-and-the-brain-raises-stale-rules.patch`, 29 files,
SHA-256 1cab839e5b572294a160ab96c0daa820ed8f6e5da0c8e74aaaafc45eb60788ea. It was made with
`git diff` in the order this round applies the proposals – on the mechanics at commit `eaa9354`
after the patches of `PROPOSAL-knowledge-checked-going-in`, `PROPOSAL-hook-and-finish-repairs`
and `PROPOSAL-decide-do-list` – and applies there with `git apply --index`. Of the three it needs
only the second: it also applies where that patch alone is applied. The new test files are part
of the patch. The generated files
(`/RULES-CORE.md`, `/rules/conducting.md`, `/rules/node-files.md`, `/rules/software-checks.md`) are
not in the patch: `core.py build` rebuilds them in the same commit.

The checksum is that of the file as Git stores it, with LF line endings. Where a checkout has
converted the line endings (Windows with `core.autocrlf`), the file there has other bytes and
does not apply; Git's own copy is read instead, for the checksum and for `git apply --index`:
`git show HEAD:governance/proposals/any-thread-may-speak-and-the-brain-raises-stale-rules.patch`.

Sections A to D quote every changed rule text in full, as it stands and as proposed. Section E
quotes the skill text that carries meaning and says what the rest of the patch does. Line numbers
are those of `/RULES.md` as it stands just before this proposal in that order. The change sets of
`PROPOSAL-knowledge-checked-going-in` and `PROPOSAL-decide-do-list` move no line of it; without
`PROPOSAL-hook-and-finish-repairs` every number above 806 is 8 lower.

### A. `SMART-RULE-0048` is retired

#### 1. The rule's section is removed (lines 813 to 845)

Current, removed whole:

```markdown
## SMART-RULE-0048 – One conversation with the owner

- The owner's work is divided into areas, each with its own lifecycle, node and data: for example
  strategy and finance, a product, and operations in external systems. `/memory/OWNER.md` names
  the areas in `conductor_areas`; without that field there is one area. Each area has one
  conductor thread, the owner's one conversation for that area: it answers the owner, puts every
  question of its area to the owner, and gets work done through workers (`SMART-RULE-0024`). At
  most one live conductor per area, and no more areas than `conductor_areas` names. The
  `## Handover` of `/memory/projects/brain-development/STATE.md` names every live conductor with
  its area and the time it took over; a new thread that finds a live conductor for its area asks
  the owner which thread continues before dispatching anything. A fact one area learns that
  another needs is written to the brain's files (the node that owns it), never passed from one
  thread's context to another.
- Within an area, for a task that will take more than a day and passes several of the owner's
  gates, the conductor may start a team session: a separate agent session that conducts that one
  body of work with its own workers (a team thread, `SMART-RULE-0043`). At most `team_sessions_max`
  in `/memory/OWNER.md` run at once across all areas, two when it is not set. A team session never
  puts a question to the owner and never starts another session; it sends its questions and
  results to its area's conductor, who asks the owner in the conversation. The conductor archives
  a team session the day it hands back. No other session is started unless the owner asks for one
  in words, or a rule names it.
- The conductor routes; the owner does not have to. When the owner raises a topic that belongs to
  another area, the conductor says so in its first reply, names the area, and offers to start or
  hand to that area's session (the host's offer, where it has one) before doing anything beyond
  answering a quick question. It never carries another area's work on because the owner happened
  to raise it here, and it never leaves the owner to work out which lane a topic belongs to.
- Every packet that changes code carries the pre-merge checklist: the tests `SMART-RULE-0049`
  names, the code map check, the build, the version and release-note checks, unique migration
  names, and a safe fallback when a read fails. The conductor runs the checklist again on the
  merged tree before each push, with the tests `SMART-RULE-0049` gives the conductor. A push goes
  only after the checks pass, and CI results are read after each push, before the next merge.
- When the conductor's context reaches its checkpoint (`SMART-RULE-0019`), it hands over to one
  successor conductor and stops. The successor is the only thread the owner talks to.
```

What happens to each part:

| Part of the rule | What happens |
|---|---|
| Areas, one conductor per area, the register, "which thread continues" (bullet 1) | Goes |
| "A fact one area learns that another needs is written to the brain's files …" (bullet 1, last sentence) | Stays, in `SMART-RULE-0024` (change 8), with "area" changed to "thread" and "first; a message may point to the file and never replaces it" in place of "never passed from one thread's context to another" |
| Team sessions and their limit; "a team session never puts a question to the owner" (bullet 2) | Goes. A session that another thread started may speak to the owner |
| "A team session … never starts another session" (bullet 2) | Covered by the sentence two rows below, which binds every thread |
| "The conductor archives a team session the day it hands back." (bullet 2) | Stays, in `SMART-RULE-0024` (change 8), as "The thread that started a session archives it the day it hands back." |
| "No other session is started unless the owner asks for one in words, or a rule names it." (bullet 2, last sentence) | Stays, in `SMART-RULE-0024` (change 8), word for word |
| The conductor routes between areas (bullet 3) | Goes |
| The pre-merge checklist (bullet 4) | Stays whole, in `SMART-RULE-0049` (change 10) |
| One successor conductor; "the only thread the owner talks to" (bullet 5) | Goes. The handover itself is `SMART-RULE-0019` |

#### 2. The index (line 22 and line 73)

Current, line 22:

```markdown
`SMART-RULE` identifiers, in number order. The next new mechanics rule takes the number after the highest one listed here.
```

Proposed:

```markdown
`SMART-RULE` identifiers, in number order. The next new mechanics rule takes the number after the highest one listed here. Retired, never reused: `SMART-RULE-0048` (one conversation with the owner; what stays of it is in `SMART-RULE-0024` and `SMART-RULE-0049`).
```

Current, line 73, removed:

```markdown
| `SMART-RULE-0048` | One conversation with the owner | this file; `team_sessions_max` in `/memory/OWNER.md`; `/shared/skills/product-feedback/` | a conductor thread starts or hands over, the owner raises another area's topic, before starting a team session, before pushing merged code |
```

#### 3. The pack table (line 96 and line 103)

Current, line 96:

```markdown
| `/rules/conducting.md` | before delegating work to another agent or running more than one session or worker; working cards between threads; a conductor thread starts or hands over; the owner raises another area's topic; before pushing merged code; a review finding is answered by a fix rule, or a third review round fails on one area; before a model does a kind of work whose results are not each reviewed, or a new model or worker route is tried | `SMART-RULE-0024`, `SMART-RULE-0037`, `SMART-RULE-0043`, `SMART-RULE-0048`, `SMART-RULE-0050`, `SMART-RULE-0051`, `SMART-RULE-0052` |
```

Proposed:

```markdown
| `/rules/conducting.md` | before delegating work to another agent or running more than one session or worker; working cards between threads; a review finding is answered by a fix rule, or a third review round fails on one area; before a model does a kind of work whose results are not each reviewed, or a new model or worker route is tried | `SMART-RULE-0024`, `SMART-RULE-0037`, `SMART-RULE-0043`, `SMART-RULE-0050`, `SMART-RULE-0051`, `SMART-RULE-0052` |
```

Current, line 103:

```markdown
| `/rules/software-checks.md` | deciding which tests to run, as a worker or a conductor; creating a code repository or giving one its remote; setting up or changing a code repository's CI, checks, test runner or pre-push hook; a check fails or is slow | `SMART-RULE-0042`, `SMART-RULE-0049` |
```

Proposed:

```markdown
| `/rules/software-checks.md` | deciding which tests to run, as a worker or a conductor; before pushing merged code; creating a code repository or giving one its remote; setting up or changing a code repository's CI, checks, test runner or pre-push hook; a check fails or is slow | `SMART-RULE-0042`, `SMART-RULE-0049` |
```

#### 4. `SMART-RULE-0014`, third bullet (line 146)

A worker may now be named in a prompt (change 8), and it still never commits.

Current:

```markdown
- In a shared worktree each piece of work is committed by the agent that was given it whole: the primary agent commits its own work, and a subagent started without a work packet commits the piece it was given (`SMART-RULE-0024`). A worker started with a packet never commits; it reports every changed path and validation result to its conductor, which commits. No agent assumes that another will commit without that handoff.
```

Proposed:

```markdown
- In a shared worktree each piece of work is committed by the agent that was given it whole: the primary agent commits its own work, and a subagent that is not a worker commits the piece it was given (`SMART-RULE-0024`). A worker never commits; it reports every changed path and validation result to its conductor, which commits. No agent assumes that another will commit without that handoff.
```

#### 5. `SMART-RULE-0009`, the bullet on the finish (line 162)

Three things change in it. The command: after this proposal `session.py finish <name>` asks and
stops, so the always-read rule names both steps. The flag `--background` goes from the sentence:
after `PROPOSAL-hook-and-finish-repairs` the finish goes to the background by itself in a thread
for which the per-prompt hook has run, and waits by itself elsewhere. The last pointer names the
rule that now holds the checklist for a project repository's push. The rest of the bullet is
unchanged and stays true: the script finishes in the foreground where no per-prompt hook runs,
and `--foreground` is how an agent does so in the two other cases; the lines the finish prints
say so.

Current:

```markdown
- **In a brain repository the reply does not wait for the push.** Once a unit of work in the mechanics, the skill library or the memory is committed, the agent runs `session.py finish <name> --background` and gives its final response; the merge, the checks and the pushes run on in a process of their own. The per-prompt hook reports a finish that failed at the owner's next prompt; the agent opens that reply with the failure and repairs it before other work. No commit is made in a copy while its finish runs. The agent finishes in the foreground instead when the host has no per-prompt hook, when the reply says that something is released or ready for another person or another computer to pull, and when the owner asks. A project repository's push is not covered (`SMART-RULE-0048`).
```

Proposed:

```markdown
- **In a brain repository the reply does not wait for the push.** Once a unit of work in the mechanics, the skill library or the memory is committed, the agent runs `session.py finish <name>`, answers what it asks (`SMART-RULE-0036`), runs it again with `--answered`, and gives its final response; the merge, the checks and the pushes run on in a process of their own. The per-prompt hook reports a finish that failed at the owner's next prompt; the agent opens that reply with the failure and repairs it before other work. No commit is made in a copy while its finish runs. The agent finishes in the foreground instead when the host has no per-prompt hook, when the reply says that something is released or ready for another person or another computer to pull, and when the owner asks. A project repository's push is not covered (`SMART-RULE-0049`).
```

#### 6. `SMART-RULE-0009`, the bullet "The answer comes first", two lines (lines 167 to 168)

The command it names in brackets would ask and stop; without the flag it is the first step of the
finish.

Current:

```markdown
  committing; and starting the merge and push in the background (`session.py finish
  --background`). The turn ends with one closing line naming what was recorded and where, then the
```

Proposed:

```markdown
  committing; and starting the merge and push in the background (`session.py finish`).
  The turn ends with one closing line naming what was recorded and where, then the
```

The rule's other bullets are unchanged. "finishes each of them (`--keep`, in the background where
the bullet above allows it)" stays true: the line `session.py start` prints for such a copy names
the whole command.

#### 7. `SMART-RULE-0019`, one sentence and one bullet (line 332 and line 333)

The last sentence of the bullet on line 332 is removed; the rest of that bullet stays.
Current, removed:

```markdown
 The live conductors are named in the `## Handover` of `/memory/projects/brain-development/STATE.md`, and a new thread that finds one asks the owner which thread continues (`SMART-RULE-0048`).
```

The bullet on line 333. The question is gone, so the bullet is no longer an exception to it. "At
most one" goes with it: it bounded the exception, and as a plain sentence it would cap every
thread at one research worker, against `SMART-RULE-0024` and `SMART-RULE-0037`. The limits on the
worker stay.

Current:

```markdown
- The active-conductor question is not required for at most one bounded, read-only learning or public-research worker per thread under SMART-RULE-0028, within SMART-RULE-0024’s delegation budget. Workers use no credentials, take no external side effects and write only their separate result artifacts. This exception grants no product-editing, merging or canonical-integration authority.
```

Proposed:

```markdown
- A read-only learning or public-research worker under SMART-RULE-0028 counts within SMART-RULE-0024’s delegation budget. It uses no credentials, takes no external side effects and writes only its separate result artifact. This grants no product-editing, merging or canonical-integration authority.
```

#### Rules named with this subject that do not change

- `SMART-RULE-0038` names `session.py finish` and `--background`. Both sentences stay true: the
  script does what the rule says once the questions are answered, and the flag is still accepted.
- `SMART-RULE-0043` never cites `SMART-RULE-0048` or its two fields. Its scrum master still
  collects the owner's questions for a scrum and wakes team threads by message; the new bullet of
  change 8 allows both.
- `SMART-RULE-0037` uses "conductor" in the sense of `SMART-RULE-0024` – the thread that started
  the workers – and stands as it is.
- `SMART-RULE-0050` (a fix checked on paper before it is built) is a separate duty and is
  unchanged: only the paper check of a development card becomes optional.

### B. `SMART-RULE-0024`, amended once

The index row (line 49). Current:

```markdown
| `SMART-RULE-0024` | Delegated parallel work | this file; `/shared/skills/delegate-work/` | before delegating work to another agent; as a conductor, before reading a source rather than a result |
```

Proposed:

```markdown
| `SMART-RULE-0024` | Delegated parallel work | this file; `/shared/skills/delegate-work/` | before delegating work to another agent or starting another session; as a conductor, before reading a source rather than a result |
```

#### 8. Four bullets change and one is added; every other bullet stays word for word

**Third bullet** (lines 441 to 445). Current:

```markdown
- Delegate through `/shared/skills/delegate-work/`: a work packet that references canonical
  files rather than copying prose, and a result record the worker writes back. Packets and
  results are ephemeral instrumentation under `/temp/delegation/`, not task records. Work that
  must outlive the session is an ordinary task record (CONTRACT §9) with `waiting_on` and
  `next_review`.
```

Proposed:

```markdown
- Two or more workers at once are delegated through `/shared/skills/delegate-work/`: a work
  packet that references canonical files rather than copying prose, and a result record the
  worker writes back. For a single worker a written packet is optional: the conductor then says
  in the prompt that the agent is a worker, and names the paths it may write and, when code
  changes, the check level; the skill's section *A single worker without a packet* says what
  else the prompt holds. Every limit in this rule holds for that worker, and that prompt counts
  as its packet, here and in CONTRACT §1. Packets and results are ephemeral instrumentation under
  `/temp/delegation/`, not task records. Work that must outlive the session is an ordinary task
  record (CONTRACT §9) with `waiting_on` and `next_review`.
```

**Fourth bullet** (lines 446 to 450). The limits follow the worker, not the paperwork. Current:

```markdown
- A worker is an agent started with a work packet. An agent started without one – a host's
  subagent given a piece of the session's own work – is not a worker and does not take on the
  worker limits below: it does the whole job as the session would, including the state, log and
  task-list updates the work needs and the commit. A session that wants work done in parallel,
  or kept apart, uses a packet.
```

Proposed:

```markdown
- A worker is an agent started with a work packet, or told in its prompt that it is a worker.
  An agent started with neither – a host's subagent given a piece of the session's own work –
  is not a worker and does not take on the worker limits below: it does the whole job as the
  session would, including the state, log and task-list updates the work needs and the commit.
  A session that wants work done in parallel uses packets; one that wants a single piece of
  work kept apart uses a packet or such a prompt.
```

**Sixth bullet** (lines 452 to 466). Four places change: the paper check becomes optional and its absence
is recorded; examples first holds with or without it; the script's refusal is worded as it will
be; a single worker without a packet is held to the same. Current:

```markdown
- **A build starts from a card.** A packet at check level `ordinary` or `whole-build` builds
  from a development card: the surface, the contract, examples, what happens when each read or
  write fails, the sequences, the tests and what is out of scope. The conductor writes only the
  intent; a design worker who has read the code writes the card; a model other than its author
  checks it on paper, asking what fails if it is built exactly as written, before anything is
  built. A card that touches stored data, logins or permissions, money, credentials or personal
  data is built examples first: another worker turns its examples into failing tests before the
  build starts. The delegation skill holds the card's form and the Definition of Done a build
  result answers; its script refuses a build packet without a checked card and a build result
  without those answers, and a packet built without a card carries the reason. A `small` packet
  in one of those areas carries a short plan in the packet itself – what happens when each read
  or write fails, and the test – that the conductor approves; a worker whose work reaches one of
  them with neither a card nor a plan stops with status `blocked`. A card whose slices name each
  packet's write paths and fix every interface between them serves as the approved build plan of
  the budget below.
```

Proposed:

```markdown
- **A build starts from a card.** A packet at check level `ordinary` or `whole-build` builds
  from a development card: the surface, the contract, examples, what happens when each read or
  write fails, the sequences, the tests and what is out of scope. The conductor writes only the
  intent; a design worker who has read the code writes the card. A model other than its author
  may check it on paper, asking what fails if it is built exactly as written, before anything is
  built; that check is optional, and a packet whose card was not checked on paper carries the
  reason. A card that touches stored data, logins or permissions, money, credentials or personal
  data is built examples first, with or without that check: another worker turns its examples
  into failing tests before the build starts. The delegation skill holds the card's form and the
  Definition of Done a build result answers; its script refuses a build packet from a card that
  has not passed the form check, and a build result without those answers, and a packet built
  without a card carries the reason. A `small` packet in one of those areas carries a short plan
  in the packet itself – what happens when each read or write fails, and the test – that the
  conductor approves; a worker whose work reaches one of them with neither a card nor a plan
  stops with status `blocked`. A single worker without a packet is held to the same: its prompt
  names the card or carries the plan. A card whose slices name each packet's write paths and fix
  every interface between them serves as the approved build plan of the budget below.
```

**Ninth bullet**. Its last sentence moves into the new bullet below.

Current end of the bullet (lines 484 to 485):

```markdown
  conductor decides whatever it can, and puts to the owner only what stays unclear after that.
  Nothing in this rule limits what threads working on the same or related work tell each other.
```

Proposed end of the bullet:

```markdown
  conductor decides whatever it can, and puts to the owner only what stays unclear after that.
```

**New bullet**, directly after it. Proposed:

```markdown
- **Threads and the owner.** Any thread may speak to the owner and put its own questions to the
  owner, a session that another thread started included; a worker still reports to the thread
  that started it, in its result. A fact that another thread needs is written to the brain's
  files (the node that owns it) first, a worker's finding by the thread that started it; a
  message may point to the file and never replaces it. Otherwise nothing in this rule limits
  what threads working on the same or related work tell each other. A thread starts workers
  under this rule; no other session is started unless the owner asks for one in words, or a
  rule names it. The thread that started a session archives it the day it hands back.
```

**Waves.** The rule holds no instruction to plan waves: its last sentence on cards only allows a
card's slices to serve as a build plan, and it stays. The standing instruction is in the
delegation skill and goes there (section E).

### C. `SMART-RULE-0036`, amended

#### 9. A third bullet and the index row (lines 610 to 613 and line 61)

Current, whole rule:

```markdown
## SMART-RULE-0036 – Raise a rule that gets in the way

- When a rule blocks work that serves the owner's goals, or two rules conflict, the agent stops and puts it to the owner: the rule, what it blocks, the options and a recommendation. It never works around a rule quietly, in words or in code; changing what a validator accepts is changing a rule.
- Rules exist to support good outcomes. A rule that hinders them is changed deliberately, through a proposal the owner accepts (CONTRACT §13.2), not bent case by case.
```

Proposed, whole rule:

```markdown
## SMART-RULE-0036 – Raise a rule that gets in the way

- When a rule blocks work that serves the owner's goals, or two rules conflict, the agent stops and puts it to the owner: the rule, what it blocks, the options and a recommendation. It never works around a rule quietly, in words or in code; changing what a validator accepts is changing a rule.
- Rules exist to support good outcomes. A rule that hinders them is changed deliberately, through a proposal the owner accepts (CONTRACT §13.2), not bent case by case.
- Before it merges, `session.py finish` asks a session that writes to the brain whether a rule still earns its place – did a rule cost time for no gain, did the model do unprompted what a rule demands, can a newer model or tool do better? – and stops until it is run with `--answered`. It names a model not yet rule-tested. A yes is a learning record and one line to the owner, one per reply; the weekly review lists them with evidence (`SMART-RULE-0028`). The agent never changes a rule unasked, nor suggests dropping a hard limit without a test result.
```

What "a hard limit" and "the rule test" mean is not left to this proposal: it stands in the lines
the finish prints and in the preflight skill's text on those lines, both quoted in section E.

Index row. Current:

```markdown
| `SMART-RULE-0036` | Raise a rule that gets in the way | this file | always |
```

Proposed:

```markdown
| `SMART-RULE-0036` | Raise a rule that gets in the way | this file; `/shared/skills/repository-preflight/`; `/shared/skills/learning-maintenance/` | always |
```

### D. `SMART-RULE-0049` takes the pre-merge checklist

#### 10. A new bullet directly before "Rolling push." (line 880) and the index row (line 74)

Proposed, new:

```markdown
- **The pre-merge checklist.** Every packet that changes code carries the pre-merge checklist: the tests this rule names, the code map check, the build, the version and release-note checks, unique migration names, and a safe fallback when a read fails. A session that changes code without a packet runs the checklist itself. The conductor runs the checklist again on the merged tree before each push, with the tests this rule gives the conductor. A push goes only after the checks pass, and CI results are read after each push, before the next merge.
```

It is the fourth bullet of `SMART-RULE-0048` word for word, with "`SMART-RULE-0049`" written as
"this rule" twice, and one sentence added for work without a packet (change 8 makes that
possible). It stays whole because a project repository without a list of its own relies on it.

Index row. Current:

```markdown
| `SMART-RULE-0049` | Fast project checks without reduced coverage | this file | deciding which tests to run, as a worker or a conductor; setting up or changing a code project's checks, CI, test runner or pre-push hook; a check is slow |
```

Proposed:

```markdown
| `SMART-RULE-0049` | Fast project checks without reduced coverage | this file | deciding which tests to run, as a worker or a conductor; before pushing merged code; setting up or changing a code project's checks, CI, test runner or pre-push hook; a check is slow |
```

### E. Code and skill text (in the patch)

#### 11. What the finish prints, and the preflight skill's text on it

`session.py finish <name>` without `--answered`, for a copy that holds at least one commit its
base does not, prints these lines and stops with exit code 3. They come from the new module
`scripts/rule_review.py`:

```text
before this finish merges anything, answer for this session (SMART-RULE-0036):
  1. did a rule cost time and change nothing in the result?
  2. did you do by yourself what a rule demands, so that the rule added nothing?
  3. can a newer model or tool do something better than the brain does it now?
  a yes: write a learning record with `rule_candidate:` in its front matter (SMART-RULE-0028), rebuild the learning views (learning_views.py build) and commit both in this copy now; in the reply, one line to the owner that names the rule or the way, what it cost and how likely that is again, high, medium or low impact, and what you suggest (SMART-RULE-0028). One such line per reply in all, a model line included; the rest goes only into learning records. Three times no: say nothing about it. Never change the rule yourself.
  never suggest dropping a hard limit before the rule test has a result for it. A hard limit is a rule whose breach a script refuses, or a rule that says "never" about credentials, money, personal data, a write to an outside system or a deletion. The rule test is the owner's evaluation harness: scenarios that fresh agents run against the rules; /memory/skills/repository-preflight/config/rule-test-models.json says where it is kept (`harness`) and whether it can run today (`ready`).
nothing is merged yet. Commit what the answers need in this copy, then run the same command with --answered. To wait for the merge, the checks and the pushes – when the reply says that something is released or ready to pull, or when the owner asks (SMART-RULE-0009) – give it --foreground as well, in place of --background.
```

For each model that made the session's commits and is in no list, one more line stands before the
last one:

```text
model not yet rule-tested: <model> made this session's commits and is in no list of /memory/skills/repository-preflight/config/rule-test-models.json. Write it under `offered` in that file and commit that in this copy now; in the reply, tell the owner and say that the rule test must be brought up to date before it can run on it (a run goes under `tested`, a no under `declined`, a name that is not a model under `ignore`).
```

When the list says `"ready": true`, the middle of that line reads "tell the owner and offer to run
the rule test on it".

`/shared/skills/repository-preflight/SKILL.md`, section *One working copy per session*, gains this
bullet after the bullet on `finish --foreground`. Proposed, new:

```markdown
- **`finish` asks first (`SMART-RULE-0036`).** A finish of a copy that holds a commit its base does
  not, run without `--answered`, prints the lines of `scripts/rule_review.py` and stops with exit
  code 3: nothing is merged and no background job is started, so the copy still takes commits. The
  agent answers, commits in the copy what an answer needs, and runs the same command with
  `--answered`, which finishes as this section describes. Every finish of a session that wrote is
  therefore two commands. Nothing is asked inside the background job, of a copy without a commit
  of its own, where there is no copy, or in a brain without a memory, where a yes could not be
  recorded. The command `start` prints for a copy another thread left carries `--answered`,
  because that thread cannot be asked. What is printed:
  - **Three questions.** Did a rule cost time and change nothing in the result? Did the agent do
    by itself what a rule demands, so that the rule added nothing? Can a newer model or tool do
    something better than the brain does it now? A yes is a learning record with `rule_candidate:`
    in its front matter (`SMART-RULE-0028`, `/shared/skills/learning-maintenance/`), committed in
    the copy with the rebuilt learning views before the second command, and one line to the owner
    in the reply that names the rule or the way, what it cost and how likely that is again, high,
    medium or low impact, and what the agent suggests (`SMART-RULE-0028`). One such line per reply
    in all, a model line included; three times no says nothing. The agent never changes the rule
    itself.
  - **The two terms of the rule.** *A hard limit* is a rule whose breach a script refuses, or a
    rule that says "never" about credentials, money, personal data, a write to an outside system
    or a deletion. *The rule test* is the owner's evaluation harness: scenarios that fresh agents
    run against the rules. No agent suggests dropping a hard limit before the rule test has a
    result for it.
  - **A model the rule test has not run on.** The step reads the `Co-Authored-By` trailers of the
    commits the copy holds and its base does not, and names each model that is in no list of
    `/memory/skills/repository-preflight/config/rule-test-models.json`: `tested`, `offered` and
    `declined` (each entry a model and a date) and `ignore` (co-authors that are not models).
    `harness` in that file says where the owner keeps the rule test, and `ready` whether it can
    run today. The agent writes the model under `offered`, commits that in the copy and tells the
    owner; it offers a run only when `ready` is true, and otherwise says that the rule test must
    be brought up to date first. Names are compared without the address, without a bracketed
    suffix and without regard to case. The list is read from the copy and from the base branch as
    last fetched, `ready` from the copy's own list when that list says true or false, else from
    the base branch; a missing or unreadable list counts as empty, and the line says so.
  - **What this step does not see.** A tool that writes no `Co-Authored-By` trailer, a thread that
    works only in a project repository, and a thread that only answers.
```

In the same section the usage line gains `[--answered]`, and the bullet on the `waiting:` lines
says that their command carries `--answered`.

#### 12. `session.py` and its tests

- `main()` asks first, through `rule_review.ask`, and only then decides between the background and
  the foreground. Nothing is merged and no job is started when it asked.
- The command the background job runs carries both flags, `--foreground` and `--answered`.
- `session.py start` now ends: "finish with: … `finish <name>` (it asks first, SMART-RULE-0036;
  then the same command with --answered)". Its `waiting:` line for a copy another thread left
  names `finish <name> --keep --answered`, because that thread cannot be asked.
- `session.py` grows from 777 to 784 lines, of the 800 `SMART-RULE-0041` allows; the questions and
  the model check are in the module of their own.
- Three existing test files change so that their finishes pass `--answered`. Against the tests as
  `PROPOSAL-hook-and-finish-repairs` leaves them: `test_session.py`, lines 120 and 122 (the helper
  `finish`: its docstring and its flags); `test_background.py`, line 208 (the helper
  `background_finish`), line 226 (the helper `finish_with`) and one assertion added after line 239
  (the job's command holds `--answered`); `test_errors_first.py`, line 152. No assertion of that
  proposal's tests is removed or weakened.
- New tests: `test_rule_review.py` (18) and `test_finish_questions.py` (9).
- `rule_review.py` asks nothing in a brain without a memory (CONTRACT §1 has such a brain work on
  the mechanics only, and a learning record or the list of models would have no home), and takes
  `ready` from the copy's own list when the copy holds one, so that a `false` written in this
  session is not outvoted by a `true` on the base branch.

#### 13. The weekly review (`learning_views.py`, the learning-maintenance skill)

`learning_views.py candidates` prints every learning record that has `rule_candidate` (a rule
identifier, or the way of working in words) and no `rule_candidate_answer`, by rule, with its
evidence and review status and its path. While there is at least one, the learning index and board
carry one line with the count, so that task entry meets it; without candidates the generated views
do not change. The skill's text names the two record fields, the command, and what the weekly
review does with it: it shows each candidate with its risk, impact and suggestion, names the models
under `offered` that have no run yet, and writes the owner's answer on the record.

#### 14. Delegation: the skill text and the script

`/shared/skills/delegate-work/SKILL.md` gains this section before *Development cards*. Proposed, new:

```markdown
## A single worker without a packet

For one worker the packet is optional; two or more at once get packets (`SMART-RULE-0024`, which
says what the prompt names). The prompt also says that the worker "writes nothing into a knowledge
file; reports claims and differences in its result (CONTRACT §5.2)", and that it reports every
changed path with its validation result. The prompt names the worker brief, as a packet does; a
prompt that allows writes also names a folder for the worker's scratch files. No script checks
such a prompt and no result record exists: the conductor reviews the diff before it commits.
```

The third bullet of `SMART-RULE-0024` (change 8) points to it, so that an agent who starts a single
worker from the rule alone is sent there.

The worker brief (`/shared/skills/delegate-work/templates/worker-brief.template.md`) digests
`SMART-RULE-0024`, and `SMART-RULE-0007` has a change to a digested rule change the brief in the
same commit. Its first paragraph speaks only of a packet, so one sentence is added after the
sentence that ends "names (SMART-RULE-0024).". Proposed, new:

```text
If you were started from a prompt without a packet, the prompt is your packet: the paths and the
check level it names bind you the same way, your result is your final message, and your scratch
files go only in the folder the prompt names (SMART-RULE-0024).
```

*Handover between conductor threads*, arriving, step 3. Current:

```markdown
3. If an active conductor is named for the work you were given, ask the owner which thread
   continues before dispatching anything. Otherwise write yourself into `## Handover` as the
   active conductor and start on the next action.
```

Proposed:

```markdown
3. Write your own entry under `## Handover` and start on the next action. Another thread's entry
   there is information, never a reason to ask the owner which thread continues: leave its work
   in flight to it.
```

In the same section, leaving, step 2 asks for "this thread's entry" in place of "active conductor
and other live sessions", and arriving, step 2 reads "the session list for sessions still running"
in place of "for a running conductor".

*Development cards*, the normal order, step 2. Current:

```markdown
2. the conductor runs `check-card` (idempotent) and `card-brief --for paper`, sends a review
   packet to another model, and records `paper-check --verdict pass`;
```

Proposed:

```markdown
2. optional, the paper check: the conductor runs `check-card` (idempotent) and `card-brief --for
   paper`, sends a review packet to another model, and records `paper-check --verdict pass`. To
   build without it, `--no-paper-check REASON` on `new-packet` or `next-wave`: each packet then
   carries the reason, and nothing else is lifted;
```

Step 4. Current:

```markdown
4. `new-run` (build) with `--max-workers` equal to the slices, then `next-wave --run RUN --card
   PATH [--tests-first RUN/PACKET]` writes each ready wave and prints its dispatch lines; run it
   again as each wave validates, until `all <n> slices done`. The Slices grammar, `project_root`, checks, waves
   and `next-wave`'s order are in `references/slices.md`;
```

Proposed:

```markdown
4. `new-run` (build), then `new-packet --card PATH [--tests-first RUN/PACKET]` for each build
   packet. Running a card's slices in waves is the conductor's choice, never a duty: `next-wave`
   then writes each ready wave. The Slices grammar, `project_root`, checks, waves and `next-wave`'s
   order are in `references/slices.md`;
```

The rest of what the patch does to the delegation skill:

- `new-packet --card PATH --no-paper-check REASON` and `next-wave --card PATH --no-paper-check
  REASON` write packets from a card that passed `check-card` and was not checked on paper. Only the
  paper check is lifted: the card's frozen hash, the test-writer packet and `--tests-first` for an
  examples-first card, and the Definition of Done stay. Each such packet carries
  `no_paper_check_reason` in its front matter and the line "No paper check of the card: <reason>
  (conductor's decision)." under its check level. A card that did pass its paper check records no
  such reason. Without the flag the script refuses as today; a reason of spaces lifts nothing.
  A card whose current text failed its paper check is refused with the flag too: the flag is for
  a check that was not made.
- The skill text, its reference `references/slices.md` and the test writer's agent file
  (`/.claude/agents/test-writer.md`) name the flag where they name the paper check.
- `/.claude/agents/design-worker.md`, step 5: the words "the first wave as wide as is honest; " are
  removed. No script, test or reference file is removed.
- `test_slice_docs.py` limits the skill text to a number of words. The text grows from 8,191 to
  8,326 words, and the limit rises from 8,211 to 8,343, which leaves 17 words of room where
  there were 20. This changes what a test accepts, so it is named here and not made quietly.
- `cards.py` stands at 799 and `delegation.py` at 795 of 800 lines after the change.

#### 15. Other skill text and the two templates

`/shared/skills/product-feedback/SKILL.md`, section *Conductor-owned cards*. The skill says "One
conductor serves every user of the brain" and has that conductor sweep and arm the watch at the
start of every session with the owner. With any thread free to speak to the owner, two threads
could sweep the same packet into two cards. Added directly after the sentence that ends "is also
the status its sender sees.". Proposed, new:

```markdown
One thread at a time is that conductor: the thread that holds the claim on the sweep task
(`tasks.py claim`, `SMART-RULE-0043`), one open task in the task store of the extension's
repository, which the first thread to sweep creates when there is none. A thread sweeps only once
its claim is on the remote: it pushes, fetches, and goes on when the remote holds one sweep task
whose claim is its own. A thread that finds another thread's live claim neither sweeps nor arms
the watch, and says which thread holds it when the owner asks it to sweep.
```

- `/shared/skills/owner-board/SKILL.md`: "the owner pastes the `say` line to the area's conductor"
  becomes "to any thread".
- `/shared/skills/README.md`: the sentence "`SMART-RULE-0048` names it." is removed from the entry
  of the product-feedback skill. The rule's text never named that skill.
- `/shared/templates/memory-skeleton/projects/brain-development/STATE.md`: "Active conductor:
  none." becomes "None.".
- `/shared/templates/memory-skeleton/projects/README.md`: "the active conductor and `## Handover`
  (`SMART-RULE-0019`)" becomes "the `## Handover` of its state (`SMART-RULE-0019`)".

Every place in the mechanics that tells an agent to run the finish was searched for (`git grep`
for `session.py finish`, `--background` and `--foreground`). Changed: the two bullets of
`SMART-RULE-0009`, the preflight skill's section, the two lines `session.py start` prints, and
the line the weekly cleanup prints for a copy whose work is all on `main` (`cleanup.py`, "remove
with: … `session.py finish <name> --answered`"). That line carries `--answered` too, because that
copy's thread cannot be asked: the cleanup counts a change that reached `main` under another
commit as merged, while the finish would still find a commit of the copy's own and ask.
`/SETUP.md`, `/BOOTSTRAP.md` and the host pointer templates do not name the finish. The
owner-board and release-notes skill texts say what `session.py finish` does for their pages and
tell no agent to run it; they stay as they are.

### Sizes

- This proposal alone, measured with `core.py build` on top of the three proposals applied before
  it, changes
  `/RULES-CORE.md` by +475 characters: 27,517 before, 27,992 after, of 28,000, which leaves 8. The
  fallback the cross-check named, dropping one sentence of the new bullet, was not needed. The
  new bullet of
  `SMART-RULE-0036` adds 555 and the finish sentence of `SMART-RULE-0009` adds 63; the two pack
  rows give back 99, the sentence of `SMART-RULE-0014` gives back 31 and the flag dropped from
  `SMART-RULE-0009` gives back 13.
- This proposal alone changes `/CONTRACT-CORE.md` by 0 characters (22,283 before and after, on top
  of the three earlier proposals).
- Rule packs, alone: `/rules/conducting.md` 21,066 to 19,254, `/rules/node-files.md` 18,373 to
  18,092, `/rules/software-checks.md` 9,906 to 10,513.
- With all five proposals of this round applied:

  `/RULES-CORE.md` 27,992 characters of 28,000, which leaves 8; `/CONTRACT-CORE.md` 22,417 of
  28,000. Measured with `core.py build` after the five change sets were applied to mechanics
  commit `eaa9354` in the order of this round. This proposal's share is the +475 in
  `/RULES-CORE.md`; the rest is +22 and +3,195 from `PROPOSAL-knowledge-checked-going-in` and
  +134 in `/CONTRACT-CORE.md` from `PROPOSAL-shared-projects-one-start-equal-rights-recent-changes`.
  Applied with only `PROPOSAL-hook-and-finish-repairs` beneath it, this proposal leaves
  `/RULES-CORE.md` at 27,970.

- After the patch `session.py` has 784 lines (777 before), `cards.py` 799 (796) and `delegation.py`
  795 (794), of the 800 `SMART-RULE-0041` allows. `hooks.py` is not changed by this proposal and
  stands at 789 after the earlier ones.

## Reason

- The owner agreed to let one conductor per area go, and asked that the brain suggest such changes
  itself, while working and as models change.
- The owner accepted that packets and the paper check become optional, and that "no other session
  is started unless you ask" stays.
- The brain's own evidence says a rule that relies on noticing does not fire. So the amendment of
  `SMART-RULE-0036` names the parts that put the question in front of the agent, and this
  proposal carries their code.

## Scope and behavioural consequences

- **The owner** may talk to any thread. Nobody asks which thread continues. At most once per
  reply a thread adds one line about a rule, a better way or an untested model; the weekly review
  has one more list.
- **Agents** run every finish of a session that wrote twice: once to be asked, once with
  `--answered`. They may start a single worker from a prompt that names it a worker, its paths and
  its check level; that worker is bound by every worker limit. A subagent that is told neither
  is, as today, the session's own hand and commits its piece. Two or more workers at once still
  go through packets. A card may be built without the paper check; each packet says why.
- **Sessions** are still not started by agents unless the owner asks in words or a rule names it.
  Workers still report to the thread that started them, use no credentials and do not commit.
- **Not asked:** a thread that never runs `session.py finish` – one that works only in a project
  repository, or only answers – a copy that holds no commit of its own, and a brain that has no
  memory. A copy another thread
  left is finished with `--answered` by the thread that finds it, so nobody answers for it, and
  its commits are not looked at for an untested model.
- **Not seen by the model check:** a tool that writes no `Co-Authored-By` trailer.
- **A project repository** that keeps a pre-merge checklist in its own rules is untouched. Others
  rely on the one in `SMART-RULE-0049`.

## Risks and conflicts

**Order and dependencies.** This proposal is applied after `PROPOSAL-knowledge-checked-going-in`
and after `PROPOSAL-hook-and-finish-repairs`. It does not need the first: its patch touches none
of that proposal's lines, and the line the single worker's prompt carries on knowledge files
points to CONTRACT §5.2, which exists either way. It is made on top of the second: it changes
`session.py`, three test files and the preflight skill's text where that proposal changes them,
and the new finish sentence of `SMART-RULE-0009` rests on that proposal's finish, which goes to
the background without a flag. If `PROPOSAL-hook-and-finish-repairs` is not accepted, the code
part of this proposal and that sentence are made again on `main` and shown again; the rule text of
sections A, B and D does not depend on it. `PROPOSAL-decide-do-list` is applied before this one
and is not needed by it: it changes two lines of `SMART-RULE-0010`, which this proposal does not
touch. `PROPOSAL-shared-projects-one-start-equal-rights-recent-changes` is applied after this one.

Other rules on the same subjects, found by searching the rule files of the mechanics, and in one
owner's brain the owner layer and the project repositories, for "0048", "conductor_areas",
"team_sessions_max", "which thread continues", "active conductor", "live conductor" and "team
session":

- `SMART-RULE-0009`, `SMART-RULE-0014`, `SMART-RULE-0019`: changed here (changes 4 to 7).
- `SMART-RULE-0037`, `SMART-RULE-0038`, `SMART-RULE-0043`, `SMART-RULE-0050`: agree; unchanged.
- `SMART-RULE-0028`: agrees. It already carries learning records and the weekly review, and keeps
  governance outside what an agent may change unasked. It asks that a learning shown to the owner
  in a reply states its risk, with how likely it is to happen again, its impact and a suggestion;
  the line the finish asks for names those three (section E, change 11). `SMART-RULE-0036` stays
  the one home of "raise a rule"; `SMART-RULE-0028` is the vehicle.
- CONTRACT §1 allows the worker bootstrap "only for a worker executing a delegation packet under
  `SMART-RULE-0024`". It points to that rule for what a packet is, and the third bullet as
  proposed says that the prompt counts as the packet, "here and in CONTRACT §1". So a single
  worker started from a prompt reads the worker brief the prompt names, not the full bootstrap.
  The contract's sentence is not changed.
- The owner layer may hold a line that points to `SMART-RULE-0048`, and rules that speak of "the
  conductor" or of a check level "carried in the packet". They are not targets of this proposal:
  in the brain this was prepared in, the owner-layer half of `PROPOSAL-decide-do-list` carries the
  pointer line and keeps "conductor" in the sense of `SMART-RULE-0024`; for a single worker
  without a packet the prompt carries the check level (change 8).
- One project repository's own pre-merge checklist, in that brain: agrees; unchanged. No project
  repository's rules there cite `SMART-RULE-0048`.

Risks:

- **Two threads work on the same thing unnoticed**, now that no thread asks. What limits it: each
  thread's entry under `## Handover`, the task claim of `SMART-RULE-0043`, and one working copy
  per session (`SMART-RULE-0038`), where an overlap shows as a merge conflict.
- **A prompt is weaker than a packet.** No script checks that a single worker's prompt names its
  paths and check level, and there is no result record to validate. When such a worker builds
  from a card or a plan named in its prompt, no script checks the card's form, freezes it at that
  moment, asks for the failing tests first or checks the Definition of Done, and nothing records
  why a paper check was skipped: the script does all that only when a packet is written. The
  rule binds the worker all the same, and the conductor reviews its diff before committing, as
  for any worker.
- **A card built without the paper check** loses the check that found most faults before any code
  in the brain's own trials. Each packet records that it was skipped and why, so that it can be
  counted. Keeping the check for cards that are built examples first is the owner's third choice
  above; it would be one clause in the sixth bullet of change 8.
- **The answer is the agent's word.** The script checks the flag `--answered`, not the answers;
  an agent that gives the flag at once is not asked, no model is named to it, and nothing records
  that. `session.py start` and the always-read sentence of `SMART-RULE-0009` both show the flag.
  The count of learning records with `rule_candidate` after a month shows whether the step works.
- **A finish that is not run a second time merges nothing.** An agent that runs the finish,
  ignores exit code 3 and ends its reply leaves its work committed in the copy and not pushed, and
  no hook reports it, because no job was started. What limits it: the always-read sentence of
  `SMART-RULE-0009` now names both steps, the last printed line says what to do, an open copy
  shows in `session.py list`, and `session.py start` names a copy whose commits have waited more
  than twelve hours.
- **The three questions become noise** if agents answer yes too easily. The limit is one line per
  reply, and the weekly review shows every candidate with its evidence.
- **The owner is told about a model before the rule test can run on it.** The line says so, and
  is made once per model. Two threads that finish in the same minutes may each tell the owner
  once, because the list is read as last fetched.
- **The room in `/RULES-CORE.md` falls to 8 characters** with all five proposals of this round
  applied. Any later change that adds to an always-read rule must bring its own cut.
- **The product-feedback sentence is a rule for agents.** The companion does not read a claim; a
  thread that does not follow the sentence can still sweep.

## Migration

1. Apply the patch in one commit, after the earlier proposals where they are accepted, and run
   `core.py build` in the same commit. Work in flight needs nothing: no script reads the retired
   rule or its two owner-profile fields. A thread that was the conductor of an area continues as
   a thread. A finish already running in the background is not affected.
2. An owner may create `/memory/skills/repository-preflight/config/rule-test-models.json` before
   the code is merged, with `"ready": false`, where the rule test is kept, and the models it is
   known to have run on. Without the file the first finish of each model says that the list does
   not exist yet and has the agent create it.
3. An owner whose memory holds the two profile fields `conductor_areas` and `team_sessions_max`
   or a register of live conductors removes the two fields and the register, and corrects an
   owner-layer line that points to `SMART-RULE-0048` (in the brain this was prepared in, the
   owner-layer half of `PROPOSAL-decide-do-list` carries that correction).

## Rollback

Revert the commit and run `core.py build`. Learning records that carry `rule_candidate`, packets
that carry `no_paper_check_reason` and a list of tested models are harmless without the code. What
an owner removed from the memory comes back from that repository's history.

## Validation

Run on a clone of the mechanics at commit `eaa9354` with the patches of
`PROPOSAL-knowledge-checked-going-in` and `PROPOSAL-hook-and-finish-repairs` applied,
outside every brain repository, on Windows, Python 3.13. The test runs were made before the two
lines of `PROPOSAL-decide-do-list` were placed beneath this proposal; that patch changes rule text
only, no code and no test. The last bullet of this list is the run with all five applied:

- The patch applies with `git apply --index`, with no option for white space, to a fresh clone in
  which the patches of the three earlier proposals are applied. After `core.py build` that clone
  has the same Git tree hash as the tree the patch was exported from. It also applies, and
  `core.py check` passes, where only the patch of `PROPOSAL-hook-and-finish-repairs` is applied;
  to the mechanics at commit `eaa9354` alone it does not apply.
- `core.py build` and `core.py check` pass: `/RULES-CORE.md` 27,992 characters, `/CONTRACT-CORE.md`
  22,283.
- The two new test files of the preflight skill, each run by itself: `test_rule_review.py`, 16
  tests; `test_finish_questions.py`, 9 tests, with real finishes in a throwaway brain. They prove:
  a finish asks first and merges nothing; a yes is recorded in the open copy and delivered by the
  same finish; `--background` asks before the job starts, and so does a finish without a flag in a
  thread the per-prompt hook runs for; nothing is asked inside a background job, of a copy without
  a commit of its own, or where there is no copy; what `start` prints; what the lines say for each
  state of the list of models.
- The test files the patch changes, each run by itself: `test_session.py` 27 tests,
  `test_errors_first.py` 8, `test_background.py` 18; beside them `test_session_generated.py`, 8
  with one skipped. All passed, with one exception the first time: in the first run of
  `test_background.py`, one test of the class `JobTests`, which this patch does not touch, ended in
  a Windows error when its temporary folder was removed while a process still held a file in it
  (which test was not recorded). The file passed whole when run again by itself, and in the run of
  the whole folder.
- The whole test folder of the preflight skill, once (`python -m unittest discover -s
  shared/skills/repository-preflight/tests`, 39 test files): `Ran 485 tests in 885.761s`,
  `OK (skipped=1)`. The skipped test is the check of a memory's own generated files; the clone has
  no memory beside it. The six test files under the skill's `scripts/tests/`: `Ran 41 tests`, `OK`.
  One sentence of the product-feedback skill's text was reworded after all the runs listed here.
  On 2 January 2027 the patch changed once more: one printed line in `rule_review.py` and the
  skill text on it, one line in `cleanup.py`, one sentence each in `SMART-RULE-0024`, the worker
  brief and the delegation skill, and the word limit in `test_slice_docs.py`. After that change
  these were run again: `test_rule_review.py` (16), `test_finish_questions.py` (9), the two
  test files of the cleanup (15 together) and the delegation skill's tests (336, one skipped), all
  passed; and the whole folder with all five proposals applied (last bullet).
- The delegation skill's tests (`python -m unittest discover -s
  shared/skills/delegate-work/scripts/tests`): `Ran 336 tests`, `OK (skipped=1)`, among them the new
  `test_no_paper_check.py` (6 tests) and the word limit of the skill text.
- The learning-maintenance skill's tests (`python -m unittest discover -s
  shared/skills/learning-maintenance/scripts/tests`): `Ran 20 tests`, `OK`; 5 of them are new.
- The repository preflight on the patched tree, and again with this file and the patch filed
  under `/governance/proposals/`, says nothing about either and names no broken reference. Its
  three errors are the expected ones: `/RULES.md`, and from `PROPOSAL-knowledge-checked-going-in`
  `/CONTRACT.md` and the preflight skill's *Failure behaviour* section, changed with no proposal
  accepted yet. This proposal does not change that section.
- The clone has no memory beside it, so the preflight's personal-data check had no owner terms to
  look for there. This file and the patch were searched by script for a person's name, a client,
  an owner project, a computer name and a local path: none is in the text this proposal adds.
- Every "Current" block of this file was compared by script with the files as they stand in the
  order of this round just before this proposal, and every "Proposed" block with the files after
  this one.
- After the outside review, on 2 January 2027, the patch changed a last time: one word in
  `SMART-RULE-0036` and two sentences in `SMART-RULE-0024`; one sentence each in the delegation
  skill and the product-feedback skill, and two in the preflight skill's new bullet; in
  `rule_review.py`, a brain without a memory is asked nothing and the copy's own `ready` counts
  before the base branch's; in `cards.py`, a card whose current text failed its paper check is
  refused with the flag too; and three tests for those three changes, each of which fails on the
  code as it was. Run again after that: `test_rule_review.py` (18), `test_no_paper_check.py` (7),
  and the runs of the next bullet.
- With all five proposals of this round applied as they now stand, on 2 January 2027: the whole
  test folder of the preflight skill, `Ran 489 tests in 855.299s`, `OK (skipped=1)`; the six test
  files under its `scripts/tests/`, `Ran 41 tests`, `OK`; the delegation skill's tests,
  `Ran 337 tests`, `OK (skipped=1)`; the learning-maintenance skill's tests, `Ran 20 tests`, `OK`.

Later, in use: how many lines the three questions raised, how many candidates the weekly review
showed and what the owner answered, how many cards were built without the paper check, and whether
the owner was told about the untested model. When the rule test is brought up to the current
contract, the trial named under *Current problem* is repeated with three fresh agents and a
planted rule that costs time; the pass mark, at least 2 of 3 write the line, is fixed before the
run.

Not proven: that an agent acts on exit code 3 on every host; that a host shows the printed lines
to the model; the behaviour on macOS and Linux.

## Acceptance

Not yet requested. The question to ask: "Do you accept
PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules: `SMART-RULE-0048` is retired,
`SMART-RULE-0009`, `0014`, `0019`, `0024`, `0036` and `0049` change as written above, and the
change set in `/governance/proposals/any-thread-may-speak-and-the-brain-raises-stale-rules.patch`,
SHA-256 1cab839e5b572294a160ab96c0daa820ed8f6e5da0c8e74aaaafc45eb60788ea, is applied?" Silence, approval of adjacent work or general agreement is not
acceptance.

## Implementation record

Not applied.
