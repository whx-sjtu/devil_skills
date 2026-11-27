# GPU and execution contracts

Read actual ATOM and dependency code for the target revision. Historical shapes, GPU bounds, API names and numerical tolerances are examples to investigate, not constants to paste into a new PR.

## G1 — Prove the tensor and dispatch contract end to end

**Trigger:** Kernel substitution/fusion, new tensor view, padding, packed KV, attention metadata or architecture support.

Write down the real producer and consumer contract: shape, valid versus padded extents, strides, dtype, quantization/scales, layout, device, alignment, index units and ownership. Follow every writer and reader, including cache write, gather/decode, prefill, plugin and warmup paths. A mode flag must select compatible allocation, publication and consumption together.

Check address/grid arithmetic at the largest admitted shape. Promote offsets before a multiplying operation can overflow; a cast after an overflowing 32-bit product does not repair it. Include allocation and indexing bounds rather than validating only a launch's output shape.

Inspect the dependency's capability interface and exact dispatch limits. Prefer its public query; a directly called private query can be an explicitly accepted small stopgap while a linked upstream boundary fix is pending, as in [#3333](https://github.com/ROCm/ATOM/pull/3333#pullrequestreview-5900211255). Verify that exact contract rather than inventing API probing. Make the kernel choice once at the owning boundary; do not choose again inside a runner or mirror an upstream condition that already has a query. Gate the actual admitted inputs, including per-request query widths; a divisible aggregate can conceal unsupported mixed widths. Refuse genuinely unsupported calls early when the configuration is known, or preserve a semantically correct supported fallback.

**Checks:** Boundary lengths, unequal queries, noncontiguous views, partial tiles, padding, multiple cache dtypes and supported architectures. Verify which implementation actually ran. A mock accepting arbitrary arguments does not establish a real kernel contract.

