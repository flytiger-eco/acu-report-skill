# Diagnosis Playbook — Pattern → Cause → Fix

For each observed acu signal, what does it typically mean, and what’s the first fix to try? This synthesizes the PPU programming principles (the companion `ppu-programming.md` at the repo root) with the profiling signals.

Read this after you've gathered the metrics (via [`05-analysis-dimensions.md`](05-analysis-dimensions.md)) — here you translate metrics into diagnoses and fix directions.

---

## How to use this doc

For each *observation* below, read:

- **Signals** — what specific metric values flag this pattern.
- **Why** — the underlying cause.
- **First-line fix** — the cheapest change to try.
- **Deeper fixes** — when first-line isn't enough.
- **Exceptions** — kernel types where this pattern is actually *expected* and should be left alone.

Most kernels will match 2-4 patterns simultaneously. **Rank them by magnitude** using the stall-percentage breakdown and acu rule engine messages. Fix the biggest one first.

---

## Pattern A — Small grid / CU idle

**Signals:**
- `launch__waves_per_cu < 0.5`
- `launch__grid_size < device__attribute_cu_count` (fewer blocks than CUs)
- acu rule: *"The grid for this launch is configured to execute only N blocks, which is less than the PPU's M CUs."*

**Why:** each CTA occupies at most one CU; with fewer CTAs than CUs, some CUs are completely idle throughout the kernel.

**First-line fix:** increase grid size. Look for a dimension the kernel currently doesn't parallelize:
- Add a split along `K` (split-K for reductions / attention).
- Split across heads / channels if grouped.
- Use Grid-stride loops so one block does multiple work units — but only if work units are cheap.

**Deeper fixes:**
- **Persistent kernel**: launch one block per CU, each block dequeues work items from an atomic counter. Good for dynamic-shape cases.
- **Fuse with adjacent kernels** so more work fits in one launch.

**Exceptions:**
- LLM decode (batch=1, query_len=1) is fundamentally small. Split-K over KV length is the standard mitigation.
- Final reduction stages of a multi-level reduction are naturally small; fuse them into the producing kernel.

**Cross-ref:** PPU principle 1 (the companion `ppu-programming.md` at the repo root).

---

## Pattern B — Tail effect (variable-length inputs)

**Signals:**
- Multi-workload: `max_seq_len / avg_seq_len > 3` in input distribution.
- Per-CU active cycles span 5-100× between slowest and fastest CU (from `--page details` distribution).
- PM timeline shape: long gradual tail at the end (visible via `plot_timeline.py`).
- `launch__waves_per_cu > 1.05` with partial last wave.
- acu rule: `"partial wave may account for up to X% of the total runtime"`.

**Why:** each CTA iterates some variable-size inner loop. When sequences have vastly different lengths, a few long-sequence CTAs keep running after everyone else finished.

**First-line fix (cheap):**
- **Packed batching / sorting**: sort inputs by length (at the application level) so CTAs running concurrently do roughly equal work.
- **Split long sequences across more CTAs**: add a `split_factor` grid dimension; each CTA handles `ceil(seq_len / split_factor)` tokens, and a small post-reduction combines partials.

**Deeper fixes:**
- **Chunkwise kernel**: break each sequence into fixed-size chunks, process chunks in parallel, then stitch with a small recurrence. This is the approach of flash-linear-attention's `chunk_delta_rule_fwd` for Mamba/GLA-style recurrences.
- **Classify-and-dispatch**: short sequences go through the simple path (one CTA per seq), long sequences through the chunked path.

**Exceptions:**
- Short kernels (< 10 µs) where partial-wave cost is absolute-small.
- Workloads where you already pre-sort / pre-pack.

**Cross-ref:** PPU principle 11.

---

## Pattern C — Uncoalesced global loads

**Signals:**
- `sass__bytes_per_sector_mem_global_op_ld < 48` (ideal is 64; 64B sector). Treat `< 32` as severe — less than half of each sector utilized.
- acu rule: *"uncoalesced global accesses resulting in a total of N excessive cachelines (X% of the total cachelines)"*.
- acu rule: *"On average, only Y of the 64 bytes transmitted per transaction are utilized"*.
- Primary stall reason on the offending load line is `vmem_dependency`.

