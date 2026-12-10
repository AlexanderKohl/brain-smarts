---
id: delegate-work-slices
title: Slices, waves and next-wave
type: process_reference
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-12-10T21:56:10+10:00
updated: 2026-12-10T22:39:33+10:00
owner: brain-owner
---

# Slices, waves and next-wave

The detail behind *Development cards* in `/shared/skills/delegate-work/SKILL.md`: how a card's
`## Slices` section is written, what `check-card` checks in it, how waves are counted, what
`next-wave` does, when a card may be the plan of a wider run, and what `close-run` records.
Code: `scripts/slices.py` (grammar, checks, waves), `scripts/waves.py` (`next-wave`),
`scripts/run_metrics.py` (the figures). Every example below is invented.

## The Slices grammar

The section may open with prose: why the cut is as it is, or, for a card of one slice, the one
line that says the work is sequential. Then each slice is a heading and a block:

````text
### S1 Parser and checks

```slice
objective: Write tools/widget.py as C2 fixes it, with its tests.
writes: /tools/widget.py
tests: /tools/tests/test_widget.py
test_command: python -m unittest discover -s tools/tests -p "test_widget.py"
waits: none
provides: C2
uses: none
rung: bounded-judgement
reads: /tools/README.md
tool_calls: 35
```
````

- The heading is `### S<n> <title>`, `n` from 1 upward in order; ids are written `S<n>`
  everywhere.
- The block opens with a line that is exactly ```` ```slice ```` and closes at the next line
  starting with ```` ``` ````. Each non-blank line inside is `<key>: <value>`; a key appears at
  most once.
- The ten keys, in this order: `objective`, `writes`, `tests`, `test_command`, `waits`,
  `provides`, `uses`, `rung`, `reads`, `tool_calls`. Required: `objective`, `writes`,
  `test_command`, `waits`, `rung`. `tests`, `provides`, `uses` and `reads` default to empty;
  `tool_calls` to 35.
- A list value is split on whitespace; `none` alone is the empty list. Paths are
  repository-root paths without spaces. `test_command` is one line, taken verbatim after the
  first `: `.
- A `waits` id matches `S<n>` (`^S[1-9]\d*$`); a `provides` or `uses` id matches `C<n>`, an
  interface fixed by that id in the card's Contract. Any other token is a bad id (K30).
- `rung` is `no-judgement`, `bounded-judgement` or `open-judgement`; the packet's model is the
  worker type `worker-<rung>`, the same on every host.
- A slice's packet write paths are its `writes` then its `tests`, in order, without repeats.
- In `## Surface`, `- changes /path` names a file the card changes and `- reads /path` one it
  only reads, one path per line; the path runs from the slash to the next space or backtick.

## The checks (check-card findings K16 to K30)

`check-card` adds these findings to its own, in this order; each prints as `ERROR <finding>` and
the card fails as any other.

