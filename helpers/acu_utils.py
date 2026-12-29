"""Shared helpers for parsing Asight Compute reports.

Usage:
    from acu_utils import load_report, safe, dump_all_metrics

The caller is expected to have set PYTHONPATH to include acu_report, e.g.:
    export PYTHONPATH=$PYTHONPATH:$PPU_SDK/asight/extras/python/
    # 或（独立安装 Asight 时）
    export PYTHONPATH=$PYTHONPATH:$ASIGHT_HOME/extras/python/

If acu_report is not importable, we try PPU_SDK then ASIGHT_HOME paths.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

try:
    import acu_report
except ImportError:
    ppu_sdk = os.environ.get("PPU_SDK")
    if ppu_sdk:
        sys.path.insert(0, ppu_sdk + "/asight/extras/python/")
    else:
        asight_home = os.environ.get("ASIGHT_HOME")
        if asight_home:
            sys.path.insert(0, asight_home + "/extras/python/")
    import acu_report


# --- Loading -----------------------------------------------------------------

def load_report(path, action_idx=0):
    """Load a .acurep file and return the specified action (= kernel launch).

    Args:
        path: path to .acurep file.
        action_idx: 0-based index of the kernel to load (default: first kernel).
                    Use rng.num_actions() to check how many actions are available.

    Returns (report, action) tuple — keep the report alive while using the action.
    """
    r = acu_report.load_report(str(path))
    rng = r.range_by_idx(0)
    action = rng.action_by_idx(action_idx)
    return r, action


def load_action(path, action_idx=0):
    """Shortcut when you don't need the report object separately."""
    rep, action = load_report(path, action_idx=action_idx)
    return rep, action


# --- Safe metric access ------------------------------------------------------

def safe(action, name, default=None):
    """Return metric value, or `default` if the metric is missing or errors."""
    try:
        return action[name].value()
    except Exception:
        return default


def safe_many(action, names, default=None):
    """Bulk-fetch multiple metrics. Returns a dict name -> value-or-default."""
    return {n: safe(action, n, default) for n in names}


def metric_or_none(action, *candidates):
    """Try each candidate name, return first that works. Useful for
    PPU-gen-specific names: some metric names differ between PPU versions."""
    for n in candidates:
        v = safe(action, n, None)
        if v is not None:
            return v
    return None


# --- Value-kind robust accessor (for per-instance data) ---------------------

def metric_value_at(m, i):
    """Read the i-th instance value regardless of value kind."""
    k = m.kind()
    if k == m.ValueKind_UINT64:
        return m.as_uint64(i)
    if k in (m.ValueKind_DOUBLE, m.ValueKind_FLOAT):
        return m.as_double(i)
    if k == m.ValueKind_STRING:
        return m.as_string(i)
    # Fallbacks
    try:
        return m.as_uint64(i)
    except Exception:
        try:
            return m.as_double(i)
        except Exception:
            return None


def per_instance_values(action, metric_name):
    """Return a list of per-instance values, or None if the metric has none."""
    try:
        m = action[metric_name]
    except Exception:
        return None
    try:
        n = m.num_instances()
    except Exception:
        return None
    if n == 0:
        return None
    return [metric_value_at(m, i) for i in range(n)]


# --- Archive all metrics -----------------------------------------------------

def dump_all_metrics(action, outfile):
    """Dump every metric name + value to a JSON file for later analysis.

    Returns the number of entries written.
    """
    out = []
    for n in sorted(action.metric_names()):
        try:
            m = action[n]
            rec = {"name": n}
            try:
                rec["value"] = m.value()
            except Exception as e:
                rec["error"] = str(e)
            try:
                rec["unit"] = m.unit()
            except Exception:
                pass
            out.append(rec)
        except Exception as e:
            out.append({"name": n, "error": str(e)})
    Path(outfile).write_text(json.dumps(out, indent=1, default=str))
    return len(out)


# --- PC → source line mapping ------------------------------------------------

