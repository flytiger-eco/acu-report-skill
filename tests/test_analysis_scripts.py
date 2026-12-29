"""End-to-end runs of the analysis CLIs against a fake .acurep (no PPU needed).

Each script is imported as a module and driven through its `main()` with a
patched argv; the report handed out by `load_action` comes from fake_acu_report.
"""
import contextlib
import importlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fake_acu_report

fake_acu_report.install()
HELPERS = Path(__file__).resolve().parents[1] / "helpers"
sys.path.insert(0, str(HELPERS))


def run_main(module, argv):
    out = io.StringIO()
    with mock.patch.object(sys, "argv", [module.__name__] + argv), contextlib.redirect_stdout(out):
        module.main()
    return out.getvalue()


class AnalysisScriptCase(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.run_dir = Path(self.td.name) / "profile" / "run"
        self.analysis = self.run_dir / "analysis"
        self.report = self.run_dir / "reports" / "full_base.acurep"
        self.report.parent.mkdir(parents=True)
        self.report.write_bytes(b"")
        fake_acu_report.set_actions([fake_acu_report.default_action()])


class AnalyzeReports(AnalysisScriptCase):
    def setUp(self):
        super().setUp()
        self.mod = importlib.import_module("analyze_reports")

    def test_single_report_writes_archive_and_key_metrics(self):
        run_main(self.mod, ["--run-dir", str(self.run_dir), "--report", str(self.report), "--tag", "base"])
        all_json = json.loads((self.analysis / "metrics_all_base.json").read_text())
        self.assertEqual(len(all_json), len(fake_acu_report.default_action().metric_names()))
        key = json.loads((self.analysis / "metrics_key_base.json").read_text())
        self.assertEqual(key["launch__grid_size"], 128)
        self.assertEqual(key["__kernel_name__"], "device_kernel<float, 64, 64>")
        # Metrics absent from the report are None, not an error.
        self.assertIsNone(key["pu__pcsamp_sample_count"])
        text = (self.analysis / "metrics_key_base.txt").read_text()
        self.assertIn("launch__grid_size", text)
        self.assertNotIn("__kernel_name__", text)

    def test_two_reports_are_compared_side_by_side(self):
        run_main(self.mod, ["--run-dir", str(self.run_dir),
                           "--report", str(self.report), "--tag", "base",
                           "--report", str(self.report), "--tag", "tuned"])
        text = (self.analysis / "compare_base_vs_tuned.txt").read_text()
        header = text.splitlines()[0]
        self.assertIn("base", header)
        self.assertIn("tuned", header)
        self.assertIn("128", text)

    def test_missing_report_is_skipped(self):
        missing = self.run_dir / "reports" / "gone.acurep"
        run_main(self.mod, ["--run-dir", str(self.run_dir), "--report", str(missing), "--tag", "x"])
        self.assertTrue(self.analysis.is_dir())
        self.assertEqual(list(self.analysis.iterdir()), [])


class ExtractStallHotspots(AnalysisScriptCase):
    def setUp(self):
        super().setUp()
        self.mod = importlib.import_module("extract_stall_hotspots")

    def test_hotspots_are_grouped_per_source_line(self):
        run_main(self.mod, ["--run-dir", str(self.run_dir), "--report", str(self.report), "--tag", "base"])
        text = (self.analysis / "stall_hotspots_base.txt").read_text()
        self.assertIn("Total distinct entries: 2", text)
        # a.cu:10 has the most stall samples (7 + 1 + 3); a.cu:12 collects FFMA
        # compute_dependency (issued 2) and BAR.SYNC sync (not issued 5).
        line10 = next(l for l in text.splitlines() if l.startswith("   0 ") and "a.cu:10" in l)
        self.assertIn("memory_dependency: 7", line10)
        self.assertIn("memory_dependency_not_issued: 3", line10)
        line12 = next(l for l in text.splitlines() if l.startswith("   1 ") and "a.cu:12" in l)
        self.assertIn("compute_dependency: 2", line12)
        self.assertIn("sync_not_issued: 5", line12)
        # Per-stall-type sections use the short display name.
        self.assertIn("--- sync_not_issued ---", text)

    def test_short_stall_name(self):
        s = self.mod.short_stall_name
        self.assertEqual(s("instruction_fetch"), "inst_fetch")
        self.assertEqual(s("instruction_fetch_not_issued"), "inst_fetch_not_issued")
        self.assertEqual(s("memory_dependency_not_issued"), "memory_dependency_not_issued")

    def test_without_lineinfo_hotspots_fall_back_to_sass(self):
        act = fake_acu_report.default_action()
        for inst in act.sass().values():
            inst.source_file_name = "<invalid>"
            inst.source_file_line_number = 0
        fake_acu_report.set_actions([act])
        per_key = self.mod.collect_from_sass(act)
        self.assertIn(("<sass>", "LDG.E R0, [R2]"), per_key)


class PlotTimeline(AnalysisScriptCase):
    def setUp(self):
        super().setUp()
        self.mod = importlib.import_module("plot_timeline")

    def test_ascii_plot_trims_zero_padding_and_scales_rows(self):
        lines = self.mod.ascii_plot([0, 0, 1.0, 4.0, 2.0, 0], "m", max_rows=4, max_cols=8)
        self.assertEqual(lines[0], "\nm")
        self.assertIn("n=3 active samples, leading_zero=2, trailing_zero=1, max=4", lines[1])
        # 2 header lines + 4 rows above the axis + axis + time label.
        self.assertEqual(len(lines), 8)
        top_row = lines[2]
        self.assertIn("#", top_row)
        # The column holding the peak (4.0) is filled on every row including the top one.
        peak_col = max(range(3), key=lambda c: [1.0, 4.0, 2.0][c])
        # Row format is "  <threshold> | <buckets>"; the buckets start right after "| ".
        buckets = top_row.split("|")[1][1:]
        self.assertEqual(buckets[peak_col], "#")

    def test_ascii_plot_handles_empty_and_all_zero(self):
        self.assertEqual(self.mod.ascii_plot([], "m"), ["m: no data"])
        self.assertEqual(self.mod.ascii_plot([0, 0], "m"), ["m: all zero"])

    def test_plot_writes_timeline_file(self):
        metric = "pmsampling:ws__warps_issue_stalled_memory_dependency.avg"
        run_main(self.mod, ["--run-dir", str(self.run_dir), "--report", str(self.report),
                           "--tag", "base", "--metric", metric])
        text = (self.analysis / "pm_timeline_plots.txt").read_text()
        self.assertIn("base: full_base.acurep", text)
        self.assertIn(metric, text)
        self.assertIn("active samples", text)

    def test_metric_without_instances_is_reported(self):
        run_main(self.mod, ["--run-dir", str(self.run_dir), "--report", str(self.report),
                           "--tag", "base", "--metric", "no_such_metric"])
        self.assertIn("no_such_metric: no instances",
                      (self.analysis / "pm_timeline_plots.txt").read_text())


if __name__ == "__main__":
    unittest.main()
