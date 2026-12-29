# Final Report Template

The report is the deliverable. Everything else (`.acurep`, Python artifacts, CSVs) is evidence. Structure matters: a busy reader should see the top findings in 30 seconds and be able to drill into details if they want.

Save as `$PROFILE_RUN_DIR/REPORT.md`.

---

## Entry mode adaptation

This template applies **regardless of how you received the profiling data**:

| Entry mode | Section 0 (Profiling setup) | Section 6 (Reproduction) |
|---|---|---|
| **You ran profiling yourself** | Fill in full compile + profile commands | Full reproduction script |
| **User provided `.acurep` file directly** | Write: "Report provided by user: `<filename>`." Extract device/kernel/grid info from report metadata. Skip compile/profile commands. | Skip or write: "N/A — report provided by user." |

**Important:** When user provides an `.acurep` file, do NOT skip the template. Sections 1–5 still apply in full. Only sections 0 and 6 are simplified.

---

## Template

```markdown
# `<kernel_name>` Profiling Report

**Kernel:** `<exact kernel name or template instantiation>`
**Target PPU:** `device__attribute_display_name` (`device__attribute_cu_count` CU, CC `device__attribute_compute_capability_major`.`device__attribute_compute_capability_minor`)
**Asight Compute:** x.x.x
**Compile flags:** `nvcc -O2 -std=c++17 -lineinfo -arch=all`
**Run directory:** `profile/<run_name>/`

---

## 0. Profiling setup

> How exactly did we get these numbers? Required for reproducibility.

- Harness: `profile/<run_name>/harness/*.cu` — what it is (standalone driver / the original binary / something else). Why.
- Workloads: which real tensors / shapes were used. Cite the workload UUID or shape tuple.
- Dispatch paths covered: list each `(SF / template params, grid, block)` combination profiled.
- Metric-name caveats: any metric names that differ from stock acu docs.
- `acu_report` version: the output of `acu_report.version()` — **required**. If the module has no `version()` function it is outdated by definition: run `python3 helpers/install_acu_report.py` BEFORE writing the report.
- Asight Compute version: the output of `acu --version` on the machine that collected the report. The report file does not record it; when the report came from someone else and the version is unknown, write `unknown (not recorded in the report)`.

Minimal runnable command listing:

    # Compile
    nvcc -O2 -std=c++17 -lineinfo -arch=all harness.cu -o harness

    # Profile (full + source import + PM)
    acu --set full --import-source yes --section PmSampling --section PmSampling_WarpStates \
        -k "regex:<kernel_regex>" -c 1 \
        -o profile/<run_name>/reports/full_<tag> \
        profile/<run_name>/harness/harness [args]


### Artifacts

    profile/<run_name>/
    ├── REPORT.md                       ← this file
    ├── harness/...                     ← standalone harness
    ├── reports/                        ← raw .acurep files (re-openable with acu-ui)
    └── analysis/                       ← scripts + extracted metrics

---

## 1. Headline numbers

> A single table that tells the whole story at a glance.

| Metric | `<tag1>` | `<tag2>` | Source |
|---|---:|---:|---|
| **Duration** | X µs | Y µs | `ppu__time_duration.sum` |
| CU throughput (% peak) | X% | Y% | `cu__throughput.avg.pct_of_peak_sustained_elapsed` |
| Memory throughput (% peak) | X% | Y% | `ppu__compute_memory_throughput.avg.pct_of_peak_sustained_elapsed` |
| DRAM throughput (% peak) | X% | Y% | `dram__bytes_read.sum.pct_of_peak_sustained_elapsed` |
| KVD hit rate | X% | Y% | `kvd__requests_hit_rate.pct` |
| L2 hit rate | X% | Y% | `l2__requests_hit_rate.pct` |
| Tensor Core usage | X% | Y% | `cu__we_pipe_tensor_cycles_active.*` |
| Reg / thread | X | Y | `launch__registers_per_thread` |
| Theoretical / Achieved occupancy | X% / Y% | ... | |
| Waves / CU | X | Y | `launch__waves_per_cu` |

**One-line read:** <"The kernel runs at X% of peak CU throughput — it's latency-bound on Y, not DRAM-BW-bound."> — this is the punchline.

---

## 2. Per-dimension analysis

> Walk through the six analysis dimensions, cite metrics, state findings.
> **For each dimension: if any metric triggers a pattern from `06-diagnosis-playbook.md`, you MUST cite the pattern ID (e.g. Pattern C), state the matched signal, root cause, and recommended fix. Do NOT leave dimensions as metric-only observations without diagnosis.**

### 2.1 CU occupancy & launch geometry
<grid size, block size, waves/CU, occupancy, register/shared-mem limits, wave math>
**Matched patterns:** <Pattern X: signal → cause → fix, or "None">

### 2.2 Thread-block balance (tail effect)
<per-CU active cycles, PM timeline shape, input distribution imbalance ratios>
**Matched patterns:** <Pattern X: signal → cause → fix, or "None">

### 2.3 Instruction-level stall analysis
<stall breakdown %, top source-line hotspots (cite file:line + samples + stall type)>
**Matched patterns:** <Pattern X: signal → cause → fix, or "None">

### 2.4 Tensor Core utilization
<value or "0%, n/a">
**Matched patterns:** <Pattern X: signal → cause → fix, or "None">

### 2.5 CU utilization timeline
<shape: flat-high / flat-low / tail / sawtooth — reference the ASCII plot in analysis/>
**Matched patterns:** <Pattern X: signal → cause → fix, or "None">

### 2.6 Memory access pattern
<transactions/instruction, L1/L2 hits, DRAM throughput, store efficiency>
**Matched patterns:** <Pattern X: signal → cause → fix, or "None">

### 2.7 Additional findings
<items from acu rule engine not otherwise mentioned — cite the rule's `rule_message.message` and severity>

---

## 3. Summary diagnosis

| Factor | `<tag1>` | `<tag2>` | Impact |
|---|---|---|---|
| <factor 1> | <status> | <status> | <ranked impact> |
| <factor 2> | ... | ... | ... |

---

## 4. Optimization directions (ranked by impact)

> Each priority: name the change, cite evidence, estimate magnitude, flag effort.

### Priority 1 — <one-line name>

<what to do, concretely, with line numbers / function names from the existing kernel>

**Evidence:**
- <metric + value>
- <acu rule + est. speedup>

**Expected impact:** <X% end-to-end, Y% on the hot path>, <which workloads benefit>

**Effort:** <low/medium/high + rough description of the code change>

### Priority 2 — ...

<same structure>

### Priority 3 — ...

(Stop at 3-5. More dilutes the signal.)

---

## 5. Confidence & caveats

- What I'm sure about: <list>
- What I'm uncertain about: <list + what would resolve the uncertainty>
- Anything the profile couldn't answer that the user should know: <list>
- Any "API unavailable / data missing" caveat MUST state the `acu_report` version it was re-confirmed on (e.g. "still missing on 2.2.1"). Writing "unavailable" or "version N/A" without first updating via `python3 helpers/install_acu_report.py` is not acceptable.

---

## 6. Reproduction

    cd /abs/path/to/repo
    export PROFILE_RUN_DIR=profile/<run_name>
    <one-block runnable script that builds the harness, runs acu, and parses>
```

---

## Style rules

- **Cite specific metric values for every claim.** "CU throughput X.X%" (with the actual number from your report) > "CU throughput is low".
- **Name files and line numbers.** "Line L of `harness.cu`" (pasting the actual file/line) > a high-level description like "the main memory load".
- **Use acu's rule engine messages and severity to prioritize fixes.** Use the `rule_message.message` content and severity level to rank recommendations, instead of guessing.
- **Rank by magnitude.** Fix the 50% problem before the 5% problem.
- **Keep the top-line summary dense.** A reader should be able to get the #1 finding in 10 seconds of reading.
- **Link to artifacts.** Don't paste huge tables into the prose — link to `analysis/compare_<tag1>_vs_<tag2>.txt` etc.

## Anti-patterns

- ❌ Generic advice without evidence ("you might consider using shared memory").
- ❌ More than 5 "priorities" — you're probably padding.
- ❌ Re-running the same profile with different tags and copy-pasting the same analysis — consolidate.
- ❌ Reporting from the CLI table directly. Extract, interpret, write — don't dump.
- ❌ Omitting the setup section. Without it, nobody can reproduce or trust the numbers. (When user provides `.acurep` directly, section 0 is simplified — not omitted. Write what you know.)
