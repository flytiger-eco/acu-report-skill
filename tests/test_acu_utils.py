"""Tests for the fault-tolerant accessors in helpers/acu_utils.py (fake acu_report)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import fake_acu_report

fake_acu_report.install()
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "helpers"))

import acu_utils  # noqa: E402


def action():
    return fake_acu_report.default_action()


class SafeAccessors(unittest.TestCase):
    def test_safe_returns_value_for_existing_metric(self):
        self.assertEqual(acu_utils.safe(action(), "launch__grid_size"), 128)

    def test_safe_returns_default_for_missing_or_broken_metric(self):
        a = action()
        self.assertIsNone(acu_utils.safe(a, "does_not_exist"))
        self.assertEqual(acu_utils.safe(a, "does_not_exist", default=-1), -1)
        self.assertIsNone(acu_utils.safe(a, "broken__metric"))

    def test_safe_many_fetches_each_name(self):
        got = acu_utils.safe_many(action(), ["launch__grid_size", "nope"])
        self.assertEqual(got, {"launch__grid_size": 128, "nope": None})

    def test_metric_or_none_picks_first_available_candidate(self):
        a = action()
        self.assertEqual(acu_utils.metric_or_none(a, "gpu__old_name", "launch__grid_size"), 128)
        self.assertIsNone(acu_utils.metric_or_none(a, "gpu__old_name", "another__old_name"))

    def test_per_instance_values_reads_every_kind(self):
        a = action()
        self.assertEqual(
            acu_utils.per_instance_values(a, "pmsampling:ws__warps_issue_stalled_memory_dependency.avg"),
            [0.0, 0.0, 1.0, 4.0, 2.0, 0.0],
        )
        self.assertEqual(acu_utils.per_instance_values(a, "launch__grid_size"), [128])
        self.assertEqual(acu_utils.per_instance_values(a, "device__attribute_device_name"), ["fake-ppu"])
        self.assertIsNone(acu_utils.per_instance_values(a, "does_not_exist"))

    def test_per_pc_values_empty_without_correlation_ids(self):
        self.assertEqual(acu_utils.per_pc_values(action(), "launch__grid_size"), [])

    def test_pc_to_source_line_falls_back_to_unknown(self):
        self.assertEqual(acu_utils.pc_to_source_line(action(), 0x1000), ("?", 0))


class DumpAllMetrics(unittest.TestCase):
    def test_dump_writes_every_metric_and_records_errors(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "metrics_all.json"
            n = acu_utils.dump_all_metrics(action(), out)
            records = json.loads(out.read_text())
        self.assertEqual(n, len(action().metric_names()))
        by_name = {r["name"]: r for r in records}
        self.assertEqual(by_name["launch__grid_size"]["value"], 128)
        self.assertIn("error", by_name["broken__metric"])
        self.assertEqual(by_name["cu__throughput.avg.pct_of_peak_sustained_elapsed"]["unit"], "%")


class RuleResults(unittest.TestCase):
    def test_rule_speedups_sorted_desc_with_zero_fallback(self):
        got = acu_utils.rule_speedups(action())
        self.assertEqual([r[1] for r in got], ["LowOccupancy", "NoLineInfo", "BadSpeedup"])
        self.assertEqual([r[0] for r in got], [12.5, 0.0, 0.0])
        self.assertEqual(got[0][2], "too few warps")

    def test_rule_results_empty_when_api_missing(self):
        a = action()
        a.rule_results_as_dicts = lambda: (_ for _ in ()).throw(AttributeError("no rule engine"))
        self.assertEqual(acu_utils.rule_results(a), [])
        self.assertEqual(acu_utils.rule_speedups(a), [])


class LoadReport(unittest.TestCase):
    def test_load_report_returns_report_and_action(self):
        fake_acu_report.set_actions([fake_acu_report.default_action()])
        with tempfile.TemporaryDirectory() as td:
            rep = Path(td) / "x.acurep"
            rep.write_bytes(b"")
            report, act = acu_utils.load_report(rep)
        self.assertEqual(act.name(), "device_kernel<float, 64, 64>")


if __name__ == "__main__":
    unittest.main()
