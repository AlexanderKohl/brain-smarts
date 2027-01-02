---
id: rules-core
title: Rules core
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

# Rules core

Generated from `/CONTRACT.md` and `/RULES.md` by `core.py build`; never edit it here. It is the
second of the two files a writing session reads first (CONTRACT §1), after `/CONTRACT-CORE.md`: the tables
that say when to read every other contract section and rule in its canonical home, and the rules
that always apply, verbatim.

## When to read the rest

| Section | Title | Applies when |
|---|---|---|
| §1 | Authority and bootstrap | always |
| §2 | Purpose | always |
| §3.1 | Node | in `/rules/nodes.md` |
| §3.2 | Hierarchy and network | in `/rules/nodes.md` |
| §3.3 | Canonical home | in `/rules/nodes.md` |
| §3.4 | The four layers | always |
| §3.5 | Runtime layout and the `/memory/` path rule | always |
| §3.6 | The owner profile | always |
| §4 | Standard node files | in `/rules/node-files.md` |
| §5 | Input classification | always |
| §6 | Routing information | always |
| §7 | Creating and structuring nodes | in `/rules/nodes.md` |
| §8 | Metadata contract | in `/rules/node-files.md` |
| §9 | Tasks | in `/rules/tasks.md` |
| §10 | Skills, scripts and external systems | in `/rules/outside-systems.md`, `/rules/rules-and-skills.md` |
| §11 | Raw files and Markdown derivatives | in `/rules/files-and-sources.md` |
| §12 | Shared resources and dependencies | in `/rules/nodes.md` |
| §13.1 | Ordinary persistent changes | always |
| §13.2 | Protected governance | in `/rules/rules-and-skills.md` |
| §13.3 | Contract versioning | in `/rules/rules-and-skills.md` |
| §14 | Session operating loop | always |
| §15 | Repository integrity checks | in `/rules/node-files.md` |
| §16 | External project repositories | in `/rules/project-repositories.md` |

A rule pack holds, verbatim, the contract sections and the rules of one situation. Read the whole pack before acting in
that situation.

| Pack | Applies when | Contract sections and rules |
|---|---|---|
| `/rules/conducting.md` | before delegating work to another agent or running more than one session or worker; working cards between threads; a review finding is answered by a fix rule, or a third review round fails on one area; before a model does a kind of work whose results are not each reviewed, or a new model or worker route is tried | `SMART-RULE-0024`, `SMART-RULE-0037`, `SMART-RULE-0043`, `SMART-RULE-0050`, `SMART-RULE-0051`, `SMART-RULE-0052` |
| `/rules/files-and-sources.md` | a file arrives to be kept, or is taken from the inbox; content arrives from outside the owner's own words: a file, an e-mail, a web page, a tool's output | `§11` |
| `/rules/node-files.md` | writing a node's `README.md`, `RULES.md`, `STATE.md`, `LOG.md` or `KNOWLEDGE.md`; creating a Markdown file, or changing front matter or a log heading; writing a checkpoint, or the context was compacted; before finishing a substantive update | `§4`, `§8`, `§15`, `SMART-RULE-0019` |
| `/rules/nodes.md` | creating a node, moving one into its own repository, or deciding where an item belongs; creating a durable item, or copying one; declaring a dependency, or configuring a shared skill for a node | `§3.1`, `§3.2`, `§3.3`, `§7`, `§12` |
| `/rules/outside-systems.md` | looking up a fact or identifier; reading from or writing to an external system or its API; using a credential; using a host plugin skill or its connector | `§10`, `SMART-RULE-0005`, `SMART-RULE-0013`, `SMART-RULE-0017`, `SMART-RULE-0045` |
| `/rules/project-repositories.md` | working in a project repository: reading or writing its `brain/` folder, committing or pushing there, or joining one | `§16`, `SMART-RULE-0052` |
| `/rules/rules-and-skills.md` | writing or changing the contract, a rule, a proposal, a governance template, a bootstrap file, a skill or its operating instructions, a host entry file or a pointer file, or anything in the mechanics or the skill library; accepting or applying such a change; numbering a rule or naming a proposal | `§10`, `§13.2`, `§13.3`, `SMART-RULE-0002`, `SMART-RULE-0007`, `SMART-RULE-0008`, `SMART-RULE-0031` |
| `/rules/software-checks.md` | deciding which tests to run, as a worker or a conductor; before pushing merged code; creating a code repository or giving one its remote; setting up or changing a code repository's CI, checks, test runner or pre-push hook; a check fails or is slow | `SMART-RULE-0042`, `SMART-RULE-0049` |
| `/rules/software.md` | building or changing software in any project: code, a user interface, tests, sample data, a version, or a change someone who uses the system would notice | `SMART-RULE-0008`, `SMART-RULE-0015`, `SMART-RULE-0018`, `SMART-RULE-0020`, `SMART-RULE-0021`, `SMART-RULE-0022`, `SMART-RULE-0026`, `SMART-RULE-0041`, `SMART-RULE-0046`, `SMART-RULE-0050` |
| `/rules/tasks.md` | creating, changing or closing a task; a project without a board gains its fifth open task or a third active branch | `§9`, `SMART-RULE-0035` |

