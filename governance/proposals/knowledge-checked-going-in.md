---
id: PROPOSAL-knowledge-checked-going-in
title: A knowledge claim is checked when it goes in and raised when it is used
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
previous_contract_version: 3.11.0
new_contract_version: 3.12.0
target_files:
  - /CONTRACT.md
  - /CONTRACT-CORE.md
  - /RULES.md
  - /RULES-CORE.md
  - /rules/node-files.md
  - /rules/files-and-sources.md
  - /repository-manifest.json
  - /shared/templates/library-skeleton/repository-manifest.json
  - /shared/skills/repository-preflight/SKILL.md
  - /shared/skills/repository-preflight/scripts/checks_b.py
  - /shared/skills/repository-preflight/scripts/preflight.py
  - /shared/skills/repository-preflight/scripts/check_output.py
  - /shared/skills/repository-preflight/scripts/hooks.py
  - /shared/skills/repository-preflight/scripts/recall.py
  - /shared/skills/repository-preflight/tests/test_checks_b.py
  - /shared/skills/repository-preflight/tests/test_knowledge_warning.py
  - /shared/skills/repository-preflight/tests/test_recall.py
  - /shared/skills/delegate-work/templates/worker-brief.template.md
---

# A knowledge claim is checked when it goes in and raised when it is used

Read `/CONTRACT.md` first. This amends `SMART-RULE-0040` and keeps its identifier.

## Plain-language summary

After this proposal nothing about knowledge claims refuses a commit that today's rules let through,
and no date refuses one. A commit that adds more `unverified` lines to the knowledge files in the
memory than it removes draws a warning: the warning is printed with the commit, and the commit is
made. The owner may choose a refusal in place of the warning; the warning is what this text
proposes (see "The choices" below).

What changes:

1. **A claim is checked before it is written into a knowledge file.** Checked means: the owner said
   it, or it was read from the system that holds the fact, or it was compared with a source that is
   the record of it, or with a second, independent source. A vendor's own current documentation
   counts as the record of what the vendor documents; how a system behaves in fact is read from
   the system. Anything else – an inference, the agent's own calculation, a reading of an unclear
   source, what one document merely asserts – is uncertain, and the agent asks the owner before
   writing it. What the owner cannot confirm stays out of the knowledge file; the claim and its
   question are kept in a task.
2. **Nothing new is written as `unverified`.** A worker or a scheduled run, which cannot ask, writes
   nothing uncertain into a knowledge file. A worker's question goes to its conductor – the thread
   that started it – whose next reply asks the owner; a run with no conductor opens a task that
   waits on the owner.
3. **When later input differs from a recorded claim**, the agent asks at once which is right, naming
   both with their dates and sources, and relies on neither value until the owner answers: work
   that depends on the claim waits, other work goes on. The answer is recorded that day: a claim
   that stands is marked as confirmed, one that changes is replaced. When the owner states the new
   value as a change, that is the answer. A figure that is expected to move and is read again is a
   new dated claim, not a conflict.
4. **When a reply rests on an old claim still marked `unverified`, or an agent acts on one**, the
   reply says so, states the claim, and asks the owner to confirm or correct it. The answer is
   written back. The mark counts wherever the file puts it – on the line, in a heading, beside a
   table – except that a confirmation on a claim's own line outweighs it, and claims from one
   section are asked about in one line. A scheduled run that acts on such a claim names it in a
   task that waits on the owner. In a project repository shared between brains the line that
   records a confirmation names the person who gave it, never "the owner".
5. **Review dates go.** The contract no longer offers "review by", and no commit is refused because
   a date has passed. Nothing is added to the weekly report. The "as of" date stays.
6. **The commit check that exists today stays exactly as it is:** a line added to a knowledge file
   in the memory that cites a source carries an evidence status, or the commit is refused.

The owner will see more questions at the moment a claim is written, and this line when an answer
rests on an unconfirmed claim:

```text
Unconfirmed: this rests on "Panel price: $465 each" (/memory/projects/example/KNOWLEDGE.md, as of 2026-09-20, unverified against the order). Is that right?
```

### The choices

The first is about the rule: what happens when a commit adds a new `unverified` line to a
knowledge file all the same.

- **A warning (proposed).** The commit is made. The check that runs at every commit (the commit
  hook) prints one line that names the file and says to ask the owner or to leave the claim and its
  question in a task. It warns when the commit adds more `unverified` lines than it removes, so a
  commit that confirms one old claim and adds one new `unverified` line draws none. The owner wrote
  on 1 January 2027 that this should not be an error at the push but be raised when the claim is
  used; item 4 above is what raises it.
- **A refusal.** The same count refuses the commit until the line is confirmed or taken out. It
  would hit the commit that adds the claim, not an unrelated one, but it is a refusal that today's
  rules do not have. A line that uses the word in another sense would have to be reworded, and a
  memory's markers would have to be migrated before the code lands. Choosing it changes one line
  of code, the tests, the sentence under the list in CONTRACT §11.6 and the *Failure behaviour*
  bullet; the patch and its checksum then change, and the text is shown again before acceptance.

The second is about timing only: whether the review dates leave a memory's knowledge files before
this proposal is accepted, on the owner's word alone, or as its first step after acceptance
(*Migration*, "Order"). Today's contract allows either, because a review date is optional there.
A knowledge file's own standing instruction to write a kind of fact as `unverified` changes with
the contract in both cases, not before.

## Current problem

- **A date put the checking off.** A claim "may carry a date to check it by". Nothing said when to set
  one or which. In one owner's memory, claims written as unverified got a date about a month ahead;
  when the date came, the date was moved and the claim was not checked.
- **The alarm came at the wrong place.** A passed date refuses every commit to the repository that
  holds the claim, whatever the commit is about. When the claim is used in an answer, nothing is said.
- **Nothing is checked at writing.** The only test is formal: a new line that cites a source must
  contain `unverified` or `verified by`.
- **The contract contradicts itself.** Section 4 says a knowledge file is not for unverified claims;
  section 11.6 rule 3 has a claim carry `unverified` until it is confirmed.
- **A wrong citation.** Section 4 cites proposal `RULE-2026-0045` for the review date. That identifier
  belongs to a different proposal. The rule came in as part 8 of `PROPOSAL-research-changes`.

## Exact changes

Line numbers are those of the files at mechanics commit `eaa9354`.

### 1. CONTRACT §5.2 – the home of the rule (always read)

Added after the paragraph that ends "(section 16.1)." (line 300):

```markdown
A claim is checked before it enters a knowledge file – a `KNOWLEDGE.md` or a subject file beside one (`SMART-RULE-0040`). An API entry keeps its own status under `SMART-RULE-0013`.

- **Checked** is one of three: the owner said it; it was read from the system that holds the fact; it was compared with a source that is the record of it, or with a second, independent source (section 11.6). The line says which and when: `verified by <who or what> <date>`; in a project repository shared between brains it names the person, never "the owner".
- **Uncertain** is everything else: an inference, the agent's own calculation, a reading of an unclear source. The agent asks the owner before writing it, and writes what the owner confirms. What the owner cannot confirm stays out of the knowledge file; the claim and its question are kept in a task. Nothing new is written as `unverified`.
- **When the owner cannot be asked** – a worker, a scheduled run – nothing uncertain goes into a knowledge file. A worker reports the claim and its question to its conductor (`SMART-RULE-0024`), whose next reply asks the owner. A run with no conductor opens a task that waits on the owner and holds both; the next session that reports to the owner asks it.
- **When later input differs from a recorded claim** – the owner says something else, a document or a system shows another value – the agent asks at once which is right, naming both with their dates and sources, and relies on neither until the owner answers. The answer is recorded that day: a recorded claim that stands is confirmed on its line, as the next bullet writes it; one that changes is replaced as section 4 says, the old claim struck through and dated, the new one with its date. When the owner states the new value as a change, that is the answer, and it is recorded. A later reading of a figure that is expected to move is a new dated claim, not a conflict. A worker or scheduled run that meets a difference changes nothing, and passes the question on as above.
- **When a reply rests on a claim marked `unverified`, or an agent acts on one**, the reply says so in a line of its own, with the claim, its file and its date, and asks the owner to confirm or correct it: `Unconfirmed: this rests on "<claim>" (<file>, as of <date>, unverified). Is that right?` The mark counts wherever the file puts it: on the line, in the heading, above or below a table; a confirmation on a claim's own line outweighs any such mark for that claim. Claims from one section are asked about in one line. The answer is written back to the claim: `verified by the owner <date>` (with the person's name in a shared project repository), or the correction as above. When the owner cannot confirm it, the claim stays `unverified`, and the next reply that rests on it says so and names who could confirm it. A worker names the claim under "Assumed or unverified" in its result, and the conductor's reply carries the line; a run with no conductor names it in a task that waits on the owner, and the next session that reports to the owner asks it.
```

