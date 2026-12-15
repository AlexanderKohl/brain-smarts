---
id: delegate-work-test-shards
title: The test shards
type: process_reference
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-12-11T00:24:19+10:00
updated: 2026-12-15T10:00:47+10:00
owner: brain-owner
---

# The test shards

The detail behind *The test shards* in `/shared/skills/delegate-work/SKILL.md`. Code:
`scripts/test_shards.py` (the runner), `scripts/test_shards_local.py` (the local parallel run),
`scripts/test_shards_read.py` (the runner's verdict), config `config/test-shards.json`.

The mechanics' full suite runs in shards, with the same command on GitHub's runners
(`.github/workflows/tests.yml`, sixteen shard jobs on every push to `main` and on
`workflow_dispatch`) and on the computer (`test_shards_local.py`, under the full-run lock). Card
`CARD-20261210-210340-full-test-suite-on-github-runners-in-par`, contract C1 to C6.

- **The files.** Every `test_*.py` directly inside a folder named `tests` under `shared/skills/`,
  by its repository-root path. A file of a `contained` folder (today
  `shared/skills/manage-credentials/tests`) runs inside one `run_all.py` container per `run`
  process as `python -m unittest -v <stem>`, started by `test_shards.py` itself with `run_all.py`'s
  container and environment helpers (`run_all.py` stays unchanged: it is part of the credential
  skill's version fingerprint); every other file runs as
  `python -m unittest discover -s <folder> -p <file> -v` from the brain root. The verbose output
  names each skipped and failed test, also when a test wrote to stderr so that `FAIL` or `ERROR`
  stands alone on a later line.
- **The config** `config/test-shards.json`: `runner_shards` 16, `runner_jobs` 2, `runner_python`
  3.13, `contained`, `serial` (files that fail under load and pass alone:
  `test_secret_store_cli.py`, `test_secret_store_restore_cli.py`), `runner_excluded` (file to the
  reason it cannot run on the runner, in the form `N of M tests need Windows: <why>`; first
  `test_secret_store_round9.py`, whose tray tests import `vault_tray`, then the seventeen credential
  files whose every failure on the first runner run, commit 1f00357, needed Windows: Windows paths and
  commands, `ctypes.windll`, `icacls`, `USERPROFILE`, and `start.py`, which refuses off Windows; and
  `test_skill_version.py`, whose ledger test failed on the second run, commit 20cae3e, because the
  fingerprint recorded on Windows hashes the files in case-insensitive path order and Linux sorts
  them case-sensitively),
  `shard_cost_mb`, `rerun_limit` 5, `file_timeout_seconds` 1800,
  `shard_margin_seconds` 300 and `weights` (seconds per file, written only by `weigh`).
- **Held back from the runner.** Whole-file exclusion holds 365 tests in those 18 files back from the
  runner; they run on the computer through `--remainder`. Per-test skips in those files are the follow-up.
- **The split** is deterministic from the config: with N of 2 or more the `serial` files are shard
  N, run one after another (its result records `jobs` 1, whatever `--jobs` was); the rest go longest-processing-time-first by weight to shards 1 to N-1
  (a file without a weight gets the median). With one shard, every file, the serial ones last.
  `--where runner` leaves out `runner_excluded` and lists it under `excluded`.
- **Commands.** `test_shards.py list [--shards N] [--where W] [--only FILE...] [--json]` prints the
  plan; `run --shard K --shards N` writes `<out>/shard-K-of-N.json` (`--out` default
  `temp/test-shards/`); `run --files FILE...` writes `files.json`, or with `--rerun-pass`
  (no rerun of its own, one file after another) `rerun-pass.json`; `summarise DIR --shards N`
  reads exactly shards 1 to N and `rerun-pass.json`, merges (passed is `ok`; passed when rerun,
  in the shard or in the rerun pass, is `rerun`; otherwise `fail`; a crashed shard fails the run)
  and writes `summary.json`; `weigh SUMMARY.json...` sets `weights` to each file's mean seconds.
- **Reruns.** A shard reruns each failed file once, alone, in name order, after every file has
  finished, when no more than `rerun_limit` failed (TS07 otherwise). The local run gives its shards
  `--no-rerun` and reruns across shards with one `--rerun-pass`.
- **Records.** `run` writes no history. `summarise` of a local summary and `test_shards_read.py`
  append one JSON line per file to `<state-dir>/<repo-key>/shards/history.jsonl`
  (`file`, `time`, `where`, `commit`, `result`); a runner summary appends one JSON line to
  `last-runner.json` there. TS08 warns when a runner count falls more than 2 % below the last;
  TS09 when a file passed only when rerun in 3 of its last 20 runs. A half-written last line is
  left as it is and skipped with a warning; the next line starts on a line of its own. Both writers
  use the same functions of `test_shards.py` for these records and for the printed block.
- **The printed block** (C4): verdict, commit, where, shards, wall and summed time; tests run,
  skipped and excluded, cache warm or cold and the install seconds; the failed tests; the files
  that passed only when rerun alone; what did not run, by file with the count and first reason;
  the warnings; the run's URL when read from GitHub.
- **Errors** TS01 to TS21 (stderr, prefixed `test_shards:`): no test files (TS01, exit 2); a wrong
  argument or `--only` path (TS02, 2); an unreadable config (TS03, 2); a container left behind
  (TS04, 1); a file that ran no test or timed out (TS05, TS06); too many failures to rerun (TS07);
  a missing shard (TS17, 2); the rest belong to the local run and the read command.
- **The local shard count** (`test_shards_local.py`) is the lowest of memory, processors (one shard per
  two logical) and idle processors. The idle processors come from the computer-wide processor
  reading of `scripts/processor_load.py`: the sampler's one-minute average when it is fresh, else
  a fresh five-second sample; the `shards:` line and `shard_count.sample_seconds` name that window
  (`over 60 s` or `over 5 s`). After the `shards:` line, and before `full_run.py` starts, the
  processor gate of `SMART-RULE-0037` waits while the reading is at or above 75 %, printing the
  figures every 30 s, and after 10 minutes refuses with exit 2; `--override REASON` starts at once.
  A load that cannot be measured is a warning, one shard per two logical processors, and no gate.
  The child under `--under-lock` does not check again.
- **Figures.** Measured before the card, under load, on the main computer (16 logical
  processors): nine credential files took 4 359 s one at a time, 2 343 s two at a time and 830 s
  four at a time; the recorded quiet full credential run took 3 370 s for 146 files at 8 at once,
  and the twelve other folders 1 174 s one after another. On the runner the slowest of sixteen
  shards is estimated near 14 minutes: to be measured. The shard counts on a quiet machine, the
  shard cost in memory and the time of the local remainder (`--remainder`): to be measured.
- **For the conductor.** A pass read with `test_shards_read.py --commit <sha>` for the commit about
  to be pushed is the full run `SMART-RULE-0049` asks for before the push; the files it did not run
  stay for `test_shards_local.py --remainder`.
