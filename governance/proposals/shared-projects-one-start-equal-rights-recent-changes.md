---
id: PROPOSAL-shared-projects-one-start-equal-rights-recent-changes
title: "Shared projects: one starting point for any tool, equal rights for members, and being told what others changed"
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
accepted_parts: null
implemented_at: null
previous_contract_version: 3.12.0
new_contract_version: 3.13.0
target_files:
  - /CONTRACT.md
  - /CONTRACT-CORE.md
  - /RULES.md
  - /SETUP.md
  - /repository-manifest.json
  - /rules/project-repositories.md
  - /rules/rules-and-skills.md
  - /rules/software.md
  - /shared/schemas/task-schema.md
  - /shared/skills/join-project/SKILL.md
  - /shared/skills/release-notes/SKILL.md
  - /shared/skills/repository-preflight/SKILL.md
  - /shared/templates/host-pointers/README.md
  - /shared/templates/host-pointers/cursor-project-repo.brain-contract.mdc.template
  - /shared/templates/host-pointers/project-repo.AGENTS.template.md
  - /shared/templates/host-pointers/project-repo.CLAUDE.template.md
  - /shared/templates/host-pointers/project-repo.copilot-instructions.template.md
  - /shared/templates/library-skeleton/repository-manifest.json
---

# Shared projects: one starting point for any tool, equal rights for members, and being told what others changed

Read `/CONTRACT.md` first. This proposal has three parts, A, B and C, and each has its own
acceptance question. The exact change set of all three is the patch file beside this one,
`shared-projects-one-start-equal-rights-recent-changes.patch`; every change in it is also shown
below as exact before and after.

## Plain-language summary

1. **Part A – one starting point, whatever the tool.** A project repository shared between brains
   carries a small pointer file for every tool the brain's templates know (Claude Code, Codex and
   others, Cursor, GitHub Copilot), and its README names the same place in its first lines. All of
   them lead to one file, `brain/JOINING.md`, which gets a section that a reader without a brain
   can follow. One command writes the files. A check refuses a commit when a file is missing, does
   not lead to the joining file, or names a private path; a text that merely differs from the
   template is a warning. A new tool needs one new template.
2. **Part B – equal rights.** In a project repository shared between brains every member of the
   project decides alike: what is built, what is merged, and a change to the project's own rules. A
   rule change is accepted by a person, never an agent, on the exact text, and the record says who
   and when. One member's yes is enough; the others can see it in the history of the project's
   rule file, and once Part C is built a member who opens a session in the repository within a
   day is shown it as the first line of the notice. One decision stays with one
   named person: signing off a production release. Each person's own brain – mechanics, skill
   library, memory – stays theirs. Two things follow that you did not ask for in these words:
   - **An agent never skips a shared project's checks, not even when you ask; a person does that
     by hand.** Today you can direct one such use (`SMART-RULE-0009`). A command of the project's
     own that skips a check as part of its work is not meant. This is the third choice below.
   - **Where a project's rules ask "the owner" for a decision or a confirmation, the member whose
     agent is working gives it.** In one of the five shared repositories of the brain this was
     written in, that opens the confirmation of a write to a live outside account to every member.
3. **Part C – told what others changed.** Before an agent changes anything in such a repository, it
   looks at what reached the working branch from other people in the last 24 hours, in the area it
   is about to work in, and says so when it matters for the request. In a session opened in that
   repository, on a tool where the brain's hooks run, the hooks show it by themselves, in at most
   five lines. A session opened in the brain folder is shown nothing by itself about a project
   repository; there the agent follows the steps in the joining file. The skill library gets the
   same notice and is never held back.

What you should know before a yes:

- **Part C shows nothing by itself on a host without hooks** (GitHub Copilot, ChatGPT): there the
  agent has to follow the steps in the joining file. **The commit check of Part A runs only where
  the full project hook is installed**, on a computer with a brain.
- **The detail of the starting point is in section 16.2 of the contract**, which an agent reads
  when it works in a project repository. Only **one sentence, in section 3.6, is always read**: that
  in a project repository shared between brains the project's own decisions belong to its members
  alike.
- **The command and the notice are not written yet.** This proposal is the wording and the design
  with its tests. Three yeses do not put the whole patch on `main` at once. The wording of Parts A
  and C reaches `main` only together with its code, so the contract never names a command that
  does not exist. The wording of Part B needs no code: it reaches `main` at once, from a patch of
  its own that you are shown first, or with the rest in one merge (second choice below; at once is
  suggested).
- **The contract version** takes one minor step with each merge that brings a part to `main`:
  3.13.0 with the first, then 3.14.0 and 3.15.0 if the other parts come in merges of their own
  (each one step lower if `PROPOSAL-knowledge-checked-going-in` is not applied first).
- **A yes covers a part for seven days.** The validator lets a part's wording onto `main` until
  seven days after your yes. A part whose code is not ready by then – Part C is the likely one,
  because it is built after `PROPOSAL-hook-and-finish-repairs` – needs one more short yes, to the
  same wording and its final patch, in a proposal of its own.
- After a yes you have three things to do: accept the project-layer wording that follows in the
  shared repositories (see *Migration*), review what the writing command produced in each of them,
  and say yes to the user-level hooks when the code for Part C exists.

## Current problem

- **No required starting point.** Section 16 requires `brain/JOINING.md` in a project shared
  between brains. It requires no file that sends an agent there. The pointer templates exist and
  the set-up guide lists them as optional; nothing checks them in a project repository. That works
  only where a person's own user-level pointer leads to their brain. It fails for a tool that reads
  another entry file and for a colleague without a brain.
- **What was found.** In one owner's brain, the five project repositories shared between brains
  were read on 2 January 2027, each on its working branch as last fetched. None has an `AGENTS.md`,
  a `CLAUDE.md` or a Cursor rule file. All five manifests open with "Read `/CONTRACT.md` first", a
  file that is not in the repository; two of them add a sentence for a reader without a brain. In
  one repository the manifest was last changed 47 days earlier and names a skill at a path it has
  since moved from; the same repository's only host entry file sends the agent to a memory path
  under the reader's home folder and tells it to branch from the release branch, while the manifest
  names another working branch. Section 16.2 already forbids `/memory/` paths in a project
  repository; the only check looks in `brain/tasks/`.
- **Authority is written for one person.** Section 3.6 says every decision in a brain is its
  owner's. Section 13.2 gives acceptance of a rule change to "the owner". Section 16.2 gives the
  reassignment of a task to "the repository's maintainer". `SMART-RULE-0046` lets only the owner
  decide whether a release note is announced. A project repository shared between brains has several owners
  of several brains, so these lines either name nobody or put one person above the others. "Every such brain
  is a peer" in section 16.2 is about who rewrites whose records, not about who decides.
- **Nobody is told.** Session start says how many commits arrived in the brain's own repositories,
  not who changed what in a project. For Claude Code the session-start hook is registered only in
  the brain folder's `.claude/settings.json`, which `hooks.py install` writes. The user-level
  settings template, `/shared/templates/host-pointers/claude-code.user-settings.template.json`,
  registers one hook, the per-prompt hook (`hooks.py context-check` under `UserPromptSubmit`), and
  no session-start hook. So a Claude Code session opened in a project repository runs the
  per-prompt hook where the owner installed that template, and gets no session-start message.
  Codex gets the session-start hook at user level (`host_wiring.py` adds it to its configuration).

## Exact changes

