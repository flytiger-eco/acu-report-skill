---
name: acu-report-skill
description: Profile HGGC kernels with Asight Compute on PPU. Use when the user asks to profile a kernel, analyze its performance, diagnose bottlenecks, read an acu report, or write an optimization plan — including variants in Chinese ("profile 一下", "为什么慢", "acu 报告"), use PROACTIVELY.
---

# Skill: HGGC Kernel Profiling (PPU / Asight Compute)

**When to use:** user asks to profile a HGGC kernel, analyze its performance, find its bottlenecks, or write an optimization plan based on Asight Compute data. Triggers include: "profile X", "为什么这个 kernel 慢", "acu report 说...", "下一步怎么优化", "帮我看一下这份 acu 报告".

**Target hardware (this repo):** PPU. Most advice below is generic; PPU-specific notes are explicitly marked.

---

## STOP — Read this before doing ANYTHING

**`.acurep` files are BINARY.** You CANNOT read them with `cat`, `read`, `head`, or any text tool — you will only see garbage. The ONLY way to extract data from an `.acurep` file is via the `acu_report` Python module.

**Do NOT:**
- ❌ `read` or `cat` the `.acurep` file
- ❌ Try to parse it as text/JSON/protobuf
- ❌ Guess metrics or kernel names without loading the report programmatically
- ❌ Start analysis before reading [`reference/04-python-api.md`](reference/04-python-api.md)
- ❌ Use metric names from GPU/NVIDIA knowledge — PPU metrics are different. Only use names from `05-analysis-dimensions.md`, `06-diagnosis-playbook.md`, or `08-ppu-metric-names.md`
- ❌ Write analysis code after reading only `04-python-api.md` — you MUST also read `05` and `06` first to know which metrics to extract
- ❌ Output any analysis or report WITHOUT first reading `07-report-template.md` — your output MUST follow that template's exact section structure, no exceptions
- ❌ Load a report in one chained call (`acu_report.load_report(...).range_by_idx(0).action_by_idx(0)`) — keep `report` and `rng` in variables as shown in [`reference/04-python-api.md`](reference/04-python-api.md), otherwise the process crashes on the next `action` call

---

## Golden rule

**Profile → Diagnose → Plan, in that order. Never guess.**

**If the user provides a `.acurep` file directly, you STILL MUST execute step 0 (create run directory), then skip steps 1–3 and start from step 4 (parse the report).** The profiling is already done — but the directory layout is mandatory regardless of entry mode. Do NOT analyze the `.acurep` from an arbitrary location and do NOT invent your own directory naming (e.g. `analysis/`, `<kernel>_analysis/`). Always: create `profile/<run_name>/`, place or symlink the user's report into `profile/<run_name>/reports/`, then proceed.

Most under-performing HGGC kernels are under-performing for exactly one reason that acu can tell you in 10 seconds. Don’t invent hypotheses before you have the report. Don’t start coding a fix before you’ve matched the observed pattern to a known diagnosis. Don’t write a wall of suggestions — rank them by evidence and expected impact.

---

## Quickstart (what to do when someone says "profile this kernel")

0. **Create a new run directory first** under `profile/<run_name>/` at the repo root — **one directory per run**, never reuse an existing one. The root is the project you are profiling; when you were only handed a `.acurep` file and there is no project, use your current working directory as the root. Each run contains its own `harness/`, `reports/`, `analysis/`, and `REPORT.md`. This rule is mandatory in this repo, **including when the user provides a `.acurep` file directly** — in that case, copy or symlink the user's report into `profile/<run_name>/reports/` before proceeding to step 4. Do NOT create ad-hoc directories like `analysis/` or `<name>_analysis/` at the repo root or anywhere outside `profile/<run_name>/`. See [`reference/00-directory-layout.md`](reference/00-directory-layout.md).

1. **Decide what you're profiling.** What inputs? Which dispatch path? What question do you want answered? If the kernel takes variable-sized inputs (variable seq lengths, variable batch sizes), you must pick specific representative shapes from the user's workload — don't profile with arbitrary inputs.

2. **Build a standalone harness** unless the user is profiling through their existing binary. Harnesses compile in seconds, run the kernel in isolation, and let you use `-lineinfo` cleanly so acu can map PASM back to source. Compile into `profile/<run_name>/harness/`. See [`reference/02-harness-guide.md`](reference/02-harness-guide.md) and the template in [`helpers/harness_template.cu`](helpers/harness_template.cu).

