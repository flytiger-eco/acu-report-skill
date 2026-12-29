# PPU Metric Name Reference

This doc lists the actual metric names available in Asight Compute on PPU. Always verify for your specific acu version by enumerating with `action.metric_names()`.

If a metric returns `None` on your kernel, first check this doc, then enumerate available names:

```python
action.metric_names()
```

---

## Canonical PPU metric set (curated)

These metric names have been confirmed to exist and return meaningful values on PPU with Asight Compute. Always verify for your specific acu version by enumerating with `action.metric_names()`.

### Launch geometry / occupancy
```text
launch__grid_size
launch__block_size
launch__grid_dim_x, launch__grid_dim_y, launch__grid_dim_z
launch__block_dim_x, launch__block_dim_y, launch__block_dim_z
launch__thread_count
launch__waves_per_cu
launch__registers_per_thread
launch__shared_mem_per_block
launch__shared_mem_per_block_static
launch__shared_mem_per_block_dynamic
launch__occupancy_limit_blocks
launch__occupancy_limit_registers
launch__occupancy_limit_shared_mem
launch__occupancy_limit_warps
device__attribute_cu_count
device__attribute_max_warps_per_cu
device__attribute_display_name
device__attribute_compute_capability_major
device__attribute_compute_capability_minor
cu__maximum_warps_per_active_cycle_pct              # theoretical occupancy %
```

### SOL (Speed-of-Light) / throughput
```text
cu__throughput.avg.pct_of_peak_sustained_elapsed
ppu__compute_memory_throughput.avg.pct_of_peak_sustained_elapsed
ppu__compute_memory_access_throughput.avg.pct_of_peak_sustained_elapsed
ppu__compute_memory_request_throughput.avg.pct_of_peak_sustained_elapsed
l1__throughput.avg.pct_of_peak_sustained_active
l2__throughput.avg.pct_of_peak_sustained_elapsed
llc__throughput.avg.pct_of_peak_sustained_elapsed
ppu__dram_throughput.avg.pct_of_peak_sustained_elapsed
dram__bytes_read.sum
dram__bytes_read.sum.pct_of_peak_sustained_elapsed
dram__bytes_read.sum.per_second                       # achieved BW
dram__bytes_write.sum
dram__bytes_write.sum.pct_of_peak_sustained_elapsed
dram__sectors_read.sum
dram__sectors_write.sum
```

### Timing
```text
ppu__time_duration.sum                                # units: ns (check .unit())
cu__cycles_active.avg
pu__issue_active.avg.per_cycle_active                  # issue rate per scheduler
pu__issue_active.avg.pct_of_peak_sustained_active
```

### Warp activity
```text
cu__warps_active.avg.pct_of_peak_sustained_active     # achieved occupancy %
cu__warps_active.avg.per_cycle_active
ws__we_warps_active.avg.per_cycle_active               # per warp scheduler
pu__we_warps_eligible.avg.per_cycle_active
```

### Compute pipelines
```text
cu__inst_executed.avg.per_cycle_active                # IPC
cu__inst_executed.avg.pct_of_peak_sustained_elapsed                           # overall IPC
cu__ws_issue_active.avg.pct_of_peak_sustained_elapsed                        # warp scheduler issue
cu__pu_pipe_salu_cycles_active.avg.pct_of_peak_sustained_elapsed             # SALU pipe
cu__pu_pipe_sls_cycles_active.avg.pct_of_peak_sustained_elapsed              # SLS pipe
cu__inst_executed_pipe_simt_control.avg.pct_of_peak_sustained_elapsed        # SIMT control
cu__inst_executed_pipe_falu_fp16.avg.pct_of_peak_sustained_elapsed           # FALU FP16
cu__inst_executed_pipe_falu_fp32.avg.pct_of_peak_sustained_elapsed           # FALU FP32
cu__inst_executed_pipe_sfu.avg.pct_of_peak_sustained_elapsed                 # SFU
cu__inst_executed_pipe_lsu.avg.pct_of_peak_sustained_elapsed                 # LSU
cu__inst_executed_pipe_sls.avg.pct_of_peak_sustained_elapsed                 # SLS inst
cu__inst_executed_pipe_salu.avg.pct_of_peak_sustained_elapsed                # SALU inst
cu__we_pipe_ialu_cycles_active.avg.pct_of_peak_sustained_elapsed             # IALU pipe
cu__we_pipe_falu_cycles_active.avg.pct_of_peak_sustained_elapsed             # FALU pipe
cu__we_pipe_crosslane_cycles_active.avg.pct_of_peak_sustained_elapsed        # Crosslane pipe
cu__we_pipe_sfu_cycles_active.avg.pct_of_peak_sustained_elapsed              # SFU pipe (WE)
cu__we_pipe_tensor_cycles_active.avg.pct_of_peak_sustained_elapsed           # Tensor pipe
```