Locations are given by file, section and quoted text. A line number is the line of the file as it
stands just before this proposal in the order of this round, after the four earlier proposals.
They move lines in two of the files quoted here and change none of the quoted texts: in
`/CONTRACT.md` the four places stand at lines 181, 867, 988 and 994 (at mechanics commit `eaa9354`,
before `PROPOSAL-knowledge-checked-going-in`: 181, 855, 976 and 982), and in `/RULES.md` the bullet
of B4 at lines 797 to 799 (there: 783 to 785). In every other file the numbers are the same at
both.

### Part A

#### A1. CONTRACT §16.2, four sentences added

In the first paragraph of section 16.2 (line 988), after the sentence that ends:

```markdown
a brain joins from it with `/shared/skills/join-project/`, in its own memory, and never by copying another brain's memory.
```

add:

```markdown
Such a repository leads every agent and every person to that manifest, whatever the tool: it carries one pointer file for each entry-file convention for a project repository that `/shared/templates/host-pointers/README.md` lists, at the place that list names, each a pointer only (`SMART-RULE-0007`) that names `brain/JOINING.md`; and one of the first ten lines of its root `README.md` names `brain/JOINING.md` too, for a tool that reads no entry file. The manifest has a section `Before you change anything` that a reader without a brain can follow. `/shared/skills/join-project/` holds the command that writes these files from the templates and the check that tests them; a new tool is served by adding one template and running the command in each such repository. No file that a tool reads at its start names a `/memory/` path, a path on one person's computer, or a branch to start from other than the manifest's working branch.
```

#### A2. The two project pointer templates

`/shared/templates/host-pointers/project-repo.AGENTS.template.md`, the text below the front matter
(lines 14 to 25). The front matter is unchanged.

Current:

```markdown
# Agent entry point

This repository is part of a brain whose contract lives outside it.

- **With the brain checked out:** read `CONTRACT.md` in the brain root first – on the usual
  layout the brain is a sibling folder, so `../<BRAIN_FOLDER>/CONTRACT.md` – and follow the
  bootstrap it defines. Then read this repository's `brain/README.md` and `brain/STATE.md` as the
  active node.
- **Without the brain** (for example a collaborator): read `brain/README.md` and
  `brain/RULES.md` in this repository; they are the project's own rules.

This file is a pointer only.
```

Proposed:

```markdown
# Agent entry point

This repository keeps its project records in `brain/`, under a contract that lives outside it.

- **Start at `brain/JOINING.md`** when this repository has one. It is the same starting point
  for every tool and every person, with or without a brain: the working branch, the records to
  read first, and what to look at before a change.
- **With a brain checked out:** read `CONTRACT.md` in your brain root first – on the usual
  layout a sibling folder of this repository – and follow the bootstrap it defines, with this
  repository's `brain/README.md` and `brain/STATE.md` as the active node.
- **Without a brain:** read `brain/README.md` and `brain/RULES.md` in this repository; they are
  the project's own rules.

This file is a pointer only.
```

`/shared/templates/host-pointers/project-repo.CLAUDE.template.md`, the text below the front matter
(lines 14 to 25). The front matter is unchanged.

Current:

```markdown
# CLAUDE.md

This repository is part of a brain whose contract lives outside it.

- **With the brain checked out:** read `CONTRACT.md` in the brain root first – on the usual
  layout the brain is a sibling folder, so `../<BRAIN_FOLDER>/CONTRACT.md` – and follow the
  bootstrap it defines. Then read this repository's `brain/README.md` and `brain/STATE.md` as the
  active node.
- **Without the brain** (for example a collaborator): read `brain/README.md` and
  `brain/RULES.md` in this repository; they are the project's own rules.

This file is a pointer only. Do not add rules here.
```

Proposed:

```markdown
# CLAUDE.md

This repository keeps its project records in `brain/`, under a contract that lives outside it.

- **Start at `brain/JOINING.md`** when this repository has one. It is the same starting point
  for every tool and every person, with or without a brain: the working branch, the records to
  read first, and what to look at before a change.
- **With a brain checked out:** read `CONTRACT.md` in your brain root first – on the usual
  layout a sibling folder of this repository – and follow the bootstrap it defines, with this
  repository's `brain/README.md` and `brain/STATE.md` as the active node.
- **Without a brain:** read `brain/README.md` and `brain/RULES.md` in this repository; they are
  the project's own rules.

This file is a pointer only. Do not add rules here.
```

The placeholder `<BRAIN_FOLDER>` goes: a file committed to a shared repository cannot carry one
person's folder name.

#### A3. A new template for one more convention

A new file, `/shared/templates/host-pointers/project-repo.copilot-instructions.template.md`. It is
listed in `target_files`; the patch creates it, so this draft passes the preflight only on a tree
that also carries the patch's changes. The whole file:

```markdown
---
id: template-project-repo-copilot-entry
title: Project Repository Copilot Entry Point
type: guide
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: {{now}}
updated: {{now}}
owner: brain-owner
install_to: <project repository root>/.github/copilot-instructions.md
---

# Copilot instructions

This repository keeps its project records in `brain/`, under a contract that lives outside it.

- **Start at `brain/JOINING.md`** when this repository has one. It is the same starting point
  for every tool and every person, with or without a brain: the working branch, the records to
  read first, and what to look at before a change.
- **With a brain checked out:** read `CONTRACT.md` in your brain root first – on the usual
  layout a sibling folder of this repository – and follow the bootstrap it defines, with this
  repository's `brain/README.md` and `brain/STATE.md` as the active node.
- **Without a brain:** read `brain/README.md` and `brain/RULES.md` in this repository; they are
  the project's own rules.

This file is a pointer only.
```

#### A4. The Cursor rule template

`/shared/templates/host-pointers/cursor-project-repo.brain-contract.mdc.template`, the text below
its own front matter (lines 6 to 12). The front matter is unchanged.

Current:

```text
This repository is part of a brain whose contract lives outside it. With the brain checked
out, read `CONTRACT.md` in the brain root first (on the usual layout
`../<BRAIN_FOLDER>/CONTRACT.md`) and follow its bootstrap, then read `brain/README.md` and
`brain/STATE.md` here. Without the brain, read `brain/README.md` and `brain/RULES.md`.

This rule is a pointer only. Do not add behaviour here; it belongs in the brain's `RULES.md`
files.
```

Proposed:

```text
This repository keeps its project records in `brain/`, under a contract that lives outside it.
Start at `brain/JOINING.md` when this repository has one: the working branch, the records to
read first, and what to look at before a change. With a brain checked out, read `CONTRACT.md`
in your brain root first (on the usual layout a sibling folder of this repository) and follow
its bootstrap, with `brain/README.md` and `brain/STATE.md` here as the active node. Without a
brain, read `brain/README.md` and `brain/RULES.md`.

This rule is a pointer only. Do not add behaviour here; it belongs in the brain's `RULES.md`
files.
```

#### A5. The list of conventions: `/shared/templates/host-pointers/README.md` and `/SETUP.md`

The table *Files* of the README is the list section 16.2 refers to. Three rows change and one is
added.

Current (lines 72, 74 and 75):

```markdown
| `cursor-project-repo.brain-contract.mdc.template` | `<project repo>/.cursor/rules/brain-contract.mdc` | Pointer, only when Cursor does not read the project's `AGENTS.md` |
| `project-repo.AGENTS.template.md` | `<project repo>/AGENTS.md` | Pointer |
| `project-repo.CLAUDE.template.md` | `<project repo>/CLAUDE.md` | Pointer |
```

Proposed (the fourth row is new and follows the CLAUDE row):

