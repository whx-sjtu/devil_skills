---
name: sglang-atom-plugin-enablement
description: "Enable or debug an ATOM-backed model in the SGLang plugin path. Use when adding SGLang external model support, choosing native ATOM attention reuse versus full_attention_backend.py, translating ForwardBatch into ATOM metadata, integrating target or draft architectures, adding scoped runtime patches, or validating eager/CUDA Graph and TP/DP/EP/PP behavior."
---

# SGLang Model Enablement

## Principle

Use SGLang for server, scheduler, request lifecycle, batching, memory allocation,
speculative lifecycle, and sampling. Use ATOM for modeling, weight loading,
model-specific kernels, MoE kernels, and attention execution.

Do not keep SGLang modeling for a model that is meant to be ATOM-backed. Route every relevant architecture through ATOM wrappers, including draft/speculative models.

A model is enabled only when the runtime path is proved, not when registration
succeeds. The minimum proof is:

```text
correct runtime source and plugin loaded
  -> expected ATOM wrapper and model classes
  -> complete target/draft weight coverage
  -> expected model-side attention class and kernel route
  -> no-spec eager correctness
  -> spec eager correctness, when applicable
  -> staged CUDA Graph equivalence
  -> workload accuracy and performance
```

## Ownership Rule

Separate SGLang semantics from ATOM execution.

- SGLang owns batch semantics: `ForwardBatch`, request ids, scheduling state,
  official `spec_info`, `DECODE`, `EXTEND`, `TARGET_VERIFY`, `DRAFT_EXTEND`,
  `DRAFT_EXTEND_V2`, `IDLE`, request filtering/merging, and memory-pool lifetimes.
- ATOM owns execution: modeling, weight loading, native attention/MoE kernels,
  model-local KV ABI requirements, and kernel selection after translation.
- The plugin owns the boundary: resolve the current SGLang pools and translate
  the current `ForwardBatch` into a fresh ATOM execution contract for that
  forward.
- ATOM metadata is derived state, not scheduler state. Do not carry it across
  scheduler phases or incrementally mutate it as if SGLang followed native
  ATOM's request lifecycle.
- The plugin should translate SGLang batch semantics into the ATOM runtime contract, then call the same kind of kernel native ATOM would use for that model and phase.
- Do not choose a SGLang kernel just because the input object is a SGLang `ForwardBatch`.
- Do not choose an ATOM kernel until the SGLang batch mode and KV ownership have been translated correctly.

The governing equation is:

$$
\operatorname{ATOM\ metadata\ for\ forward}\ t
=
f(\text{current ForwardBatch}_t,\ \text{current SGLang pools}_t,\ \text{static model config})
$$

It must not depend on an ATOM metadata object from forward $t-1$.

## Change Scope Preference

When enabling or debugging SGLang plugin functionality, prefer plugin-local
changes by default.

- Put SGLang-specific adapters, monkey patches, config rewrites, wrapper methods,
  runtime translation, and attention metadata fixes under `atom/plugin/sglang/`
  when practical.
- Avoid changing ATOM core modeling, loaders, or global envs for behavior that is
  only needed by the SGLang plugin path.
- Avoid changing upstream/workspace SGLang source when a plugin hook or runtime
  patch can express the same behavior.
- This is a preference, not a ban. If a change truly belongs in ATOM core or
  upstream SGLang, make the reason explicit and keep the core change small,
  model-agnostic, and reusable.
- During cleanup before a PR, audit diffs for accidental changes outside
  `atom/plugin/sglang/`. Migrate plugin-only behavior back into the plugin, and
  remove temporary debug instrumentation.

## Standard Flow

1. Freeze the environment: record ATOM and SGLang commits, actual imported
  source paths, model checkpoint, quant config, TP/DP/EP/PP, KV dtype, page
  size, graph mode, and speculative protocol version.
2. Identify the target and draft HF `architectures` and `model_type`. Treat a
  draft model as a separate enablement, even when it shares target weights.
3. Register each ATOM-owned architecture in
  `atom.plugin.register._ATOM_SUPPORTED_MODELS`.
4. Add each architecture to
  `atom.plugin.sglang.runtime.model_arch.MODEL_ADAPTER_SPECS`.
5. Add it to `MODEL_ARCH_SPECS` only if it should be exposed through
  `atom.plugin.sglang.models.base_model_wrapper.EntryClass`.
6. Add `prepare_config` logic for model-local name and config adaptation:
   - `packed_modules_mapping`
   - `weights_mapping` / `hf_to_atom_mapper`
   - `quant_exclude_name_mapping`
   - default excludes or model-specific config overrides
7. Keep `load_weights()` in the wrapper delegated to
  `atom.model_loader.loader.load_model_in_plugin_mode`.
8. Choose KV ownership and one attention design explicitly. Do not let target,
  draft, prefill, decode, and speculative phases fall into accidental mixed
  paths.
9. Run load-only and component probes before debugging scheduler metadata.
10. Validate no-spec eager, then spec eager, then graph stages. Never begin
   performance tuning from an unproved eager baseline.

At startup, print once per role/rank:

```text
runtime SGLang and ATOM source/commit
role = target | draft
HF architecture and selected wrapper
ATOM model class
weight loader and unloaded-parameter summary
SGLang control backend class
model-side attention class
KV owner/layout/page size
actual attention kernel family
graph stage enabled
```

## Modeling Boundary

The SGLang external model class should be a thin wrapper around ATOM modeling.

Target models:

- Construct the ATOM model through `atom.plugin.sglang.prepare.prepare_model`.
- Use ATOM model `forward`, `compute_logits`, embedding/head accessors, and post-load hooks.
- Keep SGLang `LogitsProcessor` and scheduler-facing output contracts.

Draft/speculative models:

- Do not leave draft modeling in `/app/sglang/srt/models` if the model is ATOM-owned.
- Register SGLang architecture names such as `LlamaForCausalLMEagle3` to ATOM-backed wrappers.
- Call ATOM draft model methods directly. For example, `Eagle3LlamaModel` consumes `input_ids`, `positions`, and hidden states from SGLang `spec_info`.
- Use an adapter around `compute_logits()` when the ATOM model needs norm or fused logic before logits.

## Weight Loading Correctness

Wrong weights are a common SGLang plugin failure mode. Treat weight loading as a
first-class enablement step, not as a detail.

Weight coverage is a gate before attention debugging. A model can launch,
produce finite logits, and show plausible but poor speculative acceptance while
an expert or projection is entirely unloaded. Do not use attention A/B results
until this gate passes.