### 2. CONTRACT §4, `KNOWLEDGE.md`, line 245

Current:

```markdown
Do not use it for temporary instructions, current status or unverified claims.
```

Proposed:

```markdown
Do not use it for temporary instructions or current status. A claim enters it checked (section 5.2).
```

### 3. CONTRACT §4, `KNOWLEDGE.md`, line 247, one clause

Current: `everything this section and section 11.6 say of `KNOWLEDGE.md` holds for it`

Proposed: `everything this section and sections 5.2 and 11.6 say of `KNOWLEDGE.md` holds for it`

### 4. CONTRACT §4, `KNOWLEDGE.md`, lines 249–255

Current:

```markdown
A claim that can change carries the date it was true as of, and may carry a date to check it by:
`(as of 2026-09-20)` or `(as of 2026-09-20; review by 2026-12-31)`. When a claim is replaced, the
old one is kept and marked, never overwritten or silently deleted:
`~~Agreed price: $500,000~~ (superseded 2026-09-20 by the line below)`, followed by the new claim
with its own date. A timeless fact needs no date. The repository preflight fails on a claim whose
review date has passed, so stale knowledge surfaces instead of being served as current
(proposal `RULE-2026-0045`).
```

Proposed:

```markdown
A claim that can change carries the date it was true as of: `(as of 2026-09-20)`. A timeless fact
needs no date. When a claim is replaced, the old one is kept and marked, never overwritten or
silently deleted: `~~Agreed price: $500,000~~ (superseded 2026-09-20 by the line below)`, followed
by the new claim with its own date. A claim carries no date to check it by: section 5.2 says when
it is checked, asked about and confirmed.
```

### 5. CONTRACT §11.6, rule 3 (lines 786–789) and the sentence under the list (line 793)

Current:

```markdown
3. Knowledge written from such content names its source (`/memory/sources/...` or the raw path)
   and its evidence status on the same line: `unverified` until the owner or an independent check
   confirms it, then `verified by <who or what>`. Only the owner's own statements and verified
   facts enter `KNOWLEDGE.md` as established.
```

```markdown
The repository preflight checks rule 3 on lines being added to a `KNOWLEDGE.md`.
```

Proposed:

```markdown
3. Knowledge written from such content names its source (`/memory/sources/...` or the raw path)
   and what checked it on the same line: `verified by <who or what>` (section 5.2). Such content
   checks only what it is the record of – an invoice its amount, a signed agreement its terms, a
   vendor's own current documentation what the vendor documents (not how the system behaves in
   fact, which is read from the system). What it asserts about anything else is uncertain until
   the owner, the system that holds the fact or a second source confirms it. Only the owner's own
   statements and checked facts enter `KNOWLEDGE.md`.
```

