# Six Analysis Dimensions


Every kernel profile report is ambiguous until you look at it through specific lenses. These six dimensions are the ones that consistently matter. Walk through all six; don't stop at the first finding.

For each dimension this doc describes:

- **What you're answering**
- **Which metrics to read** (PPU names)
- **How to read them** (what's "normal", what's "bad")
- **Which `helpers/` to run**

---

## Dimension 1 — CU occupancy & launch geometry

**What:** is the grid large enough to fill the PPU? Is occupancy being limited by registers, shared memory, or block-size constraints?

**Metrics:**
```text
launch__grid_size
launch__block_size
launch__grid_dim_x / _y / _z
launch__waves_per_cu
launch__registers_per_thread
launch__shared_mem_per_block
launch__occupancy_limit_blocks
launch__occupancy_limit_registers
launch__occupancy_limit_shared_mem
launch__occupancy_limit_warps
device__attribute_cu_count                     (39 on ZW-M890)
cu__maximum_warps_per_active_cycle_pct          (theoretical occupancy %)
cu__warps_active.avg.pct_of_peak_sustained_active  (achieved occupancy %)
```

**Reading:**

- **Waves / CU < 1**: grid is too small to fill the chip. On PPU (e.g. 39 CUs on ZW-M890), if `launch__grid_size < N_CUs × blocks_per_CU`, some CUs sit idle the entire time. `Est. Speedup` from acu often hits 50-90% here.
- **Waves / CU in [1, 2)**: you have a tail wave (partial last wave). Tail effect magnitude is roughly `(last_wave_blocks / wave_size) × (block_exec_time / total_kernel_time)`.
- **Waves / CU > 4**: grid is plenty big, scheduling averages out.
- **Theoretical occupancy 100% but achieved << 100%**: stalls are the bottleneck, not launch config. Move to Dimension 3.
- **Theoretical occupancy < 100% and `launch__occupancy_limit_registers` is the tightest**: reduce register usage or add `__launch_bounds__`.
- **`launch__occupancy_limit_shared_mem`** the tightest: shared mem / block is too large, reduce tile size.

**Derived: wave math**

```python
blocks_per_cu = min(occ_limit_blocks, occ_limit_registers, occ_limit_shared_mem, occ_limit_warps)
wave_size = blocks_per_cu * num_cus
num_waves = (total_blocks + wave_size - 1) // wave_size
last_wave_blocks = total_blocks - (num_waves - 1) * wave_size
last_wave_utilization_pct = last_wave_blocks / wave_size * 100
```

**Helper:** `analyze_reports.py` prints all the key launch metrics under "Launch geometry" in the output txt.

---

## Dimension 2 — Thread-block balance (tail effect)

**What:** are blocks finishing at roughly the same time, or do a few outliers drag out the kernel?

**Metrics:**

There is no single "imbalance" metric — use these signals together:

```text
# Per-CU active-cycle distribution
# IMPORTANT: `cu__cycles_active` is a per-CU instance ARRAY (one value per CU).
#   - cu__cycles_active      → array (the raw per-CU values, use for distribution analysis)
#   - cu__cycles_active.avg  → scalar (average across all CUs)
#   - cu__cycles_active.sum  → scalar (sum across CUs)
#   - cu__cycles_active.max / .min → do NOT exist; compute from the array yourself
# Use helpers/acu_utils.py :: per_instance_values() to get the array:
#   from helpers.acu_utils import per_instance_values
#   cycles = per_instance_values(action, "cu__cycles_active")  # list[float] or None
#   if cycles:
#       max_cycles, min_cycles = max(cycles), min(cycles)
#       spread = (max_cycles - min_cycles) / (sum(cycles)/len(cycles))
# Large max/min spread → tail effect or workload imbalance.
cu__cycles_active                            # per-CU instance array (NOT .sum, NOT .avg)

# PM sampling (time series) — use plot_timeline.py to visualize shapes,  the shape matters, not just the mean
pmsampling:ws__warps_issue_stalled_vmem_dependency.avg
pmsampling:ws__warps_issue_stalled_tsm_ldst_dependency.avg
pmsampling:ws__warps_issue_stalled_compute_dependency.avg
pmsampling:ws__warps_issue_stalled_wait_pc.avg
pmsampling:ws__warps_issue_stalled_salu_ctrl.avg
```

> **Availability:** `pmsampling:ws__warps_issue_stalled_*` timelines exist only in reports collected with `--section PmSampling_WarpStates`. To check, filter `action.metric_names()` by the `pmsampling:ws__` prefix. When they are absent, use the aggregate stall ratios and the per-PC `pu__pcsamp_warps_issue_stalled_*` counts (Dimension 3) instead — do not treat the stall analysis as unavailable.