| Id | Condition | Message |
|---|---|---|
| K16 | `## Slices` has no `### S<n> <title>` heading (prose, as cards before this change) | `Slices has no slice: write each as a heading '### S<n> <title>' followed by a` ```` ```slice ```` `block with objective, writes, tests, test_command, waits, provides, uses, rung (see /shared/skills/delegate-work/references/slices.md)` |
| K17 | ids are not `S1..S<n>` in order | `slice ids are not S1..S<n> in order` |
| K18 | no block, an unclosed block, a line without `: `, an unknown or repeated key, a missing required key | `slice S<n> has no slice block`, `has an unclosed slice block`, `has a line without 'key: value': <line>`, `has an unknown key '<key>'`, `repeats the key '<key>'`, `lacks <key>` |
| K19 | `writes` is empty | `slice S<n> has no write path` |
| K20 | `waits` names no slice, or the slice itself | `slice S<n> waits for S<m>, which is not a slice` |
| K21 | the waits form a cycle | `slices wait in a cycle: S<a> -> S<b> -> ... -> S<a>` |
| K22 | any two slices have packet write paths that are equal or nested | `slices S<a> and S<b> share or nest a write path: <path a> and <path b>` |
| K23 | a slice uses an id the Contract does not name and no slice it waits for (directly or through other waits) provides | `slice S<n> uses C<k>, which the Contract does not name and no slice it waits for provides (wait for S<m>, or fix C<k> in the Contract)`, `(no slice it waits for provides it)` when only the slice itself provides it, or `(no slice provides it)` |
| K24 | a Surface `- changes <path>` lies within no slice's write paths, and no slice path lies within it | `Surface changes <path>, which no slice writes` |
| K25 | `rung` is not one of the three | `slice S<n> has rung '<value>', not one of no-judgement, bounded-judgement, open-judgement` |
| K26 | `tool_calls` is not a positive integer | `slice S<n> has tool_calls '<value>', not a positive integer` |
| K27 | `examples_first: true` and no slice has a `tests` path | `examples-first card whose slices name no tests path: the test-writer packet would have nothing to write` |
| K28 | more than four slices and one waits | `card has <n> slices and S<k> waits for another: a run holds four packets, eight only when no slice waits (SMART-RULE-0024); cut it into two cards or remove the waits` |
| K29 | more than eight slices | `card has <n> slices; a run holds at most eight (SMART-RULE-0024): cut it into two cards` |
| K30 | a bad id token in `waits`, `provides` or `uses` | `slice S<n> has an invalid id '<token>' in <key> (ids are S<n>)`, or `(ids are C<n>)` for `provides` and `uses` |

K22 covers every pair, not only slices of one wave, because `new-packet` refuses a path any
earlier packet of the same run named, and a card's waves all go into one run. K28 and K29 exist
because `max_workers` counts every packet a run ever holds.

## Waves

Wave 1 holds the slices with `waits: none`; a slice's wave is one more than the greatest wave of
the slices it waits for; ids ascend within a wave. A passing card prints, just before its PASS
line, `waves: 1: S1 S2 S3 | 2: S4 | widest: 3`; with wait faults (K20, K21, K30) there are no
waves, and a failing card prints no `waves:` line. A slice packet records its wave as
`card_wave`.

## next-wave

```text
python shared/skills/delegate-work/scripts/delegation.py next-wave --run RUN --card PATH
    [--tests-first RUN/PACKET] [--done S<n> ...] [--dry-run]
    (--context-tokens N | --context-unknown REASON) [--owner-override REASON] [--session ID]
