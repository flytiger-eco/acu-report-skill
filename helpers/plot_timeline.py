#!/usr/bin/env python3
"""ASCII-plot PM sampling timeseries from .acurep files.

PM sampling metrics (those prefixed `pmsampling:`) have per-instance values
that form a time-ordered series across the kernel's execution. Plotting the
series reveals tail effects, pipeline bubbles, and sawtooth patterns that
are invisible in aggregate metrics.

Produces `<run-dir>/analysis/pm_timeline_plots.txt` with ASCII plots for each
requested metric.

Usage:
    python3 plot_timeline.py --run-dir profile/myrun \\
            --report profile/myrun/reports/full_<tag>.acurep --tag <tag>

    # Select a specific kernel action (default: 0 = first kernel)
    python3 plot_timeline.py --run-dir profile/myrun \\
            --report profile/myrun/reports/full_<tag>.acurep --tag <tag> --action-idx 1
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acu_utils import load_action, per_instance_values  # noqa: E402


# Default metric list — stall-reason timelines are the most reliable.
# SM / DRAM throughput `pmsampling:` variants may return empty instance arrays
# depending on acu version / driver / PPU; we include them here and let the
# plotter show "no data" for any that don't populate on a given report.
DEFAULT_METRICS = [
    "pmsampling:ws__warps_issue_stalled_memory_dependency.avg",
    "pmsampling:ws__warps_issue_stalled_compute_dependency.avg",
    "pmsampling:ws__warps_issue_stalled_tsm_pipe_busy.avg",
    "pmsampling:ws__warps_issue_stalled_falu_pipe_busy.avg",
    "pmsampling:ws__warps_issue_stalled_tensor_pipe_busy.avg",
    "pmsampling:ws__warps_issue_stalled_pipe_busy.avg",
    "pmsampling:ws__warps_issue_stalled_sync.avg",
    # These may or may not populate depending on acu version / driver / PPU — the plotter prints "no data" when empty.
    "pmsampling:cu__inst_executed.avg.pct_of_peak_sustained_elapsed",
    "pmsampling:cu__cycles_active.avg",
    "pmsampling:dram__bytes_read.sum.pct_of_peak_sustained_elapsed",
    "pmsampling:dram__bytes_write.sum.pct_of_peak_sustained_elapsed",
    "pmsampling:cu__we_pipe_ialu_cycles_active.avg.pct_of_peak_sustained_elapsed",
    "pmsampling:cu__inst_executed_pipe_falu_fp32.avg.pct_of_peak_sustained_elapsed",
    "pmsampling:cu__inst_executed_pipe_tensor_fp8.avg.pct_of_peak_sustained_active",
    "pmsampling:cu__inst_executed_pipe_tensor_fp16.avg.pct_of_peak_sustained_active",
    "pmsampling:cu__inst_executed_pipe_tensor_bf16.avg.pct_of_peak_sustained_active",
    "pmsampling:cu__inst_executed_pipe_tensor_fp32.avg.pct_of_peak_sustained_active",
    "pmsampling:cu__inst_executed_pipe_tensor_tf32.avg.pct_of_peak_sustained_active",
]


def ascii_plot(vals, label, max_rows=20, max_cols=80):
    """Return list of ASCII strings rendering the timeseries."""
    if not vals:
        return [f"{label}: no data"]

    # Filter None → 0
    vals = [v if v is not None else 0.0 for v in vals]

    # Trim leading/trailing zeros
    lead = 0
    for v in vals:
        if v > 0: break
        lead += 1
    trail = 0
    for v in reversed(vals):
        if v > 0: break
        trail += 1
    active = vals[lead:len(vals) - trail] if trail else vals[lead:]
    n = len(active)
    if n == 0:
        return [f"{label}: all zero"]

    # Bucket into max_cols columns
    ncols = min(max_cols, n)
    buckets = []
    for c in range(ncols):
        s = c * n // ncols
        e = (c + 1) * n // ncols
        chunk = active[s:e]
        buckets.append(sum(chunk) / len(chunk))
    mx = max(buckets) if buckets else 1.0
    if mx == 0:
        mx = 1.0

    lines = [f"\n{label}",
             f"  (n={n} active samples, leading_zero={lead}, trailing_zero={trail}, max={mx:.3g})"]
    for r in range(max_rows, 0, -1):
        threshold = mx * r / max_rows
        row = "".join("#" if b >= threshold else " " for b in buckets)
        lines.append(f"  {threshold:8.2g} | {row}")
    lines.append("  " + " " * 10 + "-" * len(buckets))
    lines.append("  " + " " * 10 + " (time →)")
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--report", type=Path, action="append", required=True)
    ap.add_argument("--tag", type=str, action="append", required=True)
    ap.add_argument("--metric", type=str, action="append", default=None,
                    help="Override default metric list.")
    ap.add_argument("--rows", type=int, default=20)
    ap.add_argument("--cols", type=int, default=80)
    ap.add_argument("--action-idx", type=int, default=0,
                    help="Kernel action index to analyze (default: 0). Use rng.num_actions() to check count.")
    args = ap.parse_args()

    if args.cols <= 0:
        ap.error("--cols must be greater than 0")

    if len(args.report) != len(args.tag):
        ap.error("--report and --tag counts must match")

    metrics = args.metric or DEFAULT_METRICS
    analysis_dir = args.run_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)

    out_lines = []
    for rep, tag in zip(args.report, args.tag):
        if not rep.exists():
            print(f"[skip] {rep} not found", file=sys.stderr)
            continue
        report, action = load_action(rep, action_idx=args.action_idx)
        out_lines.append(f"\n{'=' * 60}\n{tag}: {rep.name}\n{'=' * 60}")
        for m in metrics:
            vals = per_instance_values(action, m)
            if vals is None:
                out_lines.append(f"\n{m}: no instances")
                continue
            out_lines.extend(ascii_plot(vals, m, args.rows, args.cols))

    out_path = analysis_dir / "pm_timeline_plots.txt"
    out_path.write_text("\n".join(out_lines))
    print(f"-> {out_path}")


if __name__ == "__main__":
    main()