Common failure patterns:

- Target path is used for the draft model. SGLang global `ServerArgs` usually
  describe the target model; draft runners pass a separate draft `ModelConfig`.
- The wrapper adds the wrong prefix. Some ATOM models live under `model.*`,
  some under `language_model.*`, and some draft models have top-level
  `embed_tokens`, `fc`, `midlayer`, `norm`, and `lm_head`.
- HF checkpoint names differ from ATOM module names. Use
  `weights_mapping`, `WeightsMapper`, `hf_to_atom_mapper`, or
  `packed_modules_mapping`.
- Outer VL wrappers add prefixes that the text-only ATOM model does not have.
  Use `skip_weight_prefixes` and explicit wrapper mappings.
- Draft models can have independent embed/lm_head or token maps. Do not
  blindly share target embed/head unless the draft contract requires it.
- Quantization and scale suffixes can differ (`weight_scale_inv`,
  `weight_scale`, `scale`). Remap names before the loader drops tensors.

Required checks after every new model or draft wrapper:

- Search logs for:
  - `model parameters were NOT loaded`
  - `checkpoint tensors were silently dropped`
  - `First ... unloaded names`
  - `orig_ckpt_name → rewritten_name`
- Treat any real parameter in these warnings as a correctness bug until proven
  benign. Scale placeholders and derived post-load buffers may be benign, but
  model weights, norms, embeddings, lm heads, and expert weights are not.
- Confirm `atom_config.model` points to the correct checkpoint for the current
  wrapper. For draft wrappers this must be the draft path, not the target path.
- Confirm `atom_config.hf_config` is the model-local config used to construct
  the ATOM module. Target config dimensions must not leak into draft modeling.
- Confirm `prefix` passed to `load_model_in_plugin_mode` matches the ATOM module
  tree. Use `prefix=""` for top-level draft models when needed.
- Confirm SGLang native loader/quant config is skipped only when ATOM truly owns
  the weight path.

For MTP/speculative decoding, treat the draft model as a second model enablement
task, not as an extension of the target model.

- Target and draft load paths are separate. A target loading cleanly says
  nothing about draft loading.
- SGLang's draft worker may call `set_embed`, `set_embed_and_head`, or inspect
  `hot_token_id`. Implement these according to the ATOM draft model contract.
- Confirm the draft `atom_config.model`, `hf_config`, quant config, layer prefix,
  and load path before debugging acceptance or kernels.
- Apply the same name-mapping stages to draft quant configs that the target
  wrapper applies when the draft checkpoint reuses target module naming:
  packed-module remaps, `hf_to_atom_mapper`, and quant exclude name mappings.
- For GLM-5.x MTP/NextN, `indexers_proj -> indexer.weights_proj` is not enough.
  HF excludes for `q_a_proj` / `kv_a_proj` must also follow ATOM's
  `fused_qkv_a_proj` packed module. If this is missed, the MTP block can emit
  FP4-packed q-lora activations while `indexer.wq_b` remains BF16, causing shape
  errors such as `6x1024 and 2048x4096`.
- If accept rate is near zero, check draft weight loading and logits before
  tuning sampling or kernels. Random or partially loaded draft weights often
  look like valid execution with zero acceptance.
- For fused MoE/routed experts, verify the materialized destination parameters,
  not only source checkpoint names. Shard pre-filtering can drop tensors before
  packed/fused expert mapping reconstructs `w13_weight` or `w2_weight`.
- Add a component sanity probe at the first enabled layer: embedding/projection,
  attention output, MoE output, post-reduce hidden, norm, and logits must be
  finite and expected nonzero. A zero MoE output is a loader signal before it is
  an attention signal.
- When optimizing loader shard selection, compare the loaded parameter set with
  the known-correct full traversal. Fast loading must preserve exactly the same
  required destination-weight coverage.

## Runtime Patches

Use SGLang general plugins for anything that must run before `prepare_server_args()` or worker construction.

Register entry points in `atom/pyproject.toml`:

```toml
[project.entry-points."sglang.srt.plugins"]
atom_sglang = "atom.plugin.sglang.register:register_plugin"
```

Launch with:

```bash
export PYTHONPATH=/path/to/atom${PYTHONPATH:+:${PYTHONPATH}}
export SGLANG_PLUGINS=atom_sglang
export SGLANG_EXTERNAL_MODEL_PACKAGE=atom.plugin.sglang.models
export SGLANG_EXTERNAL_MM_PROCESSOR_PACKAGE=atom.plugin.sglang.models
```

Typical early patches:

- Bypass or adapt SGLang server-args checks that assume native SGLang modeling.
- Strip ATOM-only loader config from SGLang `LoadConfig`.
- Register processor fallbacks for text-only VL checkpoints.
- Register or patch attention backends before worker construction.
- Patch graph capture, KV pool construction, request metadata, or speculative workers when SGLang ownership differs from ATOM ownership.

Prefer centralizing these in `atom.plugin.sglang.register` and small modules under `atom.plugin.sglang.runtime`.

Runtime patch checklist:

- Confirm patch import timing: `sglang.launch_server` calls `load_plugins()` before `prepare_server_args()`.
- Keep patches idempotent with `_atom_*_patched` flags.
- Scope patches by architecture, model wrapper marker, or plugin mode. Avoid global behavior changes for native SGLang models.
- Keep compatibility comments with the SGLang API assumption being patched.

## Attention Backend Integration

Core rule: kernel choice follows ATOM first. First port SGLang batch semantics
into the ATOM attention contract. If native ATOM has a path for the same model,
phase, KV layout, and parallelism, the plugin should use the ATOM path. Only use
a SGLang kernel when ATOM does not have an equivalent scenario path.

### Choose One of Two Designs

There are two supported integration designs. Prefer Design A.

| Dimension | Design A: native ATOM attention reuse | Design B: `full_attention_backend.py` |
| --- | --- | --- |
| Compute owner | ATOM model-side attention module | SGLang-facing `AttentionForSGLang` / `RadixAttention` backend |
| SGLang backend role | Metadata/control shim | Metadata plus attention execution frontend |
| Preferred use | Production path when ATOM supports the model/phase/layout | Compatibility baseline, A/B oracle, or fallback when native binding is not yet expressible |
| Main benefit | Maximum reuse of native kernels, model semantics, and optimizations | Simpler known integration contract; useful to isolate native bridge defects |
| Main cost | Requires explicit pool binding and per-mode metadata translation | Can duplicate ATOM frontend logic and drift from native model behavior |

