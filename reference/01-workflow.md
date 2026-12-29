# Profiling Workflow — End-to-End

This is the complete checklist from "user asks to profile" to "final report". Every step has a short rationale and a pointer to the detailed doc.

---

## Phase 0 — Create a new run directory

**Always start here.** See [`00-directory-layout.md`](00-directory-layout.md) for the full convention.

```bash
# At the repo root
PROFILE_RUN_DIR=profile/<descriptive_run_name>        # e.g. <kernel>_v1_baseline
mkdir -p "$PROFILE_RUN_DIR"/{harness,reports,analysis}
```

- Pick a new, descriptive name for this run. Never reuse an existing directory.
- If you're profiling a new version of a kernel you've profiled before, that's a **new** run (e.g. `<kernel>_v2_optimized/`, not overwriting `<kernel>_v1_baseline/`).
- If you're profiling the same version against a different workload, that's also a new run — or, at minimum, each workload's `.acurep` gets a distinct tag and the analysis scripts are kept separate.

Every artifact produced in subsequent phases is written **only** under `$PROFILE_RUN_DIR`. Never into a sibling run's directory.

---

## Phase 0.5 — Frame the problem (before any tools)

Before typing any commands, answer these in your head (or in a short note to the user):

1. **What kernel(s) am I profiling?** Get the exact kernel name or regex. Kernels are often templated (`foo_kernel<8, 256>`) and acu's `-k "regex:..."` needs to match the *demangled* name.
2. **Which workload / input shape?** If the kernel takes variable-sized inputs, pick a **specific** real workload — don't invent shapes. If the user has multiple representative shapes, profile the hottest one first; profile others only if the first reveals nothing.
3. **Which dispatch path?** Many production kernels branch on input shape or other runtime values to pick different grid configs or template instantiations. Profile each *active* dispatch path separately — treating them as one kernel will average out the real patterns.
4. **What question am I answering?** "Why is this slow?" is too vague. Better: "At shape X, is the kernel latency-bound or bandwidth-bound?" or "We spent 2 weeks on optimization Y — did it actually help?"
5. **What is the baseline?** If there's a reference implementation (torch, cuBLAS, a previous version), profile it too for comparison.

If any of 1-4 are unclear, **ask the user** before profiling. Profiling the wrong thing wastes an hour.

---

## Phase 1 — Environment check

```bash
# 1. acu CLI is available
acu --version   # expect: Asight Compute Command Line Profiler

# 2. PPU is visible
ppu-smi      # confirm the PPU model and driver version

# 3. HGGC compiler is available
nvcc --version  # CUDA Toolkit, used for -lineinfo builds

# 4. acu_report Python module path (needed for parsing reports)
# Location: $PPU_SDK/asight/extras/python/ or $ASIGHT_HOME/extras/python/
ls $PPU_SDK/asight/extras/python/acu_report* 2>/dev/null || ls $ASIGHT_HOME/extras/python/acu_report* 2>/dev/null
```

Put `acu_report` on `$PYTHONPATH` so scripts work:
```bash
# Option A: PPU_SDK environment
export PYTHONPATH=$PYTHONPATH:$PPU_SDK/asight/extras/python/
# Option B: Standalone Asight install (when PPU_SDK is not available)
export PYTHONPATH=$PYTHONPATH:$ASIGHT_HOME/extras/python/

python3 -c "import acu_report; print('OK')"
```

Also set a writable `HOME` before running acu to silence the "Could not deploy stock section files" warning:
```bash
export HOME=/some/writable/dir   # or just use your normal $HOME
```

---

## Phase 2 — Build a profile target

**Option A (preferred): standalone harness.** Build a small C++ driver that launches your kernel directly. See [`02-harness-guide.md`](02-harness-guide.md). This is the right choice when:

- The kernel lives inside a JIT/template build system (TVM-FFI, PyTorch inline, Triton, CUTLASS JIT) where you can't easily add `-lineinfo`.
- You want fast iteration — the harness compiles in < 5 seconds, vs minutes for rebuilding the whole framework.
- You want precise control over inputs (e.g., load specific workload tensors from the dataset).

**Option B: profile through existing binary.** Skip the harness if:

- The build system already compiles with `-lineinfo` (check the nvcc command line).
- You *need* to profile in-context (e.g., kernel interacts with other kernels, host-side CPU work matters).

Either way, **make sure `-lineinfo` is in the nvcc command**. Without it, source-level analysis won't work.

---

## Phase 3 — Collect profiles

Run one acu invocation to collect metrics, per-PC stall data, source files, and PM sampling — **the report goes under `$PROFILE_RUN_DIR/reports/`**. Details in [`03-collection.md`](03-collection.md).

```bash
# Full profile with source import and PM sampling
acu --set full \
    --import-source yes \
    --section PmSampling --section PmSampling_WarpStates \
    -k "regex:YOUR_KERNEL_NAME" \
    -c 1 \
    -o "$PROFILE_RUN_DIR/reports/full_<tag>" \
    "$PROFILE_RUN_DIR/harness/your_harness" [args]
```

