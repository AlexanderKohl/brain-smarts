---
id: PROPOSAL-build-from-a-card
title: A build starts from a card, and a worker asks the conductor
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
owner: brain-owner
created: 2026-12-10T15:05:56+10:00
updated: 2026-12-10T17:56:43+10:00
rule_id: SMART-RULE-0024
accepted_by: brain-owner
accepted_at: 2026-12-10T17:56:43+10:00
implemented_at: 2026-12-10T17:56:43+10:00
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /RULES.md
  - /rules/conducting.md
---

# A build starts from a card, and a worker asks the conductor

Read `/CONTRACT.md` first. This proposal amends `SMART-RULE-0024` in `/RULES.md` and keeps its
identifier (CONTRACT §13.2). The contract is not changed. `/rules/conducting.md` is regenerated
from `/RULES.md`.

## Plain-language summary

- A build of ordinary size or larger starts from a development card that a design worker writes
  after reading the code. Today the conductor, which may not read the code, writes the packet.
- Another model checks the card on paper before anything is built. Risky cards get their tests
  written first, by a different worker.
- A worker may ask the conductor a question and be resumed with the answer. The owner is asked
  only what the conductor cannot settle.
- The form of the card and the checklist a finished build answers live in the delegation script
  and its templates, not in rule text. The script refuses a build without a checked card.

## Current problem

Review answers of seven weeks (136 with a verdict) failed 55 % of first code reviews and 18 % of
first paper checks. The findings were mostly things the packet never mentioned: what happens on a
missing or invalid input, every caller and route of the thing changed, the order of events, and
tests that pass without the change. The median packet stated its acceptance in 21 words. The
conductor writes the packet and, by this rule, does not read the code. The worker brief told
workers not to ask questions, so every gap became a silent decision that review then found.

## Current wording

First bullet of `SMART-RULE-0024`, its first sentence:

> Delegate to another agent only work that is independent, bounded and consumable as a
> compressed result: one clear outcome, no back-and-forth with sibling workers, and a result
> the conductor can use without the worker's reasoning.

The bullet on plans:

> **A build that carries risk starts from an approved plan.** Before a worker builds anything
> that touches stored data, logins or permissions, money, or more than one module, a short plan
> is written: the data flow, what happens when each read or write fails, the tests, and the
> checks that will be run. The conductor approves the plan before the build starts. The plan is
> the result of its own packet, or written by the conductor, and the build packet names it in its
> context references; a build packet that needs a plan and names none is not dispatched. A
> worker that finds, while building, that its work reaches one of these areas and its packet
> names no approved plan stops with status `blocked`. The approved build plan of a run of more
> than four workers serves as this plan when it covers these four points for each packet.

There is no bullet on a worker's questions.

## Proposed wording or exact diff

First bullet, first sentence, becomes:

> Delegate to another agent only work that is independent, bounded and consumable as a
> compressed result: one clear outcome, no running conversation with sibling workers, and a
> result the conductor can use without the worker's reasoning.

The bullet on plans is replaced by:

> **A build starts from a card.** A packet at check level `ordinary` or `whole-build` builds
> from a development card: the surface, the contract, examples, what happens when each read or
> write fails, the sequences, the tests and what is out of scope. The conductor writes only the
> intent; a design worker who has read the code writes the card; a model other than its author
> checks it on paper, asking what fails if it is built exactly as written, before anything is
> built. A card that touches stored data, logins or permissions, money, credentials or personal
> data is built examples first: another worker turns its examples into failing tests before the
> build starts. The delegation skill holds the card's form and the Definition of Done a build
> result answers; its script refuses a build packet without a checked card and a build result
> without those answers, and a packet built without a card carries the reason. A `small` packet
> in one of those areas carries a short plan in the packet itself – what happens when each read
> or write fails, and the test – that the conductor approves; a worker whose work reaches one of
> them with neither a card nor a plan stops with status `blocked`. A card whose slices name each
> packet's write paths and fix every interface between them serves as the approved build plan of
> the budget below.

A new bullet follows the bullet that begins "Workers use no credentials":

> **A worker asks the conductor; the owner is asked last.** A worker that meets something its
> packet or card leaves undecided does not choose silently: it returns status `question`, its
> questions numbered, each with the answer it would choose. The conductor answers from the card,
> from the design worker or from another worker's result, and resumes the same worker. The
> conductor decides whatever it can, and puts to the owner only what stays unclear after that.
> Nothing in this rule limits what threads working on the same or related work tell each other.

## Reason

The owner chose this after the review of 10 December 2026: a card pipeline, with examples first
for risky cards, and questions that reach the conductor and not the owner. The card puts the
questions a reviewer asks in front of the builder before the build. Holding its form in a script
means it cannot be forgotten and costs no rule text.

## Scope and behavioural consequences

- Every conductor thread: an `ordinary` or `whole-build` packet needs `--card`. That costs one
  design packet and one paper check per card, about ten to fifteen minutes before the build.
- `none` and `small` packets are unchanged.
- The old trigger "more than one module" goes: the check level decides.
- A worker's result may carry status `question`; two rounds, then the owner or a rewritten
  packet.

## Risks and conflicts

- `SMART-RULE-0050` (check a fix on paper): agrees. A fix at `ordinary` level reuses its card;
  the paper question is the same one.
- `SMART-RULE-0016` (independent review): agrees; the paper check is one of its reviews.
- `SMART-RULE-0021`, last bullet (list the whole surface) and `SMART-RULE-0022` (tests): agree;
  the card's Surface and Tests sections are where a build meets them. Their wording is not
  changed here.
- `SMART-RULE-0048` (one conversation with the owner): agrees; the new bullet repeats that only
  the conductor asks the owner.
- The owner layer's check levels: unchanged. Its review routes say which model checks a plan.
- The worker brief digests this rule (`SMART-RULE-0007`); it already carries the question
  wording, which fits both the current and the proposed text.
- Risk: the card adds waiting to a change that is ordinary only by its line count. The script's
  `--no-card REASON` is the recorded way past; the reasons are counted at the weekly review.
- Risk: a fault in the card checks blocks builds. The same flag is the way past.

## Migration

None for files. Threads with an open run keep their packets; the next `ordinary` or
`whole-build` packet they create needs a card.

## Rollback

Revert the commit that changes `/RULES.md` and rebuild the packs. The script's refusal is
removed by reverting the delegation skill's commit; packets created meanwhile stay valid.

## Validation

- `core.py build` and the repository preflight pass.
- After four weeks: the share of first code reviews not approved, for card-built packets against
  the 55 % of the seven weeks before; the count of `--no-card` packets and their reasons; the
  number of `question` rounds per packet; minutes from intent to build start.

## Acceptance

Accepted by the owner on 10 December 2026, answering "accept your proposal" to the one question "Do you accept `PROPOSAL-build-from-a-card` as shown above?", which followed the full before-and-after wording.

## Implementation record

The delegation skill's side (card template, checks, `question` status, Definition of Done, role
agents) was built on 10 December 2026 on the owner's instruction to implement it, as an ordinary
change to the skill. Until this proposal is accepted the rule's old wording stands beside it: the
script asks for a card where the rule asks only for a plan, and the card is that plan.

Applied to `/RULES.md` on 2026-12-10; the rule packs rebuilt with `core.py build`; the repository preflight passed.
