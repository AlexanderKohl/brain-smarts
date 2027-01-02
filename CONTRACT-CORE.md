---
id: contract-core
title: Contract core
type: generated_core
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-09-29T08:00:00+10:00
updated: 2027-01-02T20:40:14+10:00
owner: brain-owner
generated_by: /shared/skills/repository-preflight/scripts/core.py
canonical_sources:
  - /CONTRACT.md
  - /RULES.md
---

# Contract core

Generated from `/CONTRACT.md` and `/RULES.md` by `core.py build`; never edit it here. It is the
first of the two files a writing session reads first (CONTRACT §1): the contract sections that
always apply, verbatim. Then read `/RULES-CORE.md`.

## Contract sections that always apply

## 1. Authority and bootstrap

This file is the canonical operating contract for the entire brain: the mechanics repository that holds this file, the skill library checked out beneath it at `/library/`, the owner's memory repository checked out beneath it at `/memory/`, and every external project repository the memory points to (section 16).

Every AI agent, script or person working anywhere in the brain must:

1. Locate the brain root by moving upwards from the supplied path until `CONTRACT.md` is found. A path inside `/memory/` finds the contract one level above the memory checkout.
2. Treat a bootstrap reference to a repository directory as an instruction to locate the `CONTRACT.md` inside that directory and bootstrap from it.
3. Treat an absolute bootstrap path as a location hint, not repository authority. Verify that the path exists and contains this contract.
4. Choose a bootstrap tier for the current turn, before reading further:
   - **Scoped bootstrap** (allowed only for answer-only / read-only fact retrieval with no durable writes): read what the answer needs – injected host context, a file already read in this session, or targeted reads of known paths – and nothing else. Research beyond the brain's own files, and work the owner asks to run in parallel or hand to workers, is not answer-only: it takes the full bootstrap first, because `SMART-RULE-0024` decides how it runs. Nor is a proposal to start a new project, product or venture: it takes the full bootstrap first, because `SMART-RULE-0016` decides how it starts.
   - **Full bootstrap** (required before the first creation, change or deletion of brain content, a governance change, use of a skill with side effects, or when applicable policy is unclear): read `/CONTRACT-CORE.md` and `/RULES-CORE.md`, then the owner profile `/memory/OWNER.md` and the owner-layer rules `/memory/RULES.md`, then inherited node `RULES.md` files down to the active node, then the active node's `README.md`, `STATE.md` and relevant dependencies before acting. The two files are generated from this contract and `/RULES.md`: `/CONTRACT-CORE.md` holds, verbatim, the sections of this contract that always apply; `/RULES-CORE.md` holds the tables that say when every other section and rule applies, and, verbatim, the rules that always apply. Each is short enough for a host to show whole; read them, and every bootstrap file, with the host's file-reading tool (for example Read), not a shell command such as `cat`: a shell may show only the start of a long file.
   - **Worker bootstrap** (allowed only for a worker executing a delegation packet under `SMART-RULE-0024`): read the worker brief the packet names, the packet itself, and the `RULES.md` of each node the packet's write paths touch. The worker writes only inside the packet's write paths, never commits, and escalates by a blocked result. The conductor that wrote the packet has completed the full bootstrap, validates the result before it is integrated, and remains accountable for routing, tasks, logs, state and commits. A worker that must act outside its packet escalates instead of bootstrapping further.
   - **Read by situation.** Before acting in a situation named under `Applies when` in those tables, read what the row names, in full: the rule pack – a file generated from this contract and `/RULES.md` that holds, verbatim, the contract sections and the rules of one situation – or, for a section or a rule that no pack holds, that section of this contract or that rule in its canonical home. When it is unclear whether a row applies, read it.
   - **Escalation.** A turn that began scoped escalates to full bootstrap the moment it is about to write, take a side effect, use a credential or meet policy doubt: before that first action, never after it. A write to a brain repository begins with `session.py start` (`SMART-RULE-0038`), which prints the full-bootstrap reading list, so every agent in every host meets the escalation at the same step.
5. Stop and report the problem if the contract cannot be found or read, or if competing location hints identify different contracts.
6. When `/memory/` is absent, work only on the mechanics layer and say so; do not create owner content anywhere else to compensate. A fresh memory is set up from `/shared/templates/memory-skeleton/`.

Every Markdown file must contain YAML front matter with:

```yaml
contract: /CONTRACT.md
```

This reference means: if the bootstrap of the tier the work needs (item 4 above) has not been done in the current working session, do it before using the file.

Local rules may add constraints. They may not override this contract.

`contract_version` identifies the active behavioural contract. `schema_version` identifies the metadata structure used by this file. They are independent.

