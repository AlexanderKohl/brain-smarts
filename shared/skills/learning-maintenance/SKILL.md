---
id: skill-learning-maintenance
title: Learning Maintenance
type: skill
schema_version: 0.2
contract: /CONTRACT.md
created: 2026-09-17T17:14:19+10:00
updated: 2027-01-02T20:41:36+10:00
status: active
owner: brain-owner
scope: shared
---

# Learning Maintenance

Portable procedure for rule `SMART-RULE-0028` and amendment A3 of rule `SMART-RULE-0019` in `/RULES.md`. The rules define authority.

## Purpose

Capture, investigate, review and retire useful learning without reminders, with a weekly owner review. Any session may integrate; while it writes it is the only writer.

## Invocation and required inputs

At task entry read only `/memory/projects/brain-development/data/learning/index.md`. It supplies pending-work pointers; it does not hold the weekly review's due date, so run `python shared/skills/tasks/scripts/tasks.py review` for the due state rather than reading the index for it. Then continue the owner's task. Read the remaining procedure only for capture, eligible background work, recovery or integration. Inputs: relevant subject, evidence or candidate record, session identity, and actual model (unknown if unavailable). No designation to look up: any session may integrate.

## Data sources

Subject knowledge stores, API knowledge conventions, project state and relevant evidence; `/memory/projects/brain-development/data/learning/`; `/memory/tasks/`; existing delegated-work results. Read targeted records, not the whole corpus. External research uses public authoritative sources and records URL, retrieval time, claim supported, applicability and limitations; keep recommendation distinct from local verification. Never send private brain content to search engines.

## Allowed operations and permissions

Capture learning, perform credential-free read-only review or public research, and return findings. Any session may update canonical learning, the shared index and board, and learning state, holding exclusion for the duration of each write. Existing owner decisions, protected governance and raw evidence cannot be changed by maintenance. A normal thread may capture its own unique pending artifact; a background worker writes only inside its assigned result directory. Use the existing delegate-work protocol when the host supports workers. No vendor-specific skill or dispatcher is required.

## Capture and pending-work routing

Search the relevant canonical home for duplicates at a natural checkpoint. Capture observation, evidence, expected/actual result, scope, assumptions, proposed response and questions. Record owner feedback verbatim when safe to retain, classifying preference, decision, usefulness assessment or factual observation. Never copy secrets into learning.

Write the record to its canonical home and integrate it. The inbox at `/memory/projects/brain-development/data/learning/inbox/` is **optional** and exists for two cases: a worker returning findings it may not write itself, and a session that has something worth keeping but does not want to decide its canonical home. An inbox artifact is a UUID-named Markdown file with required front matter, canonical target or subject, origin session and model, and evidence pointers. Do not edit another session's artifact. Workers return their own artifacts; the launching thread preserves substantive evidence outside temporary run folders before they disappear. Outstanding integration is covered by one standing integration task, named in the learning index; link an artifact to that task, or create a separate canonical task for independently actionable work. Any session may drain the inbox at an integration checkpoint; it is not a foreground corpus scan. The startup index is a compact hint and may lag new records. Never treat absence from it as proof no learning exists.

## Integration

**Exclusion belongs to the write, not to a session.** While a session writes canonical learning, the
shared index or the board, it must be the only writer; when the write is done the exclusion is gone.
Nothing about it outlives the process that took it, so no designation can go stale and no work waits
on a session that has ended.

Work in the session's own copy of the brain (`SMART-RULE-0038`). Inside it the session is the only
writer for as long as it lives, so no lock is needed. Two sessions' integrations meet when their
branches merge, and Git shows any overlap as a conflict. A derived view (`index.md`, `board.md`)
that conflicts is taken from `main` and regenerated from the merged records. A host that must
work in the shared checkout re-reads the target immediately before writing and stages only its
own paths; it takes no lock, because a lock that no other session is known to take excludes
nobody.

Each integration batch, inside that window:

1. Re-read the target's current content. A result computed against an older revision is rechecked,
   not applied blindly.
2. Merge one record at a time, preserving prior evidence and history, recording application once by
   artifact id.
3. Update task disposition, regenerate the derived views, validate and commit.

