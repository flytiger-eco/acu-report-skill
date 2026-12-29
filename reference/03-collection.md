# Profile Collection Commands

This document lists the exact `acu` commands you should run, in what order, and what each flag does.

---

## Prerequisites recap

- `-lineinfo` in the compile flags (see `02-harness-guide.md`).
- `acu` available on PATH.
- Writable `$HOME` so acu can cache section files.
- Kernel name known (check with `hgobjdump --list-elf --demangle your_binary` if unsure).

Quick sanity check:
```bash
acu --section SpeedOfLight -k "regex:YOUR_KERNEL_NAME" -c 1 ./harness [args]
# If you see the SpeedOfLight table and "regex" matched, you're good.
```

---

## Recipe 1: Full profile (metrics, source, and PM sampling)

Collect all standard sections, per-PC stall data, source files, and PM sampling in one acu invocation. Compile with `-lineinfo` for source-line mapping.

```bash
acu --set full \
    --import-source yes \
    --section PmSampling \
    --section PmSampling_WarpStates \
    -k "regex:KERNEL_REGEX" \
    -c 1 \
    -o $PROFILE_RUN_DIR/reports/full_<tag> \
    ./harness [args]
```

| Flag | Meaning |
|---|---|
| `--set full` | Run all built-in sections — SOL, Occupancy, Memory, Compute, Scheduler, Launch, etc. |
| `--import-source yes` | Import source files into the report for source-level analysis. The report then contains your source code — do not share it outside your machine. |
| `--section PmSampling_WarpStates` | Time-series of warp stall states. |
| `-k "regex:..."` | Only profile kernels whose demangled name matches. Reduces replay count. |
| `-c 1` | Only profile the first matching kernel launch. Avoids duplicates when the kernel is called in a loop. |
| `-o $PROFILE_RUN_DIR/reports/full_<tag>` | Output path — `.acurep` is appended automatically. |

Replay count: typically 45-50 passes (5-40 seconds of wall time). Slow because each pass reruns the kernel to collect a different metric group.

Use the same `full_<tag>.acurep` for metric extraction, `extract_stall_hotspots.py`, and `plot_timeline.py`. No separate source-level collection is needed.

---

## Recipe 2: Details page (quick rule summary)

No need to collect again — just import an existing `full_<tag>.acurep`:

```bash
acu --import $PROFILE_RUN_DIR/reports/full_<tag>.acurep --page details > analysis/details_<tag>.txt
```

This produces acu's human-readable details page, including the built-in rule-engine suggestions. Each rule looks like:

```text
OPT   Est. Speedup: <pct>%
      <description of the pattern acu detected, e.g. "On average, each warp
      spends N cycles stalled waiting for a vmem_dependency on a global memory
      operation. Find the instruction producing the data being waited upon
      to identify the culprit.">
```

**Always read `details_<tag>.txt` first.** The rule engine is shockingly accurate and often points straight at the answer.

---

## Recipe 3: CSV / raw export (scripting)

```bash
# Full metric table as CSV — one row per kernel launch, one column per metric
acu --import $PROFILE_RUN_DIR/reports/full_<tag>.acurep --page raw --csv > analysis/raw_<tag>.csv

# Source page as text
acu --import $PROFILE_RUN_DIR/reports/full_<tag>.acurep --page source > analysis/source_<tag>.txt
```

Most of the time you don't need these — the Python API (`04-python-api.md`) is easier. But CSV is handy for quick `grep`/`awk` one-liners.

---

## Recipe 4: Targeted metrics only (fast)