The word `full` does not necessarily mean dense attention.
`full_attention_backend.py` may still dispatch absorbed MLA, sparse MLA, or the
same lower-level AITER kernel. Classify the design by who owns the frontend and
metadata contract, then confirm the actual kernel at runtime.

#### Design A: Native ATOM Reuse

Use this by default when native ATOM already supports the same model family,
phase, KV ABI, and parallel mode.

1. Construct or retain the native ATOM attention module in the ATOM model.
2. Let SGLang keep request scheduling and token/KV slot allocation.
3. Bind explicit ATOM views to the current SGLang-owned pool, or expose an
   ATOM proxy pool through SGLang's allocator contract.
4. Add a model-specific SGLang backend shim only to prepare current-forward
   metadata and graph buffers.
5. Build ATOM metadata from the current `ForwardBatch` and current pools.
6. Invoke the native ATOM model-side attention implementation.
7. Make shim `forward_decode()` / `forward_extend()` fail fast if they must
   never execute, so accidental fallback is visible.

Reference shape:

```text
SGLang scheduler / ForwardBatch / pools
  -> plugin metadata bridge and bound cache views
  -> ATOM model attention.forward(...)
  -> native ATOM attention implementation and kernels
```

#### Design B: `full_attention_backend.py`

Use this when native ATOM reuse is temporarily impossible, when bringing up a
known-good compatibility route, or as a controlled A/B experiment.

1. Keep the model attention frontend compatible with `AttentionForSGLang` /
   `RadixAttention`.
2. Route the intended target or draft role and every relevant phase to
   `ATOMAttnBackendForSgl` explicitly.
3. Install the matching generic model adapter and skip native-only cache-view
   binding.
4. Verify prefill, decode, target verify, and draft extend runtime backend types;
   speculative multi-step factories may bypass the normal registry.
5. Confirm the backend implements the required sparse/indexer, quant, KV, and
   graph semantics. Do not infer capability from the filename.

Do not leave an accidental hybrid where construction uses native ATOM attention
but a phase expects backend-executed attention, or vice versa. A deliberate
hybrid is acceptable only when ownership is documented per phase and runtime
type logs prove the route.

#### Decision Rule

Choose Design A unless one of these is demonstrated:

- native ATOM has no implementation for the phase/layout;
- SGLang's pool cannot yet be safely bound to the native ATOM KV ABI;
- graph/static-layout requirements cannot yet be represented by the native
  bridge;
- a known-good full backend is needed temporarily to isolate model, loader, or
  scheduler defects.

If Design B wins an A/B test, restore native reuse one phase at a time. If both
designs fail identically, stop attributing the issue to attention and move to
shared dependencies such as weights, wrapper semantics, hidden-state handoff,
verification, or request layout.

### Metadata Contract and Anti-Patterns

For every forward, derive metadata from authoritative current state:

```text
forward_mode
batch_size
seq_lens / positions
req_pool_indices
out_cache_loc
extend_seq_lens / extend_prefix_lens
official spec_info fields
current req_to_token_pool / token_to_kv_pool
```

Reject these designs:

- **Cross-phase ATOM metadata handoff**: carrying target-verify metadata into
  draft-extend/decode and applying native-style incremental updates. SGLang may
  filter, merge, compact, reorder, or preallocate between those forwards.
- **Private scheduler shadow state**: attaching plugin-only dynamic request
  fields to `spec_info` when current `ForwardBatch` or official SGLang fields
  already describe the forward.
- **`live_bs = min(...)` recovery**: silently truncating mismatched tensors.
  Assert lifecycle invariants and fix the producer instead.
- **Allocation-as-layout**: treating capacity such as a wide `out_cache_loc`
  reservation as the active token row count.
- **Partial compaction**: compacting `input_ids` but not hidden states,
  positions, slots, masks, or metadata.
- **Copied scheduler lifecycle**: replacing a whole speculative worker method
  to imitate native ATOM when a small model-specific translation hook is
  sufficient. This drifts when SGLang changes filtering or graph behavior.
- **Dual compute ownership**: allowing both the SGLang backend and native ATOM
  module to believe they execute attention.
- **Class-name proof**: concluding that attention is native or full from a
  registry log without checking the model-side class and actual compute call.

Temporary per-forward attributes are acceptable only when they are derived
from the current forward, consumed within the same model call, and removed in a
`finally` block. They must not survive a scheduler boundary.

Attention porting has two separate steps:

1. Interpret SGLang semantics:
   - `ForwardBatch`
   - request and token pool state
   - `spec_info`
   - decode / extend / mixed / target verify / draft extend / idle modes
   - SGLang-owned allocation lifetimes
2. Execute through ATOM:
   - ATOM model attention module
   - ATOM KV layout contract
   - ATOM metadata shape
   - ATOM kernel dispatch
   - ATOM collectives and parallel groups

Do not skip step 1. Do not use a SGLang kernel merely because the input object is
a SGLang `ForwardBatch`. Reuse a SGLang kernel only after verifying that ATOM has
no equivalent path for this model phase, or that the SGLang kernel is already the
same lower-level implementation behind ATOM's path.

For each attention module:

- Identify native ATOM path: MHA, MLA, GDN, sparse MHA, sparse MLA, or model-specific attention.
- Identify SGLang batch mode: decode, extend, mixed, target verify, draft extend, draft extend v2, idle.
- Identify KV ownership and layout: SGLang token pool, ATOM proxy pool, independent draft pool, full/SWA hybrid pool, page size, SHUFFLE vs NHD layout.
- Translate SGLang metadata into the ATOM attention contract.
- Compare the exact kernel used by native ATOM and plugin mode after translation.

Kernel comparison checklist:

- Start from the native ATOM implementation and identify its kernel for the same phase.
- For prefill, compare varlen FlashAttention, unified attention, sparse kernels, and model-specific top-k/index kernels.
- For decode, compare paged attention variants, persistent PA, Gluon, Triton/unified attention, and ASM paths.
- For spec decode, do not treat target verify or draft extend as ordinary extend. Translate them to the ATOM spec-decode attention contract first.
- If a kernel fails, first ask whether native ATOM would use the same kernel with the same layout and metadata. If not, fix the translation or ownership boundary before patching around the failing path.

Kernel selection rules, in priority order:

1. Use native ATOM when ATOM has this scenario: same model family, same phase, same KV layout, same parallelism mode.
2. Use an ATOM validated fallback when the exact native fast path is unavailable but ATOM has a known fallback for the scenario.
3. Reuse a SGLang kernel only when ATOM has no equivalent scenario path, or when both stacks call the same lower-level kernel and the translated inputs match exactly.
4. Do not wrap a SGLang kernel to emulate ATOM behavior when ATOM already has a direct path.
5. For mixed ownership cases, document which side owns KV layout, metadata construction, and kernel dispatch.

### New Model Attention Enablement

When a new SGLang external model should execute attention through ATOM rather
than SGLang's native attention path, apply the checklist below after the kernel
selection rules above. The GLM-5.2 DSA path and DeepSeek-V4 MTP path are the
reference patterns.

Start with the native ATOM attention contract:

- Identify the ATOM module and kernel path for the same model, phase, KV layout,
  and parallel mode. Record whether it is full attention, MHA, MLA, sparse MLA,
  SWA/CSA/HCA, GDN, or another model-specific path.
- Identify all ATOM metadata the path expects: `AttentionMetaData`,
  `AttnState`, `slot_mapping`, `block_tables`, `cu_seqlens_*`, KV indptr/indices,
  sparse/indexer metadata, compression plans, state slots, and static graph
  buffers.
- Identify the ATOM KV ABI: page size, ring vs paged layout, SHUFFLE/NHD layout,
  key/value/indexer buffers, scale buffers, and whether state is per token,
  per request, or per compressed block.

Then wire the model through plugin-local hooks:

- Add architecture detection in `atom/plugin/sglang/runtime/model_arch.py` when
  config matching needs more than a plain architecture string.
- Add a `SGLangModelAdapterSpec` entry. Use `prepare_config` for quant/name
  remaps, `construction_context` when attention must be replaced during model
  construction, `install_adapters` for post-construction patching, and
  `bind_cache_views` for per-forward KV/cache binding.
- Add the architecture to `MODEL_ARCH_SPECS` only when it should use the generic
  `base_model_wrapper.EntryClass`. Keep custom wrapper classes out of that list.
- Register the architecture in `atom.plugin.register._ATOM_SUPPORTED_MODELS`
  for SGLang plugin mode so the model is constructed by ATOM.

Choose the attention replacement strategy deliberately:

- If ATOM's core model already constructs the correct attention object, do not
  replace it. Patch only the SGLang boundary.
- If construction would otherwise create the wrong frontend, use a scoped
  `construction_context` to replace only the model-specific attention during
  initialization. GLM-5.2 uses this pattern to construct native
  `MLAAttention` for sparse DSA layers instead of the generic DeepSeek MLA
  SGLang wrapper.
- After construction, validate the expected attention class is installed. Fail
  fast if the model fell back to an unintended attention path.
- Keep model-side call signatures intact. If ATOM's lower-level attention
  frontend has a different argument order than the model calls, add a thin
  frontend adapter that preserves the model contract and delegates to the ATOM
  implementation.

Define KV ownership before writing metadata:

- **SGLang-owned KV pool, ATOM-bound views**: use when SGLang allocates token
  slots but ATOM can read the pool by binding key/value/indexer views. GLM-5.2
  follows this pattern.
- **ATOM-owned proxy KV pool, SGLang-visible allocator**: use when ATOM needs a
  custom physical layout but SGLang still needs scheduler/radix-cache ownership.
  DeepSeek-V4 follows this pattern.
- **Independent draft KV pool**: use only when the draft model owns separate
  state. Treat it as a second model enablement.
- Never pass a raw SGLang pool into ATOM attention and hope layouts match. Bind
  explicit views and validate page size, scale layout, and indexer dimensions.
- Resolve the physical ATOM KV layout from the active hardware and kernel path,
  not only from SGLang's requested KV dtype. A requested FP8 cache may select a
  packed native layout on supported GFX targets and a BF16 proxy fallback on
  others. Bind model flags, scale views, and cache strides to the layout that
  actually ran, and log any downgrade explicitly.

Create a model-specific bridge module when metadata or KV layout is not trivial:

- Put it under `atom/plugin/sglang/<model>_bridge.py`.
- Provide helpers to find active SGLang pools from the current backend or current
  `ForwardBatch`.
- Convert SGLang `ForwardBatch` fields into ATOM `AttentionMetaData` for every
  supported mode: decode, prefill, prefix-cache prefill, mixed mode, target
  verify, draft extend, and idle/dummy as applicable.
- Fail explicitly when the selected model/attention bridge does not support the
  current mode. Do not silently route an unsupported target-verify or
  draft-extend mode through ordinary prefill/extend metadata.
- Use CPU mirror fields such as `seq_lens_cpu`, `extend_seq_lens_cpu`, and
  `extend_prefix_lens_cpu` for host-side planning when available. Avoid GPU to
  CPU reads in hot paths and during graph capture.
- Make metadata tensors `int32` and contiguous when custom AITER kernels consume
  them. Do not rely on accidental `int64` compatibility.
- Keep page-size meanings separate. A model may use one page size for SGLang's
  allocator or indexer and another page size for ATOM sparse attention.
- For sparse/index-share models, allocate shared sparse index buffers once per
  active pool and bind the same buffer to every layer that must share it.
- For compressed-state models, create state-slot ownership explicitly and reset
  fresh slots. If radix cache can relocate KV, update block-to-slot ownership
  when SGLang moves logical KV locations.

Add an SGLang attention backend shim when SGLang needs a backend object:

- Put it under `atom/plugin/sglang/attention_backend/<model>_backend.py`.
- The shim should publish ATOM metadata into `forward_batch` or the backend
  object for eager and CUDA graph paths. The actual attention computation should
  still happen in ATOM model attention.
- Set `needs_cpu_seq_lens = True` if metadata planning depends on CPU sequence
  lengths.
- Implement `init_forward_metadata`, `init_forward_metadata_out_graph`, and
  `init_cuda_graph_state` for SGLang 0.5.15-style split graph metadata.
  Follow the imported backend API for `init_forward_metadata_in_graph`: current
  SGLang calls it for graph-recordable work, while a backend that prepares all
  metadata outside the graph may inherit or implement the required no-op.
  Do not copy hook sets from a different SGLang version without checking the
  actual runner call path.
- Do not require model-specific backends to keep legacy
  `init_forward_metadata_capture_cuda_graph` and
  `init_forward_metadata_replay_cuda_graph` once the targeted SGLang version
  drives capture/replay through `init_forward_metadata_out_graph`. Keep those
  legacy hooks only when the runtime version still calls them directly.
