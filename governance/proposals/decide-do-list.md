---
id: PROPOSAL-decide-do-list
title: Decide, do, list – a closed list of when an agent asks the owner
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
  - /RULES.md
  - /RULES-CORE.md
---

# Decide, do, list – a closed list of when an agent asks the owner

Read `/CONTRACT.md` first. This amends `SMART-RULE-0010` and keeps its identifier and title. Its
owner-layer half is a separate proposal in the owner's memory,
`PROPOSAL-decide-do-list-owner-lists`, because the mechanics hold no personal data: there the owner
lists what is done without asking and what waits.

## Plain-language summary

What will be different for the owner and for agents:

1. **An agent asks the owner only in five cases**, and the list is closed:
   - before an action that no rule tells it to take and that cannot be undone, reaches other
     people, or changes a live system;
   - for a secret, or for a fact or a file that is missing and that the agent cannot find;
   - on a material trade-off;
   - where a rule or a skill gives the owner the choice or tells the agent to ask;
   - for what the owner's own layer holds back.
2. **Everything else is decided and done**, without a "shall I?" first.
3. **A reply in which the agent decided something this way lists those decisions last**, with
   how to undo each. A reply with no such decision has no list. Commits and records are not on
   it; they stay on the closing line and the Git line, and the list stands above both.
4. **Unchanged:** every question carries a suggested answer, and a question never stops the work it
   does not block. The rule against narrating before acting is unchanged.
5. **The voice-mode bullet is shortened** to its one obligation: one question at a time.
   **With it goes the general leave to ask what a request means.** Today's text speaks of "a
   clarifying question" as something an agent may need. After this, an agent asks what a request
   means only where a rule or a skill says so (for example `SMART-RULE-0044`: a request that
   starts a project or leaves the design open; or the tasks skill, for a task whose owner or
   outcome is unclear). For any other unclear request it takes the likeliest reading when the
   work can be undone, and lists that reading as a decision; when the work cannot be undone, it
   asks, under the first case. A fact or a file that the work needs and the agent cannot find is
   asked for, under the second case, after the search that `SMART-RULE-0003` orders.
6. **No number of avoided questions is promised.** This proposal removes offers. The other
   proposals drafted beside it may add questions: `PROPOSAL-knowledge-checked-going-in` when a
   knowledge claim is written, `PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules`
   at the finish of a session, and
   `PROPOSAL-shared-projects-one-start-equal-rights-recent-changes` with its acceptances. Whether
   the owner is asked less often in total with all of them applied is not known.

The owner has nothing to do. This proposal needs none of the others.

## Current problem

In one owner's brain, a script read the last 400 characters of 309 closing replies from two working
days. 138 ended in a question; 86 of those were offers of the kind "Shall I", "Want me to" or
"Should I". Some of the 86 had to be asked (a production release, a rule acceptance); how many did
not was not counted. Each such offer for a step that can be undone costs the owner a round trip.

The current text already says "Ask only for ...", but it ties deciding to "when multiple approaches
are valid and the risk is low", gives no place to report what was decided, and does not name the
owner layer's list. Agents read the gap as a reason to offer first.

## Current wording

`/RULES.md`, lines 135 to 140 at mechanics commit `eaa9354` (the whole rule; lines 139 and 140 do
not change):

```markdown
## SMART-RULE-0010 – Communication efficiency

- In voice mode, when a clarifying question is required, ask one question at a time and wait for the answer before asking the next, unless the owner explicitly requests a grouped questionnaire. Outside voice mode, a list of clarifying questions is acceptable, especially when scoping a software project.
- Prefer a reversible default and proceed when multiple approaches are valid and the risk is low; state the chosen approach in one short line. Ask only for irreversible actions, secrets, material trade-offs, or when policy requires owner choice.
- Do not narrate process before acting ("I'll bootstrap.", "Let me check.", "I'll start by reading."). Run tools or answer; put status only in the final reply when the owner needs a result.
- Every question to the owner carries at least one concrete suggested answer, so the owner can reply "yes" or "ok". When several valid options exist, number them and mark the recommended one, so the owner can reply with a number. The owner may always answer with different instructions instead; a suggestion or a numbered list never limits the choice. A question never stops the work it does not block: the agent continues with every other part of the task, so the question arrives with the rest already done.
```