> **Availability:** `sass__bytes_per_sector_mem_global_op_ld` is a newly added metric — reports captured with older acu versions don't have it (query returns `None`). Fallback: compute `kvd__transactions_pipe_lsu_mem_global_op_ld.sum / ws__inst_executed_op_vmem_ld.sum` and compare against the **width-weighted** ideal — 2 for `b32`, 4 for `b32x2`, 8 for `b32x4`. The naive "ideal = 2" check false-positives on vectorized kernels (a pure-`b32x4` kernel ideally produces 8 transactions per instruction). Enumerate the SASS instruction mix via `action.sass()` (`vmem.ld.*` opcodes × `warp_executed_count`) when the ratio looks suspicious.

**Why:** lanes in a warp access non-contiguous addresses; hardware fetches extra transactions that only a few lanes use.

**First-line fix:** rework the thread ↔ data mapping:
- If current pattern is `x[lane * K + i]` (stride K), flip to `x[lane + i * 32]` (coalesced).
- Check AoS layouts: `struct { float a, b; } arr[N]` → `struct { float a[N], b[N]; }` so each field is a separate coalesced stream.

**Deeper fixes:**
- Use shared memory as a transposer: coalesced-load to shared, then arbitrary-access from shared.
- Vectorize: replace scalar `smem.ld` with `vmem.ld` / `vmem.ld.b32x4` (use `float2` / `float4` / `ushort2` types).

**Exceptions:**
- Gather/scatter by random index (sparse matmul, embedding lookup) — fundamentally uncoalesced. Sort the indices for locality if possible.
- Graph / tree traversal.

**Cross-ref:** PPU principles 2, 13.

---

## Pattern D — Sparse writes (low store efficiency)

**Signals:**
- `sass__bytes_per_sector_mem_global_op_st < 48` (ideal is 64; 64B sector). Treat `< 32` as severe — less than half of each sector utilized.
- - `kvd__requests_store_hit_rate.pct` lower than expected.
- Code contains patterns like `if (lane_id < K) { output[...] = ... }`.

> **Availability:** `sass__bytes_per_sector_mem_global_op_st` is a newly added metric — absent in older reports (returns `None`). Fallback: `kvd__transactions_pipe_lsu_mem_global_op_st.sum / ws__inst_executed_op_vmem_st.sum` against the width-weighted ideal (2 / 4 / 8 for `b32` / `b32x2` / `b32x4`) — see Pattern C's note for why the naive "ideal = 2" check misfires.

**Why:** only a subset of warp lanes write, so the KVD store buffer flushes half-empty transactions.

**First-line fix:** pack the write. Have the warp collectively produce `K` values first (via shuffle or shared memory reduction), then have exactly `K` contiguous lanes perform `K` consecutive writes.

If `K ≥ 32`: all lanes can write; make sure the per-lane index is contiguous.

If `K < 16`: consider batching multiple iterations' results into a vectorized write (e.g., 4 iterations' output packed into a single `float4`).

**Deeper fixes:**
- Write into shared memory first, then do a coalesced global store at the end of the block.

**Exceptions:**
- Histogram / scatter (inherently sparse) — different optimization path, see Pattern G.

---

## Pattern E — Latency-bound (vmem_dependency-dominated)

**Signals:**
- `pu__we_average_warps_issue_stalled_vmem_dependency_per_issue_active.ratio > 3`.
- `dram__bytes_read.sum.pct_of_peak_sustained_elapsed < 10%` (→ not DRAM-bandwidth-bound).
- Hotspot lines are global loads (check `stall_hotspots_<tag>.txt`).

**Why:** warps issue a load, then stall waiting for it to return before the next dependent op. Usually combined with low occupancy or insufficient ILP.

**First-line fix:** increase in-flight memory requests:
- **Unroll the load loop** so 4-8 loads are issued before any value is used. Compiler + hardware reorders.
- **Add more independent warps** — raise occupancy (Pattern J).
- **Use asynchronous bulk copy API** for bulk loads that don't block issue.

**Deeper fixes:**
- Software pipelining: while tile N is being computed, pre-load tile N+1 into shared memory.
- Move reused data to shared memory — subsequent accesses become low-latency TSM loads, eliminating repeated global-memory round-trips and reducing L1 cache pressure.