- Make `forward_decode` and `forward_extend` raise if they should never execute.
  This catches accidental fallback to the SGLang kernel path.
- Register the shim in `atom.plugin.register._register_custom_attention_to_sglang`.
  Reuse `aiter` only when SGLang requires a built-in backend name; otherwise
  register a model-specific name.
- Register or intercept every backend name that can select the model path, such
  as generic and sparse aliases. Scope each alias by model capability, and
  preserve the native SGLang backend for non-target models instead of routing
  every user of that name through ATOM.
- For SGLang 0.5.15, put version-compatibility patches in `atom.plugin.register`
  rather than duplicating old graph hook signatures inside every model backend:
  resolve `DecodeCudaGraphRunner` from `sglang.srt.model_executor.runner` with
  the old `cuda_graph_runner` import as fallback; handle renamed runner methods
  such as `can_run_graph` vs `can_run` and `execute` vs `replay`; and read/write
  decode graph batch sizes through `server_args.cuda_graph_config.decode.bs`,
  `cuda_graph_bs_decode`, or `cuda_graph_bs` depending on what exists.

Wire metadata into ATOM runtime:

- Extend `atom/plugin/sglang/runtime/forward_context.py` to build the
  model-specific metadata before falling back to generic metadata.
- Look for graph metadata in `forward_batch`, the active backend, backend
  `forward_metadata`, and a class-level last-metadata fallback only when needed
  for capture/replay compatibility.
- Treat `ForwardBatch` fields as version-dependent. In SGLang 0.5.15,
  `token_to_kv_pool`, `req_to_token_pool`, `page_table`, `swa_page_table`, and
  `attn_backend` may be missing or relocated. Resolve pools from the backend or
  SGLang forward context when they are absent on the batch, and accept
  `swa_page_table` as the page-table fallback when a backend path needs block
  tables.
- Bind KV/cache views in the wrapper before model forward, after
  `SGLangPluginRuntime` has installed the current forward context.
- Skip real kernel work for idle/dummy batches, but preserve shapes required by
  collectives and graph capture.

CUDA graph rules:

- Graph replay requires stable tensor addresses. Allocate persistent metadata
  buffers and update their contents in place; do not replace metadata tensors
  after capture.
- Implement separate graph metadata paths when decode and extend-shaped modes
  have different query width, masks, work buffers, or compression plans.
- For target verify and draft extend, derive query width from speculative
  metadata such as `draft_token_num` or `num_tokens_per_req`, not from ordinary
  prefill lengths.
- When target-verify graph inputs depend on the completed draft tree, implement
  the current SGLang post-draft refresh contract. In current releases this is
  expressed through hooks such as `get_verify_buffers_to_fill_after_draft()`
  and `update_verify_buffers_to_fill_after_draft(...)`. Keep positions, masks,
  and rebuilt metadata pointed at the captured fixed-address buffers.
- Wrap SGLang `ForwardMode` checks behind local helpers when calling
  `is_draft_extend(include_v2=True)`. Some versions accept `include_v2`, while
  others require separate `is_draft_extend()` / `is_draft_extend_v2()` checks.
  Centralize this compatibility in one runtime helper rather than scattering
  version probes across model bridges and attention backends.
- Resolve graph-capture helpers by import fallback. For SGLang 0.5.15 prefer
  `sglang.srt.model_executor.runner.get_is_capture_mode`; fall back to
  `sglang.srt.model_executor.cuda_graph_runner.get_is_capture_mode` for older
  releases.
- Avoid host-side tensor construction, `.cpu()`, `.tolist()`, and synchronization
  inside capture paths.

Spec/MTP attention rules:

- Enable target and draft attention independently. A working target attention
  path does not prove the draft model's attention or KV layout is correct.
- Patch SGLang's hard-coded speculative backend factories when they bypass the
  attention registry.
- For draft graph replay, make hidden states, `input_ids`, `positions`,
  `out_cache_loc`, `seq_lens`, and attention metadata describe the same fixed or
  compact token layout.
- If a graph path is not proven for a speculative mode, disable that graph path
  explicitly and keep eager correct first.

Validation sequence for new attention:

1. Load-only run: verify ATOM model class, wrapper, attention class, and weight
   loading logs.
2. No-spec eager: short deterministic prompt with `--disable-cuda-graph`.
3. Prefill/prefix/decode coverage: test fresh prefill, prefix-cache hit if
   supported, and multiple decode steps.
4. Graph decode: compare eager and graph metadata signatures for the same request.
5. Spec/MTP eager if applicable: validate target verify and draft extend before
   enabling speculative graph.
6. Workload validation: run accuracy and benchmark only after the above stages
   prove the kernel path and metadata are correct.

When debugging HIP illegal memory access:

```bash
export AMD_SERIALIZE_KERNEL=3
export HIP_LAUNCH_BLOCKING=1
export TORCH_SHOW_CPP_STACKTRACES=1
```

Read the first synchronous Python/C++ stack. Do not trust NCCL watchdog stacks alone.

## Spec Decode Enablement

Speculative decoding adds both target-side and draft-side requirements.

Target requirements:

- Expose target hidden states needed by the draft model.
- Provide SGLang-facing methods such as `set_eagle3_layers_to_capture(...)` when SGLang expects them.
- Pass aux hidden states through `LogitsProcessor` so the draft worker receives them.
- Handle target verify metadata explicitly. Query length is often draft token count, not full sequence length.

Draft requirements:

- Register draft architecture names to ATOM-backed wrappers when the draft model is ATOM-owned.
- Build or adapt draft KV cache ownership. Decide whether draft uses SGLang KV pools, target-owned proxy pools, or ATOM independent draft pools.
- Implement SGLang draft worker contracts: embed/head sharing methods, `hot_token_id`, `load_lm_head_from_target`, logits processing, and forward signatures.
- Preserve ATOM model semantics: use `compute_logits()` instead of raw `lm_head` when needed.

Spec mode checklist:

- `DECODE`: one query per request unless the algorithm says otherwise.
- `TARGET_VERIFY`: multiple draft tokens per request; needs custom masks or unified verify metadata.
- `DRAFT_EXTEND`: draft model extends its own KV cache; do not route through ordinary prefill blindly.
- `DRAFT_EXTEND_V2`: fixed draft token count per request; use SGLang's v2 metadata contract.
- `IDLE`: preserve dummy shapes and avoid real kernel work.