```markdown
The repository preflight checks rule 3 on lines being added to a `KNOWLEDGE.md` in the memory: it
fails on a line that cites a source and says neither `verified by` nor `unverified`. When a commit
adds more `unverified` lines to the memory's knowledge files than it removes, it warns and refuses
nothing.
```

### 6. CONTRACT §13.1, "When facts conflict" and "When uncertain" (lines 836–841; always read)

Current:

```markdown
- create a review task when resolution matters

When uncertain:

- label the item as unverified, provisional or incomplete
- do not store inference as immutable knowledge
```

Proposed:

```markdown
- create a review task when resolution matters; for a knowledge claim, ask the owner at once (section 5.2)

When uncertain:

- outside a knowledge file, label the item as unverified, provisional or incomplete
- write nothing uncertain into a knowledge file: ask the owner first (section 5.2)
```

### 7. `/RULES.md`, the index row of `SMART-RULE-0040` (line 65)

Current:

```markdown
| `SMART-RULE-0040` | Dated and superseded knowledge claims | `/CONTRACT.md` §4 (`KNOWLEDGE.md`); `/shared/skills/repository-preflight/` | writing or changing a claim in a `KNOWLEDGE.md` |
```

Proposed:

```markdown
| `SMART-RULE-0040` | Checked, dated and superseded knowledge claims | `/CONTRACT.md` §5.2, §4 (`KNOWLEDGE.md`); `/shared/skills/repository-preflight/` | writing, changing or using a claim in a `KNOWLEDGE.md` |
```

### 8. Preflight `SKILL.md`, *Failure behaviour*, the bullet "knowledge by subject" (line 449)

Current:

```markdown
- **knowledge by subject (CONTRACT §4):** the checks on a `KNOWLEDGE.md` – a claim past its review date, new knowledge that cites a source without an evidence status – cover every Markdown file in a `knowledge/` folder beside one; fail when a `KNOWLEDGE.md` in the mechanics or the memory is longer than 28,000 characters. A project repository's `brain/KNOWLEDGE.md` is not checked here; `scripts/state.py check --knowledge` names it
```

Proposed, two bullets:

```markdown
- **knowledge claims (CONTRACT §5.2, §11.6):** in the memory, fail when a line being added to a `KNOWLEDGE.md` cites a source (a `raw/` or `sources/` path) without an evidence status (`unverified`, or `verified by ...`). Warn, and refuse nothing, when the lines being added to knowledge files hold the word `unverified` more often than the lines being removed from them: a claim is checked before it is written. A line that already said `unverified` and is changed, confirmed, superseded or moved therefore draws no warning; a struck-through line is not counted; while a merge is in progress, a line the merged-in commit already holds is not counted; a line that uses the word in another sense is counted like any other. The pre-commit hook prints this warning with the commit it lets through. A date to review a claim by is not checked: nothing fails and nothing warns because a date has passed
- **knowledge by subject (CONTRACT §4):** the checks on a `KNOWLEDGE.md` cover every Markdown file in a `knowledge/` folder beside one; fail when a `KNOWLEDGE.md` in the mechanics or the memory is longer than 28,000 characters. A project repository's `brain/KNOWLEDGE.md` is not checked here; `scripts/state.py check --knowledge` names it
```

The first half of the first bullet is today's check in today's words; until now the skill named it
only inside the bullet on subject files.

### 9. Worker brief, item 7 (lines 60–62; it digests §4 and §11.6, `SMART-RULE-0007`)

Current:

```text
7. Knowledge claims (CONTRACT §4, §11.6): every claim that can change carries, on the same line,
   "(as of YYYY-MM-DD; source: <where it came from>, <unverified | verified by whom>)"; nothing
   unverified is written as established fact.
```

Proposed:

```text
7. Knowledge claims (CONTRACT §5.2, §4, §11.6): a claim enters a knowledge file only checked, and
   carries on the same line "(as of YYYY-MM-DD; source: <where it came from>, verified by <who or
   what>)". Write nothing uncertain there, and change no recorded claim that your input differs
   from: report the claim and its question in your result. A claim marked unverified that your
   result rests on is named under "Assumed or unverified".
```

