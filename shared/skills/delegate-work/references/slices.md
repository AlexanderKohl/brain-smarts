---
id: delegate-work-slices
title: Slices, waves and next-wave
type: process_reference
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-12-10T21:56:10+10:00
updated: 2027-01-02T20:41:36+10:00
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
- In a card that sets `project_root`, every one of these slash paths lies under that folder
  (next section).

## A card about a project repository

A card says once which folder its slash paths belong to. Without `project_root` (absent, `null`
or empty) they are brain paths, and nothing below applies: such a card hashes, checks, briefs and
becomes packets exactly as before. A card about a project repository sets `project_root` in its
front matter to the absolute folder of that repository's checkout or worktree; its `writes`,
`tests`, `reads` and Surface `- changes` and `- reads` paths are then slash paths under that
folder. The card itself stays a brain path under `/temp/`, never committed, so the absolute folder
it carries never reaches a repository.

The root has one accepted form:

- absolute, with forward slashes only and no trailing slash;
- on Windows the drive-letter form `C:/code/widget-shop`: never `/c/code/widget-shop`, never
  backslashes (`C:\code\widget-shop`);
- on Linux a leading `/`, as `/srv/code/widget-shop`;
- none of the characters `"`, `'`, `` ` ``, `$`, `&`, `|`, `;`, `<`, `>` or a newline;
- spaces are allowed (`C:/code/my shop`); the value is then a quoted YAML string, as for a colon.

`check-card` checks the root each time it runs (K31) and the `reads` paths under it (K32).
`writes` and `tests` need not exist, because a slice may create them; every `reads` path must
exist under the root. The field is part of the card's hash: editing it after `check-card` brings
the usual refusals, "changed since check-card", then, once `check-card` has run again, "has not
passed paper-check". `card-brief` prints `project_root: <root>` as its second line, for the paper
and the review brief alike.

For such a card `next-wave` writes each packet with:

- `write_paths`: each `writes` and `tests` path joined under the root, as an absolute path;
- `context_refs`: the card (a brain path), then each `reads` path joined under the root;
- `project_root`: the root, after the card fields; the test-writer packet carries it too;
- `test_command`: `cd "<root>" && <test_command>`; the test-writer packet joins one
  `cd "<root>" && <command>` per distinct slice command with ` ; `. A command's own quotes or `&&`
  are kept verbatim after the prefix; a command that cannot be chained is fixed in the card.

The test command is made for a POSIX-style shell (Git Bash, bash, zsh) or PowerShell 7. Windows
PowerShell 5.1 has no `&&`, and cmd.exe is not supported for a root on another drive than the
current one, because its `cd` does not change drive; a host whose shell lacks `&&` says so in its
host note, and the conductor rewrites the command by hand.

A packet that holds `project_root` gains one fixed sentence in two places: in the dispatch prompt,
directly after "Paths that begin with `/` are relative to that root.", and at the end of item 2 of
its Worker instructions, after "Nothing else outside the run folder.":

> Paths that begin with `<root>` are absolute and are used as written; only the other paths that
> begin with `/` are relative to the brain root.

A packet without the field has neither sentence. By hand, `new-packet --project-root <root>`
writes the same field and sentence; the root must be an existing folder in the accepted form
(P08). Without the flag, `new-packet --card` with absolute paths works as before.

K22 compares two slice paths without regard to case where the computer's file system does so
(`os.path.normcase`), for every card: on Windows `/backend/src/Routes.js` and
`/backend/src/routes.js` are one path; on Linux they stay two. The message quotes the paths as
the card writes them.

`next-wave --dry-run` makes every check the real call makes, for each chosen slice in id order
and for the test-writer packet: the overlap with the run's packets, the overlap with the earlier
slices of the same call (named by the short the real call would give them), and the existence of
the card and each `reads` path. A refusal is N11 and writes nothing; the real call meets the same
inner message as N08. So a dry run that passes is followed by a real call that passes, unless a
file changed in between: a `reads` file deleted, or a worktree removed.

### Worked example

Every path is invented. The card `/temp/delegation/cards/CARD-20261212-090000-widget-routes.md`
holds:

```yaml
project_root: /srv/code/widget-shop
```

and one slice:

````text
### S1 Routes

```slice
objective: Add the widget routes as C1 fixes them, with their tests.
writes: /backend/src/routes.js
tests: /backend/tests/routes.test.js
test_command: npm test -- routes
waits: none
provides: C1
uses: none
rung: bounded-judgement
reads: /backend/src/app.js
tool_calls: 35
```
````

`check-card` passes when `/srv/code/widget-shop/backend/src/app.js` exists;
`routes.js` and `routes.test.js` need not. `next-wave --run RUN-20261212-090500 --card <card>`
writes `W01.md` with these fields (the others as for any packet):

```text
write_paths:
  - /srv/code/widget-shop/backend/src/routes.js
  - /srv/code/widget-shop/backend/tests/routes.test.js
