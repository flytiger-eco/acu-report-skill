# Common Issues & Gotchas

Collected solutions for the recurring frustrations of profiling CUDA kernels with acu.

---

## `-k "regex:..."` matches nothing

1. **Use the demangled name.** Templates produce something like `void my_kernel<(int)8, (int)256>(...)`. Check:
   ```bash
   hgobjdump --list-elf --demangle ./my_harness
   ```
   Match against the visible string.
2. **Escape regex metacharacters.** `<` and `>` don't need escaping in most regex flavors, but be careful with parentheses.
3. **The kernel might not have been launched.** Run the harness without acu and confirm the kernel actually runs.

---

## Source view is empty / `action.source_info(pc)` returns None

The binary was compiled without `-lineinfo`. Add it to the nvcc invocation:
```bash
nvcc -O2 -std=c++17 -lineinfo -gencode=... kernel.cu -o harness
```

For JIT / framework-integrated builds:

- **TVM-FFI**: hard to inject `-lineinfo`. Easiest fix: build a standalone harness (see `02-harness-guide.md`).
- **PyTorch `torch.utils.cpp_extension.load`**: pass `extra_cuda_cflags=["-lineinfo"]`. But also switch out of `-O3 -G` to avoid heavy debug instrumentation.
- **CUTLASS**: pass `-lineinfo` via `CMAKE_CUDA_FLAGS`.
- **Triton**: harder — Triton's JIT codegen ignores user nvcc flags. To do source-level on Triton, dump the generated PTX, rebuild as a standalone, and profile.

---

## PM sampling returns nothing

1. **You didn't request it.** Add `--section PmSampling --section PmSampling_WarpStates` to the acu invocation.
2. **vGPU / MIG environment.** PM sampling isn't supported under virtualization. Use metric-based (non-timeline) analysis only.
3. **Kernel too short.** Kernels under ~20 µs produce few PM samples; what comes back is dominated by warmup noise.
4. **Specific PM metric just isn't available on your PPU / driver / acu combination.** Some `pmsampling:cu__throughput.*` or `pmsampling:dram__throughput.*` variants may return empty instance arrays even when other `pmsampling:ws__warps_issue_stalled_*` series work fine on the same report. Always check `m.num_instances() > 0`; if the CU/DRAM timeline is empty, the stall-reason timelines are a reliable proxy.

---

## acu takes forever to finish

1. **`--set full` needs 45+ replay passes.** That's normal — each pass reruns the kernel for a different metric group. If your kernel takes 3 ms, full profile takes ~15 s; 3 ms → 300 ms kernels are miserable. Mitigation: profile a smaller representative workload if possible.
2. **Kernel launches aren't isolated.** If your binary does other expensive work (data loading, CUDA context init) before every kernel launch, that runs on every replay too. Move it outside the profile window (acu only profiles kernel launches matching `-k`).
3. **Don't use `-G` (debug).** It regresses performance ~100× and is useless for perf profiling.

---

## Kernel crashes / produces NaN only under acu

1. **Profiler clock jitter.** Between replays, acu resets GPU state. Kernels that depend on specific uninitialized values (bad practice) can behave differently. Fix: initialize all inputs.
2. **Out-of-order pre-replay memory**: acu saves/restores GPU memory between replays but that can expose latent bugs like reading uninitialized global memory.

---

## Metric returns `None`

1. **Wrong metric name.** See `08-ppu-metric-names.md`. Many stock docs use names that don't exist on PPU.
2. **Metric not in the collected sections.** Add the relevant `--section` or `--set`.
3. **Value is legitimately missing.** Some metrics (like tensor pipe counters) return 0 rather than None when the feature wasn't used; but others return None for hardware not present.

Always wrap metric reads in a helper that returns a default:
```python
def safe(action, name, default=None):
    try:
        return action[name].value()
    except Exception:
        return default
```

---

## `acu_report` import fails

First response — run the installer script. It detects the OS, picks the matching wheel from the latest release on the official release site, downloads and installs it, and verifies the result:

```bash
python3 helpers/install_acu_report.py     # Windows: python helpers\install_acu_report.py
# exit 0 → done — retry the import in a fresh python3 process
# exit 1 → no matching wheel or pip failure → check the error output
# exit 3 → release site unreachable → use the SDK fallback below
# exit 4 → installed but shadowed by PYTHONPATH → apply the fix it prints
```

The wheels are `py3`-tagged (any Python 3 works — no cpXY matching needed); the script automatically picks the wheel matching the current OS platform from the latest release.

If no wheel matches the current platform (e.g. a new OS/arch not yet published), fall back to the SDK copies:

```bash
# Locate acu_report module (PPU_SDK or ASIGHT_HOME)
find $PPU_SDK -name "acu_report" -type d 2>/dev/null
find $ASIGHT_HOME -name "acu_report" -type d 2>/dev/null
# e.g. /usr/local/ppu_sdk/asight/extras/python/acu_report/
#   or /opt/asight/extras/python/acu_report/

# Option A: PPU_SDK environment
export PYTHONPATH=$PYTHONPATH:$PPU_SDK/asight/extras/python/
# Option B: Standalone Asight install (when PPU_SDK is not available)
export PYTHONPATH=$PYTHONPATH:$ASIGHT_HOME/extras/python/

python3 -c "import acu_report; print('OK')"
```