### 10. Code, tests and the rest of the preflight skill

The exact change set – items 1 to 9, the code, the tests and the version – is one patch file beside
this file, `/governance/proposals/knowledge-checked-going-in.patch`, SHA-256 `a0c7b051c6ff6de73fd11cf51c9967b31f3889f45af8dd4b19d94cd294d19be1`. It is
made with `git diff` against mechanics commit `eaa9354` and applies from the repository root with
`git apply --index`. It leaves out the generated files; `core.py build` writes them.

The checksum is that of the file as Git stores it, with LF line endings. Where a checkout has
converted the line endings (Windows with `core.autocrlf`), the file there has other bytes and
does not apply; Git's own copy is read instead, for the checksum and for `git apply --index`:
`git show HEAD:governance/proposals/knowledge-checked-going-in.patch`.

In words:

- **`scripts/checks_b.py`:** `validate_knowledge_review_dates` and its pattern are removed, with the
  error message that cited `RULE-2026-0045`. The check of a source-citing line
  (`validate_knowledge_provenance`, `added_knowledge_lines`) is not touched: not one character of it
  changes. A new function, `warn_new_unverified`, counts `unverified` in the lines a commit adds to
  and removes from the memory's knowledge files, struck-through lines left out, and adds a warning
  for each file that gained when the commit adds more than it removes. While a merge is in progress
  it counts a line only when the line is also new against the commit being merged in, so a merge
  draws no warning for what the other side had already committed.
- **`scripts/preflight.py`:** the call of the removed function goes. The new function is called with
  the list of warnings, so its finding is printed as a `WARNING:` line, as every warning of the
  validator is, and the result stays a pass.
- **`scripts/check_output.py` and `scripts/hooks.py`:** the pre-commit hook prints nothing today when
  the preflight passes, so a warning would be read only by whoever runs `preflight.py` by hand. The
  hook now prints this one warning with the commit it lets through, after the words "the commit is
  not refused". It adds two lines to `hooks.py` (766 to 768 lines of the 800 a code file may have).
  Every other warning stays where it is.
- **`tests/test_checks_b.py`:** the two review-date tests go. New tests: a passed review date
  refuses nothing and draws no warning; a new `unverified` claim draws a warning and no error; the
  check of a source-citing line gives the same one error as before; an old claim may lose its
  review date, be confirmed or be superseded; a claim moved to another file is not new; a merge
  does not count the other side's lines; a subject file is covered; a removed line that looks like
  a file name in the diff is counted with its file; a memory that is no repository draws nothing;
  the two limits named under "Risks and conflicts".
- **`tests/test_knowledge_warning.py`, new:** the whole preflight over a fictional brain passes with
  exactly one more warning after such a line is added; and a commit through the hook Git runs is
  made and shows this warning, and no other.
- **`scripts/recall.py`, `tests/test_recall.py`, and "Searching the whole brain" in the skill:** a hit
  in a knowledge file whose line, or the heading above it, says `unverified` has `UNVERIFIED` before
  its excerpt, and the last line counts them. It is an aid only: a status written under a table or in
  the line above is not seen. The rule in §5.2 is the safeguard.
- **The rest of the skill:** one new bullet beside "A failed check says why" says what the hook
  prints when a commit passes.
- **Nothing is added to the weekly clean-up report.** That report already counts the preflight's
  warnings by kind, so it shows this one only while uncommitted knowledge lines stand in the
  checkout it is run in.

`/CONTRACT-CORE.md`, `/RULES-CORE.md`, `/rules/node-files.md` and `/rules/files-and-sources.md` are
rebuilt from the contract and the rules. The contract's version becomes 3.12.0 (minor: behaviour
changes, and everything already written stays valid), in `/CONTRACT.md`, `/repository-manifest.json`
and the manifest of the library skeleton. If
`PROPOSAL-shared-projects-one-start-equal-rights-recent-changes` is applied first, this one goes
from 3.12.0 to 3.13.0. The patch file carries the three version lines as 3.11.0 to 3.12.0; in that
order those three hunks do not apply (tried), so the patch is exported again with 3.12.0 to 3.13.0
and its SHA-256 is shown before it is applied. Nothing else in it changes.