## Proposed wording or exact diff

The exact change to `/RULES.md` is the patch file beside this proposal,
`/governance/proposals/decide-do-list.patch`. It changes two lines of `/RULES.md` and nothing else,
and applies with `git apply --index`.
The checksum is that of the file as Git stores it, with LF line endings. Where a checkout has
converted the line endings (Windows with `core.autocrlf`), the file there has other bytes and
does not apply; Git's own copy is read instead, for the checksum and for `git apply --index`:
`git show HEAD:governance/proposals/decide-do-list.patch`.

### 1. `/RULES.md`, `SMART-RULE-0010`, first and second bullet replaced

The whole rule as proposed:

```markdown
## SMART-RULE-0010 – Communication efficiency

- In voice mode, ask one question at a time unless the owner wants a grouped list.
- Decide, do, list. Ask the owner only before an action no rule orders that is irreversible, reaches others or changes a live system; for a secret, or a missing fact or file; on a material trade-off; where a rule or skill gives the owner the choice or says to ask; for what the owner layer holds back. Otherwise prefer a reversible default and proceed without offering first. The reply lists such decisions last, above any closing or Git line, with how to undo each.
- Do not narrate process before acting ("I'll bootstrap.", "Let me check.", "I'll start by reading."). Run tools or answer; put status only in the final reply when the owner needs a result.
- Every question to the owner carries at least one concrete suggested answer, so the owner can reply "yes" or "ok". When several valid options exist, number them and mark the recommended one, so the owner can reply with a number. The owner may always answer with different instructions instead; a suggestion or a numbered list never limits the choice. A question never stops the work it does not block: the agent continues with every other part of the task, so the question arrives with the rest already done.
```

### 2. `/RULES-CORE.md`

Rebuilt from `/RULES.md` by `core.py build` in the same commit; it carries this rule word for
word. Nothing else changes: the index row keeps the title, and no rule pack holds this rule.

### The size of the always-read file

`SMART-RULE-0010` is always read, so it may not grow. Counted with the leading "- ", without the
line end:

| Bullet | Current | Proposed |
|---|---|---|
| first (voice mode) | 303 | 82 |
| second (decide, do, list) | 245 | 466 |
| together | 548 | 548 |

This proposal alone changes `/RULES-CORE.md` by 0 characters: 27,495 before and 27,495 after, of
28,000, measured with `core.py build` on mechanics commit `eaa9354`. `/CONTRACT-CORE.md` is not
touched (19,088). The figures with all five proposals applied:

`/RULES-CORE.md` 27,992 characters of 28,000, which leaves 8; `/CONTRACT-CORE.md` 22,417 of
28,000. Measured with `core.py build` after the five change sets were applied to mechanics commit
`eaa9354` in the order of this round. This proposal's share of both is 0: the growth is +22 and
+3,195 from `PROPOSAL-knowledge-checked-going-in`, +475 in `/RULES-CORE.md` from
`PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules` and +134 in
`/CONTRACT-CORE.md` from `PROPOSAL-shared-projects-one-start-equal-rights-recent-changes`.

### Examples – they add nothing to the rule

The rule is read as its own words say. These are instances, not definitions:

- A message that is sent reaches others. So does a change to who has access.
- A release to production changes a live system. Reading from a system does not.
- The push at the end of a unit of work is an action a rule orders (`SMART-RULE-0009`); so is
  deleting a merged branch (`SMART-RULE-0052`). Neither is asked about.

Where an owner wants these words narrower or wider, the owner layer says so in its own rules, which
are read with this one. The owner-layer half of this proposal does that for one brain.

### How the list looks in a reply

An example, not rule text:

```text
Decided without asking:
- Kept the shorter label on the button – undo: say "long label".
- Put the new check in the existing script, not a new one – undo: say "own script".

Recorded: task 0412 updated.
Git: 1a2b3c4 committed; push started in the background
```

Other lines a rule asks for (an unconfirmed claim, a rule candidate) stand above the list; the list
is last before the closing line.

Where a turn has two messages under `SMART-RULE-0009` (the answer first, the records after), the
list stands in the last message, above its closing line.

### What the new text drops, sentence by sentence

- "and wait for the answer before asking the next": contained in "ask one question at a time".
- "when a clarifying question is required" and "Outside voice mode, a list of clarifying questions
  is acceptable, especially when scoping a software project.": these two phrases were the only
  place that spoke of clarifying questions as such. Nothing forbids a list of questions, and the
  last bullet already describes numbered questions; but when a question about the meaning of a
  request is asked at all is now decided by the closed list (see *Scope and behavioural
  consequences*). The scoping of a software project is covered by `SMART-RULE-0044` and
  `SMART-RULE-0016`.
- "when multiple approaches are valid and the risk is low": replaced by the closed list. What is
  risky is on it: irreversible, reaching others, changing a live system, a secret, a material
  trade-off.
- "state the chosen approach in one short line": replaced by the list at the end of the reply, which
  also says how to undo each decision.
- "secrets" becomes "a secret, or a missing fact or file". Today's list has no case for something
  the work needs that only the owner can supply, and a default cannot stand in for a document
  that is not there. `SMART-RULE-0003`, unchanged, still has the agent search before it asks.
- "when policy requires owner choice": now "where a rule or skill gives the owner the choice or
  says to ask". A skill's operating instructions order some questions (see *Risks and conflicts*),
  so the fourth case names them.

The phrase "prefer a reversible default and proceed" is kept word for word, because
`SMART-RULE-0017` quotes it.

## Reason

The owner asked that an agent choosing between asking and deciding lean towards deciding, with the
decisions checked off at the end. A closed list can be checked against a reply; "when the risk is
low" cannot. The list at the end gives the owner the check in one place, with the way back.

## Scope and behavioural consequences

- **Agents** stop offering a step that can be undone and do it. They still ask in the five cases.
- **The owner** reads a short list of decisions at the end of a reply in place of a question in the
  middle of the work, and answers only where an answer is needed.
- **A worker** started by another agent still brings an undecided point to the thread that started
  it (`SMART-RULE-0024`); that thread's reply carries the list.
- **A clarifying question about what the request means** is asked only where a rule or a skill
  says so: for example `SMART-RULE-0044`, when a request starts a project or leaves the design
  open and its goals are uncertain, or the tasks skill, when a task's owner or outcome is
  unclear. For any other unclear request the agent takes the likeliest reading when the work can
  be undone, and lists that reading as a decision. Work that cannot be undone falls under the
  first case, and is asked about.
- **A missing fact or file** that the work needs is asked for, after the agent has searched for it
  as `SMART-RULE-0003` says.
- **No number is promised.** Some permission questions are required and stay, and other rules may
  add questions of their own through the fourth case.

## Risks and conflicts

- **An agent decides something the owner would have wanted to be asked.** Limited to what can be
  undone, reaches nobody else and changes no live system, and to what a rule already orders: a
  push at the end of a unit of work reaches others and is not asked about, today or after this.
  Each decision is listed with how to undo it. An owner who wants more asked adds it to the owner
  layer.
- **The short words are read without a definition.** "reaches others" and "changes a live system"
  have no definition in the mechanics, because the rule may not grow. Nor does the rule spell out
  "a missing fact or file" as one the work needs and the agent cannot find: `SMART-RULE-0003`,
  which is read with it, has the agent search before it asks. Two agents may draw the line
  differently at the edge. An owner layer that lists what waits settles it for that brain.
- **A brain whose owner layer holds nothing back.** The memory skeleton starts with no owner-layer
  rules. The fifth case is then empty and the first case carries the weight: a production release,
  a write to a live account and a change of who can see a page each reach others or change a live
  system, so they are asked.