Rules inherit in this order, each level adding constraints and none overriding an earlier one:

```text
/CONTRACT.md  ->  /RULES.md  ->  /memory/RULES.md  ->  node RULES.md files down to the active node
```

`/RULES.md` holds generic rules any owner could adopt. `/memory/RULES.md` is the owner layer: always read, it applies to the whole brain, including the mechanics layer and external project repositories, and holds the owner's own standing preferences.

## 2. Purpose

The brain is a portable, file-based operating context that can be used by different AI systems without depending on one platform.

It must:

- preserve durable knowledge
- describe current state
- maintain a traceable activity history
- manage outstanding tasks and responsibility
- provide reusable skills and executable scripts
- preserve raw source files
- create accessible Markdown representations of source files
- route information to its correct canonical home
- remain understandable and maintainable by people

### 3.4 The four layers

The brain is made of four layers, each with its own repository and its own audience.

1. **Mechanics (this repository).** The contract, generic rules, bootstrap and onboarding files, the core skills the brain itself depends on (a skill a `SMART-RULE` or this contract requires, or that another core skill calls), templates, schemas, the raw-file system node and governance proposals about the mechanics. It holds **no personal data**: no owner name, client, contact, company, account, location or tenant identifier, email address, phone number, machine path or owner project name. Anyone could adopt it unchanged.
2. **Skill library (`/library/`).** Every other reusable skill: access to an outside system, or a way of working an owner may choose. Instructions, scripts, tests and generic external-API knowledge, under the same no-personal-data condition as the mechanics. An owner uses the skills listed in `active_skills` in `/memory/OWNER.md`, and may merge skills from other libraries into their own.
3. **Memory (`/memory/`).** Everything specific to one owner: the owner profile, owner-layer rules, the tasks that belong to no project, in-brain projects with their own tasks, sources and knowledge, contacts, the raw files and sources that belong to no single node, outbox, boards, the brain-wide `STATE.md`, `LOG.md` and `KNOWLEDGE.md`, per-skill owner configuration and notes, and pointer nodes for projects that live in their own repositories.
4. **Project repositories.** Bodies of work with their own lifecycle, each in its own repository, checked out as siblings of the brain root (section 16). Each holds its project node, tasks and sources included, in its `brain/` folder. The memory keeps a small pointer node for each, holding only what the owner keeps private about the project.

When an item could sit in memory or in a shareable layer (the mechanics or the skill library), it belongs in memory unless it is free of every owner specific listed above and useful to another owner as it stands. A mechanism learnt from an owner incident goes to the mechanics layer in generalised form, and the original incident, with its real identifiers, stays in memory at the node that owns it.

### 3.5 Runtime layout and the `/memory/` path rule

One working tree holds three repositories:

```text
<brain_root>/                  mechanics repository; the brain root "/"; CONTRACT.md lives here
<brain_root>/library/          skill library repository; listed in the mechanics repository's .gitignore
<brain_root>/memory/           memory repository; listed in the mechanics repository's .gitignore
<project_repos_root>/<repo>/   each external project repository, a sibling checkout
```

- A repository-root path such as `/CONTRACT.md`, `/RULES.md` or `/shared/...` names a file in the mechanics repository.
- A library skill is addressed as `/library/skills/<skill>/`. A core skill stays `/shared/skills/<skill>/`. Owner configuration, data and notes for either live at `/memory/skills/<skill>/`. A script that needs another skill finds it from the brain root, never by a path relative to its own folder, so a skill works whichever repository holds it.
- Everything owned by memory is addressed as `/memory/...`: for example `/memory/tasks/open/`, `/memory/projects/<node>/`, `/memory/raw/YYYY/MM/<source-id>/`, `/memory/sources/<source-id>.md`, `/memory/outbox/`, `/memory/boards/`, `/memory/STATE.md`.
- **Path rule:** an item that belongs to memory keeps the path it would have in a single tree, prefixed with `/memory/`: `/X` becomes `/memory/X`. Moving content into memory applies this rule mechanically and does not rename the rest of the path.
- Owner-specific configuration, data and notes for a shared or library skill live at `/memory/skills/<skill>/`, using the same inner layout as the skill (`config/`, `data/`, `knowledge/` and so on). A shared script finds them by locating the brain root (moving upwards to `CONTRACT.md`) and joining `memory/skills/<skill>/`, or by a path the owner profile names. It never hard-codes a machine path.
- A system node in the mechanics, `/systems/<system>/`, holds the mechanism: its rules, its procedure and the state of the mechanism itself. The owner's records for that system – its log of use, the owner's state, decisions and configuration – live in memory at `/memory/systems/<system>/`, a node of the same name. An owner fact about a system is written there, never in the mechanics node.
- `/temp/` is local scratch in the brain root working tree, ignored by every brain repository. Nothing durable belongs there.
- The mechanics repository never commits anything under `/memory/` or `/library/`; the memory repository never carries a copy of a mechanics or library file; the library never carries a copy of a mechanics file. A file that must change in both layers is changed in each repository and committed in each.