Sizes, this proposal alone, measured with `core.py`'s own rendering before and after the patch:
`/RULES-CORE.md` 27,495 to 27,517 characters (+22) of 28,000; `/CONTRACT-CORE.md` 19,088 to 22,283
(+3,195) of 28,000; `/rules/node-files.md` 18,485 to 18,373 (−112); `/rules/files-and-sources.md`
4,865 to 5,387 (+522). With all five proposals of this round applied:

`/RULES-CORE.md` 27,992 characters of 28,000, which leaves 8; `/CONTRACT-CORE.md` 22,417 of
28,000. Measured with `core.py build` after the five change sets were applied to mechanics commit
`eaa9354` in the order of this round. Beside this proposal's +22 and +3,195 stand +475 in
`/RULES-CORE.md` from `PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules`
and +134 in `/CONTRACT-CORE.md` from `PROPOSAL-shared-projects-one-start-equal-rights-recent-changes`;
the other two add nothing to either file.

## Reason

A check that can be put off was put off, and a block that hits an unrelated commit produced new dates,
not checks. The moment a claim is written is the one moment when its source is open and the agent can
ask. The moment it is used is the one moment when the owner cares whether it is right. A warning at
the commit says so to the agent that is writing; it stops nobody's work.

## Scope and behavioural consequences

- **Agents** ask before writing an uncertain claim, ask at once when input differs from a recorded
  claim, and say so in a line of its own in a reply that rests on an `unverified` claim, as shown
  above.
- **The owner** answers more questions when knowledge is written, and none by a deadline.
- **Workers and scheduled runs** write nothing uncertain into a knowledge file and change no recorded
  claim that their input differs from. The question goes to the conductor or into a task that waits
  on the owner.
- **Commits:** no commit fails because of a date, and no commit fails that passes today. A commit to
  the memory that adds more `unverified` lines to knowledge files than it removes is made; the hook
  prints a warning that names the file and says to ask the owner or leave the question in a task.
- **Where it holds:** every `KNOWLEDGE.md` and every subject file beside one, in the mechanics, the
  memory and project repositories. The refusal that stays and the new warning cover the memory only,
  as the checks did before. In a project repository shared between brains the line that records a
  confirmation names the person who gave it.
- **What is not touched:** `unverified` outside knowledge files – a handover, a worker's result, a
  skill's own notes on an outside system, a report – stays allowed (§13.1 as amended). An API entry
  in an access skill's `knowledge/` folder keeps `status: pending` for a hypothesis
  (`SMART-RULE-0013`).

A worked case of a differing value:

```text
Two values for the agreed price: the knowledge file says $500,000 (as of 2026-09-20, verified by the owner); the quote filed today says $465,000 (/memory/sources/quote-2.md, dated 2027-01-03). Which is right?
```

and what is written after the answer:

```markdown
- ~~Agreed price: $500,000 (as of 2026-09-20, verified by the owner 2026-09-20)~~ (superseded 2027-01-03 by the line below)
- Agreed price: $465,000 (as of 2027-01-03; source: /memory/sources/quote-2.md, verified by the owner 2027-01-03)
```

## Risks and conflicts

- **More questions.** Several uncertain claims from one piece of work may be asked together
  (`SMART-RULE-0010` allows numbered questions); no rule orders it. A claim the owner cannot
  confirm stays out of the knowledge file, and the claim and its question are kept in a task
  (§5.2 as proposed).
- **A vendor's documentation can be wrong or out of date.** §11.6 rule 3 as proposed lets a
  vendor's own current documentation check what the vendor documents, so an API limit or a price
  list is written without a question to the owner, who could not confirm it anyway. The line
  names the page and the date; what a system does in fact is still read from the system.