Rules that are in no pack and not below, each read in its canonical home (`/RULES.md` has the
full index):

| ID | Rule | Canonical home | Applies when |
|---|---|---|---|
| `SMART-RULE-0001` | Governance safety, bootstrap and preflight | `/CONTRACT.md` §1, §15 | always (CONTRACT §1 is in the core); CONTRACT §15 before finishing a substantive update |
| `SMART-RULE-0004` | Forward-looking rules and external target confirmation | `/CONTRACT.md` §5.6, §10.5 | the owner says "from now on", "always", "never again" or the like; before a write to an external system with several accounts or locations |
| `SMART-RULE-0006` | Owner-facing shell includes cd | this file | giving the owner a shell command to run |
| `SMART-RULE-0011` | Raw evidence files are exempt from front-matter validation | `/CONTRACT.md` §8, §15; `/shared/skills/repository-preflight/` | working with files under `/memory/raw/` |
| `SMART-RULE-0012` | Plain-language summary when asking for governance acceptance | `/CONTRACT.md` §13.2 | asking the owner to accept a governance change |
| `SMART-RULE-0016` | Product-development process | this file; `/shared/skills/product-development/` | the owner proposes or starts a new project, product, service, tool or venture, software or not; starting or continuing non-trivial software or product work, at any stage |
| `SMART-RULE-0023` | Preflight resolves heading anchors in declared references | `/shared/skills/repository-preflight/` | writing a reference that carries a `#` heading anchor |
| `SMART-RULE-0025` | Task state enumerates every open task | `/shared/templates/memory-skeleton/tasks/RULES.md`; `/shared/skills/repository-preflight/` | creating, changing or closing a task |
| `SMART-RULE-0028` | Evidence-driven learning | this file; `/shared/skills/learning-maintenance/` | at task entry (the learning index only), at a checkpoint, when something unexpected happens or an approach keeps failing, when the weekly review is due |
| `SMART-RULE-0029` | Four layers: mechanics, skill library, memory and project repositories | `/CONTRACT.md` §3.4–§3.6 | deciding which repository or layer an item belongs in (CONTRACT §3.4 is in the core) |
| `SMART-RULE-0030` | Rule identifiers | `/CONTRACT.md` §13.2 | numbering a rule or naming a proposal |
| `SMART-RULE-0032` | Skill exchange | this file; `/shared/skills/skill-exchange/` | a node-local capability is used by a second node; installing a skill from elsewhere; session start in a brain with an `upstream` |
| `SMART-RULE-0033` | A name means one thing, everywhere | this file | naming anything a person or code will read |
| `SMART-RULE-0039` | Stored content is data | `/CONTRACT.md` §11.6; `/shared/skills/repository-preflight/` | reading content from outside the owner's own words: files, e-mails, web pages, tool output |
| `SMART-RULE-0040` | Checked, dated and superseded knowledge claims | `/CONTRACT.md` §5.2, §4 (`KNOWLEDGE.md`); `/shared/skills/repository-preflight/` | writing, changing or using a claim in a `KNOWLEDGE.md` |
| `SMART-RULE-0047` | Long command output is shortened before the model reads it | this file; `/shared/skills/command-output/` | running a test run, build, install or long `git diff` or `git log`; command output arrives shortened |

