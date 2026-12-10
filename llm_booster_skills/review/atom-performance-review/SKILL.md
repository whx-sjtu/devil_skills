---
name: atom-performance-review
description: Review ROCm/ATOM performance PRs for credible benchmarks, kernel dispatch boundaries, hidden host-device synchronization and graph replay correctness. Use for optimization claims or changes to fused kernels and runtime execution.
---

# ATOM performance review

Resolve ATOM as `../../../../ATOM` relative to this skill directory, or use the user's explicit checkout. Confirm Git identity and fixed revisions following [atom-pr-review](../atom-pr-review/SKILL.md). Paths below refer to ATOM, not LLM-Booster.

## Establish what is being accelerated

Identify the changed operation, intended workload, hardware and affected native/plugin path. Trace dispatch and backend selection to confirm the measured run uses the change. First establish correctness, using [atom-numerical-review](../atom-numerical-review/SKILL.md) when math/state changes.

For a threshold, determine whether it measures per-request length, total packed tokens, cached context or padded rows, and whether that matches the kernel's actual cost. Check supported cases on both sides and at the boundary, including fallback dtypes/layouts. Do not turn an unmeasured performance concern into a quantified regression.

## Assess benchmark comparability

Record baseline/candidate SHAs, GPU architecture/count, ROCm/PyTorch/AITER versions, model/checkpoint, TP/DP/EP settings, weight and KV dtypes, feature flags, graph settings, prompt/output lengths, concurrency and cache-hit policy. Control unrelated changes and GPU contention.

Keep these evidence levels distinct:

- **Kernel:** Does the operation improve on representative shapes, with correctness checked?
- **Step:** Does prefill/decode improve after accounting for casts, layout conversions, cache gather/write, allocation and communication?
- **Serving:** Does the target workload improve in throughput, TTFT, inter-token latency or request latency without an unacceptable tradeoff?

A microbenchmark cannot establish an end-to-end gain. A baseline from another commit/day is useful preliminary evidence but confounded; state the limitation and the comparison needed. In closed-loop serving, faster systems complete a different request mix. Inspect paired requests and output lengths when possible; do not attribute all aggregate changes to the kernel.

Record repetitions and variability. Keep forced speculative acceptance separate from production-like measurements: it can isolate execution costs but does not establish real speculative throughput or accuracy. Use the same evaluation settings on both sides, including few-shot counts and decoding configuration.

## Measure on ROCm

Use existing ATOM benchmark/profile recipes and available ROCm tooling. Do not require CUDA-only CUPTI/FlashInfer/Nsight commands. PyTorch's `torch.cuda` API can operate on a ROCm build; inspect the actual environment rather than rejecting the namespace.

For isolated timing, warm up compilation and allocation, synchronize measurement boundaries appropriately, and exclude setup unless it is the subject of the claim. HIP event timing or graph replay can reduce host launch noise; distinguish graph-only measurements from eager execution used in production. Preserve representative strided inputs and quant scale layouts.

Specify hot-cache versus cold/rotating-buffer behavior. Determine relevant cache capacity for the actual GPU rather than copying a fixed size. Include casts, shuffles and copies when reporting the benefit of replacing an entire path. For multiple ranks, account for slow-rank/collective completion and avoid extrapolating rank-0 kernel sums into end-to-end latency without evidence.

Use controlled ablations or traces to attribute gains. Store commands and compact results; retain profiler artifacts when they support the conclusion. A profiler is not required for every small change.

## Audit synchronization and graph contracts

Inspect `.item()`, `.cpu()`, GPU-dependent Python branches, boolean indexing, dynamic output sizes, blocking copies and explicit synchronization in the changed hot path. Establish whether they actually synchronize in this environment; source patterns alone are candidates, not proof of measured cost.

Do not recommend `non_blocking=True` without following the dependency: CPU consumers of a D2H result must wait for completion; source/destination storage must remain valid. Check multi-stream event ordering and buffer reuse before removing synchronization.

For graph capture/replay check:

- Input/state/output address stability and in-place updates between replays.
- Shapes, strides, padding and supported capture buckets.
- Python shape/feature decisions frozen during tracing versus custom-op runtime dispatch.
- Custom-op fake outputs and mutation/alias declarations matching real outputs.
- Initialization/allocations and metadata conversions performed once vs per-layer or per-step.
- Data correctness on later replays, not only initial capture.

Follow ATOM compile/graph and dependency behavior at the pinned revision; do not transplant TensorRT-specific wrappers or CUDA architecture gates.

## Report

Separate demonstrated defects/regressions from weak evidence or missing measurements. Give the supported trigger, observed or source-predicted consequence, and exact evidence. Summarize benchmark comparability, measured scope and remaining limits without manufacturing a speedup or merge requirement.

## Sources and adaptation

Adapted on 2026-10-12 from vLLM `kernel-microbenchmark` and TensorRT-LLM `perf-torch-sync-free` / `perf-torch-cuda-graphs`. Unmodified snapshots and source license files are in `references/upstream/`; [sources.json](references/sources.json) pins commits, URLs and SHA-256 hashes. CUDA-specific tools/workflows and universal timing defaults were replaced with ROCm-aware evidence checks. Original snapshots are provenance, not instructions to run automatically or complete upstream skill installations.