test_command: cd "/srv/code/widget-shop" && npm test -- routes
context_refs:
  - /temp/delegation/cards/CARD-20261212-090000-widget-routes.md
  - /srv/code/widget-shop/backend/src/app.js
card_slice: S1
card_wave: 1
project_root: /srv/code/widget-shop
```

Item 2 of its Worker instructions ends: "Nothing else outside the run folder. Paths that begin
with `/srv/code/widget-shop` are absolute and are used as written; only the other paths
that begin with `/` are relative to the brain root." Its dispatch prompt, for a brain at
`/srv/brain`, begins:

```text
You are a worker agent for the Portable AI Brain at repository root `/srv/brain`. Paths that begin with `/` are relative to that root. Paths that begin with `/srv/code/widget-shop` are absolute and are used as written; only the other paths that begin with `/` are relative to the brain root. Read the work packet at `/temp/delegation/runs/RUN-20261212-090500/W01.md` and execute it exactly as written, ...
```

On Windows the same card would carry `project_root: C:/code/widget-shop`, and the paths would
begin `C:/code/widget-shop/backend/...`.

## The checks (check-card findings K16 to K32)

`check-card` adds these findings to its own, in this order; each prints as `ERROR <finding>` and
the card fails as any other. K31 and K32 come after the slice findings and only for a card that
sets `project_root`; the three K31 forms are exclusive, the first that applies is the finding,
and K32 is skipped when K31 fired.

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
| K31 | `project_root` is not in the accepted form, or not absolute on the running platform | `` project_root <value> is not in the accepted form: an absolute folder with forward slashes and no trailing slash, C:/code/widget-shop on Windows or /srv/code/widget-shop on Linux, without " ' ` $ & \| ; < > or a newline `` |
| K31 | in the form, but not an existing folder | `project_root <value> does not exist or is not a folder` |
| K31 | an existing folder inside the brain root | `project_root <value> lies inside the brain root; leave the field out for brain paths` |
| K32 | a slice's `reads` path does not exist under the root (one finding per path, in card order) | `slice S<n> reads <path>, which does not exist under project_root <value>` |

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
    [--tests-first RUN/PACKET] [--no-paper-check REASON] [--done S<n> ...] [--dry-run]
    (--context-tokens N | --context-unknown REASON) [--owner-override REASON] [--session ID]
```

It reads everything before it writes anything:

1. The run must be open (N06).
2. The card passes the same refusals as `new-packet --card` (checked, unchanged since, paper-checked
   or `--no-paper-check REASON`, `--tests-first` where the card is examples-first).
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
| N11 | next-wave --dry-run | `error: next-wave --dry-run would stop at S<n>: <message>` (`test-writer` in place of `S<n>` for the test-writer packet) |
| P01 | new-run | `error: --plan names card <id>, which has not passed check-card` |
| P02 | new-run | `error: --plan names card <id>, which changed since check-card (hash <checked> vs <now>): run check-card again` |
| P03 | new-packet | `error: --card-slice and --card-wave need --card` |
| P04 | new-packet | `error: --card-slice must be S<n> and --card-wave a positive integer` |
| P05 | new-packet | `error: --card-slice and --card-wave go together` |
| P06 | new-run | `error: --plan names card <id>, whose slices wait for one another; SMART-RULE-0024 grants more than four workers only to slices that need no other's result: --max-workers 4 at most, or cut the card` |
| P07 | new-run | `error: --plan names card <id>, whose Slices fail check-card: <finding>` |
| P08 | new-packet | `error: --project-root <value> is not an existing folder in the accepted form (see check-card K31)` |

Every refusal exits 1 and writes nothing, except N08, which keeps the packets written before it.