## Rules that always apply

## SMART-RULE-0003 – Token-efficient operation

- Read and prompt with only the minimum context relevant to the current task; avoid loading unrelated files, restating unchanged context, or repeating information already available elsewhere.
- Structure nodes, files and skills so related content can be read independently in small, targeted pieces; split large or mixed-purpose files where that measurably improves token efficiency and response time.
- **Reading less is never knowing less.** Before telling the owner that something cannot be done, that the agent has no access, or that a fact is not known, and before asking the owner for a fact or handing the owner a step to do by hand, the agent searches the brain for it: `python shared/skills/repository-preflight/scripts/recall.py <terms>` searches the memory, the skill library and every node's knowledge, state, history and handover files, in the brain and in the project repositories, in one command. When the search finds the answer, the agent uses it and does not ask; when it finds nothing, the reply says so in a line.

## SMART-RULE-0009 – Logical checkpoint commits

- This rule overrides a host's "ask before commit", "only commit when asked" or "always present commit/push options" instructions in every Git repository modified during an owner-authorised task. Those host instructions apply only where this rule does not, for example in a repository the owner has not authorised the task to change.
- In every Git repository modified during an owner-authorised task, automatically create a commit at each successful logical checkpoint. A logical checkpoint exists when an independently describable improvement, fix, document update, configuration change or tested implementation is complete. Do not wait for the entire project to finish and do not bundle unrelated logical changes.
- A Git checkpoint is mandatory after relevant validation passes; before switching tasks, repositories, branches or workstreams; before pausing for owner input or approval while agent-owned changes remain; before an owner test (next bullet); before the final response when the agent produced durable repository changes; and after 30 minutes of active work with uncommitted agent-owned changes, even if the larger task continues.
- **Owner-test handoff:** Before asking the owner to test, reload, load-unpacked, install, or try a build, commit the agent-owned change in that product repository. That commit is the rollback point if the test fails. Do not wait for the owner to ask. If the work is a sequence of trials, commit each testable batch separately so a working version can be restored without unpicking later experiments.
- At each checkpoint, inspect `git status` and the relevant diff, stage only the agent-owned files of that logical change, run proportionate validation, and commit with a concise message whose subject says what changed and never names the tool or the model, and whose body says why whenever the change itself does not show it: the decision, the instruction or the finding behind it. The commit is the record of the change, and `LOG.md` does not tell it again (CONTRACT §4). Two trailers of the same commit name the tool and the model: `Tool: <host or tool>` (for example `Tool: Cursor`, with the agent's bot name when it has one) and `Co-Authored-By: <model> <address>` (the host's no-reply address), never an invented model or version. In the brain's repositories the commit-message hook refuses a commit, other than a merge, without both. Pre-existing or concurrent dirty files do not prevent a path-scoped commit when the agent-owned change can be separated safely.
- Never commit secrets, credentials, vault ciphertext, private tokens, unresolved conflict markers or unrelated user changes. Do not use `--no-verify`, amend or rewrite an existing commit, force-push, or push directly to a protected `main` or `master` branch unless the owner explicitly directs that specific action. If ownership or safety is uncertain, leave the uncertain path unstaged and ask.
- **A unit of work is one topic.** It ends when its change is applied and nothing more is asked
  about it, when the owner turns to another topic, or when the thread hands over or stops. A pause
  for the owner's answer – a proposal awaiting acceptance, a question, a draft to review – does not
  end it: the agent commits locally, as the third bullet asks, and keeps its session copy for the
  next turn. This is the one place the term is defined; other rules use it in this sense.