def per_pc_values(action, metric_name):
    """For a source-level metric (with correlation_ids = PCs), return list of (pc, value)."""
    try:
        m = action[metric_name]
    except Exception:
        return []
    try:
        n = m.num_instances()
    except Exception:
        return []
    if n == 0 or not m.has_correlation_ids():
        return []
    cor = m.correlation_ids()
    out = []
    for i in range(n):
        try:
            pc = cor.as_uint64(i)
        except Exception:
            try:
                pc = int(cor.as_double(i))
            except Exception:
                pc = None
        try:
            v = metric_value_at(m, i)
        except Exception:
            v = 0
        out.append((pc, v))
    return out


def pc_to_source_line(action, pc):
    """Return (file, line) for a given PC, or ('?', 0) if unavailable.

    Requires -lineinfo at compile time.
    """
    try:
        si = action.source_info(pc)
        if si is None:
            return "?", 0
        return si.file_name(), si.line()
    except Exception:
        return "?", 0


# --- Curated metric sets -----------------------------------------------------
#
# These metric names are known to exist and return meaningful values on
# PPU with Asight Compute. For a fuller list and rationale
# see ../reference/08-ppu-metric-names.md. Other PPU versions
# and future acu releases may need alternate names — always
# verify with action.metric_names() if a metric returns None.