For each mode, identify the native ATOM spec-decode path before selecting kernels. The plugin may use SGLang's mode names and scheduler state, but kernel choice should follow the ATOM target/draft implementation.

Before changing kernels, identify the SGLang speculative protocol in use.

- Confirm whether the server is running Spec V1 or Spec V2 from logs and runtime
  source. For Spec V2, expect logs such as `Spec v2 is enabled by default...`
  and runtime classes such as `EAGLEWorkerV2`,
  `EagleVerifyInputV2Mixin.prepare_for_v2_verify()`, and
  `EagleDraftInputV2Mixin.prepare_for_v2_draft()`.
- In Spec V2, some fields are allocation-oriented rather than token-layout
  truth. For example, `out_cache_loc` may be a preallocated draft cache region
  (`bs * topk * num_steps`) rather than the exact row count consumed by the
  current forward.
- In `TARGET_VERIFY`, verifier KV writes are sized by `spec_info.draft_token_num`
  slots assigned by `assign_extend_cache_locs_func`; do not blindly trust
  prefill-style `extend_seq_lens`.
- In `DRAFT_EXTEND`, first determine whether SGLang is presenting fixed-width
  draft rows or compact accepted-token rows, then translate all token-level
  tensors to the same contract before calling ATOM kernels.

## Spec Decode Layout Contracts

Speculative decoding often has two valid token layouts. Never mix them.

- **Fixed-width tree layout**: `bs * num_draft_tokens`. This is common in
  `TARGET_VERIFY`, tree construction, and verifier-side draft token buffers.
- **Compact accepted-token layout**: `sum(accept_lens)`. This is common when
  `DRAFT_EXTEND` writes the accepted path back into the draft KV cache for the
  next iteration.

Core invariant:

`DRAFT_EXTEND` token-level tensors must all agree on either fixed-width tree
layout or compact accepted-token layout. Do not compact one tensor while leaving
another in fixed-width layout.

For `DRAFT_EXTEND` / `DRAFT_EXTEND_V2`, check these tensors together:

- `input_ids`
- `hidden_states`
- `positions`
- `out_cache_loc`
- `extend_lens`
- `extend_num_tokens`
- `seq_lens`
- `qo_indptr`
- `kv_indptr`
- `custom_mask` / `mask_indptr`
- `max_q_len`
- `max_kv_len`
- `select_index`

If `input_ids` is compacted by `accept_lens`, then `hidden_states` and
`out_cache_loc` must be compacted the same way. `extend_lens` must become
`accept_lens`, `extend_num_tokens` must become `sum(accept_lens)`, and any
post-extend `select_index` must be based on the compact/ragged layout, for
example `cumsum(accept_lens) - 1`.

Sparse MLA indexer metadata must be translated as a batch contract, not patched
field-by-field.

- Identify the indexer's KV owner first: SGLang token pool, ATOM proxy pool, or
  independent draft pool. Use that owner to build block tables and slot mappings.
- In `TARGET_VERIFY`, derive query rows from `spec_info.draft_token_num`, not
  from `extend_seq_lens`. The block table should insert verifier draft slots at
  prefix `seq_lens`.
- In `DRAFT_EXTEND`, do not cap or compact based only on `out_cache_loc`.
  `out_cache_loc` may be preallocated wider than the active rows in Spec V2.
  Confirm `input_ids`, `hidden_states`, `positions`, `extend_lens`,
  `out_cache_loc`, and the attention metadata all describe the same layout.
- If CPU mirror lengths exist (`extend_seq_lens_cpu`, `extend_prefix_lens_cpu`,
  `seq_lens_cpu`), prefer them for host-side planning. Avoid reading GPU tensors
  back on hot paths or inside graph capture.
- Metadata tensors passed to AITER top-k / gather kernels should be `int32` and
  contiguous (`block_table`, `cu_starts`, `cu_ends`, per-token request ids).
  `int64` metadata may work accidentally in eager code and fail in cuda graph
  or custom kernels.

Remember the `accept_lens` convention:

- `accept_lens` includes the bonus token.
- The number of correct draft tokens is `accept_lens - 1`.
- The accepted path length written into draft KV is `accept_lens`, not
  `num_draft_tokens`.

Padding slots are not harmless. If fixed-width padding enters attention or KV
write paths as real tokens, it can cause:

- bogus token ids such as `0`
- hidden norm becoming `0`
- residual norm becoming `inf` or `nan`
- next-step draft logits collapsing
- accept length staying near bonus-only (`~1.0`)

When debugging low acceptance, log the layout state before tuning kernels:

- `accept_lens`
- `next_token_ids`
- `select_index`
- `input_ids.shape` and a token sample
- `hidden_states.shape` and per-row norm
- `positions`
- `out_cache_loc.shape` and a slot sample
- `extend_lens` and `extend_num_tokens`
- `qo_indptr` and `kv_indptr`
- `max_q_len` and `max_kv_len`
- draft model midlayer output norm and residual norm
- draft logits top-1 / top-k

Compare against the native ATOM proposer when possible. For EAGLE-style
drafting, native ATOM may run an incremental accepted-token path, while SGLang
may represent the same phase as a fixed-width tree. The plugin must translate
SGLang's batch representation into the ATOM execution contract before calling
ATOM attention or model kernels.

## Spec Decode Debugging

Spec decode bugs are usually semantic mismatches across target/draft, eager/graph,
or SGLang/ATOM ownership. Do not start with parameter sweeps. First locate the
first divergence.

Before patching, confirm the actual runtime source from inside the serving
container:

```bash
PYTHONPATH=/path/to/atom python3 - <<'PY'
import inspect
from sglang.srt.model_executor.model_runner import ModelRunner
print(inspect.getfile(ModelRunner))
print(inspect.getsource(ModelRunner._forward_raw))
PY
```

Check the real graph runner path too. Some SGLang versions use
`ModelRunner.graph_runner` / `sglang.srt.model_executor.cuda_graph_runner`, while
newer trees may use `decode_cuda_graph_runner`. Patching the wrong path silently
does nothing.

Use a deterministic short prompt first:

```json
{"messages":[{"role":"user","content":"What is 2+2? Answer with only the number."}],"temperature":0,"max_tokens":8}
```

Validation notes:

- Treat accept rate as a draft/target agreement signal, not as correctness.
  Always check finish reason, extracted answer, and a few raw outputs.