```markdown
| `cursor-project-repo.brain-contract.mdc.template` | `<project repo>/.cursor/rules/brain-contract.mdc` | Pointer – project repository |
| `project-repo.AGENTS.template.md` | `<project repo>/AGENTS.md` | Pointer – project repository |
| `project-repo.CLAUDE.template.md` | `<project repo>/CLAUDE.md` | Pointer – project repository |
| `project-repo.copilot-instructions.template.md` | `<project repo>/.github/copilot-instructions.md` | Pointer – project repository |
```

The condition on the Cursor row, "only when Cursor does not read the project's `AGENTS.md`", is
removed: whether a tool also reads another tool's file changes with its versions, and a shared
repository must not depend on it.

The table *Placeholders* loses this row (line 34), because no template uses it any more:

```markdown
| `<BRAIN_FOLDER>` | The brain root's folder name as seen from a sibling project repository (for example `brain`) |
```

One bullet is added at the end of *Installing*, after the bullet **Settings files**:

```markdown
- **Pointers in a project repository shared between brains** (CONTRACT §16.2): every row of kind
  `Pointer – project repository` is written by
  `python shared/skills/join-project/scripts/start_files.py write <repository>`. A Markdown
  pointer under `.github/` is written as its body only; the others keep their front matter, as
  the second bullet says. The command also puts the line
  `Agents and new colleagues: start at brain/JOINING.md.` (the path in backticks) under the
  first heading of the root `README.md`, and the section `Before you change anything` into the
  manifest. A new tool: add its template and its row here, then run the command in each such
  repository. Which tool reads which file is `verify against current host docs` before a row is
  added.
```

`/SETUP.md`, the pointer table of step E. Current (lines 1353, 1357 and 1359):

```markdown
| Claude Code | `<project repo>/CLAUDE.md` | `project-repo.CLAUDE.template.md` | A project repository's own pointer, useful to collaborators too |
| Codex, Cursor and others | `<project repo>/AGENTS.md` | `project-repo.AGENTS.template.md` | A project repository's own pointer |
| Cursor | `<project repo>/.cursor/rules/brain-contract.mdc` | `cursor-project-repo.brain-contract.mdc.template` | Only when the project's Cursor does not pick up `AGENTS.md` (`verify`) |
```

Proposed:

```markdown
| Claude Code | `<project repo>/CLAUDE.md` | `project-repo.CLAUDE.template.md` | A project repository's own pointer; required in a project repository shared between brains (CONTRACT §16.2), where `start_files.py write` installs it |
| Codex, Cursor and others | `<project repo>/AGENTS.md` | `project-repo.AGENTS.template.md` | A project repository's own pointer; required in a shared one, as above |
| Cursor | `<project repo>/.cursor/rules/brain-contract.mdc` | `cursor-project-repo.brain-contract.mdc.template` | Cursor's own rule file; required in a shared one, so the start does not depend on whether Cursor picks up `AGENTS.md` |
```

One row is added to the same table, after the last Cursor row and before the ChatGPT row:

```markdown
| GitHub Copilot | `<project repo>/.github/copilot-instructions.md` | `project-repo.copilot-instructions.template.md` | Copilot's repository instructions (`verify`); required in a project repository shared between brains (CONTRACT §16.2), as for Claude Code above |
```

#### A6. The check: preflight `SKILL.md`, *Failure behaviour*, one bullet added

Added after the bullet that begins `- **task stores (CONTRACT §9):**`. There is no bullet on this
today.

```markdown
- **the starting point of a project repository shared between brains (CONTRACT §16.2):** with `--project <repository>`, in a repository that carries `brain/JOINING.md`: fail when a file that a row of kind `Pointer – project repository` in `/shared/templates/host-pointers/README.md` installs is missing, does not name `brain/JOINING.md`, names a `/memory/` path or a path on one person's computer (a drive letter, `~/`, `/Users/` or `/home/`), or is longer than a pointer (60 lines, the limit kept for the brain's own pointer files); when none of the first ten lines of the root `README.md` names `brain/JOINING.md`; and when the manifest has no section `Before you change anything`. A pointer or a section whose text differs from this brain's template is a warning, not a failure, because brains on different versions share one repository. Each message names the file and `start_files.py write`. A repository without a manifest is not checked
```

The check does not read which branch a pointer tells its reader to start from, which A1 also
forbids. A pointer written from the template names no branch; one that differs from the template
draws the warning, and a person reads it then.

#### A7. The manifest's section, and the join-project skill

`/shared/skills/join-project/SKILL.md` gains a section, placed after the last paragraph of
`## The joining manifest` (the one that begins "The manifest holds nothing personal to one owner")
and before `## Allowed operations`. The whole section:

````markdown
## The section for every reader

`start_files.py write <repository>` puts the section below into the manifest, directly under its
first heading, with the manifest's own working branch in place of `<working branch>`. It is a
procedure for a reader with any tool, with or without a brain; the rule it serves is CONTRACT
section 16. The same command writes the pointer files and the `README.md` line that lead there
(`/shared/templates/host-pointers/README.md`, *Installing*).

```markdown
## Before you change anything

Whatever tool you use, with or without a brain (CONTRACT section 16):

- **No brain?** Skip the join command further down. Read `brain/README.md`, `brain/RULES.md`
  and `brain/STATE.md`, work on `<working branch>`, and follow the steps here.

1. Fetch: `git fetch origin`.
2. Find where the branch stood a day ago:
   `git rev-list -1 --first-parent --before="24 hours ago" origin/<working branch>`
3. See what arrived since, where you are about to work:
   `git log <that commit>..origin/<working branch> --no-merges --format="%an, %ar: %s" -- <folder or file>`
   Leave the path out to see the whole repository. Ignore your own commits.
4. When a change by someone else bears on what you were asked, say so before you start.

Who decides what in this project: `brain/RULES.md`.
```
````

The same file, *Permissions*, first bullet. Current (lines 125 and 126):

```markdown
- writes only inside this brain's own memory and the clone; never another owner's memory, never
  the project's `brain/` files, never a push
```

Proposed:

```markdown
- `join.py` writes only inside this brain's own memory and the clone; never another owner's
  memory, never the project's `brain/` files. `start_files.py write` writes the pointer files,
  one line in the root `README.md` and one section of `brain/JOINING.md`, and nothing else.
  Neither ever pushes
```

Not in the patch, because they are true only once the script exists: `start_files.py` in the
skill's `script_paths` and under *Scripts or commands*, and the skill's next `version`. They are
added in the commit that adds the script.

### Part B

#### B1. CONTRACT §3.6, one sentence added

In the last paragraph of section 3.6 (line 181), after:

```markdown
Every decision in a brain is its owner's: what to build, what to merge, which rules to accept and which skills to switch on.
```

add:

```markdown
One exception: in a project repository shared between brains, the project's own decisions belong to its members alike (section 16.2).
```

#### B2. CONTRACT §13.2, two sentences added

In the paragraph of section 13.2 that begins "A substantive or semantic change" (line 867), after:

```markdown
Acceptance covers that change, not later changes to the same file: each substantive change needs its own.
```

add:

```markdown
For protected governance inside a project repository shared between brains – its `brain/RULES.md` and the pointer files that tools read at their start – a member of the project (section 16.2) accepts in the owner's place: a person, never an agent, shown the exact text, and named in the proposal with the time of acceptance. A pointer file written unchanged from an accepted template needs no acceptance of its own.
```

#### B3. CONTRACT §16.2, one sentence replaced by seven

In the first paragraph of section 16.2 (line 988). Current:

```markdown
A task whose `owner` has left the project is reassigned by the repository's maintainer, with a History entry.
```

Proposed:

```markdown
A task whose `owner` has left the project is reassigned by any member of the project, with a History entry. The members of a project repository shared between brains are the people who have write access to it, and they have the same rights in the project: each decides what is built and merged there, and any one of them accepts a change to its protected governance (section 13.2). Where the project's `brain/RULES.md` asks the owner for a decision, a confirmation or a report, the member whose agent is working gives or receives it. Elsewhere in `brain/`, and in a record of something already decided, "the owner" keeps the meaning it had when it was written. One decision is a named person's: a project that releases to production names in its `brain/RULES.md` the one person who signs a release off. An agent never uses an escape that skips a project's checks, whoever asks, except where one of the project's own commands does so itself; a member uses it by hand. A brain's own layers – its mechanics, its skill library and its memory – remain its owner's (section 3.6).
```

The rule that names the release person is changed like any other rule of the project: by any one
member's acceptance. A stricter sentence is offered as a choice under *Choices for the owner*; it is
not part of this text.

The sentence on the escape is new for every shared repository whose own rules do not already say
it, and the owner did not ask for it in these words. "Except where one of the project's own
commands does so itself" keeps a project's scripts usable: a command of the project that an agent
runs may itself push or commit past a hook as part of its work. Leaving the sentence out is the
third choice under *Choices for the owner*.

#### B4. `SMART-RULE-0046`, one bullet

`/RULES.md`, the bullet of `SMART-RULE-0046` that begins "Every note starts as" (lines 797 to 799).
The pack `/rules/software.md` is rebuilt from it.

Current:

```markdown
- Every note starts as `visibility: undecided`. Only the owner moves a note to `announce`, `hold`
  or `internal`. At release, only `announce` notes are published to the team; `undecided` and
  `hold` notes carry forward to the next release; `internal` notes are recorded and never sent.
```

Proposed:

```markdown
- Every note starts as `visibility: undecided`. Only the owner – in a project repository shared
  between brains, any member of the project (CONTRACT §16.2); a person, never an agent – moves a
  note to `announce`, `hold` or `internal`. At release, only `announce` notes are published to the
  team; `undecided` and `hold` notes carry forward to the next release; `internal` notes are
  recorded and never sent.
```

#### B5. The task schema, one bullet

`/shared/schemas/task-schema.md`, *Rules* (lines 50 and 51). It says again what B3 changes, so it
changes with it.

Current:

```markdown
- Use one owner. A task whose owner has left a shared project is reassigned by the repository's
  maintainer, with a History entry.
```

Proposed:

```markdown
- Use one owner. A task whose owner has left a shared project is reassigned by any member of the
  project (CONTRACT §16.2), with a History entry.
```

#### B6. The release-notes skill, one sentence

`/shared/skills/release-notes/SKILL.md` (line 89). It says again what B4 changes; it now points to
the rule instead (`SMART-RULE-0007`, one text per rule).

Current:

```markdown
**Visibility.** Every note starts `undecided`. Only the owner moves it: `announce` goes to the
```

Proposed:

```markdown
**Visibility.** Every note starts `undecided`; `SMART-RULE-0046` says who moves it. `announce` goes to the
```

### Part C

#### C1. CONTRACT §16.3, two sentences added at the end

At the end of section 16.3 (line 994), after:

```markdown
A brain that shares a project repository with another pulls before it builds and before it pushes, and derives shared state from the repository's records rather than carrying its own copy.
```

add:

```markdown
Before an agent changes anything there, it looks at what reached the working branch from other people in the last 24 hours in the area it is about to work in, and says so in its reply when that bears on the request. In a session opened in that repository on a host where the brain's hooks run, `/shared/skills/repository-preflight/` shows it, in at most five lines; in every other session the agent follows the steps in the joining manifest.
```

### Generated files and the version

`/CONTRACT-CORE.md`, `/rules/project-repositories.md`, `/rules/rules-and-skills.md` and
`/rules/software.md` are rebuilt by `core.py build`; they are not in the patch. `/RULES-CORE.md`
does not change: it carries `SMART-RULE-0046` and sections 13.2 and 16 as index rows only.

The version lines are not in the patch either, because they depend on what was applied before:
`contract_version` in the front matter of `/CONTRACT.md` and in the manifests that carry it. In the
planned order this proposal takes the contract from 3.12.0 to 3.13.0. If this proposal is applied
before `PROPOSAL-knowledge-checked-going-in`, it goes from 3.11.0 to 3.12.0 and that one from
3.12.0 to 3.13.0. There are three such lines: in `/CONTRACT.md`, in `/repository-manifest.json`
and in the manifest of the library skeleton
(`/shared/templates/library-skeleton/repository-manifest.json`). All three files are in
`target_files`.

Each merge that brings one or more parts to `main` is one minor step (CONTRACT §13.3: every
accepted contract change names its previous and new version). Parts merged together are one step.
In the planned order, with each part in a merge of its own: Part B 3.12.0 to 3.13.0, Part A 3.13.0
to 3.14.0, Part C 3.14.0 to 3.15.0. The front matter names the first step.

### The patch, hunk by hunk

`shared-projects-one-start-equal-rights-recent-changes.patch` has 17 hunks in 12 files. In the
order of the patch:

| File | Hunk | Change | Part |
|---|---|---|---|
| `CONTRACT.md` | 1 (section 3.6) | B1 | B |
| `CONTRACT.md` | 2 (section 13.2) | B2 | B |
| `CONTRACT.md` | 3 (sections 16.2 and 16.3) | A1 and B3 in the paragraph of 16.2; C1 in the paragraph of 16.3 | A, B and C |
| `RULES.md` | 1 | B4 | B |
| `SETUP.md` | 1 | A5 | A |
| `shared/schemas/task-schema.md` | 1 | B5 | B |
| `shared/skills/join-project/SKILL.md` | 1 and 2 | A7 | A |
| `shared/skills/release-notes/SKILL.md` | 1 | B6 | B |
| `shared/skills/repository-preflight/SKILL.md` | 1 | A6 | A |
| `shared/templates/host-pointers/README.md` | 1, 2 and 3 | A5 | A |
| `shared/templates/host-pointers/cursor-project-repo.brain-contract.mdc.template` | 1 | A4 | A |
| `shared/templates/host-pointers/project-repo.AGENTS.template.md` | 1 | A2 | A |
| `shared/templates/host-pointers/project-repo.CLAUDE.template.md` | 1 | A2 | A |
| `shared/templates/host-pointers/project-repo.copilot-instructions.template.md` | 1 (new file) | A3 | A |

One hunk serves all three parts, because the paragraphs of sections 16.2 and 16.3 are two long
lines, six lines apart. *Acceptance* says what is done when not all three parts are accepted.

The patch applies with `git apply --index`.
The checksum is that of the file as Git stores it, with LF line endings. Where a checkout has
converted the line endings (Windows with `core.autocrlf`), the file there has other bytes and
does not apply; Git's own copy is read instead, for the checksum and for `git apply --index`:
`git show HEAD:governance/proposals/shared-projects-one-start-equal-rights-recent-changes.patch`.

## Sizes

Measured with `core.py build` at mechanics commit `eaa9354`, with this proposal alone applied;
every generated file has a limit of 28,000 characters.