**Reading:**

- *(NOT YET AVAILABLE — skip this bullet)* acu's `details` page will eventually report: `"One or more CUs have a much lower number of active cycles than the average. Maximum instance value is X% above, while the minimum is Y% below."` X=51% / Y=95% means severe imbalance. Until this feature ships, compute the spread yourself from `per_instance_values(action, "cu__cycles_active")`.
- Render the PM-sampling time series (use `plot_timeline.py`). Possible shapes:
  - **Flat high → clean drop**: ideal. Well-balanced, good CU fill.
  - **Flat high → gradual tail**: tail effect. The tail's length is how much time a few slow blocks waste. Usually caused by variable-length inputs (e.g. seq_len varies per batch element).
  - **Flat low**: grid is too small (Dimension 1).
  - **Periodic waves / sawtooth**: pipeline bubbles — compute and memory alternate, nothing overlaps.

**Where imbalance typically comes from:**

1. **Variable-length per-CTA work**: when each CTA's iteration count depends on an input axis (e.g., per-element lengths driven by a prefix-sum / cumulative-length array), CTAs take very different times.
2. **Branch-and-early-exit inside the kernel**: some blocks bail early via `return`, others don't.
3. **Work-stealing without proper load balancing**: custom scheduling logic that happens to assign heavy work to a few blocks.

**Fix direction:** chunk the variable-length work (e.g., time-chunking for sequence-style workloads)

**Helper:** `plot_timeline.py` produces ASCII timeline plots. If you see a gradual slope on the right side, that's your tail effect.

Additionally, **always inspect the input distribution**. If per-CTA work is driven by an array like `per_element_lengths`:
```python
# Example: given a per-CTA work-count array, compute imbalance ratios
work_per_cta = [...]  # derive this from whatever drives the inner loop count
avg = sum(work_per_cta) / len(work_per_cta)
print(f"max/avg = {max(work_per_cta)/avg:.2f}x, max/min = {max(work_per_cta)/min(work_per_cta):.2f}x")
```

Ratios > 5x indicate significant potential for tail effect.

---

## Dimension 3 — Stall reason breakdown + per-line hotspots

**What:** when warps aren't issuing, what are they waiting for? Which source lines generate the most stalls?

**Aggregate stall metrics (SOL-adjacent, aggregated over the kernel):**
```text
# Ratio per issued warp — how many of 16 active warps are in each stall state
pu__we_average_warps_issue_stalled_vmem_dependency_per_issue_active.ratio
pu__we_average_warps_issue_stalled_tsm_ldst_dependency_per_issue_active.ratio
pu__we_average_warps_issue_stalled_compute_dependency_per_issue_active.ratio
pu__we_average_warps_issue_stalled_pipe_busy_per_issue_active.ratio
pu__we_average_warps_issue_stalled_sync_per_issue_active.ratio
pu__we_average_warps_issue_stalled_inst_fetch_per_issue_active.ratio
pu__we_average_warps_issue_stalled_not_selected_per_issue_active.ratio
pu__we_average_warps_issue_stalled_wait_pc_per_issue_active.ratio
pu__we_average_warps_issue_stalled_fence_sys_per_issue_active.ratio
pu__we_average_warps_issue_stalled_salu_ctrl_per_issue_active.ratio
```

**Per-line stall metrics:**
```text
pu__pcsamp_sample_count                                  # total samples
pu__pcsamp_warps_issue_stalled_memory_dependency         # per-PC counts
pu__pcsamp_warps_issue_stalled_compute_dependency        
pu__pcsamp_warps_issue_stalled_pipe_busy                 
pu__pcsamp_warps_issue_stalled_sync                      
pu__pcsamp_warps_issue_stalled_wait_pc                   
pu__pcsamp_warps_issue_stalled_salu_ctrl                   
pu__pcsamp_warps_issue_stalled_amc
...
```

**Stall reasons you need to know:**

| Reason | Meaning | Typical cause | Fix direction |
|---|---|---|---|
| `vmem_dependency` | waiting on off-chip memory dep | global memory load hasn't returned | coalesce, reuse, add ILP |
| `tsm_ldst_dependency` | waiting on on-chip shared memory dep | TSM load/store latency | reduce bank conflicts, add ILP |
| `compute_dependency` | waiting on compute result | earlier instruction result not ready (VALU/SFU/TFU RAW) | add ILP, shorten dep chains |
| `memory_throttle` | outstanding memory requests full | warp wants to issue memory op but queue is saturated | reduce memory pressure, improve locality |
| `pipe_busy` | execution unit busy (back-pressure from downstream) | downstream module slow (e.g. KVD bank conflict) | balance pipe usage, reduce conflicts |
| `sync` | barrier wait (`__syncthreads`) | other threads haven't arrived | reduce syncs, fix divergence |
| `wait_pc` | waiting for PC update (branch/jump) | scalar branch or simt branch resolving | reduce dynamic branches |
| `salu_ctrl` | scalar control instruction | non-jump SALU ops completing | usually minor |
| `not_selected` | eligible but scheduler picked another | **good sign** — plenty of parallelism | ignore |
| `inst_fetch` | instruction fetch stall | i-cache miss or waiting for fetch slot | usually minor |
| `sleeping` | nanosleep | explicit sleep | by design |
| `fence_sys` | system fence | memory ordering constraint | minimize fence usage |

