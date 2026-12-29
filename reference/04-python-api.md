# `acu_report` Python API

Use the Python module, not CLI output, for anything beyond a quick look. The API lets you extract, aggregate, compare, and archive metric data cleanly.

Module path — import resolution order:
```bash
# 1. Check the import first:
python3 -c "import acu_report; print('OK')"
#    import OK    → proceed with the analysis — no further setup needed
#    import fails → go to step 2

# 2. Run the installer script (downloads the wheel for this OS from the
#    official release site. Windows: use `python`; the path is relative to
#    the skill directory, so run it from there or give the full path):
python3 helpers/install_acu_report.py
#    exit 0 → acu_report is ready — no PYTHONPATH setup needed
#    exit 4 → PYTHONPATH shadowing → apply the fix the script prints
#    exit 3 → release site unreachable → go to step 3
#    exit 1 → no matching wheel or pip failure → go to step 3

# 3. SDK fallback — use when step 2 exited 1 or 3. acu_report ships inside the
#    SDK; add the directory CONTAINING acu_report/ to PYTHONPATH:
export PYTHONPATH="$PPU_SDK/asight/extras/python:$PYTHONPATH"     # SAIL SDK install
export PYTHONPATH="$ASIGHT_HOME/extras/python:$PYTHONPATH"        # standalone Asight
#    (the module itself lives at .../asight/extras/python/acu_report/ — the
#     path above points at its parent directory, NOT at acu_report/ itself)
#    Windows PowerShell: $env:PYTHONPATH = "<sdk>\asight\extras\python;$env:PYTHONPATH"

# 4. Verify — path contains site-packages (step 2) or asight/extras/python (step 3):
python3 -c "import acu_report; print(acu_report.__file__)"
```

> **Missing API = outdated module — update first, never work around it.** If ANY API documented in this file raises `AttributeError` (e.g. `rule_results_as_dicts()`, `action.sass()`) or behaves differently than documented, STOP the analysis, run `python3 helpers/install_acu_report.py`, and retry in a fresh process. Do NOT treat the API as "unavailable", do NOT write it into the report as a limitation, and do NOT ask the user for permission — updating is the expected action. A module without a `version()` function is outdated **by definition**.

---

## Basic loading

```python
import os
import sys

# Try importing acu_report directly first. If already on PYTHONPATH, no extra setup needed.
try:
    import acu_report
except ImportError:
    # Not on PYTHONPATH — add PPU_SDK or ASIGHT_HOME path.
    # IMPORTANT: These are environment variables. You MUST read them at runtime
    # via os.environ.get(). Do NOT hardcode the path (it differs per machine).
    # Wrong: sys.path.insert(0, "/root/.local/lib/.../asight/extras/python/")
    # Right: sys.path.insert(0, os.environ["PPU_SDK"] + "/asight/extras/python/")
    ppu_sdk = os.environ.get("PPU_SDK")
    if ppu_sdk:
        sys.path.insert(0, ppu_sdk + "/asight/extras/python/")
    else:
        asight_home = os.environ.get("ASIGHT_HOME")
        if asight_home:
            sys.path.insert(0, asight_home + "/extras/python/")
    import acu_report

from acu_report import IAction

report = acu_report.load_report("path/to/full_<tag>.acurep")

# A report contains one range (range_by_idx(0)), which holds one or more actions
# (one action = one kernel launch). With -c 1, you capture exactly one kernel execution.
# Use rng.num_actions() to get the count.
rng = report.range_by_idx(0)
action = rng.action_by_idx(0)               # 0 = first kernel; pass different index for other kernels
# Keep `report` and `rng` in variables: `action` points into them, and a chained
# one-liner (load_report(...).range_by_idx(0).action_by_idx(0)) crashes the process.

print(f"Kernel name: {action.name()}")       # void my_kernel<8, 256>(...)
print(f"Kernel demangled name: {action.name(IAction.NameBase_DEMANGLED)}")       # void my_kernel<8, 256>(...)
print(f"Total metrics collected: {len(action.metric_names())}")
```

---

## Reading a single metric

```python
def safe(action, name, default=None):
    """Return metric value, or default if missing / errors."""
    try:
        return action[name].value()
    except Exception:
        return default

sm_util = safe(action, "cu__throughput.avg.pct_of_peak_sustained_elapsed")
dram_read_bw = safe(action, "dram__bytes_read.sum.per_second")
duration_ns = safe(action, "ppu__time_duration.sum")     # usually in ns

print(f"CU throughput: {sm_util}%")
print(f"DRAM read BW:  {dram_read_bw/1e9:.2f} GB/s")
print(f"Duration:      {duration_ns/1e3:.2f} µs")
```