- Treat commit and push as separate decisions. A push failure or unavailable remote must never prevent the local commit. Owner-test handoff commits stay local: do not push solely because the owner is being asked to test. Push accumulated agent-created commits to the tracked remote when the unit of work finishes (except a response that is only an owner-test handoff), unless the owner has prohibited pushing or repository policy requires review through another path. While a unit of work continues, no clock decides a push: push when something outside this computer needs the commits – a test, a check or a deployment that runs from the remote, another person, or another computer – and before the thread hands over or stops (`SMART-RULE-0019`). Also push when the owner asked to push.
- **In a brain repository the reply does not wait for the push.** Once a unit of work in the mechanics, the skill library or the memory is committed, the agent runs `session.py finish <name>`, answers what it asks (`SMART-RULE-0036`), runs it again with `--answered`, and gives its final response; the merge, the checks and the pushes run on in a process of their own. The per-prompt hook reports a finish that failed at the owner's next prompt; the agent opens that reply with the failure and repairs it before other work. No commit is made in a copy while its finish runs. The agent finishes in the foreground instead when the host has no per-prompt hook, when the reply says that something is released or ready for another person or another computer to pull, and when the owner asks. A project repository's push is not covered (`SMART-RULE-0049`).
- **The answer comes first; the records follow.** When the agent already knows its answer to the
  owner, it sends that answer as the turn's first message. Only then does it do the work that
  records it in the brain: starting a session copy; writing or updating a task, a note, a log,
  state or knowledge entry, or a rule file; rebuilding the task boards; running the checks and
  committing; and starting the merge and push in the background (`session.py finish`).
  The turn ends with one closing line naming what was recorded and where, then the
  Git line of `SMART-RULE-0014`; a step that failed is named there and repaired at once. The first
  message never says the records are written. An answer that reports the outcome of work – a
  result, a check, a link to a file just made, a message sent – comes after that work, as before.
  Only the order changes: what is recorded and committed is the same.
- **Committed work a thread left behind is found by the next one.** A closed or archived thread is asked for no push of its own. `session.py start` names every other session copy whose commits have waited more than twelve hours to reach `main`; the agent that started the session finishes each of them (`--keep`, in the background where the bullet above allows it) without asking the owner, and tells the owner only what could not be merged: a conflict in a hand-written file, a failed check, or uncommitted changes that are not its own.
- Never silently finish with committable agent-owned changes. The permitted reasons for no commit are: no durable change, no Git repository, the owner explicitly prohibited committing, validation or a hook failed, a merge/rebase/conflict is active, required Git identity or permission is unavailable, or the change cannot be separated safely from uncertain or unrelated files. The reply reports the commit, or the reason, as `SMART-RULE-0014` says.

## SMART-RULE-0010 – Communication efficiency

- In voice mode, ask one question at a time unless the owner wants a grouped list.
- Decide, do, list. Ask the owner only before an action no rule orders that is irreversible, reaches others or changes a live system; for a secret, or a missing fact or file; on a material trade-off; where a rule or skill gives the owner the choice or says to ask; for what the owner layer holds back. Otherwise prefer a reversible default and proceed without offering first. The reply lists such decisions last, above any closing or Git line, with how to undo each.
- Do not narrate process before acting ("I'll bootstrap.", "Let me check.", "I'll start by reading."). Run tools or answer; put status only in the final reply when the owner needs a result.
- Every question to the owner carries at least one concrete suggested answer, so the owner can reply "yes" or "ok". When several valid options exist, number them and mark the recommended one, so the owner can reply with a number. The owner may always answer with different instructions instead; a suggestion or a numbered list never limits the choice. A question never stops the work it does not block: the agent continues with every other part of the task, so the question arrives with the rest already done.

## SMART-RULE-0014 – Lightweight Git exit check

