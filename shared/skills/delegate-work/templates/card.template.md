---
id: development-card-template
title: Development card template
type: template
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-12-10T15:31:42+10:00
updated: 2026-12-10T15:31:42+10:00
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

Every entry point, command, caller, file and stored field the change touches, with file and line.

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

Prose the conductor reads to write the packets: for each slice its write paths, its test paths, its test command, and the order between slices. The conductor passes these to `new-packet` by hand; nothing here is parsed.

## Risk

Which risk areas, examples-first yes or no, check level, and why.

## Open questions

Each question numbered, with `Recommended:` and the answer the design worker would give. `none: <why>` when there is none.

## Housekeeping

Version, release note, code map, skill text.