### 3.6 The owner profile

The owner of the brain is described in `/memory/OWNER.md`, whose front matter carries at least:

```yaml
owner_name: Full name
owner_short_name: Name the agents use in conversation
timezone: IANA zone (UTC offset)
brain_root: absolute local path of the brain root
github_account: account that owns the brain repositories
project_repos_root: absolute local folder where project repositories are checked out
default_host: the host and tool the owner usually works in
```

In mechanics files, the metadata value `owner: brain-owner` means the person named in `/memory/OWNER.md`, and prose says "the owner". Where a concrete value is needed (a local path, a timezone, an account), mechanics text says "see `/memory/OWNER.md`" instead of repeating it. Memory files may name the owner directly.

Every decision in a brain is its owner's: what to build, what to merge, which rules to accept and which skills to switch on. One exception: in a project repository shared between brains, the project's own decisions belong to its members alike (section 16.2). In a brain set up from someone else's original, the upstream maintainer (whoever maintains the original repositories) decides only two things: whether a contribution offered upstream as a pull request is taken, and who may read a private original. An agent never infers the owner from a repository's GitHub account, a remote URL or the Git authors in its history, and never sends the owner to the upstream maintainer for a decision about their own brain. When `/memory/OWNER.md` is missing, or its front matter has no `owner_name`, the agent says so and resumes `/SETUP.md` at the first step not done, instead of guessing who the owner is.

## 5. Input classification

Every user input must be classified into one or more of the following categories before repository updates are made.

### 5.1 Temporary instruction

An action to perform now.

Examples:

- draft a document
- analyse a file
- retrieve Xero information
- update a plan

After completion, the instruction itself may be forgotten unless it creates a task, changes state, produces knowledge or warrants a log entry.

### 5.2 Durable knowledge

A fact, principle, preference, definition or established relationship expected to remain useful.

Store it in the `KNOWLEDGE.md` file or dedicated knowledge node that owns the subject.

Place knowledge according to subject ownership, not the project active when it was mentioned. A fact about one project belongs in that project node's `KNOWLEDGE.md` – in its repository when it has one – and not in `/memory/KNOWLEDGE.md` or another node, unless the owner keeps it private, when it goes to the project's pointer node (section 16.1).

A claim is checked before it enters a knowledge file – a `KNOWLEDGE.md` or a subject file beside one (`SMART-RULE-0040`). An API entry keeps its own status under `SMART-RULE-0013`.

- **Checked** is one of three: the owner said it; it was read from the system that holds the fact; it was compared with a source that is the record of it, or with a second, independent source (section 11.6). The line says which and when: `verified by <who or what> <date>`; in a project repository shared between brains it names the person, never "the owner".
- **Uncertain** is everything else: an inference, the agent's own calculation, a reading of an unclear source. The agent asks the owner before writing it, and writes what the owner confirms. What the owner cannot confirm stays out of the knowledge file; the claim and its question are kept in a task. Nothing new is written as `unverified`.
- **When the owner cannot be asked** – a worker, a scheduled run – nothing uncertain goes into a knowledge file. A worker reports the claim and its question to its conductor (`SMART-RULE-0024`), whose next reply asks the owner. A run with no conductor opens a task that waits on the owner and holds both; the next session that reports to the owner asks it.
- **When later input differs from a recorded claim** – the owner says something else, a document or a system shows another value – the agent asks at once which is right, naming both with their dates and sources, and relies on neither until the owner answers. The answer is recorded that day: a recorded claim that stands is confirmed on its line, as the next bullet writes it; one that changes is replaced as section 4 says, the old claim struck through and dated, the new one with its date. When the owner states the new value as a change, that is the answer, and it is recorded. A later reading of a figure that is expected to move is a new dated claim, not a conflict. A worker or scheduled run that meets a difference changes nothing, and passes the question on as above.
- **When a reply rests on a claim marked `unverified`, or an agent acts on one**, the reply says so in a line of its own, with the claim, its file and its date, and asks the owner to confirm or correct it: `Unconfirmed: this rests on "<claim>" (<file>, as of <date>, unverified). Is that right?` The mark counts wherever the file puts it: on the line, in the heading, above or below a table; a confirmation on a claim's own line outweighs any such mark for that claim. Claims from one section are asked about in one line. The answer is written back to the claim: `verified by the owner <date>` (with the person's name in a shared project repository), or the correction as above. When the owner cannot confirm it, the claim stays `unverified`, and the next reply that rests on it says so and names who could confirm it. A worker names the claim under "Assumed or unverified" in its result, and the conductor's reply carries the line; a run with no conductor names it in a task that waits on the owner, and the next session that reports to the owner asks it.