3. **Run one full profile**: `--set full --import-source yes --section PmSampling --section PmSampling_WarpStates` to collect metrics, source files, and timelines together. A report collected this way embeds your source code — keep it on your machine and do not attach it to a public issue. Write `full_<tag>.acurep` to `profile/<run_name>/reports/` and use it for all analysis; no separate source-level collection is needed. See [`reference/03-collection.md`](reference/03-collection.md).

4. **Parse with `acu_report`** Python module — not by eye-balling the CLI. **You MUST read [`reference/04-python-api.md`](reference/04-python-api.md) FIRST** — it contains the correct API patterns and copy-pasteable code. Write analysis outputs to `profile/<run_name>/analysis/`. The `helpers/` directory has ready-to-run scripts for common tasks (see Helpers table below) — use them when they fit your need.

5. **Work through the six analysis dimensions.** See [`reference/05-analysis-dimensions.md`](reference/05-analysis-dimensions.md). Every one matters, but on any given kernel only 1–2 will dominate.

6. **Match patterns to the diagnosis playbook.** See [`reference/06-diagnosis-playbook.md`](reference/06-diagnosis-playbook.md). For each anomalous signal found in step 5, look up the matching Pattern (A–N) to identify the root cause and fix. **After this step, do NOT output anything yet — proceed to step 7.**

7. **⚠️ MANDATORY BEFORE ANY OUTPUT: Read the report template.** Read [`reference/07-report-template.md`](reference/07-report-template.md) NOW. Then write the report at `profile/<run_name>/REPORT.md` following its **exact section structure**. Do NOT invent your own format, do NOT skip this step, do NOT output analysis results in any other structure. The template defines required sections, headings, and what evidence to include under each. **If you have already completed steps 4–6, you are NOT done — reading 07 and formatting output per its template IS the final deliverable.** After writing the file, you MUST also print the **full report content** to the conversation — do NOT summarize, do NOT abbreviate, do NOT say "see REPORT.md for details". The user expects to read the complete report on screen. **The report MUST be written in Chinese (中文).** All analysis text, tables, and conclusions must use Chinese; keep the section headings as written in the template (a Chinese gloss in parentheses is fine). Metric names, code snippets, and file paths remain in their original form.

---

## Where the PPU is

Only `acu` (and the harness it launches) needs a PPU. `acu --import` and every
Python helper only read and write files, so they run on a machine or in a
container without one. Building the harness never needs a PPU either: the
documented `-arch=all` embeds device code for every PPU generation the SDK
supports, so the same command builds on a machine without a card and the
binary runs on any PPU. No helper picks a device or locks a clock: run `acu`
on the PPU your environment gives you, the way it runs any PPU command.

---

## File index

### Reference docs (read these when you need details)

| File | Purpose |
|---|---|
| [`reference/00-directory-layout.md`](reference/00-directory-layout.md) | **Read first.** Directory / naming conventions — one run = one subdirectory, no cross-contamination |
| [`reference/01-workflow.md`](reference/01-workflow.md) | End-to-end checklist from "user request" to "final report" |
| [`reference/02-harness-guide.md`](reference/02-harness-guide.md) | When and how to build a standalone harness (mandatory for TVM-FFI, PyTorch kernels, JIT-compiled code) |
| [`reference/03-collection.md`](reference/03-collection.md) | acu command recipes: full profile with source import and PM sampling, targeted metrics, A/B comparisons |
| [`reference/04-python-api.md`](reference/04-python-api.md) | `acu_report` Python API patterns with copy-pasteable code |
| [`reference/05-analysis-dimensions.md`](reference/05-analysis-dimensions.md) | Six analysis dimensions: occupancy, balance, stalls, tensor core, timeline, memory |
| [`reference/06-diagnosis-playbook.md`](reference/06-diagnosis-playbook.md) | Pattern → diagnosis → fix. Merges PPU programming principles with acu signals |
| [`reference/07-report-template.md`](reference/07-report-template.md) | How to structure the final report |
| [`reference/08-ppu-metric-names.md`](reference/08-ppu-metric-names.md) | PPU metric names — reference for acu metric naming conventions |
| [`reference/09-common-issues.md`](reference/09-common-issues.md) | PM sampling gaps, TVM-FFI / PyTorch gotchas |

### Helpers (reusable code)