### Cache hit rates
```text
kvd__requests_load_hit_rate.pct                                    # KVD (L1 equivalent)
l2__requests_hit_rate.pct                                          # L2
llc__requests_hit_rate.pct                                         # LLC
```

### Memory access counts & transactions
```text
ws__inst_executed_op_vmem_ld.sum                                   # global LD
ws__inst_executed_op_vmem_st.sum                                   # global ST 
ws__inst_executed_op_tsm_ld.sum                                    # TSM load instruction count
ws__inst_executed_op_tsm_st.sum                                    # TSM store instruction count

kvd__transactions_pipe_lsu_mem_global_op_ld.sum                    # KVD transactions for global LD
kvd__transactions_pipe_lsu_mem_global_op_st.sum                    # KVD transactions for global ST
kvd__requests_pipe_lsu_mem_global_op_ld.sum                        # LD request count
kvd__requests_pipe_lsu_mem_global_op_st.sum                        # ST request count
# transactions/ inst = transactions.sum / inst_executed.sum (ideal = 2 for 128B coalesced with 64B transactions)
```

### Stall reasons — aggregate ratios

Format: `pu__we_average_warps_issue_stalled_<reason>_per_issue_active.ratio`

**Dependency stalls (waiting for data):**
```text
pu__we_average_warps_issue_stalled_vmem_dependency_per_issue_active.ratio      # VMEM dependency (off-chip)
pu__we_average_warps_issue_stalled_smem_dependency_per_issue_active.ratio      # SMEM dependency
pu__we_average_warps_issue_stalled_tsm_ldst_dependency_per_issue_active.ratio  # TSM load/store dependency
pu__we_average_warps_issue_stalled_compute_dependency_per_issue_active.ratio   # compute (RAW) dependency
pu__we_average_warps_issue_stalled_memory_dependency_per_issue_active.ratio    # all memory dependency (top-level)
pu__we_average_warps_issue_stalled_compute_war_per_issue_active.ratio          # write-after-read dependency
pu__we_average_warps_issue_stalled_mem_prefetch_dependency_per_issue_active.ratio
pu__we_average_warps_issue_stalled_commit_dependency_per_issue_active.ratio
```

**Throttle / resource stalls:**
```text
pu__we_average_warps_issue_stalled_memory_throttle_per_issue_active.ratio      # memory request queue full
pu__we_average_warps_issue_stalled_pipe_busy_per_issue_active.ratio            # functional unit busy (top-level)
pu__we_average_warps_issue_stalled_falu_pipe_busy_per_issue_active.ratio       # FALU pipe busy
pu__we_average_warps_issue_stalled_sfu_pipe_busy_per_issue_active.ratio        # SFU pipe busy
pu__we_average_warps_issue_stalled_ialu_pipe_busy_per_issue_active.ratio       # IALU pipe busy
pu__we_average_warps_issue_stalled_tensor_pipe_busy_per_issue_active.ratio     # Tensor pipe busy
pu__we_average_warps_issue_stalled_vmem_pipe_busy_per_issue_active.ratio       # VMEM pipe busy
pu__we_average_warps_issue_stalled_smem_pipe_busy_per_issue_active.ratio       # SMEM pipe busy
pu__we_average_warps_issue_stalled_tsm_pipe_busy_per_issue_active.ratio        # TSM pipe busy
pu__we_average_warps_issue_stalled_sctl_pipe_busy_per_issue_active.ratio       # SCTL pipe busy
```