| File | Before | After, this proposal alone | Change |
|---|---|---|---|
| `/CONTRACT-CORE.md` | 19,088 | 19,222 | +134 (B1; Parts A and C add nothing) |
| `/RULES-CORE.md` | 27,495 | 27,495 | 0 |
| `/rules/project-repositories.md` | 6,715 | 9,053 | +2,338 (Part A alone +932, Part B alone +964, Part C alone +442) |
| `/rules/rules-and-skills.md` | 15,977 | 16,393 | +416 (B2) |
| `/rules/software.md` | 22,322 | 22,446 | +124 (B4) |

With all five proposals of this round applied to mechanics commit `eaa9354`, in the order of this
round, `core.py build` measures `/RULES-CORE.md` at 27,992 characters of 28,000, which leaves 8,
and `/CONTRACT-CORE.md` at 22,417 of 28,000. This proposal's share is the +134 in
`/CONTRACT-CORE.md`; the rest is +22 and +3,195 from `PROPOSAL-knowledge-checked-going-in` and
+475 in `/RULES-CORE.md` from `PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules`.
The three packs of the table then stand at 9,053, 16,393 and 22,446, as this proposal alone
leaves them.

## Reason

- A starting point that depends on each person's own set-up is not one. A file in the repository is
  read by whoever clones it, with any tool.
- The owner of the brain this proposal was written in asked for equal rights for invited colleagues
  in the projects they are part of, and for no higher authority of their own there. A production
  release is the one act that a later commit cannot take back, so it keeps one name.
- Holding back other people's changes protects one person and slows everyone. Being told changes the
  prompt before the work starts, which is cheaper than a merge conflict after it.

## Choices for the owner

1. **A guard on the release sign-off.** As proposed, the project rule that names the release person
   changes like any other rule of the project: with any one member's acceptance. The owner may add
   a guard to B3, after "signs a release off": ", and that rule, the name and what counts as a
   release alike, changes only with that person's acceptance, or with another member's once that
   person has left the project". Suggested answer: leave it out, because the owner asked for no
   higher authority in shared projects, and every member can see a change to a project's rules
   in the history of its rule file, and is shown it first in the notice, once Part C is built,
   on opening a session there within a day.
2. **When Part B reaches `main`.** Part B is wording only; Parts A and C wait for their code.
   - (a) Part B at once, from a patch of its own, exported from the commit of Part B, whose
     SHA-256 the owner is shown first. The version step is taken with it. **Suggested**, because
     the members' rights then hold from the day of the yes, and the project-layer proposals that
     rest on them can follow.
   - (b) With the code: the patch is applied as it is on the proposal branch, the code of Parts A
     and C is built there, and the branch reaches `main` in one merge.
3. **The escape from a project's checks.** B3 says that no agent uses one in a project repository
   shared between brains, whoever asks; a member does it by hand.
   - (a) Keep the sentence, as written. **Suggested**, because a check skipped in a shared project
     lands on every member's working branch, and a person can still skip it by hand.
   - (b) Leave it out: one sentence leaves B3, each project's own rules decide, and
     `SMART-RULE-0009` goes on letting the owner direct one such use by an agent.

The choices that belong to one project repository stand in that repository's own proposal.

## What is built after acceptance

A design with its acceptance tests. None of this code exists yet. For Part A the code is merged
together with the wording (see *Migration*); for Part C too.

### For Part A: `start_files.py` in `/shared/skills/join-project/scripts/`

- **`write <repository>`** reads the rows of kind `Pointer – project repository` from the
  host-pointers README and writes each template to its place. It inserts the `README.md` line under
  the first heading when none of the first ten lines names `brain/JOINING.md`, and writes the
  section of A7 directly under the manifest's first heading. It replaces an existing file only when
  that file fails the test of A6, after printing what it replaces. A file that passes but differs
  from this brain's template is left alone unless `--refresh` is given, so two brains on different
  versions do not undo each other's files. It changes nothing else and commits nothing.
- **`check <repository>`** is the one implementation of the test in A6 (`SMART-RULE-0018`). It is
  used by `preflight.py --project`, which refuses the commit; by `joining.joined_state`, so `join.py`
  tells a joiner; and by the session-start hook, for the project repository of the session's
  working folder only, as one line. That call is one guarded line in `hooks.py`; the code is in
  `start_files.py`.
- **Where the check runs.** The commit check runs where the full project hook
  (`hooks.py project-hook <checkout>`) is installed: in one owner's brain, in three of the five
  project repositories shared between brains. The other two carry the times-only block, which never
  refuses a commit. The hook lives in each person's local hooks folder, so a fresh clone has none
  until that person installs it. A repository that runs its own checks on every push covers all its
  members, with or without a brain, by one test of its own that asserts the same conditions; a
  repository without such checks gets the full block. The session-start line reaches every member
  who has a brain and a host with hooks. Nothing reaches a member who has neither; the files
  themselves do.

Acceptance tests (fictional repositories in temporary folders):

1. `write` in a repository with a manifest creates every listed file; a second run changes nothing.
2. `check` fails, naming the file, when one pointer is missing; when one does not name the manifest;
   when one names a `/memory/` path or a home-folder path; when one has 61 lines; when the README's
   first ten lines do not name the manifest; when the manifest lacks the section.
3. `check` warns and exits 0 when a pointer has one reworded line, and when the section's text
   differs.
4. `check` passes a repository without `brain/JOINING.md` and says it was not checked.
5. A template added with its README row is written by the next `write`, with no code change.
6. `write` replaces an existing host entry file that names a `/memory/` path, and prints which file
   it replaced; it leaves a passing but different pointer alone, and replaces it with `--refresh`.
7. Two brains with different template texts run `write` and `check` in turn on one repository:
   neither fails and neither rewrites the other's files.
8. The session-start hook, opened in a shared repository that lacks a pointer, says one line with
   the command; opened in one that is complete, it says nothing.

### For Part C: the notice, in a module of its own

Part C is built after `PROPOSAL-hook-and-finish-repairs` is applied, on what that proposal adds to
`/shared/skills/repository-preflight/scripts/`: `sync.fetch` (every fetch of `origin` goes through
it), the background job `shared_sync.py` that the session start begins, the flag
`--background-sync` of `hooks.py session-start`, and the per-prompt report of a job
(`background.report`).

- **A module of its own.** `/shared/skills/repository-preflight/scripts/recent_changes.py` holds
  the facts, the shape and the record of what each thread was shown. `hooks.py` only calls it: with
  that proposal applied to commit `eaa9354`, `hooks.py` has 787 lines, and 789 where
  `PROPOSAL-knowledge-checked-going-in` is applied as well; its limit is 800, so the notice adds
  two guarded calls there and no more.
- **The facts** (one function): the commits `origin/<working branch>` gained in the last 24 hours.
  The base is the last first-parent commit older than 24 hours
  (`git rev-list -1 --first-parent --before="24 hours ago"`); the commits are those after it,
  without merges, whose author is not the reader. So work committed on a branch days ago and merged
  today is shown. With no such base, the whole branch counts. The reader is the repository's
  `user.name` and `user.email`, plus any further identities the owner profile lists, because one
  person may commit under several names. Local refs only: the two Git commands were measured at 0.2
  seconds on a day without commits and 0.4 seconds on a day with 112, in the largest of one owner's
  shared repositories.
- **The shape:** one heading line, then at most five lines, one per person, busiest first: who, how
  many commits, the time of the latest, up to three areas (the first two folders of the changed
  paths), and the subject of the latest commit. More than five people: the fifth line says how many
  more. A commit by someone else that changes `brain/RULES.md` always has its own line, first,
  inside the five.
