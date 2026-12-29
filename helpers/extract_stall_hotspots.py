#!/usr/bin/env python3
"""Aggregate per-PC stall samples into per-source-line or per-SASS hotspots.

Requires:
    - .acurep collected with `acu --set full`

Uses action.sass() to fetch all SASS instructions with stall data, source
mapping, and register info in a single call. Groups by (file, line) when
line info is available, otherwise by SASS instruction text.

Produces in `<run-dir>/analysis/`:
    stall_hotspots_<tag>.txt — top entries ranked by total stall samples,
                               with per-stall-type breakdown, plus per-stall
                               top entries.

Usage:
    python3 extract_stall_hotspots.py --run-dir profile/myrun \\
            --report profile/myrun/reports/full_<tag>.acurep --tag <tag>

    # Select a specific kernel action (default: 0 = first kernel)
    python3 extract_stall_hotspots.py --run-dir profile/myrun \\
            --report profile/myrun/reports/full_<tag>.acurep --tag <tag> --action-idx 1
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acu_utils import load_action  # noqa: E402


# WarpStallReason field names (both .stall and .not_issued_stall have these)
STALL_FIELDS = [
    "amc",
    "compute_dependency",
    "fence_sys",
    "instruction_fetch",
    "memory_dependency",
    "memory_throttle",
    "not_selected",
    "others",
    "pipe_busy",
    "salu_control",
    "simt_control",
    "sleeping",
    "sreg_read",
    "sync",
    "wait_pc",
]

# All stall names (issued + not_issued) for iteration
STALL_NAMES = []
for _f in STALL_FIELDS:
    STALL_NAMES.append(_f)
    STALL_NAMES.append(f"{_f}_not_issued")

# Map WarpStallReason field names to display names
_SHORT_NAME = {
    "instruction_fetch": "inst_fetch",
    "salu_control": "salu_ctrl",
    "simt_control": "simt_ctrl",
}


def short_stall_name(name):
    suffix = ""
    base = name
    if name.endswith("_not_issued"):
        suffix = "_not_issued"
        base = name[:-len("_not_issued")]
    base = _SHORT_NAME.get(base, base)
    return base + suffix


def has_lineinfo(sass_map):
    """Check if any instruction in the sass_map has valid source line info."""
    for inst in sass_map.values():
        if inst.source_file_name and inst.source_file_name != "<invalid>" and inst.source_file_line_number:
            return True
    return False


def collect_from_sass(action):
    """Use action.sass() to collect per-PC stall data in one call.

    Returns dict[(file, line_or_sass)] -> dict[stall_name -> count].
    Keys are (source_file_name, line_number) when line info is available
    across the report, or ("<sass>", sass_code) when the report has no lineinfo.
    This prevents mixed source-line and SASS entries in the same report.
    """
    sass_map = action.sass()
    use_source = has_lineinfo(sass_map)
    per_key = defaultdict(lambda: defaultdict(int))
    for pc, inst in sass_map.items():
        if use_source:
            src_file = inst.source_file_name
            src_line = inst.source_file_line_number
            key = (src_file, src_line if src_line else "?")
        else:
            key = ("<sass>", inst.sass_code if inst.sass_code else f"0x{pc:x}")
        for field in STALL_FIELDS:
            issued = getattr(inst.stall, field, 0)
            not_issued = getattr(inst.not_issued_stall, field, 0)
            if issued:
                per_key[key][field] += issued
            if not_issued:
                per_key[key][f"{field}_not_issued"] += not_issued
    return per_key


def write_report(per_key, out_path, tag, top_n=30):
    totals = []
    for (f_, ln), stalls in per_key.items():
        total = sum(stalls.values())
        totals.append((total, f_, ln, dict(stalls)))
    totals.sort(key=lambda x: -x[0])

    def format_key(fn, ln):
        if fn == "<sass>":
            return ln
        return f"{Path(str(fn)).name if fn and fn != '?' else '?'}:{ln}"

    with open(out_path, "w") as f:
        f.write(f"===== Stall hotspots for {tag} =====\n")
        f.write(f"Total distinct entries: {len(totals)}\n\n")
        f.write(f"{'Rank':>4} {'Total':>10} {'Location':<50}  Breakdown (stall: count)\n")
        f.write("-" * 150 + "\n")
        for i, (total, fn, ln, stalls) in enumerate(totals[:top_n]):
            breakdown = ", ".join(
                f"{short_stall_name(k)}: {v}"
                for k, v in sorted(stalls.items(), key=lambda x: -x[1]) if v
            )
            f.write(f"{i:>4} {total:>10} {format_key(fn, ln):<50}  {breakdown}\n")

        f.write("\n\n===== Per-stall-type top lines =====\n")
        for sn in STALL_NAMES:
            items = [((fn, ln), s.get(sn, 0)) for (fn, ln), s in per_key.items()]
            items = [it for it in items if it[1] > 0]
            items.sort(key=lambda x: -x[1])
            if not items:
                continue
            f.write(f"\n--- {short_stall_name(sn)} ---\n")
            for (fn, ln), v in items[:10]:
                f.write(f"  {v:>8}  {format_key(fn, ln)}\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--report", type=Path, action="append", required=True,
                    help="Path(s) to .acurep file(s). Pass multiple with repeated flag.")
    ap.add_argument("--tag", type=str, action="append", required=True)
    ap.add_argument("--top", type=int, default=30)
    ap.add_argument("--action-idx", type=int, default=0,
                    help="Kernel action index to analyze (default: 0). Use rng.num_actions() to check count.")
    args = ap.parse_args()

    if len(args.report) != len(args.tag):
        ap.error("--report and --tag counts must match")

    analysis_dir = args.run_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)

    for rep, tag in zip(args.report, args.tag):
        if not rep.exists():
            print(f"[skip] {rep} not found", file=sys.stderr)
            continue
        rep, action = load_action(rep, action_idx=args.action_idx)
        per_key = collect_from_sass(action)
        out = analysis_dir / f"stall_hotspots_{tag}.txt"
        write_report(per_key, out, tag, top_n=args.top)
        print(f"[{tag}] -> {out} ({len(per_key)} distinct entries)")


if __name__ == "__main__":
    main()