**Exceptions:**
- Pointer chasing / graph traversal — data dep chain is fundamental.

**Cross-ref:** PPU principles 7, 15.

---

## Pattern F — Compute-bound but not on tensor cores

**Signals:**
- `cu__inst_executed_pipe_falu.avg.pct_of_peak_sustained_active > 50%`.
- `cu__we_pipe_tensor_cycles_active.avg.pct_of_peak_sustained_elapsed = 0%`.
- Workload is matmul-ish (GEMM, attention, conv).

**Why:** kernel uses FMA via the VALU pipe instead of tensor cores. On PPU, tensor cores (TFU) provide significantly higher throughput than ALU pipes for matrix operations.

**First-line fix:** use tensor core MMA instructions. If hand-rolling is too much, use a library tuned for the target arch.

**Deeper fixes:**
- Restructure data layout to meet MMA tile-shape constraints.

**Exceptions:**
- Non-matrix workloads (reduction, sort, element-wise) — tensor cores don't help.
- Small matrices (M, N, K < 32) — tensor-core tiles are too coarse.

**Cross-ref:** PPU principle 10.

---

## Pattern G — Atomics contention

**Signals:**
- `vmem_dependency` samples concentrate on `ATOM` / `RED` instructions.
- `llc__transactions_pipe_fabric_mem_global_op_atom.sum` is large.
- LLC throughput is high but compute throughput is low.

**Why:** many threads atomically updating few locations → serialization.

**First-line fix:** hierarchical reduction.
- Within-warp: `__shfl_down_sync` (no atomic).
- Within-block: shared memory reduction (no atomic).
- Between blocks: single atomic at the end per block.

**Deeper fixes:**
- Shared-memory histogram that flushes to global in one coalesced pass.
- Bucketing: thread writes to `output[tid % N_buckets]`, followed by a merge kernel.

**Exceptions:**
- PCCL-style communication — atomics are fundamental there.

**Cross-ref:** PPU principle 12.

---

## Pattern H — TSM bank conflicts

**Signals:**
- `tsm__transactions_pipe_lsu_mem_shared_op_ld.sum.pct_of_peak_sustained_elapsed` or `tsm__transactions_pipe_lsu_mem_shared_op_st.sum.pct_of_peak_sustained_elapsed` high for shared-mem ops.
- `tsm__bank_conflicts_pipe_lsu_mem_shared_op_ld_rate.ratio` or `tsm__bank_conflicts_pipe_lsu_mem_shared_op_st_rate.ratio` high (conflict wavefronts / achieved wavefronts).
- `tsm_ldst_dependency` stalls concentrated on TSM load lines.
- Access pattern has regular strides that align to bank boundaries.

**Why:** TSM has 32 banks; same-bank accesses serialize.

**First-line fix:** padding. `__shared__ float tile[32][33]` instead of `[32][32]` breaks regular bank alignment.

**Deeper fixes:**
- Swizzle: XOR-scramble indices so accesses spread across banks.
- Restructure data layout so warp lanes access different banks.

**Exceptions:**
- Broadcast reads (all lanes read same address) are conflict-free.
- Low TSM access volume — don't bother.

**Cross-ref:** PPU principle 4.

---

## Pattern I — Synchronization overhead

**Signals:**
- `pu__pcsamp_warps_issue_stalled_sync` > 20% of samples.
- Source hotspot line is `s.blksyn`.

**Why:** `__syncthreads()` waits for the slowest warp. Combined with any per-warp work imbalance, this amplifies.

**First-line fix:**
- Replace block-level syncs with warp-level primitives (`__shfl_sync`, `__ballot_sync`, `__syncwarp`) where only warp-scoped synchronization is needed.
- Reduce total sync count — consolidate multiple synchronized phases.

**Deeper fixes:**
- Warp-specialized execution: producer warps and consumer warps with mbarrier instead of `__syncthreads`.

**Cross-ref:** PPU principle 16.

---

## Pattern J — Low achieved vs theoretical occupancy