- For reasoning-capable chat models, fix the intended output mode during
  evaluation. A model can be numerically correct but fail extraction if it
  emits long thinking text or never reaches a concise final answer.
- Know where defaults are applied. Some serving stacks support server-side
  chat-template defaults; others require request-level fields such as
  `chat_template_kwargs`. Do not assume a recipe flag, server arg, and eval
  harness arg are equivalent.

When comparing eager vs cuda graph, compare the same request, same forward step,
same TP rank, and same token row. Include `tp_rank` in any JSONL debug output;
cross-rank comparisons are misleading.

Record compact signatures instead of long logs:

- batch inputs: `input_ids`, `positions`, `out_cache_loc`, `seq_lens`
- backend metadata: `qo_indptr`, `kv_indptr`, `mask_indptr`
- `custom_mask` row counts
- hidden `finite`, `norm`, `sum8`, `absmax8`
- logits `top_idx` / `top_val`
- accept length/rate

Use symptoms to choose the first stage to inspect:

- **No-spec output is bad**: start with target model loading, chat template,
  tokenizer, target attention, and target logits. Spec decoding is not the
  first suspect.
- **No-spec is good, spec output is globally wrong**: suspect `TARGET_VERIFY`
  first, especially verifier query width, masks, logits slicing, and graph
  replay metadata. Wrong verifier logits can accept or reject the wrong tokens
  even when the draft model is reasonable.
- **Only rows after row 0 are wrong**: suspect multi-token verifier layout:
  `draft_token_num`, tree width, `qo_indptr`, `custom_mask`, output buffer row
  count, or capture-time launch shape.
- **Accept rate is very low but target output remains correct**: suspect draft
  loading, draft logits, draft hidden-state handoff, or `DRAFT_EXTEND` state
  update. Verify draft top-k before changing target verify.
- **Accept rate is high but accuracy is bad**: do not trust acceptance alone.
  Inspect raw output, finish reason, target verify predictions, and accepted
  token ids. High acceptance can also mean verifier/draft agree on the wrong
  layout.
- **Accuracy drops only on long prompts or GSM8K**: suspect prefill/extend
  metadata, sparse indexer block tables, context-length-dependent masks, or
  chat template output mode before blaming short-prompt target quality.
- **Crash only under cuda graph**: suspect capture-time static shape, workspace,
  or graph buffer mismatch. Reproduce eager first, then compare capture and
  replay metadata for the same request.
- **HIP illegal memory appears in `set_stream`, `torch.zeros`, or sampling**:
  treat that stack as a synchronization exposure point. The real write may have
  happened in the preceding target verify, draft extend, attention, or custom
  kernel stage.

Localize by pipeline stage before changing code:

1. **Target prefill / no-spec decode**
   - Goal: prove the target model and tokenizer/template path are sane without
     draft interference.
   - Check: short deterministic prompts, stop reason, final text, and target
     logits top-1 on the last prompt row.
   - Log: `forward_mode`, `input_ids.shape`, `positions.shape`, `seq_lens`,
     hidden finite/norm after selected layers, final logits top-k.
   - If this fails, do not debug speculative decoding yet.

2. **Draft loading and first draft forward**
   - Goal: prove the draft model is constructed from the right config and
     weights before judging accept rate.
   - Check: unloaded parameter names, quant/exclude decisions for draft-only
     modules, embed/head sharing, and `spec_info.hidden_states` shape.
   - Log: draft `atom_config.model`, `hf_config.model_type`, layer prefix,
     quant dtype/type for key projections, draft input ids/positions/hidden
     shapes, draft logits top-k.
   - If logits are random or accept is near zero from the first step, inspect
     loading before attention kernels.

3. **Target verify**
   - Goal: prove target verifies the draft tree with the intended row layout.
   - Check: `draft_token_num`, `retrieve_index`, custom mask shape, target
     verify hidden/logits row count, and which rows feed `LogitsProcessor`.
   - Log: `target_predict` vs `candidates` for row 0, verifier logits top-k per
     draft position, `qo_indptr`, `kv_indptr`, `mask_indptr`, `max_q_len`, and
     `max_kv_len`.
   - If row 0 is correct and later rows diverge, suspect tree width, query
     length, mask capacity, or graph capture launch shape.

4. **Accept / sample**
   - Goal: separate bad verifier logits from bad acceptance bookkeeping.
   - Check: `predict`, `accept_index`, `accept_lens`, `accept_token_num`, bonus
     token convention, and final selected token ids.
   - Log: first request's candidates, target predictions, accepted indices, and
     accepted output ids. Keep this low-volume and env-gated.
   - If logits and candidates match but accept is low, inspect retrieve/accept
     indices and accepted-token compaction.

5. **Draft extend after accept**
   - Goal: prove accepted tokens are written into the draft KV/hidden state with
     one consistent layout.
   - Check together: `accept_lens`, `input_ids`, `hidden_states`, `positions`,
     `out_cache_loc`, `extend_lens`, `extend_num_tokens`, and any `select_index`.
   - Log: token row count, KV slot row count, per-row hidden norm before/after
     MTP block, sparse indexer top-k shape, and draft logits for the next step.
   - If the next draft step collapses, look for padding tokens treated as real
     tokens, stale hidden rows, or mismatched compact/fixed-width layouts.

6. **Attention metadata / sparse indexer**
   - Goal: prove SGLang batch fields were translated into ATOM kernel metadata.
   - Check: KV owner, page size, block table dtype/shape, slot mapping shape,
     query ranges, request ids per token, and whether metadata matches the
     active token rows rather than an allocation buffer.
   - Log: metadata shapes and dtypes first. Only log tensor values with small
     CPU mirrors or outside graph capture.
   - If a custom kernel fails, first ask whether native ATOM would use the same
     kernel with the same layout and metadata.

7. **Cuda graph replay**
   - Goal: prove capture-time static shapes match runtime speculative shapes.
   - Check: captured `bs`, `draft_token_num`, `max_q_len`, `max_query_len`,
     workspace size, custom mask capacity, and output buffer row count.
   - Log: capture-time and replay-time metadata signatures for the same request.
   - If eager passes and graph fails, prioritize launch shape/static buffer
     mismatch over model weight or sampling changes.

Useful triage patterns:

- **row0 correct, rows1+ wrong**: prioritize speculative multi-token shape
  semantics: `draft_token_num`, `num_tokens_per_bs`, `max_q_len`,
  `max_query_len`, `qo_indptr`, and capture-time kernel launch shape.