- **Work waits on an answer** when input differs from a recorded claim: the agent relies on neither
  value. Work that does not depend on the claim goes on.
- **A warning can be passed over.** The rule in §5.2 forbids a new `unverified` line; the check only
  says so. A line that is written all the same is raised when a reply next rests on it.
- **Where the warning is seen.** At the commit, printed by the hook, and whenever `preflight.py` is
  run over uncommitted changes: the count reads uncommitted changes only. So it is not seen at the
  finish of a session once its lines are committed, and not for a commit made without the hook.
  Like today's check of a source-citing line, the count compares the working files with the last
  commit, whether or not a change is staged: a change left out of the commit is counted with it,
  so it can draw the warning or, when it removes an `unverified` line, hide one.
- **The word in another sense.** A new knowledge line such as "an unverified account cannot send"
  draws the warning although nothing is wrong. Nothing has to be reworded.
- **The count can balance.** A commit that confirms one old claim and adds one new `unverified` line
  draws no warning. The rule forbids it; the check does not see it.
- **The search mark is partial**, as said in item 10.
- **Order.** Of the five proposals of this round this one is applied first, and it needs none of the
  others. The others are made on top of it, and none of them needs it: each of their patch files
  was tried without this one on a clone of mechanics commit `eaa9354` and applies there (that of
  `PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules` once that of
  `PROPOSAL-hook-and-finish-repairs` is applied). When this one is not accepted,
  `PROPOSAL-shared-projects-one-start-equal-rights-recent-changes` takes the contract from
  3.11.0 to 3.12.0.
- **A worker without a brief.** Item 9 reaches a worker through the brief.
  `PROPOSAL-any-thread-may-speak-and-the-brain-raises-stale-rules` lets a single worker start from a
  prompt alone, and puts the same duty into what that prompt must say.
- **Other rules on the subject**, found by searching the rule files for "unverified", "verified by",
  "review by" and "knowledge claim":
  - `SMART-RULE-0039` (CONTRACT §11.6): rule 3 is amended here (item 5) and now points to §5.2.
  - `SMART-RULE-0024`: a worker's claims are unverified until the conductor checks them, and a result
    has "Assumed or unverified", "Facts to route" and "Open questions". This agrees, and is the route
    item 1 names. The worker brief's digest changes (item 9).
  - `SMART-RULE-0013`: an API entry records a confirmed or a hypothesised behaviour of an outside
    system, with `status: pending` for a hypothesis. Such an entry is not a knowledge file in the
    sense of §5.2, which says so, and the commit checks read such a folder only when a
    `KNOWLEDGE.md` sits beside it. It agrees.
  - `SMART-RULE-0019`: a checkpoint separates what is verified from what is assumed. It is about a
    handover, not a knowledge file, and agrees.
  - CONTRACT §10.4: retrieved data records its source system and retrieval time. This is what "read
    from the system that holds the fact" writes down, and agrees.
  - A skill in an owner's skill library may tell agents to write figures into knowledge as
    `unverified`. This proposal changes no library: such a skill is changed in its own repository,
    as an ordinary change, after acceptance. Library skills that mark a fact about an outside system
    as "unverified live" do so in their own instructions, which are not knowledge files.
  - No rule in the owner-layer skeleton decides it. An owner's own rules and knowledge files, and
    project repositories, are searched when this is applied there (see Migration).
- **The old citation** of `RULE-2026-0045` stays in the proposal record of the research changes: a
  historical record keeps the identifiers it was written with (§13.2). Nothing live cites it.

## Migration

- **Order:** the markers are migrated first, in each memory that has them, while today's check still
  runs. Then the code and the contract change land. Today's contract allows the first step: a review
  date is optional there ("may carry"), and `unverified` is still a permitted status.