Run this command once per (kernel, dispatch path, representative workload) combination. Use the same `full_<tag>.acurep` for metric extraction, source-line hotspots, and timelines.

Each `--set full` run takes ~30-60 seconds with many replay passes. 

---

## Phase 4 — Extract structured data

Do not eyeball the CLI output. Parse reports in Python so you can compare, aggregate, and archive. See [`04-python-api.md`](04-python-api.md) and use the helpers in [`../helpers/`](../helpers/).

Minimum analysis artifacts to produce:

| Artifact | Tool | What it tells you |
|---|---|---|
| `metrics_key_<tag>.txt` | `analyze_reports.py` | ~90 curated metrics (launch geom, SOL, occupancy, stalls, sectors) |
| `metrics_all_<tag>.json` | `analyze_reports.py` | All collected metrics (roughly 900 for `--set full`), archive for later |
| `compare_<a>_vs_<b>.txt` | `analyze_reports.py` | Side-by-side metric comparison between workloads / versions |
| `stall_hotspots_<tag>.txt` | `extract_stall_hotspots.py` | Top source lines ranked by stall samples |
| `pm_timeline_plots.txt` | `plot_timeline.py` | ASCII time-series plots — reveals tail effect visually |
| `details_<tag>.txt` | `acu --import ... --page details` | acu's built-in rule-based suggestions (each with `Est. Speedup: X%`). Needs the `acu` CLI; when it is not available (no PPU on this machine, or the report came from someone else), read the same rule results from the report with `action.rule_results_as_dicts()` instead (see `04-python-api.md`) |

Save everything under `$PROFILE_RUN_DIR/analysis/`. The user will want to re-inspect these; if two runs mix artifacts, you've already failed.

---

## Phase 5 — Diagnose

Work through the six analysis dimensions — see [`05-analysis-dimensions.md`](05-analysis-dimensions.md):

1. **CU occupancy & wave structure** — are enough blocks launched to fill the chip? Is occupancy register- / shared-mem- / block-limited?
2. **Thread-block balance (tail effect)** — do per-CU active cycles match? Does the PM timeline show a clean drop or a gradual tail?
3. **Instruction-level stall analysis** — what stall reason dominates? Which source line generates it?
4. **Tensor Core utilization** — if this is a GEMM-ish kernel, are tensor cores actually being used?
5. **CU utilization timeline** — flat high, flat low, periodic waves, gradual tail?
6. **Memory access pattern** — transactions/instructions, L1/L2/LLC hit rates, DRAM throughput.

For each dimension, write down the observed signal *and the specific metric value* that produced it. "Kernel is memory bound" is useless; something like "`dram__bytes_read.sum.pct_of_peak_sustained_elapsed = X%` (well below peak) shows the kernel is *not* DRAM-bandwidth-bound — the `vmem_dependency` stall rate of Y% says it's latency-bound on L1" is diagnosis. Fill in X and Y from your own report.

Then consult [`06-diagnosis-playbook.md`](06-diagnosis-playbook.md) which maps observed patterns to likely causes and concrete fixes.

---

## Phase 6 — Write the report

Structure described in [`07-report-template.md`](07-report-template.md). Key elements:

1. **Setup section**: exactly how you profiled (harness path, workloads, acu commands, metric-name caveats). Required for reproducibility.
2. **Headline numbers**: duration, CU throughput, DRAM throughput, occupancy, tensor core usage. A table on the first page.
3. **Per-dimension analysis** with evidence (metric values + acu rule text).
4. **Optimization directions** ranked by expected impact (use acu's `Est. Speedup: X%` when available — these are surprisingly accurate).
5. **Confidence & caveats**.

Keep the report short enough that a busy reader can see the top 3 findings in 30 seconds. Put deep detail in the artifacts, not the prose.

---

## Anti-patterns to avoid

- ❌ **"I ran acu and it says memory throughput is 14%"** — without naming the metric, workload, and kernel, this is un-actionable. Always give metric + value + what it means.
- ❌ **Profiling with synthetic shapes that don't match real workloads.** A uniform-element batch is a very different problem than a batch with highly skewed per-element work (the latter exposes tail effects the former hides). If the production workload has imbalance, you must profile on an imbalanced workload.
- ❌ **Dumping the full acu CLI output into the report.** It's noisy, narrow-formatted, and has no interpretation. Extract the numbers, cite the source, add your reading.
- ❌ **Proposing optimizations without evidence.** "Maybe we should use shared memory" is not a profiling result. A real proposal cites a specific source line, its stall-sample count, the relevant acu rule's `Est. Speedup`, and the mechanism of the fix — e.g. "line L's global-load instruction accounts for N% of `vmem_dependency` samples; acu reports the access pattern is non-coalesced with M% excess transactions; reshaping the per-thread index from stride-K to contiguous should eliminate most of those stalls."
- ❌ **Missing the #1 finding because you got distracted by a smaller one.** Rank findings by impact. Tail effects and CU idle time often dwarf coalescing issues; fix the big one first.