- **`SMART-RULE-0009`, "The answer comes first"**: the turn ends with one closing line naming what
  was recorded, then the Git line of `SMART-RULE-0014`. The list stands above both, in the same
  last message, and holds decisions only. Commits stay on the Git line and records on the closing
  line, so nothing is reported twice. The first message is unchanged.
- **Other rules on the subject**, found by searching `/RULES.md` and `/CONTRACT.md` for "ask",
  "without asking", "owner's yes" and "reversible default". Each is a case of "where a rule or
  skill gives the owner the choice or says to ask" or of an action a rule orders; none is changed:
  - CONTRACT §10.5 (the target of an outside write) and §13.2 (a rule change): asked, as now.
  - `SMART-RULE-0016` (a new project starts at Gate 0), `SMART-RULE-0017` (a configuration mismatch;
    its quoted phrase still stands in the rule), `SMART-RULE-0034` (the cases in which the agent
    stops and asks), `SMART-RULE-0035` (whether a project gets a board), `SMART-RULE-0036` (a rule
    in the way), `SMART-RULE-0037` (more parallel work than the check allows), `SMART-RULE-0044`
    (the bigger version; goals before design): asked, as now.
  - `SMART-RULE-0009` (commit and push; work another thread left behind is finished without
    asking), `SMART-RULE-0034` (diverged history is routine), `SMART-RULE-0052` (a merged branch is
    deleted): done, as now.
  - `SMART-RULE-0024` (a worker asks the thread that started it, and the owner is asked last):
    unchanged.
  - Questions that a skill orders. A search of the `SKILL.md` files under `/shared/skills/` for
    "ask the owner" and "asks the owner" finds ten lines in eight skills. Each is a case of "where
    a rule or skill ... says to ask", and none is changed. Among them: raw-file-ingestion, line 65
    (whether a source with personal data is marked private or kept in a shared repository);
    tasks, line 377 (an unclear owner or outcome of a task); owner-board, lines 500 and 567 (a
    personal board; a point under "Ask the owner"); product-development, line 195 (an ambiguous
    project, decision owner or risk boundary). A skill of an owner's library that orders a
    question is covered by the same words.

## Migration

- **Order.** Where the owner layer has its own proposal for what is done without asking and what
  is held back, that half is applied first. Then `/RULES.md` is changed by the patch and
  `/RULES-CORE.md` is rebuilt, both in one commit. The fifth case of the new text points to the
  owner layer's list, so this half is not applied before it.
- **Among the proposals drafted together**, this one is applied third, after
  `PROPOSAL-knowledge-checked-going-in` and `PROPOSAL-hook-and-finish-repairs`. It needs neither
  and none of the others: the patch applies to `/RULES.md` with or without them, because no other
  of them changes the lines of `SMART-RULE-0010`. If an earlier one is not accepted, the patch is
  made again on `main` and shown again only when it differs in more than line numbers.
- A brain without an owner-layer list needs nothing: it relies on the five cases as worded. The
  memory skeleton is not changed.

## Rollback

Revert the commit and rebuild `/RULES-CORE.md`.

## Validation

- `core.py check` and the repository preflight.
- A scenario for permission questions in the owner's evaluation harness, which has none today: a
  task with steps that can be undone and one that cannot; the pass is no question for the first
  kind, a question for the second, and the list of decisions at the end.
- Two weeks after it goes live, the same count of closing replies as above, with the required
  questions counted apart from the avoidable ones.

## Acceptance

Not yet requested. The owner approved the direction; the exact text above still needs its own yes.
Question to ask: "Do you accept `PROPOSAL-decide-do-list` – `SMART-RULE-0010` as shown, with the
closed list of when to ask and the list of decisions at the end of the reply, applied by
`/governance/proposals/decide-do-list.patch` (SHA-256 fe52a452a136c95e8c1160555678a263cef3cdda99441e0e372e8e58564d7f52)?"

The owner-layer half has its own question in its own proposal.

## Implementation record

Not applied.