**Always wrap in a try/except or helper.** Metric names differ between PPU generations — see [`08-ppu-metric-names.md`](08-ppu-metric-names.md). A metric that exists on one version may return `None` on another.

---

## Enumerating available metrics

```python
# Full list — roughly 900 metrics for --set full (the count varies with acu version and set)
all_names = action.metric_names()

# Filter by pattern
for name in sorted(all_names):
    if "warps_issue_stalled" in name and "ratio" in name:
        print(name, "=", safe(action, name))
```

This is how you discover the *actual* metric names available on your PPU instead of guessing.

---

## Per-instance (per-CU, per-PC, per-time-sample) values

Many metrics have multiple values per collection. `value()` returns the aggregate (sum / avg depending on `rollup_operation`), but you can also enumerate the individual samples. For `pmsampling:` metrics the aggregate is not meaningful — read the per-instance series below instead.

```python
m = action["pmsampling:cu__inst_executed.avg.pct_of_peak_sustained_elapsed"]
n = m.num_instances()              # e.g., 1660 for a PM-sampled metric
print(f"instances: {n}")

vals = []
for i in range(n):
    try:
        v = m.as_double(i)
    except Exception:
        try:
            v = float(m.as_uint64(i))
        except Exception:
            v = None
    vals.append(v)
```

For PM sampling this is the timeline — index `i` is a time-ordered sample. Bucket these for an ASCII plot (see `helpers/plot_timeline.py`).

---

## Per-PC → per-source-line mapping

The source-level report (collected with `--set full`) has per-PC samples. Map them to source lines via `action.source_info(pc)`:

```python
def per_pc_stalls(action, stall_metric):
    try:
        m = action[stall_metric]
    except Exception:
        return []
    if m is None:
        return []
    try:
        n = m.num_instances()
    except Exception:
        return []
    if n == 0:
        return []
    try:
        if not m.has_correlation_ids():
            return []
    except Exception:
        return []
    cor = m.correlation_ids()
    out = []
    for i in range(n):
        pc = cor.as_uint64(i)
        try:
            val = m.as_uint64(i)
        except Exception:
            try:
                val = int(m.as_double(i))
            except Exception:
                continue
        try:
            si = action.source_info(pc)
        except Exception:
            si = None
        if si is None:
            file, line = "<unknown>", 0
        else:
            file = si.file_name() or "<unknown>"
            line = si.line()
        out.append((file, line, val))
    return out

stalls = per_pc_stalls(action, "pu__pcsamp_warps_issue_stalled_memory_dependency")
```

Aggregate by `(file, line)` and sort by total to get hottest stall lines. See `helpers/extract_stall_hotspots.py` for a complete implementation.

---

## Discovering Value Kind

Each metric has a value kind (uint64, double, float, string). Use `m.kind()` to check before calling the right accessor:

```python
def metric_val(m, i=None):
    k = m.kind()
    VK = m.ValueKind_UINT64, m.ValueKind_DOUBLE, m.ValueKind_FLOAT, m.ValueKind_STRING
    if i is None:
        return m.value()          # aggregate
    if k == m.ValueKind_UINT64:
        return m.as_uint64(i)
    if k in (m.ValueKind_DOUBLE, m.ValueKind_FLOAT):
        return m.as_double(i)
    if k == m.ValueKind_STRING:
        return m.as_string(i)
    # Try generic conversions as fallbacks
    try:
        return m.as_uint64(i)
    except Exception:
        return m.as_double(i)
```

---

## Useful `action` / `metric` methods

```python
# Action (= one kernel launch's profile data)
action.name()                   # demangled kernel name
action.metric_names()           # list of all metrics
action.metric_by_name(name)     # same as action[name]
action.source_info(pc)          # IPC → SourceInfo (file, line) — only if -lineinfo was used
action.sass_by_pc(pc)             # string {pc → PASM instruction string}
action.sass()                     # dict[pc → SassInstruction] — all instructions in one call
                                  #   .sass_code: PASM instruction string
                                  #   .source_file_name / .source_file_line_number
                                  #   .stall / .not_issued_stall: WarpStallReason (per-stall-type counts)
                                  #   .warp_executed_count, .scalar_live_registers, .vector_live_registers
                                  # Prefer this over sass_by_pc() when you need all instructions.
action.rule_results_as_dicts()  # acu rule-engine output as list of dicts

# Metric
m.value()                       # aggregate value
m.unit()                        # string, e.g. "%" or "cycle"
m.kind()                        # value kind (UINT64 / DOUBLE / ...)
m.num_instances()               # per-instance count (0 if aggregate only)
m.has_correlation_ids()         # True for per-PC metrics
m.correlation_ids()             # parallel array for num_instances
m.description()                 # human-readable metric description (not available on acu_report 2.2.1: raises AttributeError — guard with hasattr(m, "description"))
```

---

## Exploring when you don't know the right metric name