If you already know which metrics you want (e.g., you're re-running after a code change and only want to check if the fix worked), collect just those:

```bash
acu --metrics \
    cu__throughput.avg.pct_of_peak_sustained_elapsed,\
    cu__warps_active.avg.pct_of_peak_sustained_active,\
    dram__bytes_read.sum.pct_of_peak_sustained_elapsed,\
    kvd__requests_load_hit_rate.pct,\
    ppu__time_duration.sum,\
    kvd__transactions_pipe_lsu_mem_global_op_ld.sum,\
    kvd__requests_pipe_lsu_mem_global_op_ld.sum \
  -k "regex:KERNEL_REGEX" -c 1 \
  ./harness [args]
```

Takes one or two replay passes. Prints a table directly to stdout. No `-o` output file.

---

## Recipe 5: A/B comparison (before vs after optimization)

```bash
# Before
acu --set full -k "regex:my_kernel" -c 1 \
    -o $PROFILE_RUN_DIR/reports/v1 ./harness_v1 [args]

# After
acu --set full -k "regex:my_kernel" -c 1 \
    -o $PROFILE_RUN_DIR/reports/v2 ./harness_v2 [args]
```

Then use `analyze_reports.py` with multiple tags to produce a side-by-side comparison, or manually:

```python
import acu_report
r1 = acu_report.load_report("$PROFILE_RUN_DIR/reports/v1.acurep")
r2 = acu_report.load_report("$PROFILE_RUN_DIR/reports/v2.acurep")
# action_by_idx(0) = first kernel; change the index for other kernels
# Use rng.num_actions() to check how many actions are in the report
a1 = r1.range_by_idx(0).action_by_idx(0)
a2 = r2.range_by_idx(0).action_by_idx(0)
t1 = a1["ppu__time_duration.sum"].value()
t2 = a2["ppu__time_duration.sum"].value()
print(f"Speedup: {t1/t2:.2f}x")
```

---

## What each `--set` contains

```bash
acu --list-sets           # list all sets
acu --list-sections       # list all sections
```

Rough mapping (PPU, acu):

| Set | Sections included | Replay passes | Use when |
|---|---|---|---|
| `basic` (default) | SOL, LaunchStats, Occupancy, ComputeWorkload, MemoryWorkload, InstructionStats, SourceCounters | ~3-5 | Smoke test — is acu working at all? |
| `detailed` | basic + Scheduler, WarpState, MemoryWorkload Tables | ~18-28 | Middle-ground, often too limited |
| `full` | detailed + Icnlink (tables/topology), PM sampling, MemoryWorkload Chart, Professional | ~21-32 | First-pass profile. Always start here. |
| `pmsampling` | only PM sampling (time series + warp states) | ~10 | Already covered by `--section PmSampling_WarpStates,PmSampling` on top of full |

---

## Common section additions

```bash
# PM sampling (add to --set full)
--section PmSampling
--section PmSampling_WarpStates

# Source counters (can also be requested explicitly)
--section SourceCounters

# ICN bandwidth (if profiling multi-PPU)
--section Icnlink_Topology
--section Icnlink_Tables
```

---

## Profiling multiple kernel launches

If the kernel is called multiple times and you want different iterations:

```bash
# Skip the first 5 invocations, then profile 3 consecutive launches
acu -k "regex:my_kernel" -s 5 -c 3 -o report ./harness
```

`-s N` skips the first N matches. `-c N` limits to N matches. Useful for ignoring warmup or focusing on a steady-state iteration.

---

## PPU frequency locking (for reproducibility)

```bash
# Check current clocks
ppu-smi -q -d CLOCK

# Lock to boost frequency (sudo required)
sudo ppu-smi -lpc <boost_clock_mhz>

# Unlock when done
sudo ppu-smi -rpc
```

For PPU this is usually unnecessary — the PPU boosts to steady-state during profiling because acu replays the kernel 45+ times. If your results are jittery between runs, lock the clock.

---

## Gotchas

- **Profile run time blows up with `--set full`**: that's normal, each replay is a full kernel execution.
- **`regex:...` doesn't match anything**: check with `hgobjdump --list-elf --demangle ./harness` and make sure you're looking at the demangled name. Templates produce names like `void my_kernel<(int)8, (int)256>(...)` — the regex needs to match this string.
- **Report file is empty / 0 KB**: profile terminated before the kernel launched. Usually means `-k` regex didn't match, or the harness crashed.
- **PM Sampling returns nothing**: check you used `--section PmSampling` and the PPU supports PM sampling.
- **"Could not deploy stock section files to $HOME"**: set `HOME` to a writable directory first.