- **The first step by itself ends the refusals by date.** Today's check of review dates fails on
  one thing only: a line of a knowledge file, not struck through, that holds the words `review by`
  and a date that has passed. Once no live line holds those words, no date refuses a commit,
  whenever the second step lands. Each working copy is checked on its own files, so a session copy
  made before the first step holds the dates until it merges `main`.
- **Existing "review by" markers:** each marked claim is read first. The words `; review by <date>`
  are removed from every live claim, with any words that say the date was moved. The "as of" date
  and the status stay: an `unverified` claim stays `unverified`. A claim that no `verified by` and
  no `unverified` covers – on its line, in its section or at the head of its file – gets
  `unverified` in place of the removed words, so that §5.2 raises it when it is next used.
  Struck-through lines keep their words.
- **A standing instruction:** a knowledge file that itself tells agents to write a kind of fact as
  `unverified` is changed when the contract change lands, to point to §5.2. It is not changed
  with the markers, because its new text cites a section that is not in force before then.
- **One owner's memory:** the markers, their dates and the exact before and after of each line are
  kept in that memory, not in this file.
- **Project repositories** may hold markers too; no check reads them there. They are removed the
  same way, each in its own repository, under one task opened when this is accepted.
- **Existing `unverified` claims** are not gone through in a round. Each is confirmed or corrected
  when a reply next rests on it.
- **After it is live,** an edit that only changes or removes such a line draws no warning, because
  it adds no `unverified`.
- **Manifests:** when the change lands, `preflight.py --write-manifest` writes the new contract
  version into the manifest of the memory and of the skill library; until then the preflight fails
  there on the version.

## Rollback

Revert the commit in the mechanics and rebuild the core. The review dates removed from a memory come
back only by reverting that commit too; dates that have passed meanwhile then refuse commits again
until they are moved or the claims confirmed.

## Validation

- On a clone of the mechanics at commit `eaa9354` with the patch applied and the core rebuilt, the
  whole test folder of the preflight skill (`python -m unittest discover -s
  shared/skills/repository-preflight/tests`): 430 tests, all pass. At that commit the folder holds
  417; this proposal takes two away and adds fifteen. That run was made before eight sentences
  of contract text in the patch changed on 2 January 2027 (seven in §5.2, one in §11.6 rule 3); no
  code and no test of this proposal changed then. With all five proposals of this round applied as
  they now stand, the whole folder: `Ran 489 tests in 855.299s`, `OK (skipped=1)`.
- On a second clone with the patch applied, no memory checked out, on a branch named
  `proposal/knowledge-checked-going-in`, with this file and the patch file beside it: the
  repository preflight passes, and names the contract, the rule file and the preflight skill in
  warnings, as it does for a draft.
- The patch applies to a fresh clone at that commit with `git apply --index`; `core.py build` and
  `core.py check` then pass. The result differs from the tree of the 430-test run only in those
  eight sentences of `/CONTRACT.md` and in the two generated files that carry them
  (`/CONTRACT-CORE.md` and `/rules/files-and-sources.md`).
- The two knowledge checks, run read-only against one owner's memory as it stands: no error and no
  warning.
- When applied: the repository preflight in each repository changed, and `core.py check`.
- Two weeks after it goes live: no live "review by" in any knowledge file of the memory; the task
  for the project repositories is closed or dated; the number of live lines holding `unverified` in
  the memory's knowledge files – lines holding the word in a `KNOWLEDGE.md` or a subject file beside
  one, struck-through lines left out – is not above its number on the day this went live.

## Acceptance

Not yet requested. The question to ask: "Do you accept `PROPOSAL-knowledge-checked-going-in` as
worded – the contract changes 1 to 6, the row of `SMART-RULE-0040`, the *Failure behaviour* bullet,
the worker brief's item 7, and the code and tests, all as in the patch file
`/governance/proposals/knowledge-checked-going-in.patch` with SHA-256 `a0c7b051c6ff6de73fd11cf51c9967b31f3889f45af8dd4b19d94cd294d19be1`, with the new
`unverified` check as a warning, and the migration in the order given?"

## Implementation record

Not applied.