**Synchronization / control stalls:**
```text
pu__we_average_warps_issue_stalled_sync_per_issue_active.ratio                 # barrier sync
pu__we_average_warps_issue_stalled_fence_sys_per_issue_active.ratio            # FENCE_SYS
pu__we_average_warps_issue_stalled_salu_ctrl_per_issue_active.ratio            # scalar branch/call
pu__we_average_warps_issue_stalled_wait_pc_per_issue_active.ratio              # wait PC (v8.9+)
pu__we_average_warps_issue_stalled_simt_ctrl_per_issue_active.ratio            # SIMT control (v0-8.0)
```

**Other stalls:**
```text
pu__we_average_warps_issue_stalled_not_selected_per_issue_active.ratio         # eligible but not selected
pu__we_average_warps_issue_stalled_sleeping_per_issue_active.ratio             # nanosleep
pu__we_average_warps_issue_stalled_inst_fetch_per_issue_active.ratio           # instruction fetch
pu__we_average_warps_issue_stalled_fetch_warp_exit_per_issue_active.ratio      # warp exit
pu__we_average_warps_issue_stalled_sreg_read_per_issue_active.ratio            # SREG read port
pu__we_average_warps_issue_stalled_amc_per_issue_active.ratio                  # power AMC
pu__we_average_warps_issue_stalled_other_per_issue_active.ratio                # miscellaneous
pu__we_average_warps_issue_stalled_selected_per_issue_active.ratio             # productive (issued)
```

### Stall reasons — per-PC 
```text
pu__pcsamp_sample_count                                            # total sample count
pu__pcsamp_warps_issue_stalled_memory_dependency                   # per-PC counts (top-level)
pu__pcsamp_warps_issue_stalled_compute_dependency
pu__pcsamp_warps_issue_stalled_memory_throttle
pu__pcsamp_warps_issue_stalled_pipe_busy
pu__pcsamp_warps_issue_stalled_sync
pu__pcsamp_warps_issue_stalled_not_selected
pu__pcsamp_warps_issue_stalled_sleeping
pu__pcsamp_warps_issue_stalled_inst_fetch
pu__pcsamp_warps_issue_stalled_salu_ctrl
pu__pcsamp_warps_issue_stalled_simt_ctrl                           # SIMT control (v0-8.0)
pu__pcsamp_warps_issue_stalled_sreg_read
pu__pcsamp_warps_issue_stalled_fence_sys
pu__pcsamp_warps_issue_stalled_amc
pu__pcsamp_warps_issue_stalled_others
pu__pcsamp_warps_issue_stalled_wait_pc                             # wait PC (v8.9+)
pu__pcsamp_warps_issue_stalled_memory_dependency_not_issued
pu__pcsamp_warps_issue_stalled_compute_dependency_not_issued
pu__pcsamp_warps_issue_stalled_memory_throttle_not_issued
pu__pcsamp_warps_issue_stalled_pipe_busy_not_issued
pu__pcsamp_warps_issue_stalled_sync_not_issued
pu__pcsamp_warps_issue_stalled_not_selected_not_issued
pu__pcsamp_warps_issue_stalled_sleeping_not_issued
pu__pcsamp_warps_issue_stalled_inst_fetch_not_issued
pu__pcsamp_warps_issue_stalled_salu_ctrl_not_issued
pu__pcsamp_warps_issue_stalled_simt_ctrl_not_issued                # SIMT control (v0-8.0)
pu__pcsamp_warps_issue_stalled_sreg_read_not_issued
pu__pcsamp_warps_issue_stalled_fence_sys_not_issued
pu__pcsamp_warps_issue_stalled_amc_not_issued
pu__pcsamp_warps_issue_stalled_others_not_issued
pu__pcsamp_warps_issue_stalled_wait_pc_not_issued                   # wait PC (v8.9+)
```
Each of these has `num_instances() > 0` with `correlation_ids()` that map to PCs. Use `action.source_info(pc)` to map PCs to `(file, line)`.