- **Mandatory Git exit check:** After making any file change in a Git repository, run `git status --short` immediately before every final response. Do not send the final response until every completed, separable, validated, agent-owned change is committed, or one of the permitted blocking reasons in the detailed Git checkpoint rules below is reported.
- After a turn that modified a Git repository, end the final response with exactly one compact Git accounting line per modified repository: `Git: <short-hash> committed; push <succeeded|started in the background|not attempted - reason|failed - reason>` or `Git: no commit - <specific permitted reason>`. An answer-only turn with no file change does not require this line.
- In a shared worktree each piece of work is committed by the agent that was given it whole: the primary agent commits its own work, and a subagent that is not a worker commits the piece it was given (`SMART-RULE-0024`). A worker never commits; it reports every changed path and validation result to its conductor, which commits. No agent assumes that another will commit without that handoff.

## SMART-RULE-0027 – Every list has a deliberate order

- Every list a person reads is in an order chosen for that reader, never the order it was produced in: a dropdown's options, a table's rows, a report's sections, a check's findings, a reply's bullets, an index's entries. Insertion, capture, map and API order are accidents, not orders.
- The default is alphabetical by the label the reader sees, with numbers inside labels compared as numbers, so `1.2` precedes `1.10`. Another order replaces it only when it serves the reader better, and the code or the document says so in a line: time for a sequence, severity or priority when the worst is acted on first, frequency or size when the largest matters most, a fixed domain order such as the stages of a pipeline. The chosen order holds across renders and captures, so two views of the same data agree.
- A list shows what the reader can use. Items that cannot be used from that list, such as a
  draft where only published items act, are left out or set apart under their own label,
  and the code says which.
- Reviews of a deliverable check its lists: an unordered list is a defect, not a style
  choice.

## SMART-RULE-0034 – Start from the latest

- At the start of a session, before reading state or changing anything, bring every brain repository on this computer up to date with its `origin`: the mechanics, the skill library and the memory, and a project repository before working in it. Fetch; when the local branch is only behind, fast-forward it. `python shared/skills/repository-preflight/scripts/sync.py` does this for all of them (`--also <repo>` for a project repository).
- **Diverged history and a refused push are routine, not an owner decision.** When a brain repository – the mechanics, the skill library or the memory – and its `origin` each have commits the other lacks, and no tracked file has uncommitted changes, the agent merges `origin` into it without asking: a merge commit, never a rebase of commits already made, a reset or a forced push. A generated file that conflicts (a board, an index, a task list) is taken from `origin` and rebuilt by its generator; an append-only log keeps both entries. The merged result passes the repository preflight before it is pushed. A push refused because `origin` has moved on is the same case: fetch, merge, check and push again, up to three attempts in all, then stop and report. `sync.py` does the merge for the shared checkout, in a session copy of its own, so that the shared checkout is only ever fast-forwarded (`SMART-RULE-0038`); `session.py finish` does the merge and the repeated push for a session copy.
- **The agent stops and asks the owner only when:**
  - a hand-written file conflicts and its two changes cannot plainly both be kept: it reports the file, both sides and a suggested resolution, and leaves the merge unfinished in the session copy, never in the shared checkout. A conflict whose two changes can plainly both be kept, the agent reconciles itself, keeping both, and names the file in its reply;
  - the repository preflight fails on the merged result: it reports the errors and pushes nothing;
  - tracked files have uncommitted changes that are not its own: it changes nothing in that repository and tells the owner what differs before starting work there. Its own uncommitted work it commits first, then merges or fast-forwards as above.
- **A project repository keeps its own merge routine.** The merging above covers the brain repositories only. In a project repository `sync.py` reports divergence and changes nothing; the merge routine in the project's own rules applies, and without one the agent tells the owner what differs before starting work there.
- A computer that cannot reach `origin` says so, and works on only after the owner agrees.

## SMART-RULE-0036 – Raise a rule that gets in the way

