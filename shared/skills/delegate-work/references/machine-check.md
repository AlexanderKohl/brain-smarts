---
id: delegate-work-machine-check
title: The machine check – memory and processors before work starts
type: reference
schema_version: 0.2
contract: /CONTRACT.md
status: active
created: 2026-12-15T10:09:07+10:00
updated: 2026-12-15T10:09:07+10:00
owner: brain-owner
---

# The machine check – memory and processors before work starts

Read `/CONTRACT.md` first. `SMART-RULE-0037` decides what is checked; this page says how the
delegation scripts check it.

`new-run` (through `scripts/machine_check.py`) measures free memory and logical processors (Windows: `GlobalMemoryStatusEx`; POSIX:
`MemAvailable` in `/proc/meminfo`, else `os.sysconf`), reads `agent_session_cost_mb` from the
`machines` row of `/memory/OWNER.md` whose `hostname` matches this computer (case-insensitive,
domain ignored), and applies `SMART-RULE-0037`'s formula. A run whose `max_workers` (the
default, `--max-workers`, `--plan` or `--trial-workers`) exceeds the result is refused with the
figures: free MB, MB kept back, MB per session, the number by memory, logical processors, the
number by processors, and the number allowed. RUN.md records them as `machine:` (`hostname`,
`free_mb`, `margin_mb`, `session_cost_mb`, `logical_processors`, `by_memory`, `by_processors`,
`allowed`, `tight`). A computer with no recorded cost, or memory that cannot be measured, is
refused more than one worker. `--owner-override REASON` proceeds and records `owner_override`.

Before any of `new-run`, `next-wave` and `test_shards_local.py` starts work, it reads the computer's processor load from `scripts/processor_load.py`: one sampler per computer, started on demand, keeps a one-minute average in a per-user temp folder (`BRAIN_MACHINE_DIR` overrides it); a reading older than ten seconds is replaced by a five-second sample. Work starts only below 75 % busy; otherwise the script waits, printing the figures every 30 s, for up to 10 minutes, then refuses naming the figures. `--owner-override REASON` (`--override` for the shards) starts without waiting. A computer whose load cannot be measured prints a warning and goes on. RUN.md's `machine:` records `processor_busy_percent`, `processor_window_seconds`, `processor_waited_seconds` and `processor_unmeasured`.