### 5.3 State change

Something currently true that has changed or may change later.

Update the relevant `STATE.md`.

Create a `LOG.md` entry when the change is a decision, or when no commit records it and it is significant or needed for traceability (section 4).

### 5.4 Task

An outstanding action that must remain visible after the current interaction.

Create or update a canonical task record in its task store (section 9): the `tasks/` folder of the node its project reference names, or `/memory/tasks/` for a task with no project. Work that concerns several projects becomes one task per project (section 9).

### 5.5 Mixed input

One statement may contain several categories.

Example:

> Send the revised contract to Cameron. Nick has approved the figures. The agreed price is $500,000.

Possible handling:

- perform or create the sending task
- update project state to record Nick's approval
- log the approval
- store the agreed price as durable project knowledge if verified

### 5.6 Durable operating rule

A forward-looking instruction that changes how agents must behave in future sessions.

Signals include phrases such as "in the future", "from now on", "going forward", "always", "never again", or equivalent language that clearly intends ongoing behaviour rather than a one-off action.

When such an instruction is identified:

1. Do not treat it as a temporary chat preference.
2. Identify the correct governance level: this contract, root `/RULES.md` (a mechanism any owner could adopt), the owner layer `/memory/RULES.md` (this owner's own preference), a node `RULES.md`, or a skill's permissions and operating instructions.
3. Draft or update the rule at that level. If the target is protected governance under section 13.2, follow the proposal-and-acceptance process before applying it.
4. Record the decision in the relevant log when the rule becomes active.

Until the rule is active in the governing file, do not claim the instruction is durable repository policy.

## 6. Routing information

For each persistent item, determine:

1. What subject owns this information?
2. Is it local to one node, part of an enduring domain or reusable across nodes?
3. Does a canonical item already exist?
4. Is this knowledge, state, history, a task, a skill, data or a source?
5. Which nodes need references to it?
6. Which layer holds it: mechanics, memory or a project repository (sections 3.4 and 7.1)?

Information mentioned during one project may belong elsewhere.

Do not store information in the active node merely because that is where it was mentioned.

### 13.1 Ordinary persistent changes

Before modifying persistent files:

1. identify the canonical file
2. read applicable rules
3. assess whether the change affects knowledge, state, tasks, logs, metadata or dependencies
4. avoid duplicate records
5. preserve raw evidence
6. leave `updated` to the commit, and write `{{now}}` for any other present time (section 8.2)
7. append relevant log entries
8. validate links and metadata

When facts conflict:

- do not silently choose one
- preserve evidence and provenance
- mark the conflict
- create a review task when resolution matters; for a knowledge claim, ask the owner at once (section 5.2)

When uncertain:

- outside a knowledge file, label the item as unverified, provisional or incomplete
- write nothing uncertain into a knowledge file: ask the owner first (section 5.2)

## 14. Session operating loop

When an agent starts work:

1. choose the bootstrap tier; for full bootstrap read `/CONTRACT-CORE.md` and `/RULES-CORE.md` (section 1)
2. read `/memory/OWNER.md` when memory is present
3. establish the active node
4. read inherited rules (`/memory/RULES.md`, then node rules; the rule pack whose `Applies when` fits the work, or a section of this contract or a `/RULES.md` rule that no pack holds) and active state
5. inspect relevant open tasks
6. inspect declared dependencies
7. classify the user's input
8. perform immediate instructions
9. persist knowledge, state changes, tasks and source records
10. update logs
11. check that created or changed Markdown files have valid metadata
12. before pausing or reporting completion, execute the applicable inherited Git checkpoint rule for every repository modified during the task: the mechanics repository, the memory repository and each project repository are separate repositories with separate commits
13. report completed work, unresolved issues, created tasks, commit hashes and push status; when no commit was created despite durable changes, report the exact blocking reason

An agent must not claim autonomous future follow-up unless an external scheduler or automation capability is actually configured. A promise to remind the owner, check back or follow up at a later time is a task: before the reply that makes it, the agent creates a reminder dated for that time (`/shared/skills/tasks/`, section 9) and names its identifier in the reply. A timer, wake-up or background command inside the session is not a reminder, because it ends with the session. The session-start sync (`SMART-RULE-0034`) prints the reminders that have come due; the agent opens its first reply with them, and completes each one when the owner has it.

Next: read `/RULES-CORE.md`, with the file-reading tool.
