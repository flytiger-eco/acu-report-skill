# Helpers

Reusable code for profiling harnesses and report analysis. See `../SKILL.md` for context.

## C++ / CUDA

| File | Purpose |
|---|---|
| `harness_template.cu` | Starting point for a profiling harness. Copy into your run dir, fill in the `TODO(you)` sections. |
| `safetensors_loader.h` | Header-only safetensors reader (no external deps). Use from your harness to load real workload tensors. |

### Typical harness setup

```bash
cd profile/<run_name>/harness/
cp /path/to/acu-report-skill/helpers/harness_template.cu my_kernel_harness.cu
cp /path/to/acu-report-skill/helpers/safetensors_loader.h .
# edit my_kernel_harness.cu to include your kernel + fill in main()
nvcc -O2 -std=c++17 -lineinfo -arch=all \
     my_kernel_harness.cu -o my_kernel_harness
```

## Python

| File | Purpose |
|---|---|
| `acu_utils.py` | Shared helpers: `load_report`, `safe`, `per_pc_values`, `PPU_KEY_METRICS`, `rule_speedups`, ... |
| `analyze_reports.py` | Extract key metrics + side-by-side comparison from one or more `.acurep`s |
| `extract_stall_hotspots.py` | Aggregate per-PC stall samples → per-source-line rankings (use the full report; compile with `-lineinfo`) |
| `plot_timeline.py` | ASCII plot PM sampling timelines (reveals tail effect, pipeline bubbles) |
| `list_flashinfer_workloads.py` | Browse a flashinfer-trace dataset: show axes, histogram workload shapes, print safetensors paths for specific UUIDs |
| `install_acu_report.py` | Install/update `acu_report` from the official release site — cross-platform (Windows/macOS/Linux), platform detection, version check, digest check, PYTHONPATH shadow detection |

### Typical Python workflow

```bash
export PROFILE_RUN_DIR=profile/<run_name>
HELPERS=/path/to/acu-report-skill/helpers
export FIB_DATASET_PATH=/path/to/flashinfer-trace  # if using FIB workloads

# (Optional) Browse workload shapes for a flashinfer-trace dataset
python3 $HELPERS/list_flashinfer_workloads.py --definition <def_name>
python3 $HELPERS/list_flashinfer_workloads.py --definition <def_name> --unique-axes <axis1>,<axis2> --no-paths

# Extract key metrics for each report
python3 $HELPERS/analyze_reports.py --run-dir $PROFILE_RUN_DIR \
    --report $PROFILE_RUN_DIR/reports/full_<tag1>.acurep --tag <tag1> \
    --report $PROFILE_RUN_DIR/reports/full_<tag2>.acurep --tag <tag2>

# Per-line stall hotspots from the same full reports (compile with -lineinfo)
python3 $HELPERS/extract_stall_hotspots.py --run-dir $PROFILE_RUN_DIR \
    --report $PROFILE_RUN_DIR/reports/full_<tag1>.acurep --tag <tag1> \
    --report $PROFILE_RUN_DIR/reports/full_<tag2>.acurep --tag <tag2>

# ASCII PM timeline plots
python3 $HELPERS/plot_timeline.py --run-dir $PROFILE_RUN_DIR \
    --report $PROFILE_RUN_DIR/reports/full_<tag1>.acurep --tag <tag1> \
    --report $PROFILE_RUN_DIR/reports/full_<tag2>.acurep --tag <tag2>
```

All three scripts take `--run-dir` and write under `<run-dir>/analysis/`.

`acu_utils.py` tries to auto-locate `acu_report` from common SAIL SDK paths. If that fails, run the installer — only if it reports the site unreachable (exit 3) should you fall back to the SDK `PYTHONPATH` setup (see `../reference/09-common-issues.md`):

```bash
python3 helpers/install_acu_report.py
```