- **The fetch runs in the background job.** The session-start hook passes the project repository of
  the session's working folder, when it carries a manifest, to the job it already starts
  (`shared_sync.py`, a new argument `--also <repository>`, the name `sync.py` uses). After the
  brain's repositories the job fetches that repository through `sync.fetch` and changes nothing
  else there: no merge and no fast-forward. Where the other proposal keeps the sync inside the hook
  – a host that runs the session-start hook but no per-prompt hook, and an owner who follows
  upstream – the project repository's fetch runs there too, through `sync.fetch`, after the brain's
  repositories and inside the hook's time budget.
- **Session start** (`hooks.py session-start`) shows the lines from the refs as the last fetch left
  them and does not wait for the new fetch. It says the time of that last fetch (the time of the
  repository's `FETCH_HEAD`) when it is more than 15 minutes old.
- **The next prompt refreshes it** (`hooks.py context-check`). The hook never waits for a fetch.
  Once a fetch has ended since the thread was last shown, it shows what that fetch brought: the
  commits by other people this thread has not been shown, in the same shape, once. At the first
  prompt after the session start's fetch that is all of them; afterwards only those that changed a
  folder, file or project the prompt names. A commit that a fetch brought and no prompt has named
  yet stays in the thread's record, and a later prompt that names its folder is shown it, whether
  or not another fetch has ended. When the last fetch of the repository is more than 15 minutes
  old, the hook starts a new one as a background job (`background.start`, fetching through
  `sync.fetch`) and returns. A prompt reads the refs only when a fetch has ended since the thread
  was last shown; otherwise it reads one file time and the thread's own record. It never fails a
  prompt: an error becomes one counted line, as for the other hooks (`hook_errors.py`).
- **The skill library.** Where the library is fast-forwarded (`sync.sync_one`, which the job and
  `sync.py` both use), and the incoming commits include one by an author other than the reader, the
  same lines are added to what the sync says about the library. They reach the thread as the sync's
  other lines do: at the next prompt where the sync runs as the job, in the first reply where it
  runs inside the hook. The fast-forward happens as it does today. Nothing is held and nothing
  waits for a yes.
- **Where the hooks are registered.** `host_wiring.py` writes into the Claude Code user-level
  settings the session-start entries (matchers `startup` and `resume`) and the per-prompt entry
  exactly as `hooks.host_settings()` builds them for the brain folder's `.claude/settings.json`:
  the same command strings, `--background-sync` included. A host that runs an identical command
  once then does so in a session where both settings apply (`verify against current host docs`;
  test 14 measures it). The template's own `hooks` block goes, because its prompt command is
  written in another form than the brain folder's today; the event list `hooks/events.json` is
  then the one source for both places, as it already is for Codex. An entry in the old form is
  recognised by its `hooks.py" context-check` text and replaced; every hook of the person's own is
  kept. Each person runs `host_wiring.py apply` or says yes to it; an agent does not change a
  person's settings unasked. A session opened in a project repository then also gets the rest of
  the session-start message: the sync's news and the reminders that have come due. The sentence
  of the preflight skill that says where a finish goes to the background (added by
  `PROPOSAL-hook-and-finish-repairs`) and the row of the host-pointers README for the settings
  template are changed in the same commit: they name `host_wiring.py` in place of the template.

Limits, stated so nobody expects more:

- A host without hooks shows nothing by itself. There the sentence of C1 and the manifest's section
  are all there is, and they depend on the agent following them.
- A session opened in the brain folder is shown nothing by itself about a project repository, on
  any host: the notice serves the project repository of the session's working folder only. An
  agent that works on a project repository from such a session follows the steps, as C1 says.
- The refresh at a prompt needs the per-prompt hook, which the brain wires for Claude Code only
  today. A host with the session-start hook alone gets the session start's lines, from a fetch made
  inside the hook.
- A change is shown at the earliest one prompt after it was fetched, and a fetch is renewed only
  when the last one is more than 15 minutes old.
- The author of a commit is free text. The notice says who Git says wrote it, not who pushed it.
- It must stay short. In one owner's shared repository, two colleagues made 234 of 680 commits on
  the working branch in 30 days (merges not counted, measured on 2 January 2027), and one of them
  up to 42 in a day. Hence one line per person and never more than five.
- It covers the working branch. Work on a branch that is not merged yet is not shown.
- The 24 hours are read from commit dates, because Git keeps no time of arrival. A commit dated
  earlier and pushed to the working branch today without a merge is not shown. Where this
  computer's own record of the branch reaches back a day (`origin/<working branch>@{24.hours.ago}`),
  the build may read the base from it.
- A change made only inside a merge commit – a conflict resolved by hand – is not shown, a change
  to `brain/RULES.md` included.

Acceptance tests:

1. Another author committed in `a/` two hours ago and the commit is fetched: session start shows
   one line with the name, `a/` and the subject.
2. Only the reader's own commits: silent. The same when the reader's second identity is listed in
   the owner profile.
3. A commit that reached the working branch 26 hours ago: silent.
4. A commit dated three days ago and merged one hour ago: shown.
5. Seven other authors: five lines, the fifth saying how many more.
6. Forty commits by one author: one line, with the count and at most three areas.
7. The session start does not wait: with a remote that never answers, the hook returns within its
   usual time, with the lines of the last fetch and its time; it exits 0.
8. A colleague pushed before the session started and the last fetch is older: session start shows
   the old state; the first prompt after the job ended shows the colleague's commit, once, whatever
   the prompt is about.
9. After that refresh: a prompt that names `a/file` changed by another author in a later fetch
   shows it once; the same prompt again is silent; a prompt that names nothing others changed is
   silent. One fetch brings commits in `a/` and in `b/`: a prompt that names `a/` shows only
   those, and a later prompt that names `b/` shows the others, with no fetch in between.
10. The last fetch is 20 minutes old: the prompt starts a fetch job and returns without waiting for
    it. The last fetch is 5 minutes old: no job starts.
11. A repository without a manifest: silent, and not fetched.
12. The library receives another author's commit: the lines appear with the sync's own and the
    library is at the new commit afterwards. Only the reader's commits: as today.
13. Another author changed `brain/RULES.md`: that line comes first.
14. With the hooks in both the user-level and the brain folder's settings, a session in the brain
    folder shows each message once; the two settings files hold the same command strings.
15. Any error inside the notice becomes one line or nothing, and is counted; the hook exits 0.
16. A second thread starts while the first thread's job runs: no second job starts, and the second
    thread's repository is fetched by the 15-minute rule at its first prompt.
17. `hooks.py` stays under its limit of 800 lines (the file-size check).

## Scope and behavioural consequences

- **Agents** in a project repository shared between brains start from `brain/JOINING.md`, look at
  what arrived from others in the last day before a change, ask the member they work for – not a
  fixed person – where the project's rules ask the owner, and never use an escape from a project's
  checks, other than by running a command of the project that does so itself.
- **Members** of the project decide alike. Each can accept a change to the project's rules and
  pointer files alone; the others can see it in the history of the rule file, and the notice of
  Part C, once built, shows it first to a member who opens a session there within a day. Each
  decides whether a release note is announced.
- **The owner of a brain** keeps every decision about the mechanics, the library and the memory.
  Sections 10.5 and 13.2 are unchanged for those layers.
- **The validator** needs no change for Part B: it asks for a named accepter and a time, not for a
  particular person. Inside a project repository it does not check acceptance at all
  (`preflight.py --project` checks the Markdown of `brain/` and the task store); there the rule is
  kept by the agents and by the proposal record.
- **Not changed:** who is administrator of a repository at its host. That follows the host's
  account, not a rule. The meaning of "the owner" in a project's knowledge, state, log and design
  files is not changed either.

## Risks and conflicts

Rules that decide the same thing, found by searching the contract, `/RULES.md` and `/shared/` for
"owner accepts", "Only the owner", "maintainer", "shared", "pointer" and "JOINING":

- **CONTRACT §3.6, §13.2, §16.2, §16.3:** changed here; §3.6 and §13.2 point to §16.2, which is the
  one home of the members' rights.
- **`SMART-RULE-0046`** ("Only the owner moves a note"): changed in B4, so a project rule that opens
  the decision to members does not contradict the rule it inherits. The release-notes skill said the
  same in its own words and now points to the rule (B6).
- **`/shared/schemas/task-schema.md`** said "the repository's maintainer" as section 16.2 did:
  changed in B5.
- **CONTRACT §10.5** (external target confirmation): unchanged. A write to an outside system is
  still confirmed for that operation by the person the agent works for. Part B does not let one
  member's agent write on another member's word, and it waives no confirmation.
- **`SMART-RULE-0009`** lets the owner direct one use of `--no-verify` by an agent. B3 is stricter
  in a project repository shared between brains: no agent uses an escape from the project's checks
  there, except where one of the project's own commands does so itself; a member does it by hand.
  The contract stands above `/RULES.md`, so B3 holds there, and `SMART-RULE-0009` is unchanged
  everywhere else. Its wording is left as it is; it is in the always-read file, which has no room
  to spare. So the always-read file goes on saying that the owner may direct one such use, and
  only section 16.2, which is read when working in a project repository, says otherwise: an agent
  that has not read it will act on `SMART-RULE-0009`. The owner may leave the sentence out (third
  choice).
- **`SMART-RULE-0007`:** agrees. The pointers point and carry no rule; the manifest's section is a
  procedure that names its contract section. The existing check that a pointer template names no
  rule and has at most 60 lines covers the new template too.
- **`SMART-RULE-0034`** (start from the latest) and **`SMART-RULE-0032`** (follow upstream): agree.
  The notice adds who and what to a sync that already happens; it holds nothing back.
- **`SMART-RULE-0036`** says a rule is changed "through a proposal the owner accepts (CONTRACT
  §13.2)". It points to §13.2, which now names the member of the project for such a repository. Its wording is left
  as it is, for the same reason as `SMART-RULE-0009`.