If there's still an `ImportError`, check that the module is compatible with your Python version. The compiled `.so` extensions inside the `acu_report/` package are built for one specific Python version.

---

## Data retrieval fails mid-analysis → check for an `acu_report` update

When a documented API is missing (`AttributeError`, e.g. `action.sass()`) or metric queries return `None` unexpectedly, the loaded `acu_report` may be outdated. Run the installer script — it compares `acu_report.version()` against the latest wheel published for this OS and updates only when newer (a missing `version()` is treated as outdated):

```bash
python3 helpers/install_acu_report.py     # Windows: python helpers\install_acu_report.py
# exit 0 → already latest, or updated successfully
# exit 1 → no matching wheel or pip failure → check the error output
# exit 3 → release site unreachable → use the SDK fallback above
# exit 4 → PYTHONPATH shadowing → apply the fix it prints
```

**Make the update take effect:**

1. Re-run analysis scripts in a **fresh** `python3` process — a process that already imported the old module cannot pick up the new one.
2. **PYTHONPATH shadows site-packages** — if PYTHONPATH contains an SDK `extras/python/` entry, the stale SDK copy still wins after `pip install`. The script detects this (exit 4) and prints the exact fix:
   ```bash
   export PYTHONPATH=$(echo "$PYTHONPATH" | tr ':' '\n' | grep -v 'extras/python' | paste -sd: -)
   ```
3. Verify the new copy is the one loaded:
   ```bash
   python3 -c "import acu_report; print(acu_report.version(), acu_report.__file__)"
   # version == the wheel just installed; path contains site-packages, NOT extras/python
   ```

If data is still unavailable after updating to the latest wheel, the report was captured by an older acu that never emitted it. Don't chase it further — continue the analysis with the other rules in this skill, simply without the unavailable data.

---

## TVM-FFI specific
### "I can't profile my kernel, it's built by `tvm_ffi.cpp.build`"

- Locate the cached `.so` and `kernel.cu`:
  ```text
  ~/.cache/flashinfer_bench/cache/tvm_ffi/<solution_hash>/
  ```
- You'll see `build.ninja` with the nvcc invocation — note it does *not* include `-lineinfo`.
- **Workaround:** build a standalone harness from the cached `kernel.cu` (see `02-harness-guide.md`).
- **Alternative:** inject `-lineinfo` into `build.ninja` and recompile manually. But this breaks on the next TVM rebuild.

### "The Python benchmarking script runs but acu sees no matching kernel"

`-k "regex:..."` must match the demangled name. TVM-FFI wraps kernels in `__global__ void kernel(...)` with a fixed name — check with `hgobjdump --list-elf --demangle <path to .so>`.

---

## PyTorch specific

### Profiling a PyTorch model's kernel

1. Identify the kernel. Use `torch.profiler` to name it, or look for the generated kernel from `torch.compile`.
2. The kernel is often auto-generated (Triton, CUTLASS, cuDNN). For Triton kernels specifically, Triton recompiles between runs and the kernel name changes. Profile a single script invocation.
3. For `torch.compile`-generated Triton, inspect `TORCH_LOGS=+dynamo` or `TORCH_COMPILE_DEBUG=1` to see the emitted code.

### Profiling CUDA Graph-captured kernels

acu handles CUDA Graph launches fine — each captured kernel shows up as a separate "kernel launch". Use `-k` regex + `-c N` to target.

---

## Reproducibility

### Results jitter between runs

1. **Lock GPU clocks:**
   ```bash
   sudo ppu-smi -lgc <boost_clock_mhz>    # check with ppu-smi -q -d CLOCK
   # profile
   sudo ppu-smi -rgc                      # unlock
   ```
2. **Enable persistent mode** (avoids driver unload between invocations):
   ```bash
   sudo ppu-smi -pm 1
   ```
3. **Pin the CUDA stream** explicitly rather than relying on default stream.

### Reports don't match colleague's results

- Check acu version (`acu --version`). Metric names change between major versions.
- Check PPU driver version (`ppu-smi`). Some metrics only exist on certain drivers.
- Check exact nvcc invocation — a stray `-G` or missing `-lineinfo` makes a big difference.

---

## Output interpretation

### "`cu__throughput = X%`, is that good?"

It depends on the kernel type:
- GEMM / matmul: should be 50%+ on PPU. Below 30% is bad.
- Element-wise / reduction: usually 10-30%, because they're DRAM-BW-bound.
- Attention / recurrence kernels: varies wildly; compare against a reference implementation.

Always check Speed-of-Light alongside: `dram__bytes_read.sum.pct_of_peak_sustained_elapsed`. If DRAM is saturated, low CU throughput is expected and OK. If DRAM is idle AND CU is idle, you're latency-bound.

### "The details page says `Est. Speedup: X%` — is that reliable?"

Yes, mostly. acu's rule engine does a reasonable job estimating individual rule impact. Caveats:

- The sum of all `Est. Speedup`s is usually > 100%, because rules overlap (fixing A might also help B). Don't add them.
- Rules are per-pattern; the rule engine doesn't know which one is hardest/easiest to fix in your codebase.
- Use `Est. Speedup: X%` to rank patterns by magnitude; use your judgement for ease of implementation.