```python
# `action` is the kernel action from "Basic loading" above
# Print all metric names sorted
for n in sorted(action.metric_names()):
    print(n)

# Print metrics matching a pattern with their current value
import re
pat = re.compile(r"dram__bytes.*sum")
for n in sorted(action.metric_names()):
    if pat.search(n):
        try:
            v = action[n].value()
            print(f"{n} = {v}  (unit: {action[n].unit()})")
        except Exception as e:
            print(f"{n} = ERROR {e}")
```

This is how I built [`08-ppu-metric-names.md`](08-ppu-metric-names.md) — by enumerating everything available on PPU.

---

## Comparing two reports programmatically

```python
def compare(rep1_path, rep2_path, metrics, action_idx=0):
    r1 = acu_report.load_report(rep1_path)
    r2 = acu_report.load_report(rep2_path)
    a1 = r1.range_by_idx(0).action_by_idx(action_idx)
    a2 = r2.range_by_idx(0).action_by_idx(action_idx)
    print(f"{'Metric':<75} {'v1':>15} {'v2':>15} {'change':>10}")
    for m in metrics:
        v1 = safe(a1, m)
        v2 = safe(a2, m)
        if isinstance(v1, (int, float)) and isinstance(v2, (int, float)) and v1:
            chg = (v2 - v1) / v1 * 100
            print(f"{m:<75} {v1:>15.4g} {v2:>15.4g} {chg:>+9.1f}%")
        else:
            print(f"{m:<75} {str(v1):>15} {str(v2):>15}")

compare("v1.acurep", "v2.acurep", [
    "ppu__time_duration.sum",
    "cu__throughput.avg.pct_of_peak_sustained_elapsed",
    "dram__bytes_read.sum.pct_of_peak_sustained_elapsed",
    "pu__we_average_warps_issue_stalled_vmem_dependency_per_issue_active.ratio",
    "kvd__requests_load_hit_rate.pct",
])
```

---

## Extracting acu's rule suggestions

The rule engine results — the "OPT Est. Speedup: X%" bullets — are accessible as structured data:

```python
if not hasattr(action, "rule_results_as_dicts"):
    print("[WARN] rule_results_as_dicts() not available in this acu_report version, skipping rule extraction.")
else:
    for result in action.rule_results_as_dicts():
        rule_name = result.get("name", "?")
        rule_message = result.get("rule_message", {})
        message = rule_message.get("message", "?")
        severity = rule_message.get("type", "?")      # enum, e.g. MsgType.OK / MsgType.OPTIMIZATION (not an int)
        speedup = result.get("speedup_estimation")
        est_speedup = speedup.get("speedup", None) if speedup else None
        print(f"[{severity}] {rule_name}: {est_speedup}% — {message}")
```

Only some rules carry an estimate. A rule without one has no `speedup_estimation` key, so `speedup` above is `None`: skip the estimate for that rule and rank it by its metric evidence instead. A missing estimate is not a sign of an outdated module or a missing API — do not update or report it as unavailable.

Sort by `est_speedup` descending to surface the highest-impact suggestions first.

---

## Saving everything for later

Always archive the full metric dump:

```python
import json
from pathlib import Path

def dump_all(action, outpath):
    rows = []
    for name in sorted(action.metric_names()):
        try:
            m = action[name]
            rows.append({
                "name": name,
                "value": m.value(),
                "unit": m.unit() if hasattr(m, "unit") else "",
            })
        except Exception as e:
            rows.append({"name": name, "error": str(e)})
    Path(outpath).write_text(json.dumps(rows, indent=1, default=str))

dump_all(action, "analysis/metrics_all_<tag>.json")
```

This makes future re-analysis cheap: the raw data lives as JSON, you don't need to reopen the `.acurep`.

---

## Gotchas

- **`KeyError` on a metric that "should" exist**: the metric has a different name on this PPU. Check [`08-ppu-metric-names.md`](08-ppu-metric-names.md) or enumerate with `action.metric_names()`.
- **`num_instances() == 0`** but you expected per-instance data: the metric wasn't collected in instanced mode, or the section that produces it wasn't requested. Re-run acu with the right `--section`.
- **`has_correlation_ids() == False`** on a source-level metric: `-lineinfo` wasn't on the compile line. Rebuild.
- **`source_info(pc)` returns None**: same as above — rebuild with `-lineinfo`.
- **Metric value is a string** like `"PolicySpread"`: it's an enum, use `m.as_string()` or `m.value()` and expect a string.
- **Keep `report` and `rng` in variables** as shown in "Basic loading". `action` points into them, so a one-line chain such as `acu_report.load_report(path).range_by_idx(0).action_by_idx(0)` frees them early and the process crashes (segfault, exit 139) on the next `action` call, with no Python exception.
