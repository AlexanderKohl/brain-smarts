---
id: PROPOSAL-test-databases-from-a-snapshot
title: Tests that need a database load a ready-made snapshot instead of building the schema
type: governance_proposal
schema_version: 0.2
contract: /CONTRACT.md
status: implemented
accepted_by: brain-owner
accepted_at: 2026-12-31T16:27:17+10:00
implemented_at: 2026-12-31T16:27:17+10:00
owner: brain-owner
rule_id: SMART-RULE-0049
amends:
  - SMART-RULE-0049
created: 2026-12-31T16:27:17+10:00
updated: 2026-12-31T16:27:17+10:00
previous_contract_version: 3.10.0
new_contract_version: 3.10.0
target_files:
  - /RULES.md
  - /rules/software-checks.md
---

# Tests that need a database load a ready-made snapshot

Read `/CONTRACT.md` first. This proposal amends `SMART-RULE-0049`, keeping its identifier. It changes no contract wording.

## Plain-language summary

Every new project whose tests need a database starts with one helper that hands each test its own copy of a ready-made database. Existing projects move to it when their test setup is next changed.

## Reason

In one project nearly every backend test built its database from the schema. Loading a snapshot instead cut the full suite from 675 seconds to between 305 and 319, with the same 1,636 tests passing.

## Current and proposed wording

Current: the rule says nothing about test databases. Added to `SMART-RULE-0049`, before "Rolling push":

> - **Test databases load from a snapshot.** Where a project's tests need a database, one shared helper gives each test a fresh database of its own, loaded from a ready-made snapshot; no test builds the schema itself. The snapshot is built once from the project's real schema and stored outside the repository under a key covering everything it was built from. It is published atomically, checked before use, and built again when missing, damaged or out of date. A new project's tests start this way; an existing project's move to it when its test setup is next changed.

## Scope and consequences

Every code project with database tests. The rule's other bullets, its triggers and the contract are unchanged.

## Risks and conflicts

Proved with an in-memory database only; a project on a database server needs its own form of the idea, such as a template database. A stale snapshot would test an old schema, which the key covering everything it was built from prevents.

## Migration

None at once; each existing project moves when its test setup is next changed.

## Rollback

Remove the bullet and rebuild the rule packs.

## Planned validation

`core.py check` and the repository preflight pass; the next project that needs database tests shows whether the wording is enough.