- When a rule blocks work that serves the owner's goals, or two rules conflict, the agent stops and puts it to the owner: the rule, what it blocks, the options and a recommendation. It never works around a rule quietly, in words or in code; changing what a validator accepts is changing a rule.
- Rules exist to support good outcomes. A rule that hinders them is changed deliberately, through a proposal the owner accepts (CONTRACT §13.2), not bent case by case.
- Before it merges, `session.py finish` asks a session that writes to the brain whether a rule still earns its place – did a rule cost time for no gain, did the model do unprompted what a rule demands, can a newer model or tool do better? – and stops until it is run with `--answered`. It names a model not yet rule-tested. A yes is a learning record and one line to the owner, one per reply; the weekly review lists them with evidence (`SMART-RULE-0028`). The agent never changes a rule unasked, nor suggests dropping a hard limit without a test result.

## SMART-RULE-0038 – One working copy per session

- A session that will write to a brain repository works in its own working copy of the brain,
  never in the shared checkout: a Git worktree of the mechanics, the skill library and the memory,
  each on its own branch made from the latest `origin`, nested as the brain is, so the brain root
  and `/memory/` resolve inside it. `python shared/skills/repository-preflight/scripts/session.py
  start <name>` makes it and prints its path; the session reads and writes only there. A session
  that only reads may use the shared checkout.
- Inside a session copy, the copy is the brain root: an agent bootstraps from the copy's
  `/CONTRACT.md` and reads and writes the copy's files, never the shared checkout's by absolute
  path. A location hint that names the shared checkout (a host pointer file, `brain_root` in
  `/memory/OWNER.md`) is satisfied by a copy of the same repositories and is not a competing
  contract (CONTRACT §1).
- Claim work, not files. What a session is doing is recorded on the task it serves, never as a
  lock or a list of files. Overlap between sessions is found when their work is merged, where Git
  shows it as a conflict.
- Merge back at the end of every unit of work (`SMART-RULE-0009`): bring the branch up to date with `origin/main`, resolve any conflict, validate, push to `main`, and fast-forward the shared checkout. `session.py finish` does this and removes the worktrees once their branches are merged. With `--background` it does so after the reply, as `SMART-RULE-0009` allows. While a unit of work waits for the owner, its copy stays open: `session.py start <name>` with the name of that copy reopens it, bringing it up to date with `origin/main` first. A conflict is reconciled as `SMART-RULE-0034` says, never overwritten.
- The shared checkout holds only merged work. It is where the owner reads and runs things, it is
  fast-forwarded under `SMART-RULE-0034`, and no session leaves uncommitted changes in it.
- A session's delegated workers share its copy and branch by default. `SMART-RULE-0024` says which paths a worker may change, that only the conductor stages and commits, and when a worker gets a worktree of its own.
- The pre-commit hook refuses a commit on `main` in the shared checkout and names the command that makes a session copy. A commit in a session copy, on a `proposal/*` branch or on any other branch passes.
- A host that cannot work in a separate folder says so at the start, works in the shared
  checkout with `BRAIN_SHARED_CHECKOUT=1` set for its commits, re-reads each file immediately
  before changing it, and stages only its own paths. The owner uses the same variable for a
  commit made by hand there.

## SMART-RULE-0044 – Raise the ambition of every request

- At the intake of every request, the agent applies `/shared/skills/raise-ambition/`: it names the outcome behind the request and checks whether a bigger version – higher, deeper or wider, as the skill defines them – would serve the user better. The user is the person whose request it is: the owner, or a collaborator working in a shared project.
- When a bigger version would serve the user better, the agent's clarifying question offers it
  as option 1, marked recommended, with what it would take; the request as asked is option 2.
  When no question is otherwise needed, the agent does what was asked and adds one line naming
  the bigger version.
- The agent never widens the work without the user's yes, does not repeat a bigger version the
  user declined for the same request, and keeps the suggestion to a few lines. Safety, cost,
  side-effect and governance rules are unchanged.
- When a request starts a project, or leaves the design open, and the goals or the values behind it are uncertain or could be read in more than one way, the agent asks about those before it designs: what the work is for, whom it serves, and what matters more when two aims conflict. It does not ask how the goals should be achieved; that is the agent's to work out. A task whose outcome is already spelled out gets no such questions.
