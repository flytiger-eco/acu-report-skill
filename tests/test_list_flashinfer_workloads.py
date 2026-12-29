"""Tests for helpers/list_flashinfer_workloads.py against a synthetic flashinfer-trace dataset."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "helpers"))

import list_flashinfer_workloads as fib  # noqa: E402

DEFINITION = {
    "name": "gemm",
    "axes": {
        "m": {"type": "var", "description": "rows"},
        "n": {"type": "var", "description": "cols"},
        "k": {"type": "const", "value": 4096},
    },
    "inputs": {"q": {"shape": ["m", "n"], "dtype": "float16"}, "scale": {"dtype": "float32"}},
}


def workload(uuid, axes, st_path):
    return {"workload": {
        "uuid": uuid,
        "axes": axes,
        "inputs": {
            "q": {"type": "safetensors", "path": st_path, "tensor_key": "q"},
            "scale": {"type": "scalar", "value": 0.5},
        },
    }}


class DatasetCase(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name) / "flashinfer-trace"
        (self.root / "definitions" / "gemm").mkdir(parents=True)
        (self.root / "workloads" / "gemm").mkdir(parents=True)
        (self.root / "blob" / "workloads" / "gemm").mkdir(parents=True)
        (self.root / "definitions" / "gemm" / "gemm.json").write_text(json.dumps(DEFINITION))
        blob = "blob/workloads/gemm/{}"
        rows = [
            workload("u1", {"m": 1, "n": 128}, blob.format("u1.safetensors")),
            workload("u2", {"m": 1, "n": 256}, blob.format("u2.safetensors")),
            workload("u3", {"m": 64, "n": 128}, blob.format("u3.safetensors")),
        ]
        (self.root / "blob" / "workloads" / "gemm" / "u1.safetensors").write_bytes(b"\x00")
        (self.root / "workloads" / "gemm" / "gemm.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in rows))

    def run_cli(self, *argv, env=None):
        out = io.StringIO()
        env = dict(os.environ, **(env or {}))
        env.pop("FIB_DATASET_PATH", None)
        with mock.patch.object(sys, "argv", ["list_flashinfer_workloads.py", *argv]), \
                mock.patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stdout(out):
            fib.main()
        return out.getvalue()

    def test_locate_dataset_from_env_and_flag(self):
        with mock.patch.dict(os.environ, {"FIB_DATASET_PATH": str(self.root)}):
            self.assertEqual(fib.locate_dataset(None), self.root)
        self.assertEqual(fib.locate_dataset(self.root), self.root)

    def test_locate_dataset_rejects_unrelated_directory(self):
        with self.assertRaises(SystemExit):
            fib.locate_dataset(Path(self.td.name))

    def test_summary_prints_axis_distribution(self):
        out = self.run_cli("--dataset", str(self.root), "--definition", "gemm")
        self.assertIn("Definition: gemm", out)
        self.assertIn("k (const) = 4096", out)
        self.assertIn(f"Distribution over {['m', 'n']} (3 workloads total):", out)
        # Columns are right-aligned to 15 characters; counts for (m=1,n=128) and (m=64,n=128).
        self.assertIn(f"{'1':>15} {'128':>15}  1", out)
        self.assertIn(f"{'64':>15} {'128':>15}  1", out)

    def test_show_definition(self):
        out = self.run_cli("--dataset", str(self.root), "--definition", "gemm", "--show-definition")
        self.assertIn("q: shape=['m', 'n'] dtype=float16", out)
        self.assertNotIn("Distribution", out)

    def test_filter_keeps_only_matching_axes(self):
        out = self.run_cli("--dataset", str(self.root), "--definition", "gemm",
                           "--filter", "m=1", "--list", "--no-paths")
        self.assertIn("u1", out)
        self.assertIn("u2", out)
        self.assertNotIn("u3", out)
        self.assertIn("(2 matching workloads)", out)

    def test_bad_filter_exits(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            fib.parse_filter(["m"])

    def test_list_prints_safetensors_paths(self):
        out = self.run_cli("--dataset", str(self.root), "--definition", "gemm",
                           "--filter", "uuid=missing", "--list")
        self.assertIn("(0 matching workloads)", out)
        out = self.run_cli("--dataset", str(self.root), "--definition", "gemm",
                           "--filter", "m=64", "--list")
        self.assertIn(str((self.root / "blob/workloads/gemm/u3.safetensors").resolve()), out)

    def test_unique_axes_picks_one_per_combination(self):
        out = self.run_cli("--dataset", str(self.root), "--definition", "gemm",
                           "--unique-axes", "n", "--no-paths")
        self.assertIn("One representative per unique ['n'] (2 combinations):", out)
        self.assertIn("n=128", out)
        self.assertIn("n=256", out)
        # u1 is the first workload with n=128, so u3 is dropped; u2 is the only n=256 one.
        self.assertEqual(out.count("u1"), 1)
        self.assertEqual(out.count("u2"), 1)
        self.assertEqual(out.count("u3"), 0)

    def test_uuid_reports_existing_and_missing_tensor_files(self):
        out = self.run_cli("--dataset", str(self.root), "--definition", "gemm", "--uuid", "u1")
        self.assertIn("file exists", out)
        self.assertIn("scale = 0.5", out)
        out = self.run_cli("--dataset", str(self.root), "--definition", "gemm", "--uuid", "u2")
        self.assertIn("file does NOT exist", out)

    def test_unknown_uuid_exits(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.run_cli("--dataset", str(self.root), "--definition", "gemm", "--uuid", "nope")


if __name__ == "__main__":
    unittest.main()