Stage only your own paths. `SMART-RULE-0009` requires it and the pre-commit hook enforces it; it is
what actually stops one session disturbing another, and it matters more here than any lock. Treat a
Git conflict as the signal to reconcile, never to overwrite. If interrupted, inspect the actual Git
diff and artifact ids before continuing; never infer success from a status label. Retain pending
evidence until integration is verified.

## Canonical record and review

Keep the record with its subject: API entries retain SMART-RULE-0013 conventions; other provisional learning lives in that node's `data/learnings/`. Established KNOWLEDGE may link to it rather than duplicate it. Existing unstructured lessons can be indexed by heading without mass migration. New standalone records carry a stable ID, category, subject scope, evidence status, review status, origin session/model and evidence links. Categories: decisions/constraints; goals/preferences; observed behaviour; recovery methods; working methods. Body contains the capture fields, next action, feedback, usage and dated changes. Preserve one canonical identity when status changes.

Review pending records in a later session. Record exact reviewed revision, reviewer session/model, evidence, counterexamples, changed assumptions and disposition. Independence is `independent` only when both underlying models are known and different, otherwise `same_model` or `unknown`. Useful reviews need not be independent. Empirical confirmation requires evidence such as a live probe or observed subsequent use; model agreement alone is insufficient and independent review is not a prerequisite to recording an observed fact. Unknown models do not strand records. Investigate disagreement; escalate only under the rule's four conditions.

**Rule candidates (`SMART-RULE-0036`).** A record that names a rule which may no longer earn its place, or a better way of working, carries `rule_candidate:` in its front matter: the rule's identifier, or the way of working in a few words. `session.py finish` asks for such a record when the agent answers yes to one of its three questions (`/shared/skills/repository-preflight/`, *One working copy per session*). The owner's answer is written on the record as `rule_candidate_answer:`, and a record with an answer is no longer listed. A candidate changes no rule: that takes a proposal the owner accepts (CONTRACT §13.2).

Run at most one background worker per thread, at most three records per run, depth one within SMART-RULE-0024. Name a concrete effort/time limit in its packet and stop when it is reached, returning partial findings and remaining work. Log observed cost/time when available and unknown otherwise. Optional Six Hats can examine facts, feelings, benefits, risks, alternatives and next actions for an important or disputed question; do not represent these lenses as different models.

## Maintenance, feedback and forgetting

Keep evidence status separate from review status and usefulness. Retain old advice as refuted/superseded/withdrawn with reason and replacement/exception links; exclude it from current recommendations, but let targeted searches find its warning. Never retire solely because old or rarely used. Before relying on significant retirement, test an obsolete-advice scenario and a valid rare exception with a fresh agent when available. If that validation is unavailable, leave the significant retirement pending. Script checks and agent trials are reported separately.

Owner preferences govern usefulness within their scope; decisions remain protected from automatic retirement. A usefulness judgement does not change factual truth. Preserve conflicting factual observations and investigate; record a directly contradicted claim as disputed/pending with the specific evidence, retaining the prior status history. For each retrieval/application record date, session, outcome helpful/ineffective/harmful/unknown and basis self_report/observed/independent where supported. Count retrieval and application separately; do not infer historical use. Accumulate per-session notes and fold them in at a natural checkpoint rather than writing on every lookup.

Changes made unasked (`SMART-RULE-0028`, *Maintain and forget deliberately*) are kept undoable on the records themselves: the changed record names what changed it and how to undo it, and the next weekly snapshot lists each such change with that undo. A learning the owner confirmed is never changed this way; the session asks instead. An undo by the owner is written on both records of the pair, and the pair is not changed again. A pair judged to both stand is written on both records as judged, with the date, and is not judged again without new evidence. Before an unasked change, the session counts the owner's undos among the last five unasked changes of that kind: at two, it makes none of that kind and puts the reason in the next snapshot. One session makes at most ten unasked changes.

Owner corrections (`SMART-RULE-0028`, *Offer a rule the second time*): before recording a correction about how to work, search the learning records for the same correction. A first occasion is recorded with the owner's words. On a second, offer the rule with both occasions quoted, and record the offer and the owner's answer (`kept` or `declined`) on the learning; an answered offer is not repeated unless the owner raises it.

## Index, board and weekly delivery