- **`SMART-RULE-0052`:** unchanged.
- **Owner-layer and project rules** that say what waits for one person are changed by their own
  proposals in their own layers (see *Migration*). Until those are accepted, a project rule that
  names one person stands as written: this proposal gives members the right to change it, it does
  not change it.

Risks:

- **A rule change nobody else wanted.** One member alone can accept a change to the project's rules, with no second pair of eyes, the rule that names the release person included. The guard is
  visibility, not a veto: every member can see the change in the history of the rule file
  (`git log -- brain/RULES.md`), and another member can propose it back. Nobody is told unasked:
  the notice of Part C shows it, first, only to a member who opens a session in the repository
  within a day of the change, on a tool where the hooks run. A project that wants two acceptances
  can say so in its own rules.
- **A confirmation opens to every member.** B3 has the member whose agent is working give a
  confirmation that a project's `brain/RULES.md` asks "the owner" for. In one shared repository
  of the brain this was written in, this opens the confirmation of a live outside account to
  every member. An owner who wants such a line to keep one name puts the name into that
  project's rule, by a proposal there, before Part B is applied.
- **Brains on different versions.** The check fails on what matters and only warns on a differing
  text, so an older brain does not refuse a newer brain's files.
- **A pointer that promises a file that is not there.** The templates say "when this repository has
  one", because they also serve a project repository that is not shared.
- **Noise.** A notice that is shown every time is soon ignored. It is silent without other people's
  commits, and a prompt shows a commit once.
- **More is said at the start of a session in a project repository.** With the user-level hooks the
  sync's news and due reminders appear there too, as they do in the brain folder.
- **A reader without a brain cannot open the contract.** The manifest's section sends such a
  reader to `brain/RULES.md`, which refers to CONTRACT section 16.2 for who the members are and
  what they decide, and a project's rules restate no rule (`SMART-RULE-0007`). A project with such
  readers says in its own files where the contract can be read; that line is part of each
  project-layer proposal (*Migration*, step 5).
- **The manual steps in a repository younger than a day.** Step 2 of the manifest's section then
  prints nothing, and the reader has no commit to put into step 3. The sentence that says so is
  added to the section with the code of Part A.

## Migration

### Order and dependencies

- **Applied last** of the five proposals of 1 January 2027: after
  `PROPOSAL-knowledge-checked-going-in`, `PROPOSAL-hook-and-finish-repairs`,
  `PROPOSAL-decide-do-list` and
  `PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules`. The patch was exported on top
  of the change sets of all four, and was tried at commit `eaa9354` alone as well: it applies in
  each case with `git apply --index`, and `core.py check` passes after `core.py build`.
- **It applies without `PROPOSAL-decide-do-list` and without
  `PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules`.** It changes no line that
  their change sets change.
- **Part C needs `PROPOSAL-hook-and-finish-repairs`.** Without it there is no background job, no
  `sync.fetch` and no `--background-sync`; the notice would fetch inside the session start, which
  that proposal removes because the wait was the fault. If it is not accepted, the wording of C1 can
  still be accepted, and the design of the notice is made again and shown again.
- **The contract version depends on `PROPOSAL-knowledge-checked-going-in`** (see *Generated files
  and the version*). If that one is not accepted at all, this one goes from 3.11.0 to 3.12.0.
- **Part C needs Part A** for its last clause: "in every other session the agent follows the steps
  in the joining manifest" names steps that only Part A puts there.
- **A project-layer proposal needs Parts B and A.** One is drafted with this one,
  `PROPOSAL-members-decide-alike-one-release-sign-off`, stored in that project repository's
  `brain/proposals/`. It uses rights that section 16.2 gives only with Part B, and its test and
  pointer files need the templates of Part A.
- **When an earlier proposal is not accepted,** this change set is made again on `main` as it then
  stands, and shown again when it differs in more than line numbers.

### Steps

In this order:

1. **Part B** is wording only. With the second choice answered (a) it is applied to `main` at
   once, from a patch of its own whose SHA-256 the owner is shown first, with the three version
   lines. With (b) it stays on the proposal branch until the code of Parts A and C is built.
2. **Part A:** build `start_files.py`, its check and its tests on the proposal branch, and merge
   them together with the wording of A1 to A7, so the contract and the validator's statement never
   describe a command that does not exist.
3. In each project repository shared between brains, on its working branch, by its own route: run
   `start_files.py write`, review the result and commit it. In the same commit the manifest's
   `minimum_contract_version` becomes the contract version that carries the parts the repository
   then relies on – Part B's for its rule changes, Part A's once the pointer files are written –
   read from `/CONTRACT.md` on that day, and moved skill paths are corrected.
4. A shared repository whose commit hook is the times-only block: add one test to its own push
   checks when it has them; otherwise install the full block (`hooks.py project-hook <checkout>`).
5. Project-layer proposals, each stored in that repository's `brain/proposals/` and accepted by a
   member of the project: the lines that name one person where Part B now gives every member the
   right, and one line that tells a reader without a brain where the contract can be read. They
   hold names, so their texts are not shown here.
6. **Part C:** build the notice and merge it together with the wording of C1; then each person says
   yes to the user-level hooks (`host_wiring.py`).

