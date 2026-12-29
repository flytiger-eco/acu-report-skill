"""A minimal stand-in for the real `acu_report` package, used by the CPU-only tests.

The real package ships with the SAIL SDK / official release site and needs a PPU
to produce reports, so the tests install this module as `sys.modules["acu_report"]`
before importing `acu_utils`. It mimics only the API surface the helpers use:
`load_report`, `range_by_idx`, `action_by_idx`, metrics, SASS and rule results.
"""
import sys
from types import SimpleNamespace


class Metric:
    ValueKind_UINT64 = 0
    ValueKind_DOUBLE = 1
    ValueKind_FLOAT = 2
    ValueKind_STRING = 3

    def __init__(self, values, unit="", kind=ValueKind_UINT64):
        if not values:
            raise ValueError("a metric needs at least one value")
        self._values = values
        self._unit = unit
        self._kind = kind

    def value(self):
        return self._values[0]

    def num_instances(self):
        return len(self._values)

    def kind(self):
        return self._kind

    def unit(self):
        return self._unit

    def has_correlation_ids(self):
        return False

    def correlation_ids(self):
        return Metric(list(range(len(self._values))))

    def as_uint64(self, i):
        return int(self._values[i])

    def as_double(self, i):
        return float(self._values[i])

    def as_string(self, i):
        return str(self._values[i])


class BrokenMetric(Metric):
    """Simulates a metric that exists but raises when read."""

    def value(self):
        raise RuntimeError("metric not available on this PPU")


def make_inst(pc, sass_code, stall=None, not_issued=None, file_name=None, line=None):
    stall_fields = {f: (stall or {}).get(f, 0) for f in STALL_FIELDS}
    not_issued_fields = {f: (not_issued or {}).get(f, 0) for f in STALL_FIELDS}
    return SimpleNamespace(
        pc=pc,
        sass_code=sass_code,
        source_file_name=file_name,
        source_file_line_number=line,
        stall=SimpleNamespace(**stall_fields),
        not_issued_stall=SimpleNamespace(**not_issued_fields),
    )


# Same field names as extract_stall_hotspots.STALL_FIELDS.
STALL_FIELDS = [
    "amc", "compute_dependency", "fence_sys", "instruction_fetch",
    "memory_dependency", "memory_throttle", "not_selected", "others",
    "pipe_busy", "salu_control", "simt_control", "sleeping", "sreg_read",
    "sync", "wait_pc",
]


class Action:
    def __init__(self, name, metrics, sass=None, rules=None):
        self._name = name
        self._metrics = metrics
        self._sass = sass or {}
        self._rules = rules or []

    def name(self):
        return self._name

    def metric_names(self):
        return sorted(self._metrics)

    def __getitem__(self, metric_name):
        try:
            return self._metrics[metric_name]
        except KeyError:
            raise KeyError(f"no such metric: {metric_name}")

    def sass(self):
        return self._sass

    def rule_results_as_dicts(self):
        return iter(self._rules)

    def source_info(self, pc):
        return None


class Range:
    def __init__(self, actions):
        self._actions = actions

    def action_by_idx(self, idx):
        return self._actions[idx]


class Report:
    def __init__(self, actions):
        self._actions = actions

    def range_by_idx(self, idx):
        return Range(self._actions)


_ACTIONS = []


def set_actions(actions):
    """Make `load_report` hand out these actions; the path argument is ignored."""
    global _ACTIONS
    _ACTIONS = list(actions)


def load_report(path):
    return Report(_ACTIONS)


def version():
    return "0.0.0-fake"


def default_action():
    """An action shaped like a real `acu --set full` report of a tiny kernel."""
    metrics = {
        # Scalar launch / SOL metrics, a few of which are in PPU_KEY_METRICS.
        "launch__grid_size": Metric([128]),
        "launch__block_size": Metric([256]),
        "launch__registers_per_thread": Metric([64]),
        "cu__cycles_active.avg": Metric([1024.5], unit="cycle", kind=Metric.ValueKind_DOUBLE),
        "cu__throughput.avg.pct_of_peak_sustained_elapsed":
            Metric([37.5], unit="%", kind=Metric.ValueKind_DOUBLE),
        "dram__bytes_read.sum": Metric([1 << 20]),
        "device__attribute_device_name": Metric(["fake-ppu"], kind=Metric.ValueKind_STRING),
        "broken__metric": BrokenMetric([1]),
        # PM sampling series: zero padding on both ends + a bump in the middle.
        "pmsampling:ws__warps_issue_stalled_memory_dependency.avg":
            Metric([0, 0, 1.0, 4.0, 2.0, 0], kind=Metric.ValueKind_DOUBLE),
        "pmsampling:empty_series.avg": Metric([0, 0, 0], kind=Metric.ValueKind_DOUBLE),
    }
    sass = {
        0x1000: make_inst(0x1000, "LDG.E R0, [R2]", file_name="a.cu", line=10,
                          stall={"memory_dependency": 7, "wait_pc": 1},
                          not_issued={"memory_dependency": 3}),
        0x1040: make_inst(0x1040, "FFMA R4, R0, R2, R4", file_name="a.cu", line=12,
                          stall={"compute_dependency": 2}),
        0x1080: make_inst(0x1080, "BAR.SYNC", file_name="a.cu", line=12,
                          not_issued={"sync": 5}),
    }
    rules = [
        {"name": "LowOccupancy", "severity": "warning", "rule_message": {"message": "too few warps"},
         "speedup_estimation": {"speedup": 12.5}},
        {"name": "NoLineInfo", "severity": "info", "rule_message": {"message": "compile with -lineinfo"},
         "speedup_estimation": None},
        {"name": "BadSpeedup", "severity": "info", "rule_message": {"message": "x"},
         "speedup_estimation": {"speedup": "n/a"}},
    ]
    return Action("device_kernel<float, 64, 64>", metrics, sass=sass, rules=rules)


def install():
    """Register this module as `acu_report` so `acu_utils` imports the fake."""
    sys.modules["acu_report"] = sys.modules[__name__]