### PM sampling (time series)
```text
pmsampling:ws__warps_issue_stalled_vmem_dependency.avg
pmsampling:ws__warps_issue_stalled_smem_dependency.avg
pmsampling:ws__warps_issue_stalled_tsm_ldst_dependency.avg
pmsampling:ws__warps_issue_stalled_memory_throttle.avg
pmsampling:ws__warps_issue_stalled_compute_dependency.avg
pmsampling:ws__warps_issue_stalled_sync.avg
pmsampling:ws__warps_issue_stalled_pipe_busy.avg
pmsampling:ws__warps_issue_stalled_not_selected.avg
pmsampling:ws__warps_issue_stalled_sleeping.avg
pmsampling:ws__warps_issue_stalled_other.avg
pmsampling:ws__warps_issue_stalled_salu_ctrl.avg
pmsampling:ws__warps_issue_stalled_wait_pc.avg
pmsampling:ws__warps_issue_stalled_inst_fetch.avg
pmsampling:ws__warps_issue_stalled_fetch_warp_exit.avg
```

Note: which `pmsampling:` metrics a report contains depends on how it was collected. The stall-reason timelines (`pmsampling:ws__warps_issue_stalled_*`) exist only when the profile was collected with `--section PmSampling_WarpStates`; reports collected without it contain only the throughput- and cache-level `pmsampling:` metrics (or none at all when `--section PmSampling` was not requested). Some `pmsampling:` metrics may also return empty instance arrays depending on acu version / driver / PPU — always check `m.num_instances() > 0` before using. When the stall-reason timelines are absent, the aggregate stall ratios and the per-PC `pu__pcsamp_*` counts carry the stall analysis.

---

## Discovering metrics

```bash
# All available metrics for a given chip
acu --query-metrics

# Filter by name pattern
acu --query-metrics | grep -i warps_issue_stalled
acu --query-metrics | grep -i kvd
```

From Python, you can also enumerate per-report:
```python
all_names = action.metric_names()      # all metrics collected in this report
```

---

## Gotchas

1. **Metric exists in acu's list but returns `None` from Python**: the metric wasn't *collected* in this report. Rerun acu with the right `--section` or `--set`.
2. **Metric value is `0.0`**: either the hardware counter reports zero (e.g., no tensor core activity), or the metric is synthetic and depends on other metrics that weren't collected.
3. **`.avg` vs `.sum` vs `.max`**: each aggregate is a separate metric name. `.avg` is most commonly useful for rates / percentages; `.sum` for counts; `.max` for worst-case analysis.
4. **`pct_of_peak_sustained_elapsed` vs `pct_of_peak_sustained_active`**: `_elapsed` normalizes against total kernel time (including idle CUs); `_active` normalizes against cycles where the CU was actually running. `_elapsed` is more honest for under-utilized kernels.
5. **`pu__thread_inst_executed_per_inst_executed.ratio` only counts VALU pipeline.** This metric measures average active threads per instruction, but it ONLY tracks the VALU (vector ALU) pipeline. Load/store, TFU (Tensor/FMA unit), and SFU (special function unit) instructions are NOT included. Do NOT use this metric alone to conclude "no warp divergence" — a kernel heavy on memory or tensor ops may show ratio=32 here while still having divergence on non-VALU paths.
6. **`dram__sectors_write.sum` / `dram__bytes_write.sum` may be significantly underreported.** On PPU, store data only needs to reach LLC before the instruction completes. The LLC→DRAM writeback is controlled by the driver’s eviction policy and may happen after the kernel finishes — outside the profiling window. As a result, DRAM write metrics can appear much smaller than the actual write volume. Use `llc__bytes_store_pipe_fabric.sum` as a more reliable measure of total write traffic leaving the compute die.