- **NaNs or binary-looking output**: check custom-mask capacity/staging,
  attention output finite/norm, hidden finite/norm by layer, output buffer
  completeness, and whether an env-gated read/clone changes behavior.
- **hidden matches but logits differ**: check LM head, logits processor, output
  slicing, and `next_token_logits_buffer` reuse.
- **logits match but accept is low**: check verifier-side `draft_token`,
  `retrieve_index`, `accept_index`, accepted-token compaction, and KV
  eviction/copy.

For layer localization, bisect with compact signatures:

1. Compare selected post-layer hidden states: `0,1,2,4,8,16,24,last`.
2. Once a range diverges, instrument inside that block:
   - after input norm
   - after attention
   - after post-attention norm
   - after FFN/MoE
3. Keep instrumentation env-gated and remove it after the fix unless it is a
   reusable low-noise diagnostic.

Cuda graph-specific checklist:

- Confirm logs show the intended mode running with `cuda graph: True`.
- Correct replay tensor values are not enough. Capture-time shape, launch grid,
  `max_q_len`, `max_query_len`, `max_seq_len`, and static buffer sizes must cover
  runtime speculative shapes.
- If replay metadata is correct but graph output is wrong, inspect capture-time
  kernel launch shape and workspace.
- Avoid host-side tensor construction or GPU-to-CPU synchronization inside
  capture paths. Patterns such as `torch.tensor(list, device=device)` and
  `tensor.detach().cpu()` can fail with `hipErrorStreamCaptureUnsupported`.
  Build metadata from device tensors or use SGLang's CPU mirror fields before
  entering graph capture.
- Keep debug instrumentation capture-aware. Env-gated logs that call `.cpu()`,
  `.tolist()`, `torch.cuda.synchronize()`, or host-side tensor construction can
  create failures that do not exist in the real path.
- Validate in this order: no-spec baseline, MTP eager, target/draft cuda graph
  capture, short deterministic prompts, then workload evaluation. Do not debug
  graph replay before the same request is correct in eager.

MiniMax-M3 EAGLE3 lesson: target-verify graph capture once used
`max_query_len=1`, but runtime had `draft_token_num=4`. This captured sparse
attention work for only row0; rows1+ diverged. The minimal fix is:

```python
if is_stream_capturing and forward_mode.is_target_verify():
    max_query_len = spec_info.draft_token_num
```

HIP illegal-memory debugging should locate the first synchronous failing kernel,
not the later cleanup stack.

- Reproduce with the same workload that fails; changing `max_gen_toks`,
  concurrency, cuda graph, or request formatting can hide the bug.
- Use `HIP_LAUNCH_BLOCKING=1` and `TORCH_SHOW_CPP_STACKTRACES=1`; add
  `AMD_SERIALIZE_KERNEL` only if the runtime accepts the value in that container.
- Treat stacks in `torch.cuda.set_stream`, `torch.zeros`, or NCCL watchdog as
  exposure points unless the preceding synchronized stack proves they are the
  first failing operation.
- Place synchronization probes after individual custom kernels only
  temporarily. Remove them before final validation because they can change
  scheduling and capture behavior.
- If an error appears in verifier sampling after target verify forward, suspect
  the preceding target-verify graph replay, attention metadata, or output buffer
  writes before changing sampling code.

## Parallelism

Validate every model in the intended parallelism mode.

Tensor parallelism:

- Use ATOM TP-aware layers and weight loaders.
- Check embedding/lm_head sharing across target and draft.
- Check all-reduce fusion assumptions and whether SGLang performs an extra gather.

Data parallelism and DP attention:

- Generate correct `ParallelConfig` from SGLang ranks.
- Ensure DP metadata is present in ATOM forward context.
- Avoid hidden CPU/GPU synchronizations in graph capture or hot paths.

Expert parallelism:

- Keep MoE ownership in ATOM.
- Verify EP/TP groups match ATOM kernels and AITER collectives.
- Check shared experts and all-to-all dispatch buffers.

Pipeline parallelism:

- Preserve `IntermediateTensors` contracts.
- Ensure aux hidden states and speculative outputs only exist on ranks where they are valid.
- Do not assume first/last rank modules exist on every rank.

## Minimal Launch Template

```bash
export CUDA_VISIBLE_DEVICES=0,1,2,3
export PYTHONPATH=/home/qichu_qle/zhiwei/dsv4/atom${PYTHONPATH:+:${PYTHONPATH}}
export SGLANG_PLUGINS=atom_sglang
export SGLANG_EXTERNAL_MODEL_PACKAGE=atom.plugin.sglang.models
export SGLANG_EXTERNAL_MM_PROCESSOR_PACKAGE=atom.plugin.sglang.models
export SGLANG_USE_AITER=1
export SGLANG_AITER_FP8_PREFILL_ATTN=0
export ATOM_FORCE_ATTN_TRITON=1

python3 -m sglang.launch_server \
  --model-path "$MODEL" \
  --trust-remote-code \
  --tensor-parallel-size "$TP" \
  --attention-backend aiter \
  --disable-radix-cache \
  --disable-cuda-graph
```

Add model-specific flags only after the basic target path loads and a short request works.

Add speculative decoding only after the target path is stable:

```bash
  --speculative-algorithm EAGLE3 \
  --speculative-draft-model-path "$DRAFT" \
  --speculative-num-steps 3 \
  --speculative-eagle-topk 1
```

## Debug Checklist

For MTP/EAGLE-specific phase contracts, acceptance analysis, loader gates, and
staged speculative CUDA Graph work, use the sibling
`sglang-atom-mtp-enablement` skill.

- Confirm SGLang imports `/app/sglang`, not a stray workspace checkout, unless intentionally testing workspace SGLang.
- Confirm ATOM imports the intended source tree via `PYTHONPATH`.
- Confirm `atom_sglang` general plugin is loaded before server args.
- Confirm SGLang model registry resolves to ATOM wrapper classes.
- Confirm ATOM model class is used for both target and draft when intended.
- Confirm `load_weights()` is ATOM-owned.
- Confirm load logs do not report real unloaded parameters or dropped checkpoint tensors.
- Confirm target and draft checkpoint paths are separate when spec decode is enabled.
- Confirm target wrapper captures aux hidden states for EAGLE3.
- Confirm draft architecture is ATOM-backed when the design requires ATOM modeling.
- Confirm attention metadata matches the kernel actually called.
- Compare any kernel failure with native ATOM dispatch before patching.