```

It reads everything before it writes anything:

1. The run must be open (N06).
2. The card passes the same refusals as `new-packet --card` (checked, unchanged since, paper-checked,
   `--tests-first` where the card is examples-first).
3. The card's slices pass the checks above (N02); each `--done` names a slice (N03).
4. Every packet of the run has both its packet file and its result skeleton, each with front
   matter (N10). A packet of this card at another hash refuses the run (N07).
5. Examples-first, without `--tests-first`: one test-writer packet is written, with the union of
   the slices' `tests` paths, model `test-writer` and the sum of their `tool_calls`, and the
   command stops. The build waves go in a fresh run with `--tests-first <RUN>/<packet>` once it
   validates. A second call writes nothing and says the same.
6. Done is a slice whose packet in this run is `completed` and validates, or one named by
   `--done`. Dispatched is a slice with any other packet in this run. Ready is a slice neither
   done nor dispatched whose waited-for slices are all done.
7. Budget: when the run has fewer free packet slots than the slices still needed, it refuses
   before writing (N09) and names the `--max-workers` to open with. Open a card's run with
   `--max-workers` equal to its number of slices.
8. Machine room: memory allows `by_memory` more sessions (1 when memory or the session cost is
   unknown); processors allow `by_processors` minus the run's pending packets. The first ready
   slices up to the smaller are written; the rest wait with the reason. `--owner-override`
   writes every ready slice.
9. Each ready slice becomes one `new-packet` with its objective, the card and its `reads` as
   context, its write paths, test command, `worker-<rung>`, `tool_calls`, `--card-slice` and
   `--card-wave`. A refused `new-packet` stops the wave (N08); the packets written before it are
   complete, and the next call lists them as dispatched.
10. Output: `written:`, one `dispatch-prompt` line per packet under `Dispatch <k> packet(s) in one
    message:`, then `dispatched:`, `waiting:` (each slice with what it waits for and its state, or
    its machine reason), `done:`, and `all <n> slices done` at the end. `--dry-run` prints
    `would write:` and the same lines, and writes nothing.

A failed or blocked slice is reported, never rewritten: its paths are taken in that run, so the
retry is a fresh run with `--done` for the slices that landed.

## A card as the plan of a run

A card whose slices wait for one another runs inside the ordinary budget of four packets per
run. Five to eight workers are granted only to a card whose slices all have `waits: none`,
because `SMART-RULE-0024` grants that budget only when no worker needs another's result. A card
with waits and more than four slices is cut into two cards or loses its waits.

So `new-run --plan <card> --max-workers <slices>` opens a run of five to eight for a card that
has passed `check-card`, is unchanged since, passes the slice checks and has no waits. A card
with waits opens an ordinary run, `--max-workers <slices>`, with or without `--plan`. A plan file
that is not a card is accepted as before.

## Run figures

`close-run` records `parallel_metrics` on `RUN.md` and prints nothing new:

- `packets`: the count of packet files;
- `widest_wave`: the most packets sharing one `card_wave` (null when none carries one);
- `elapsed_minutes`: from the earliest packet's creation to the latest reported result file;
- `packet_elapsed_minutes`: the sum, over reported packets, of result file time minus creation;
- `measure`: `elapsed from packet creation to result file; waiting on dispatch and on questions included`;
- `unreadable`: the packets whose result or creation time could not be read (`none` when all could).

These are elapsed times, not working time; every run before this change can be measured the same
way. `summarise` prints, after its `status:` line, `metrics: packets 4; widest wave 3; elapsed
50.0 min; packet elapsed 93.0 min (creation to result, waits included)`, with `-` for a missing
figure, and before it `WARN metrics: <path> could not be read` for each unreadable result.

## Messages

| Id | Command | Message |
|---|---|---|
| N02 | next-wave | `error: card <id> Slices: <finding>` |
| N03 | next-wave | `error: --done S<n> is not a slice of card <id>` |
| N06 | next-wave | `error: run <RUN> is closed (status <status>)` |
| N07 | next-wave | `error: run <RUN> holds <short> for card <id> at hash <old>; the card is now at hash <new>: open a new run for it` |
| N08 | next-wave | `error: next-wave stopped at S<n>: <new-packet's message>` |
| N09 | next-wave | `error: run <RUN> has room for <r> more packet(s) but card <id> still needs <needed>: open the run with --max-workers <n>` |
| N10 | next-wave | `error: run <RUN> has an incomplete packet <short> (<reason>): delete <packet path> and <result path>, then run next-wave again; when <short> is not the highest-numbered packet, open a new run instead (new-packet numbers packets by counting files)` |
| P01 | new-run | `error: --plan names card <id>, which has not passed check-card` |
| P02 | new-run | `error: --plan names card <id>, which changed since check-card (hash <checked> vs <now>): run check-card again` |
| P03 | new-packet | `error: --card-slice and --card-wave need --card` |
| P04 | new-packet | `error: --card-slice must be S<n> and --card-wave a positive integer` |
| P05 | new-packet | `error: --card-slice and --card-wave go together` |
| P06 | new-run | `error: --plan names card <id>, whose slices wait for one another; SMART-RULE-0024 grants more than four workers only to slices that need no other's result: --max-workers 4 at most, or cut the card` |
| P07 | new-run | `error: --plan names card <id>, whose Slices fail check-card: <finding>` |

Every refusal exits 1 and writes nothing, except N08, which keeps the packets written before it.