**Reading the ratio metric:** a value of e.g. `pu__we_average_warps_issue_stalled_vmem_dependency_per_issue_active.ratio = R` means: for every cycle in which a warp issues, R other warps (on that CU sub-partition, per cycle-with-an-issue) were stalled on `vmem_dependency`. Higher values = more stalled time. On a kernel with 16 active warps per scheduler, R is bounded above by ~15 (all other warps stalled on this reason).

**Reading the `pcsamp` percentages:** normalize by `pu__pcsamp_sample_count` to get "% of samples stalled on X". Rules of thumb:

- **`vmem_dependency` > 40% of samples**: kernel is memory-latency-bound. Check Dimension 6 (access patterns) next.
- **`tsm_ldst_dependency` > 30%**: shared memory contention — check for bank conflicts or TSM access patterns.
- **`sync` > 20%**: too much synchronization, or warp divergence before a barrier.

**Helper:** `extract_stall_hotspots.py` produces `stall_hotspots_<tag>.txt` which ranks source lines by total stall samples. This directly points at the offending load, barrier, or compute op in source.

---

## Dimension 4 — Tensor Core utilization

**What:** is the kernel using tensor cores at all? If yes, how well?

**Metrics:**
```text
cu__we_pipe_tensor_cycles_active.avg.pct_of_peak_sustained_elapsed      # overall TC activity
cu__we_pipe_tensor_cycles_active.avg.pct_of_peak_sustained_active       # per active CU cycle
cu__inst_executed_pipe_tensor_fp16.avg.pct_of_peak_sustained_active    # FP16 tensor instruction throughput
cu__inst_executed_pipe_tensor_bf16.avg.pct_of_peak_sustained_active    # BF16 tensor instruction throughput
cu__inst_executed_pipe_tensor_fp32.avg.pct_of_peak_sustained_active    # FP32 tensor instruction throughput
cu__inst_executed_pipe_tensor_tf32.avg.pct_of_peak_sustained_active    # TF32 tensor instruction throughput
cu__inst_executed_pipe_tensor_int8.avg.pct_of_peak_sustained_active    # INT8 tensor instruction throughput
cu__inst_executed_pipe_tensor_fp8.avg.pct_of_peak_sustained_active     # FP8 tensor instruction throughput
cu__inst_executed_pipe_tensor_fp4.avg.pct_of_peak_sustained_active     # FP4 tensor instruction throughput
```

**Reading:**

- **`cu__we_pipe_tensor_cycles_active = 0%`**: no tensor core usage at all. For matmul-ish kernels (attention, GEMM, conv), this is almost always a missed optimization.
- **`... = X%` but X << 50%**: tensor cores are being used but underutilized. Usually means data isn't arriving fast enough (Dimension 6) or tile sizes are wrong.
- **`... > 50%`** on PPU: kernel is doing well on the Tensor-Core front. Focus elsewhere.

**Fix direction:** if you see 0% and the workload is matrix-multiplication-shaped, redesign around MMA. This is usually a major refactor but gives 2-10× on compute-bound paths.

---

## Dimension 5 — CU utilization timeline

**What:** How does CU utilization vary over the kernel's lifetime? PM sampling provides time-ordered samples (~20 µs interval on PPU) revealing tail effects, pipeline bubbles, and sawtooth patterns invisible in aggregate metrics.

**Metrics (PM sampling, time-series):**
```text
# NOTE: Available PM sampling metrics vary by report and acu version.
# Use action.metric_names() filtered by "pmsampling:" prefix to discover available ones.
# Commonly available metrics:
pmsampling:cu__inst_executed.avg.pct_of_peak_sustained_elapsed
pmsampling:cu__inst_executed.avg.per_cycle_active
pmsampling:cu__cycles_active.avg
pmsampling:dram__bytes_read.sum.pct_of_peak_sustained_elapsed
pmsampling:dram__bytes_write.sum.pct_of_peak_sustained_elapsed
pmsampling:kvd__requests_hit_rate.pct
pmsampling:l2__requests_hit_rate.pct
```

**Reading (timeline shapes):**