PPU_KEY_METRICS = [
    # Launch geometry
    "launch__grid_size",
    "launch__block_size",
    "launch__grid_dim_x",
    "launch__grid_dim_y",
    "launch__grid_dim_z",
    "launch__block_dim_x",
    "launch__waves_per_cu",
    "launch__registers_per_thread",
    "launch__shared_mem_per_block",
    "launch__thread_count",
    "launch__occupancy_limit_blocks",
    "launch__occupancy_limit_registers",
    "launch__occupancy_limit_shared_mem",
    "launch__occupancy_limit_warps",
    "device__attribute_cu_count",
    "device__attribute_max_warps_per_cu",
    # Timing
    "ppu__time_duration.sum",
    "cu__cycles_active.avg",
    # SOL
    "cu__throughput.avg.pct_of_peak_sustained_elapsed",
    "ppu__compute_memory_throughput.avg.pct_of_peak_sustained_elapsed",
    "ppu__compute_memory_access_throughput.avg.pct_of_peak_sustained_elapsed",
    "l1__throughput.avg.pct_of_peak_sustained_active",
    "l2__throughput.avg.pct_of_peak_sustained_elapsed",
    "llc__throughput.avg.pct_of_peak_sustained_elapsed",
    "ppu__dram_throughput.avg.pct_of_peak_sustained_elapsed",
    # Occupancy
    "cu__maximum_warps_per_active_cycle_pct",
    "cu__warps_active.avg.pct_of_peak_sustained_active",
    "cu__warps_active.avg.per_cycle_active",
    "ws__we_warps_active.avg.per_cycle_active",
    "pu__we_warps_eligible.avg.per_cycle_active",
    # IPC
    "cu__inst_executed.avg.per_cycle_active",
    "pu__issue_active.avg.per_cycle_active",
    "pu__issue_active.avg.pct_of_peak_sustained_active",
    # Compute pipes
    "cu__inst_executed_pipe_falu.avg.pct_of_peak_sustained_active",
    "cu__inst_executed_pipe_falu.avg.pct_of_peak_sustained_elapsed",
    "cu__inst_executed_pipe_lsu.avg.pct_of_peak_sustained_active",
    "cu__inst_executed_pipe_lsu.avg.pct_of_peak_sustained_elapsed",
    "cu__inst_executed_pipe_sfu.avg.pct_of_peak_sustained_active",
    "cu__inst_executed_pipe_sfu.avg.pct_of_peak_sustained_elapsed",
    # Tensor core
    "cu__we_pipe_tensor_cycles_active.avg.pct_of_peak_sustained_active",
    "cu__we_pipe_tensor_cycles_active.avg.pct_of_peak_sustained_elapsed",
    # DRAM
    "dram__bytes_read.sum",
    "dram__bytes_read.sum.pct_of_peak_sustained_elapsed",
    "dram__bytes_read.sum.per_second",
    "dram__bytes_write.sum",
    "dram__bytes_write.sum.pct_of_peak_sustained_elapsed",
    "dram__sectors_read.sum",
    "dram__sectors_write.sum",
    # Caches
    "kvd__requests_hit_rate.pct",
    "l2__requests_hit_rate.pct",
    "llc__requests_hit_rate.pct",
    # Memory instruction counts
    "ws__inst_executed_op_vmem_ld.sum",
    "ws__inst_executed_op_vmem_st.sum",
    "ws__inst_executed_op_vmem_ld_tsm.sum",
    "ws__inst_executed_op_tsm_ld.sum",
    "ws__inst_executed_op_tsm_st.sum",
    # Transactions / instructions (for coalescing analysis)
    "kvd__transactions_pipe_lsu_mem_global_op_ld.sum",
    "kvd__transactions_pipe_lsu_mem_global_op_st.sum",
    "kvd__requests_pipe_lsu_mem_global_op_ld.sum",
    "kvd__requests_pipe_lsu_mem_global_op_st.sum",
    # Stall reasons — aggregate ratios
    "pu__we_average_warps_issue_stalled_vmem_dependency_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_smem_dependency_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_tsm_ldst_dependency_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_compute_dependency_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_memory_dependency_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_memory_throttle_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_pipe_busy_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_sync_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_not_selected_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_sleeping_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_inst_fetch_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_salu_ctrl_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_wait_pc_per_issue_active.ratio",
    "pu__we_average_warps_issue_stalled_other_per_issue_active.ratio",
    # Stall reasons — per-PC 
    "pu__pcsamp_sample_count",
    "pu__pcsamp_warps_issue_stalled_memory_dependency",
    "pu__pcsamp_warps_issue_stalled_compute_dependency",
    "pu__pcsamp_warps_issue_stalled_memory_throttle",
    "pu__pcsamp_warps_issue_stalled_pipe_busy",
    "pu__pcsamp_warps_issue_stalled_sync",
    "pu__pcsamp_warps_issue_stalled_not_selected",
    "pu__pcsamp_warps_issue_stalled_sleeping",
    "pu__pcsamp_warps_issue_stalled_inst_fetch",
    "pu__pcsamp_warps_issue_stalled_salu_ctrl",
    "pu__pcsamp_warps_issue_stalled_simt_ctrl",
    "pu__pcsamp_warps_issue_stalled_fence_sys",
    "pu__pcsamp_warps_issue_stalled_wait_pc",
    "pu__pcsamp_warps_issue_stalled_others",
    "pu__pcsamp_warps_issue_stalled_memory_dependency_not_issued",
    "pu__pcsamp_warps_issue_stalled_compute_dependency_not_issued",
    "pu__pcsamp_warps_issue_stalled_memory_throttle_not_issued",
    "pu__pcsamp_warps_issue_stalled_pipe_busy_not_issued",
    "pu__pcsamp_warps_issue_stalled_sync_not_issued",
    "pu__pcsamp_warps_issue_stalled_not_selected_not_issued",
    "pu__pcsamp_warps_issue_stalled_sleeping_not_issued",
    "pu__pcsamp_warps_issue_stalled_inst_fetch_not_issued",
    "pu__pcsamp_warps_issue_stalled_salu_ctrl_not_issued",
    "pu__pcsamp_warps_issue_stalled_simt_ctrl_not_issued",
    "pu__pcsamp_warps_issue_stalled_fence_sys_not_issued",
    "pu__pcsamp_warps_issue_stalled_wait_pc_not_issued",
    "pu__pcsamp_warps_issue_stalled_others_not_issued",
]


# --- Convenience: acu rule results --------------------------------------------

def rule_results(action):
    """Return the acu rule-engine results as a list of dicts, or [] if unavailable."""
    try:
        return list(action.rule_results_as_dicts())
    except Exception:
        return []


def rule_speedups(action):
    """Return list of (est_speedup_pct, rule_name, message) sorted desc by est_speedup.
    Missing est_speedup becomes 0."""
    out = []
    for rr in rule_results(action):
        speedup = rr.get("speedup_estimation")
        est = speedup.get("speedup", 0.0) if speedup else 0.0
        try:
            est = float(est)
        except Exception:
            est = 0.0
        rule = rr.get("name", "?")
        rule_message = rr.get("rule_message", {})
        msg = rule_message.get("message", "?")
        out.append((est, rule, msg))
    out.sort(key=lambda x: -x[0])
    return out