`index.md` and `board.md` are written only by `python shared/skills/learning-maintenance/scripts/learning_views.py build`, from the records' front matter (including each record's one-line `next_action:`); they are derived, not a second knowledge store, and nobody edits them by hand. Closing or changing a record means editing the record (its `next_action`, `review_status`, history) and running `build` in the same commit. `build` writes both views from one read, so they cannot disagree. A record whose front matter cannot be parsed is listed under `Not read:` in both views; a record without `next_action` shows `not set`; both make `check` fail. Views carry stable IDs, canonical links, category, evidence and review status and next action, ordered by category, newest record first, then title. Preserve withdrawn entries in the changed-since-last-delivery digest even when excluded from routine retrieval. Missing or stale views are repaired in background by whichever session notices; foreground work continues with targeted subject search.

The first digest is due seven days after activation. **Any session may prepare and present it.** Presenting is a read of canonical records plus a message to the owner; it writes no learning. Rationale: restricting presentation to one designated session would make `SMART-RULE-0028`'s weekly review unreachable, because that session is usually not the one active when the digest falls due. A skill may implement a rule's duties and must not narrow one into something that cannot happen.

When due in an active session, that session prepares a snapshot of all new learning and substantive changes since the last delivered snapshot, including retirements, uncertainty and owner questions. Record snapshot ID and status prepared, then presenting before showing it, and delivered only after actually displaying it. The weekly review's due date is held by one repeating reminder task in the brain-development task store and shown by `tasks.py review`; nothing else holds it: not `index.md`, not `STATE.md`, not a constant in a script. Delivering the review ends with `python shared/skills/tasks/scripts/tasks.py done <ID>` on that task, which re-arms it seven days on. The views carry no due date and no `next is due` phrase. If delivery is uncertain, retain the snapshot and label the next presentation a possible repeat. Two sessions reaching the due date together are safe: the states are at-least-once by design, and a repeat is labelled rather than hidden. A digest may be offered in the normal response without a separate interruption. No scheduler or real-time guarantee is implied. Presentation never accepts governance. Each learning shown carries its risk, impact and suggestion, as `SMART-RULE-0028` requires (**Show each learning with its risk, impact and suggestion**).

**Rules and ways of working to reconsider.** The weekly review runs `learning_views.py candidates`, shows each record it lists under that heading with its risk, impact and suggestion, names the models under `offered` in `/memory/skills/repository-preflight/config/rule-test-models.json` that have no run of the rule test yet, and writes the owner's answer on each record. While at least one record has `rule_candidate` and no `rule_candidate_answer`, `index.md` and `board.md` carry one line with the count, so that task entry meets it; without candidates the views do not change.

A weekly review the owner sees twice costs little; one they never see costs the whole mechanism.

## Scripts or commands

The procedure is agent-executed; two commands keep the views honest, and a third lists the rule candidates. Run them from the brain root:

- `python shared/skills/learning-maintenance/scripts/learning_views.py build [--out DIR]` writes `index.md` and `board.md` from the records, rewriting a file only when its content, apart from the `Derived at` line and `updated`, would change.
- `python shared/skills/learning-maintenance/scripts/learning_views.py check [--dir DIR]` builds in memory and exits 1, naming each view and its first differing line, when a committed view differs from a fresh build, when a record could not be read, or when a record has no `next_action`.
- `python shared/skills/learning-maintenance/scripts/learning_views.py candidates` prints every record that has `rule_candidate` and no `rule_candidate_answer`, by the rule or way named and then by title, with its evidence and review status and its path; `candidates: none` when there is none.

Tests: `python -m unittest discover -s shared/skills/learning-maintenance/scripts/tests`. Use repository preflight for structural validation.

## Outputs

Canonical learning or linked evidence, pending tasks/artifacts, review receipts in record history, generated Markdown index/board, weekly digest, and explicit validation limitations.

## Failure behaviour

When workers are unavailable, preserve pending work; when exclusion cannot be taken or the evidence is uncertain, defer integration and retry later. Continue independent foreground work. Investigate failures/disagreement rather than automatically asking the owner. Apply the four escalation conditions in SMART-RULE-0028. No silent deletion, invented model identity, assumed delivery or claimed future execution.

## Logging and state, knowledge and task updates

The integrating session records each substantive integration batch in the owning LOG, updates affected task state, and commits under the Git rules. Do not modify shared logs from a worker. The standing integration task named in the learning index tracks operation, integration and initial behavioural evaluation. Keep task status and `/memory/tasks/STATE.md` consistent. Record observed failures as learning and adjust through the same process; operating-rule changes still require acceptance.
