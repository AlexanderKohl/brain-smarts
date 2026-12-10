---
id: development-card-template
title: Development card template
type: template
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-12-10T15:31:42+10:00
updated: 2026-12-11T03:39:04+10:00
owner: brain-owner
---

---
id: {{ID}}
title: "{{TITLE}}"
type: development_card
schema_version: 0.2
contract: /CONTRACT.md
status: draft
run: {{RUN}}
parent: {{PARENT}}
design_model: unknown
project_root: null
check_level: ordinary
risk_areas: []
examples_first: false
checked_at: null
checked_hash: null
paper_at: null
paper_model: null
paper_verdict: null
paper_result: null
paper_hash: null
created: "{{NOW}}"
updated: "{{NOW}}"
owner: {{OWNER}}
---

# {{TITLE}}

A development card. The design worker fills every section below; `check-card` refuses a card with a section missing, empty, holding only this template's text, or saying only `none`. Set `design_model` to the model that wrote the card, `check_level` to ordinary or whole-build, `risk_areas` to the areas touched (stored-data, logins-permissions, money, credentials, personal-data) and `examples_first: true` when any area is named.

## Intent

The outcome, for whom, and what must not change. The conductor's words, quoted where they exist.

## Surface

Every entry point, command, caller, file and stored field the change touches, with file and line. A file the card changes is a line `- changes /path` (one path per line); a file it only reads is `- reads /path`; `check-card` refuses a changed file no slice writes.

## Contract

Names, command-line surface, file formats, data shapes and refusal messages, fixed for every slice.

## Examples

Numbered given/when/then examples. Each is a heading `### E<n> (<happy|unhappy>, <read|write|command|none>)` followed by lines starting `Given`, `When`, `Then`. Every input kind that appears has at least one unhappy example.

## Unhappy paths

Each read or write that can fail and what then happens.

## Sequences and state

Orders of events, a second run, stale or half-written files, a retry.

## Screen states

Each state a person sees, with the artefact it must match by path, or `no screen: <why>`.

## Tests

A table `| Test | Proves | Fails without |`: each row an id `T<n>`, the example ids it proves, and the code it fails without.

## Out of scope

What this card does not do.

## Slices

How the work is cut, then one slice per heading `### S<n> <title>` with a ```` ```slice ```` block (objective, writes, tests, test_command, waits, provides, uses, rung, reads, tool_calls; see /shared/skills/delegate-work/references/slices.md). Cut by write path; fix every interface in the Contract first, by id, so no slice needs another's result; a slice's tests ride with it; the widest first wave that is honest; work that is truly sequential says so here in one line instead of being cut for show. A run holds every slice as a packet: at most four slices when any slice waits, eight when none does (SMART-RULE-0024). `check-card` checks the slices and prints the waves; `next-wave` writes the packets. A card about a project repository sets `project_root` in its front matter to the absolute folder of that repository's checkout or worktree; its `writes`, `tests`, `reads` and Surface paths are then slash paths under that folder, and `next-wave` writes absolute paths and a test command that starts there (see the reference).

## Risk

Which risk areas, examples-first yes or no, check level, and why.

## Open questions

Each question numbered, with `Recommended:` and the answer the design worker would give. `none: <why>` when there is none.

## Housekeeping

Version, release note, code map, skill text.