- **Flat high, clean drop**: ideal.
- **Flat high, long tail**: tail effect (Dimension 2).
- **Flat low**: grid too small (Dimension 1) or severely stall-bound (Dimension 3).
- **Periodic sawtooth (compute ↕ memory)**: no compute-memory overlap — missing pipeline/double-buffering.
- **Slow ramp up, flat middle, clean drop**: kernel has warmup work (prologue), then steady state. Usually fine.

**Helper:** `plot_timeline.py` produces ASCII timeline plots from pmsampling metrics. Use it to visualize kernel execution shape and detect tail effects, pipeline bubbles, and sawtooth patterns.

**Note:** PM sampling has ~20µs interval on PPU. Very short kernels (< 200 µs) produce few samples — interpret with care.

---

## Dimension 6 — Memory access pattern & cache efficiency

**What:** are global loads coalesced? Are caches hit? Is DRAM actually busy?

**Metrics:**
```text
# DRAM
dram__bytes_read.sum
dram__bytes_read.sum.pct_of_peak_sustained_elapsed
dram__bytes_write.sum.pct_of_peak_sustained_elapsed
# ⚠️ dram__bytes_write / dram__sectors_write may underreport on PPU — LLC→DRAM writeback
#    can happen after kernel finishes (outside profiling window). Use
#    llc__bytes_store_pipe_fabric.sum (bytes written out through the fabric) to cross-check.
dram__bytes_read.sum.per_second                    # achieved BW

# KVD / L2 / LLC hit rates
kvd__requests_hit_rate.pct
l2__requests_hit_rate.pct
llc__requests_hit_rate.pct

# Transactions per instruction (coalescing quality)
kvd__transactions_pipe_lsu_mem_global_op_ld.sum              # total transactions
ws__inst_executed_op_vmem_ld.sum                             # total instructions
# Compute transactions/instruction = transactions_sum / instructions_sum — ideal is 2 (fully coalesced)

# Global instruction counts
ws__inst_executed_op_vmem_ld.sum
ws__inst_executed_op_vmem_st.sum
ws__inst_executed_op_tsm_ld.sum + ws__inst_executed_op_tsm_st.sum    # 0 if no shared memory
```

**Reading:**

- **`dram__bytes_read.sum.pct_of_peak_sustained_elapsed` ≈ 80-100%**: genuinely DRAM-bandwidth-bound. Reduce bytes / amortize reads with shared memory.
- **`... << 10%` but kernel is slow**: *not* bandwidth-bound. It's latency-bound (Dimension 3) or compute-bound (check `cu__throughput`).
- **`kvd__requests_hit_rate.pct > 90%`**: good data locality, KVD is absorbing the reuse.
- **`l2__requests_hit_rate.pct < 50%`**: L2 is being blown through, reads fall to LLC.
- **`llc__requests_hit_rate.pct < 50%`**: LLC is being blown through, reads fall to DRAM.
- **Transactions/instruction ≈ 2 (ideal, fully-coalesced 128B load)**: each load instruction generates exactly 1 request → 2 transactions.
- **Transactions/instruction > 4**: coalescing issue — threads are accessing non-contiguous addresses.
- **Transactions/instruction > 16**: serious non-coalesced access — big optimization opportunity.
- **`ws__inst_executed_op_tsm_ld.sum + ws__inst_executed_op_tsm_st.sum == 0`**: kernel uses no shared memory. Fine for element-wise kernels; often a missed optimization for data-reuse-heavy kernels.

acu's rule engine reports coalescing issues directly via `action.rule_results_as_dicts()`:
```text
OPT   Est. Speedup: 10.8%
      The memory access pattern for global loads from KVD might not be optimal...
```

**Fix directions (by pattern):**

- Strided access (e.g. `x[lane * stride + i]`): change the per-thread layout so lanes access contiguous elements.
- AoS → SoA: restructure the data.
- Sparse writes: pack writes into a single coalesced store at the end of the warp.
- Register spill: add `__launch_bounds__`, reduce intermediate variables, or split kernel.

---

## Cross-dimension synthesis

After walking through all six, write a one-line diagnosis combining them. Structure: name the top 3–4 signals, each tied to a specific dimension. For example:

> "The kernel runs at X% of peak CU throughput and Y% of peak DRAM (Dim 1, 6). Stall time is dominated by `<stall_reason>` (Z% of samples, Dim 3), concentrated on `<N>` source lines whose access pattern is `<coalesced/uncoalesced/...>` (Dim 6). The PM timeline shows `<flat / tail / sawtooth>` shape (Dim 2/5). Tensor cores `<used / unused at W%>` (Dim 4)."

Fill in the X/Y/Z/W/N values and `<classifications>` from your own report. That sentence is the deliverable. Everything else in the report is evidence backing it.
