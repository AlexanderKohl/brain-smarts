---
id: definition-of-done-template
title: Definition of Done template
type: template
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-12-10T15:31:42+10:00
updated: 2026-12-10T15:31:42+10:00
owner: brain-owner
---

# Definition of Done

Appended by `new-packet --card` to the result skeleton: the list of the packet's role. The worker ticks each item `[x]` with its evidence on the `Evidence:` line, or `[-]` with `Evidence: not applicable: <why>`. `validate-result` refuses a completed card-bound result with an item unticked or without evidence.

## Build

- D1 The packet's test command was run exactly as written; its last lines are quoted; every test the card's Tests section names for this packet's paths exists and passes.
- D2 Tests first: the tests in the packet's tests_first result failed before the change and pass after it, shown by quoted output; not applicable when the packet names none.
- D3 Every example of the card that this packet's paths implement is built as written; a deviation was a numbered question, never a silent choice.
- D4 Every unhappy path of the card that this packet's paths implement is handled, and the test that proves it is named.
- D5 No file outside the packet's write paths changed; every changed file is listed with its line count, none over 800.
- D6 The card's Housekeeping items for these paths are done, or named as the conductor's.
- D7 What was not seen working on real data or a real system is said in one sentence, or "nothing: all seen".
- D8 The number that did not move, the expectation that did not hold, and any defect introduced and fixed on the way are reported, or "none" with what was checked.

## Test-writer

- W1 The packet's test command was run exactly as written; its last lines are quoted; every new test fails.
- W2 Each new test is listed with the example it proves, its file and line, and the reason it fails, which is the reason its example's Then states.
- W3 Every example the card's Tests section assigns to this packet's paths has a test; an example that could not be made to fail against the current code is a numbered question, not a passing test.
- W4 No file outside the packet's write paths changed, and no code under test changed; every changed file is listed with its line count, none over 800.
- W5 The tests use invented data only (SMART-RULE-0008) and the project's test framework and layout.
- W6 What a build worker must know to make these tests pass that the card does not say is listed, or "nothing".