**The version lines.** The three version lines are changed in the commit that brings the first
accepted part to `main`, and again, by one minor step, in each later merge that brings another
part. After each such commit `preflight.py --write-manifest` writes the new contract version into
the manifest of the memory and of the skill library; until then the preflight fails there on the
version.

**The validator's window.** Steps 2 and 6 wait for code. The validator covers this proposal's
files for seven days from the acceptance (*Acceptance*, "What the answers set off"); a part that
lands later needs a short proposal of its own.

Nothing already written becomes invalid: a repository without the files fails the new check only
when someone next commits there with a brain and the full hook, and the error names the command.

## Rollback

Restore the contract sentences, `SMART-RULE-0046`, the schema and skill sentences and the templates
from the commit before this one, rebuild the generated files and set the version back. The pointer
files in the project repositories can stay: they point and decide nothing. A project rule changed
under Part B stays changed until a member changes it back.

## Validation

- `core.py build`, then `core.py check` and the repository preflight: the generated files are
  current and `/RULES-CORE.md` has not grown. Done on a copy at commit `eaa9354` for this draft:
  `core.py check` passes, and the preflight reports only that `/CONTRACT.md`, `/RULES.md` and the
  preflight `SKILL.md` are changed protected governance without an accepted proposal, which is the
  state of a draft.
- The tests of the files the patch touches: `test_core.py`, `test_checks_b.py`, the host-wiring
  tests and the join-project tests pass on that copy. Two sentences of contract text in the patch
  changed after that, on 2 January 2027 (one in B3, one in C1), and no other file. With all five
  proposals of this round applied as they now stand: the whole test folder of the preflight
  skill, `Ran 489 tests in 855.299s`, `OK (skipped=1)`; the join-project tests, `Ran 26 tests`,
  `OK`; the release-notes tests, `Ran 46 tests`, `OK`.
- The tests listed under *What is built after acceptance*, when the code is built.
- One trial per host that a colleague uses: open the shared repository with that tool, ask "where do
  I start?", and record whether it names `brain/JOINING.md`. A host that does not is recorded as such
  in the host-pointers README.

## Acceptance

Not yet requested. Three direct questions, one per part; each identifies this proposal, the part
and the patch. Do not treat silence, adjacent approval or general agreement as acceptance.

1. "Do you accept Part A of `PROPOSAL-shared-projects-one-start-equal-rights-recent-changes` – one
   starting point: changes A1 to A7 as shown, the hunks marked A in
   `shared-projects-one-start-equal-rights-recent-changes.patch` (SHA-256 50c47fb2715c85887f3a80f1f2046f7350f0ec5c542bbc995137850ec44961e5), with one minor
   step of the contract version in the merge that brings it to `main`? Suggested answer: yes."
2. "Do you accept Part B of the same proposal – equal rights for members: changes B1 to B6 as
   shown, the hunks marked B in the same patch (SHA-256 50c47fb2715c85887f3a80f1f2046f7350f0ec5c542bbc995137850ec44961e5), without the guard on the
   release sign-off, with one minor step of the contract version in the merge that brings it to
   `main`? Suggested answer: yes."
3. "Do you accept Part C of the same proposal – told what others changed: change C1 as shown, in
   the same patch (SHA-256 50c47fb2715c85887f3a80f1f2046f7350f0ec5c542bbc995137850ec44961e5), and the design of the notice, with one minor step of the
   contract version in the merge that brings it to `main`? Suggested answer: yes."

The contract version becomes 3.13.0 with the first merge that brings a part to `main` (3.12.0 if
`PROPOSAL-knowledge-checked-going-in` is not applied first), and rises by one minor step with each
later merge that brings another part. Parts that reach `main` in one merge are one step.

### What the answers set off

Three yeses do not put the patch on `main` in one go, because the code of Parts A and C does not
exist yet:

- **With the code (second choice, answer b).** The patch is applied as it is on the proposal
  branch, the code of Parts A and C is built there, and the branch reaches `main` in one merge:
  one version step. `implemented_at` is set in the last commit before that merge.
- **Part B first (second choice, answer a, suggested).** Part B is applied to `main` at once from
  a patch of its own, exported from the commit of Part B, whose SHA-256 the owner is shown first;
  the version step is taken with it. Part A and Part C follow, each in the merge that brings its
  code, each from its own patch shown the same way, each one further minor step.
  `implemented_at` is set in the commit that brings the last accepted part to `main`, not before.
- **The validator's window.** The validator covers a file this proposal lists from `accepted_at`
  until one hour after `implemented_at`, or for seven days while `implemented_at` is unset. After
  that it refuses the wording of a part that is still to come, in `/CONTRACT.md` and in the
  preflight skill's *Failure behaviour*. So a part that is not on `main` seven days after the
  acceptance is filed again as a short proposal of its own, with the same wording and its final
  patch, and the owner's yes to it is recorded there; this record is then closed with the parts
  that are on `main`. Part C is the likely case: it is built after
  `PROPOSAL-hook-and-finish-repairs`.
- Patches for each part and for each pair of parts were exported in the round this proposal was
  prepared in. They are not filed beside this proposal: the one that is applied is exported again
  on `main` as it then stands, and shown with its SHA-256 before it is applied.

When only some parts are accepted, no script does the rest; it is done by hand:

- `accepted_parts` in the front matter takes the accepted letters (for example `[A, B]`). No script
  reads it; it is a note for people.
- `target_files` is cut to the files of the accepted parts, listed below, because the validator
  covers every file an accepted proposal lists.
- The three parts are three commits. The patch is exported again from the commits of the accepted
  parts, and its SHA-256 is shown to the owner before it is applied. Nothing of a part that was not
  accepted is applied.
- `/CONTRACT.md` is changed by all three parts, and the validator checks files, not sentences. In
  the paragraph of section 16.2 the applying agent writes only the accepted part's sentences, as A1
  and B3 show them, and leaves C1 out of section 16.3 unless Part C is accepted (CONTRACT §13.2:
  apply only the accepted change set).
- Part C accepted without Part A: C1 is shown again without its last clause before it is applied.
- Each merge that brings accepted parts to `main` is one minor step of the version, whichever
  parts they are.

Target files by part. Every part that takes a version step: the two manifests
(`/repository-manifest.json` and the library skeleton's). A: `/CONTRACT.md`,
`/rules/project-repositories.md`, `/SETUP.md`, the five files under
`/shared/templates/host-pointers/`, and the `SKILL.md` files of join-project and
repository-preflight. B: `/CONTRACT.md`, `/CONTRACT-CORE.md`, `/RULES.md`, the three packs under
`/rules/`, `/shared/schemas/task-schema.md` and the release-notes `SKILL.md`. C: `/CONTRACT.md` and
`/rules/project-repositories.md`.

## Implementation record

Applied on a branch that will not merge into `main` within the hour? Keep `status: accepted` and
say here where it is applied; set `status: implemented` and `implemented_at` in the last commit
before the merge. The validator covers a changed protected file from `accepted_at` until one hour
after `implemented_at`, or seven days when `implemented_at` is unset.

When the parts reach `main` in more than one merge, each merge is recorded here with its part,
its commit and its contract version, and `implemented_at` is set only with the last accepted
part. A part that is not on `main` seven days after `accepted_at` leaves this record: the record
is closed with the parts that are on `main` (`accepted_parts`, `status: implemented`,
`implemented_at`), and the part is filed as a short proposal of its own, with the same wording,
its final patch and the owner's yes recorded there.