**Sources:** [#2561: per-request query width](https://github.com/ROCm/ATOM/pull/2561#discussion_r4356505672); [#2665: dispatch bound must match AITER](https://github.com/ROCm/ATOM/pull/2665#discussion_r4401234168); [#2915: capability ownership](https://github.com/ROCm/ATOM/pull/2915#pullrequestreview-5924263206); [#2710: one dispatch decision, honest fallback and unsupported limits](https://github.com/ROCm/ATOM/pull/2710#issuecomment-6486552000).

## G2 — Preserve the intended numerical and sampling law

**Trigger:** Quantization, normalization, routing/top-k, softmax, reductions, speculation, argmax or sampling changes.

Trace rounding, saturation, scale application, accumulation precision, operation order and FP8 format normalization against the named reference. Do not assume two framework references have identical semantics. Check tie rules, masked/dummy rows, finite/NaN/infinite inputs and whether a precondition is actually enforced. Test explicit counterexamples near thresholds, not only typical random input.

For speculative sampling, distinguish lossless target distribution, acceptance rate, greedy equivalence and a heuristic/forced-acceptance mode. Preserve the correct filtering/renormalization and per-request randomness contract. Uniform scalar filters and per-row filters can require different work; passing tensors everywhere can add launches and make warmed scalar specializations unreachable. Check target, draft and verification ownership separately.

Respect existing composition invariance where ATOM promises/tests it. For example, changing split/reduction order according to another request's length may violate an existing bitwise BF16 batch-composition contract. Elsewhere an explicitly accepted precision tolerance may be the right contract. A difference is not automatically a user-visible regression without tracing how it affects output.

**Checks:** Greedy/stochastic/mixed rows, ties, boundary probabilities, zero/dummy rows, short/long heterogeneous requests, graph/eager, and relevant quantization/reference comparisons. State unavailable GPU numerical evidence; do not infer accuracy from compilation.

**Sources:** [#2665: eager/graph semantics and finite-input domain](https://github.com/ROCm/ATOM/pull/2665#discussion_r4401234186), [same PR's input precondition](https://github.com/ROCm/ATOM/pull/2665#discussion_r4401234174); [#2641: references differ and measured precision concern can be nonblocking](https://github.com/ROCm/ATOM/pull/2641#discussion_r4415139819); [#2582: scalar/per-row correction](https://github.com/ROCm/ATOM/pull/2582#pullrequestreview-5773016502); [#3102: existing composition contract](https://github.com/ROCm/ATOM/pull/3102#pullrequestreview-5970046031).

## G3 — Distributed agreement and stream ordering are semantic requirements

**Trigger:** TP/DP/EP/PP/SP, process-group reuse, collective selection, asynchronous streams or cross-rank error handling.

Check rank/world-size units and group roles; identical membership does not imply interchangeable `GroupCoordinator` behavior or ownership. Every participating rank must take a compatible collective sequence and agree on feature support, shape and failure outcomes before executing dependent work. Include TP1, PP non-last stages, producer-only roles, idle/empty ranks and the actual feature-off path where relevant.

Trace the producer's stream through an event/wait to the first consumer. A source buffer must outlive all queued readers; a ready flag is meaningful only with its publication ordering. Preserve fences needed for correctness even if a local microbenchmark is faster without them. Avoid a host/current-stream wait that cannot be satisfied while a persistent consumer is running. Use the existing group/stream abstractions where they own the behavior.

Do not insert `record_stream` mechanically into shared code. During graph capture it can retain every layer's buffer until capture ends and inflate peak memory. Check capture versus eager ownership and the existing lifetime protocol. [PR #2376 explicitly withdrew this suggested fix after measuring capture retention](https://github.com/ROCm/ATOM/pull/2376#issuecomment-6085270640).

A sleep, extra synchronization or failure-free run can be a mitigation rather than proof of the root fix. Establish the causal ordering that removes the race before describing it as solved; retain uncertainty and any accepted documented limitation when only the observed failure rate changed.

**Checks:** Asymmetric sizes, staggered ranks, one-rank refusal/failure, stream overlap, buffer reuse and shutdown. CPU simulation can prove a protocol property; it does not automatically prove RCCL/device execution, while an explicit current-PR waiver may accept it for a limited change.

**Sources:** [#2050: same ranks are not the same group semantics](https://github.com/ROCm/ATOM/pull/2050#issuecomment-5461216239); [#2339: producer readiness and actual stream](https://github.com/ROCm/ATOM/pull/2339#issuecomment-5789797790); [#2789: missing stream lifetime tracking](https://github.com/ROCm/ATOM/pull/2789#discussion_r4409223163); [#3514: scoped acceptance of topology simulation](https://github.com/ROCm/ATOM/pull/3514#pullrequestreview-5985871422).

## G4 — Validate trace, warmup, capture and replay as separate phases

**Trigger:** A compiled/traced model, CUDA/HIP graph, kernel cache key, specialization, graph buffer or warmup sequence changes.

Determine which functions are actually traced and which are eager. The studied snapshot's `CLAUDE.md` allows changes to `@support_torch_compile` model files with care; re-read the current instructions rather than applying obsolete guidance saying “never modify.” Keep diagnostic instrumentation at appropriate call boundaries and verify the compiled path after relevant edits.

Ensure every reachable specialization is compiled/warmed as intended; static flags, optional arguments, shape buckets, codegen constants and behavior-changing environment values must participate in the correct cache key. A warmup taking `None` and execution taking a Tensor can select different graphs. Read runtime predicates rather than assuming a knob was armed.

Preserve storage capacity and pointer identity. A resize can silently invalidate a captured pointer. Initialization recorded in a graph can reset live state on every replay. The dummy/capture batch must not overwrite metadata or history needed by a real request. Do not clear global dependency state or unrelated user caches as a routine review step.

**Checks:** Fresh construction, warmup, capture and multiple replays; changing batch contents inside fixed capacity; eager versus relevant compile/graph modes; disabled and enabled configurations. Missing compiled/device coverage is explicit, not replaced by an eager smoke test.

**Sources:** [#1910: captured storage resized after warmup](https://github.com/ROCm/ATOM/pull/1910#issuecomment-5633190713); [#2561: captured initialization resets recurrent state](https://github.com/ROCm/ATOM/pull/2561#issuecomment-6379212135); [#2582: warmed forms made unreachable](https://github.com/ROCm/ATOM/pull/2582#pullrequestreview-5773016502); [#3042: cache identity and compiled specialization](https://github.com/ROCm/ATOM/pull/3042#pullrequestreview-5939937658).

## G5 — Count repeated work on the path users actually run

**Trigger:** A patch adds allocations, H2D/D2H copies, `.contiguous()`, casts, synchronization, launches, locks, metadata walks, serialization or repeated Python dispatch.

List the added work at its frequency: per token, request, layer, step, shape or initialization. Include kwargs/context-manager overhead, no-op hooks and serialized instance fields when they lie on a genuinely hot default/feature-off path. Hoist stable decisions, reuse owned storage/views and existing fused operations where contracts allow it. Do not copy a tensor merely because a consumer might require contiguity—check the consumer.

Consider the critical path and overlap. Removing work on another stream may not improve E2E latency. A fusion that adds two materializing copies may lose its theoretical advantage. Shared helper extraction can change GPU code generation and make spills or default-path latency worse; quantified duplication can be justified. Persistent buffers also cost memory and ownership complexity, so do not hoist them indiscriminately.

**Checks:** Real selected route, feature off/on, affected workload envelope, generated code when relevant, and the smallest matched measurement that can change the conclusion. Accept demonstrated noise or an agreed small residual instead of endlessly patching nanoseconds. Follow the [measurement rules](integration-and-validation.md#i5--make-accuracy-and-performance-claims-reproducible).

**Sources:** [#265: avoid unnecessary materializing copies](https://github.com/ROCm/ATOM/pull/265#discussion_r2895778474); [#873: fusion added two contiguous copies](https://github.com/ROCm/ATOM/pull/873#discussion_r3288791889); [#2665: decide stable support at construction](https://github.com/ROCm/ATOM/pull/2665#discussion_r4413521778); [#2807: contribution to E2E on another stream](https://github.com/ROCm/ATOM/pull/2807#issuecomment-6487112665); [#2949: measured helper cost justified keeping a duplicated tail](https://github.com/ROCm/ATOM/pull/2949#pullrequestreview-5989216887).