| File | Purpose |
|---|---|
| [`helpers/harness_template.cu`](helpers/harness_template.cu) | Standalone harness template — paste your kernel, fill in input allocation, done |
| [`helpers/safetensors_loader.h`](helpers/safetensors_loader.h) | Header-only safetensors reader (no external deps) for loading real workload tensors |
| [`helpers/analyze_reports.py`](helpers/analyze_reports.py) | Extract key metrics, produce side-by-side comparisons |
| [`helpers/extract_stall_hotspots.py`](helpers/extract_stall_hotspots.py) | Per-line stall aggregation via `action.sass()`, groups by source line (with `-lineinfo`) or SASS text |
| [`helpers/plot_timeline.py`](helpers/plot_timeline.py) | ASCII PM-sampling timeline plotter — makes tail effect visible |
| [`helpers/list_flashinfer_workloads.py`](helpers/list_flashinfer_workloads.py) | Browse a flashinfer-trace dataset — shape histograms, filter by axis, resolve safetensors paths for specific UUIDs |
| [`helpers/acu_utils.py`](helpers/acu_utils.py) | Optional utility functions (safe metric access, report loading). **Not a substitute for `reference/04-python-api.md`** — always read the API doc first |
| [`helpers/install_acu_report.py`](helpers/install_acu_report.py) | Install/update `acu_report` from the official release site — cross-platform (Windows/macOS/Linux), platform detection, version check, digest check, PYTHONPATH shadow detection. Run this first when `import acu_report` fails or data retrieval breaks |

---

## Critical lessons (don't skip)

1. **PPU metric names differ from other GPU platforms.** Do NOT use metric names from your training knowledge — they will return `None` on PPU. Only use names found in [`reference/08-ppu-metric-names.md`](reference/08-ppu-metric-names.md), [`reference/05-analysis-dimensions.md`](reference/05-analysis-dimensions.md), or enumerate via `action.metric_names()`.

2. **Always compile with `-lineinfo`.** Without it, acu's source view is blank and you cannot do per-line stall analysis. If you can't add `-lineinfo` to the build system (TVM-FFI, PyTorch inline, JIT), **build a standalone harness** — that's the whole point.

3. **PM sampling is the only way to see tail effects.** Static metrics average over the whole kernel; only the time-series (either `pmsampling:` metrics or the ASCII plotter in `helpers/`) shows the shape of utilization over time.

4. **Load-imbalance on variable-length inputs is often the #1 bottleneck.** If the user's workload has sequences of varying length, per-CU active-cycle variance will often dwarf every other effect. Always check the input distribution.

5. **acu's rule engine (`--page details`) already does half the work.** Each rule comes with a diagnosis message. Read them first — they often point straight at the answer.

6. **Don't delegate understanding.** Run the profiles yourself, open the reports, cite specific metric values. Never write "the profile shows it's memory-bound" — instead, name the two or three metric values that back your conclusion (e.g., "`dram__bytes_read.sum.pct_of_peak_sustained_elapsed` well under 10%, and `memory_dependency` stalls dominate the pcsamp histogram, so the kernel is **latency-bound on L1**, not DRAM-bandwidth-bound"). Fill in the actual numbers from your report. Specificity is the deliverable.

7. **`reference/04-python-api.md` is the API authority.** When writing Python scripts to parse reports, you MUST read `reference/04-python-api.md` first for the correct API usage patterns. Do NOT infer the API from `helpers/acu_utils.py` or other helper scripts — they are convenience wrappers that may use internal patterns not suitable for direct use.

8. **`acu_report` missing or stale? Run `python3 helpers/install_acu_report.py`.** If `import acu_report` fails — or data retrieval breaks mid-analysis (missing API, unexpected `None`) — run the installer script: it downloads and installs the wheel for the current OS from the official release site, updates when `acu_report.version()` is older, and verifies the result. If it reports PYTHONPATH shadowing (exit 4), apply the fix it prints. Two non-negotiables: a module without `version()` is outdated **by definition** — run the script immediately; and running it is the expected action — **do NOT ask the user for permission**, and do NOT mark an API/metric "unavailable" in the report until it still fails on the latest version. Details: [`reference/09-common-issues.md`](reference/09-common-issues.md).

---

## Related skills

- [`ppu-programming.md`](ppu-programming.md) — PPU-specific programming principles and checklists, preserved as a companion reference. Use it when proposing *new* kernel designs; use this skill when diagnosing *existing* kernels.