**Signals:**
- `cu__maximum_warps_per_active_cycle_pct > 50%` but `cu__warps_active.avg.pct_of_peak_sustained_active << 50%`.
- acu rule: *"The difference between calculated theoretical (X%) and measured achieved occupancy (Y%) ..."*.

**Why:** Theoretical occupancy is the max warps that *could* be resident. Achieved is how many are *actually* running. Gap is caused by: stalls (leaves slots empty), imbalance (some CUs empty), short kernel (warmup dominates).

**Reading:** if the gap is large AND Pattern B (tail effect) is present, fixing imbalance will close the gap. If no imbalance, look at stall reasons (Pattern E, H, I).

**First-line fix:** look for the stall reason causing the gap and address that pattern.

---

## Pattern K — Register spill

**Signals:**
- `ws__sass_inst_executed_mem_local_ld.sum > 0` or `ws__sass_inst_executed_mem_local_st.sum > 0`.
- acu rule: *"register spill instructions have been identified."* in SourceCounter.
- acu rule: *"The use of registers is restricted, resulting in register spill."* in SourceCounter.
- acu rule: *"There is still avaliable capacity in the registers, but the stack has already been used."* in SourceCounter.
- `launch__registers_per_thread = 128 && launch__stack_size_per_thread > 0`.
- `launch__stack_size_per_thread > 0 && launch__registers_per_thread > 254`.
- `launch__stack_size_per_thread > 0 && (128 < launch__registers_per_thread < 254)`.

**Why:** compiler couldn't fit all live variables in registers, spilled some to local memory (which is DRAM-backed).

**First-line fix:** `__launch_bounds__(maxThreadsPerBlock, minBlocksPerMultiprocessor)` on the kernel. This tells the compiler to stay within a register budget.

**Deeper fixes:**
- Reduce the number of live values: recompute values instead of caching, split the kernel into two.
- Move per-thread arrays to shared memory with explicit indexing.

**Exceptions:**
- Large fused kernels (FlashAttention) accept some spill in exchange for larger savings upstream.

**Cross-ref:** PPU principle 6.

---

## Pattern M — Pipeline bubbles (no compute/memory overlap)

**Signals:**
- PM timeline of `cu__throughput` and `dram__throughput` shows a sawtooth (high compute ↔ high DRAM alternating).
- `vmem_dependency` stalls high but DRAM throughput also high.

**Why:** kernel loads a tile, computes on it, loads next tile — single-buffered.

**First-line fix:** double-buffer. Use two TSM tiles; while computing on tile A, load tile B. `__syncthreads` between phases.

**Deeper fixes:**
- Multi-stage pipeline (3-4 stages). Use asynchronous bulk copy API for async loads.

**Cross-ref:** PPU principle 15.

---

## Pattern N — Warp divergence

> **SKIP** — This pattern does not apply to acu currently. Detection method will be replaced in a future update.

<!--
**Signals:**
- `pu__thread_inst_executed_per_inst_executed.ratio < 32` (far from the 32 ideal).
- Branch efficiency metric low in `--page details`.
- Divergent branches cluster on specific source lines.

**Why:** lanes in a warp take different paths at a branch; hardware serializes.

**First-line fix:**
- Rearrange so all lanes in a warp take the same branch. Sort / partition data if possible.
- Convert `if (cond) a else b` to branchless `mask * a + (1-mask) * b` — cheap if both sides are cheap.

**Exceptions:**
- Tree reductions in warps (last few steps have half / quarter / ... active). Use `__shfl_down_sync` to handle cleanly.
- Boundary handling (a few warps at tensor edge) — not worth fighting.

**Cross-ref:** PPU principle 5.
-->

---

## Ranking template for the final report

When you hand back an optimization plan, rank by `(expected speedup) × (effort ratio)`. acu's `Est. Speedup` is your best estimator for the rules that report one; for rules without an estimate, rank by the stall share and the metric values that triggered the pattern.

```text
Priority 1: <pattern> — <concrete fix>
  Evidence: <metric value(s)>
  acu Est. Speedup: X%
  Effort: <low / medium / high>
  Why now: <reason this is the highest-leverage fix>

Priority 2: ...
```

A good rule of thumb: at most 3-5 priorities in the plan. More than that dilutes the signal, and priorities > 5 usually contribute < 5% speedup each.
