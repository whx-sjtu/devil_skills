---
name: sglang-atom-mtp-enablement
description: "Enable, debug, or optimize MTP/EAGLE speculative decoding for an ATOM-backed model in SGLang. Use when adding a target/draft model pair, diagnosing low draft acceptance, translating TARGET_VERIFY or DRAFT_EXTEND metadata, comparing native ATOM with full_attention_backend.py, handling continuous batching or TP, isolating long-context sparse-attention regressions, scoping model-family routing, or staging speculative CUDA Graph support."
---

# SGLang + ATOM MTP Enablement

Chinese companion for learning and review: [SKILL.zh-CN.md](SKILL.zh-CN.md).
This `SKILL.md` remains the canonical discovery and execution source.

## Goal

Enable an ATOM-backed MTP/EAGLE model under SGLang while preserving both
frameworks' ownership:

- SGLang owns requests, batching, filtering/merging, speculative tree state,
  official `spec_info`, sampling, and KV-slot allocation.
- ATOM owns target/draft modeling, weight loading, model semantics, native
  attention/MoE kernels, and model-local KV ABI requirements.
- The plugin translates the current SGLang forward into the ATOM execution
  contract. It must not recreate native ATOM's scheduler inside SGLang.

Success means more than a server that generates text:

```text
target quality is correct without speculation
target and draft weights are complete
draft intermediate outputs and logits are sane
MTP eager accuracy and acceptance are healthy
continuous batching preserves per-request identity
TP ranks agree on scheduler-visible verify results
CUDA Graph matches the frozen eager baseline
```

## Non-Negotiable Invariants

### Current Forward State Is Authoritative

Build every ATOM `AttentionMetaData` object from the current
`ForwardBatch`, current SGLang pools, and static model config:

$$
M_t = f(B_t, P_t, C)
$$

where $B_t$ is the current `ForwardBatch`, $P_t$ is the current pool state, and
$C$ is static model configuration. Never define production behavior as:

$$
M_t = \operatorname{update}(M_{t-1}, \text{private handoff})
$$

SGLang may filter, merge, compact, reorder, or preallocate between forwards.
Native ATOM metadata evolution therefore cannot be copied mechanically into the
plugin.

Use current fields such as:

```text
forward_mode
batch_size
seq_lens / seq_lens_cpu
positions
req_pool_indices
out_cache_loc
extend_seq_lens / extend_prefix_lens
official spec_info fields
```

`ForwardBatch` supplies current per-forward values. Resolve runtime pools from
their current owner as described in the next section; do not assume they are
batch fields.

Do not:

- hand an ATOM metadata object from target verify to draft extend/decode;
- attach plugin-private dynamic fields to `spec_info` to shadow scheduler state;
- infer a defensive batch width with `min(...)` and silently truncate
  inconsistent tensors;
- treat allocation capacity as the active token layout;
- copy a whole SGLang worker lifecycle when a per-forward translation hook is
  sufficient.

If an algorithm truly needs persistent state that SGLang does not expose, make
it an explicit scheduler-integrated state with defined create/filter/merge/free
and graph-staging behavior. It still must not be hidden inside ATOM attention
metadata.

### Current `ForwardContext` Owns Runtime Objects

Resolve pool ownership from the imported runtime API. In current
post-pool-migration SGLang, the active `ForwardContext.attn_backend` is the
runtime owner; legacy versions may differ. EAGLE may switch the active backend
between target, draft-extend, and individual draft-decode substeps. Resolve
these objects for every forward:

```text
current ForwardContext
  -> current attention backend
  -> current token_to_kv_pool
  -> current req_to_token_pool
```

Do not cache a previous backend or pool on `ForwardBatch`, preserve the first
injected pool, or use a process-global "last metadata" object as an ownership
bridge. A compatibility fallback to legacy batch fields is acceptable only
when the imported SGLang version and caller contract are proved.

For every role and substep, assert that the resolved backend, pool pair, KV
layout, and metadata producer belong to the same runtime path. An apparently
valid pool from the wrong substep is more dangerous than a missing field
because it can silently corrupt KV reads.

### Target and Draft Are Separate Enablements

A healthy target model proves nothing about the draft model. Verify separately:

```text
checkpoint and hf_config
architecture registration and wrapper
prefix and weight-name mappings
quant config and excludes
embedding / lm_head sharing contract
attention class and KV ownership
compute_logits semantics
graph support
```

### Route by Capability, Not Family Name

Shared architecture names and `model_type` values are not sufficient routing
contracts. A sibling model may use the same target class while lacking MTP,
IndexShare, sparse-attention, or graph-layout features required by the new
adapter.

Define a positive capability predicate from the smallest stable config
contract, for example:

```text
base architecture matches
and required MTP layer/config exists
and required model-family capability fields exist
  (for example, IndexShare/DSA fields for GLM-5.2)
and incompatible sibling signature is absent
```

Add no-GPU positive and negative routing tests. The positive model must select
the new wrapper/backend; each sibling and non-MTP variant must retain its old
path. Never broaden a global adapter, cache view, or graph hook solely because
one model in the family needs it.

### Accuracy and Acceptance Are Independent Gates

High acceptance does not prove correctness, and correct target output can hide
a broken draft path. Track both final output quality and draft agreement.

SGLang `accept_lens` includes the bonus token. For $N$ forwards and $K$ proposed
draft tokens per request, where $K$ excludes the guaranteed bonus token:

$$
\text{draft acceptance}
=
\frac{\sum_{i=1}^{N}(\text{accept\_lens}_i-1)}{N K}
$$

Also report mean accept length and the histogram of accepted draft tokens. A
value of `0.58` is 58%, not 0.58%.

## Enablement Workflow

Follow the gates in order. Do not move forward while an earlier gate is broken.

### Gate 0: Freeze Runtime Facts

Record:

```text
ATOM source path, branch, and commit
SGLang imported source path, branch, and commit
target and draft checkpoints
target and draft HF architectures
Spec V1 or V2 and runtime worker classes
num_steps, draft_tokens, topk, sampling settings
TP/DP/EP/PP, KV dtype, page size
prefix/radix cache mode
eager or CUDA Graph and graph stages
quant configs and online-quant artifacts
prompt/template, stop rules, workload, concurrency
```

Confirm imported runtime files with `inspect.getfile()`. Do not infer runtime
source from the workspace directory.

Also record the worktree role and delta:

```text
golden eager reference | current experiment | main migration | sibling control
HEAD, merge base, dirty files, and product commits under test
expected runtime import precedence and container mount paths
artifact directory and exact launch command
```

Directory names are not evidence of ancestry or baseline age. Before a long GPU
run, verify `git rev-parse HEAD`, the imported Python files, and the candidate
diff. Keep a recoverable ref before rebases or ownership refactors.

### Gate 1: Prove Target Without MTP

Run deterministic no-spec eager requests first. Validate:

- tokenizer and chat template;
- target ATOM wrapper and model class;
- target weight coverage;
- prefill and multi-step decode;
- target attention class and actual kernel route;
- final text, finish reason, and workload accuracy.

If no-spec output is wrong, stop. MTP metadata is not the first suspect.

### Gate 2: Prove Weight Coverage Before Attention

Treat loading as a correctness test, not startup noise.

For target and draft separately:

- list unloaded destination parameters;
- list dropped checkpoint tensors after all name mappings;
- classify every missing tensor as expected derived/placeholder or a real
  parameter;
- verify embeddings, norms, lm heads, projections, routed/shared experts, and
  quant scales;
- compare any optimized loader with known-correct full checkpoint traversal.

For fused routed experts, verify final materialized weights such as
`w13_weight` and `w2_weight`. A shard pre-filter can accidentally discard source
tensors before packed expert mapping reconstructs the destination parameter.

Add low-volume component probes around the first draft block:

```text
input projection / fused input output
attention output
MoE/expert output
post-allreduce hidden
final norm
logits top-k
```

Check finite status, shape, norm, and a compact checksum. Exact zero where a
trained component should be nonzero is a loader or dispatch alarm.

Do not interpret attention A/B experiments until this gate passes. If both
variants share a broken loader, their relative results cannot identify the
attention root cause.

### Gate 3: Enable the Draft Model Contract

Register the draft architecture to an ATOM-backed wrapper when ATOM owns it.
Implement the SGLang worker-facing contract deliberately:

```text
forward(input_ids, positions, batch, hidden_states...)
compute_logits()
set_embed() / set_embed_and_head()
load_lm_head_from_target, if valid
hot-token or replicated-vocab behavior, if required
target auxiliary-hidden consumption
```

Do not call raw `lm_head` when native ATOM applies a norm, shared head, fused
logic, or vocabulary mapping in `compute_logits()`.

For EAGLE3/NextN, verify:

- captured target layer ids and tensor order;
- packed-token and per-request row selection;
- pre-logits norm semantics;
- target-hidden versus draft-hidden chain semantics;
- position offsets;
- embedding/head replication or sharing across TP.

### Gate 4: Choose the Attention Design

Prefer native ATOM attention reuse:

```text
SGLang ForwardBatch and pools
  -> plugin current-forward metadata bridge
  -> native ATOM model-side attention
  -> native ATOM kernels
```

Use `full_attention_backend.py` as a compatibility path when native reuse is not
yet expressible, or as a controlled A/B baseline. The `full` name does not imply
dense attention; confirm whether it dispatches sparse MLA, absorbed MLA, or the
same lower-level kernel.

For either design, log actual runtime types for target and draft:

```text
runner base backend
multi-step draft backend and per-step backends
draft-extend backend
model-side attention module
actual compute method / kernel family
```

Do not infer compute ownership from a backend registration line alone.

Before editing, complete this matrix for every active phase:

| Phase | Scheduler/worker owner | Control backend | KV owner/layout | Metadata producer | Model-side attention | Graph runner |
| --- | --- | --- | --- | --- | --- | --- |
| Target prefill/decode |  |  |  |  |  |  |
| Draft prefill/decode |  |  |  |  |  |  |
| Target verify |  |  |  |  |  |  |
| Draft extend |  |  |  |  |  |  |

If one row has mixed or unknown ownership, resolve it before introducing a
sidecar metadata object. Numeric parity in a sidecar does not help when the
model frontend consumes a different backend-owned object.

When comparing native reuse and full backend:

1. Hold commits, weights, wrapper, workload, graph mode, and sampling fixed.
2. Switch one role or phase at a time.
3. Verify runtime routing before measuring acceptance.
4. If both fail identically, inspect their shared dependencies.
5. If full works and native fails, restore native prefill, decode, and extend
   one phase at a time to find the first bad translation.

### Gate 5: Prove MTP Eager by Phase

Use eager mode with graph, compile, and large dumps disabled unless needed.
Trace the pipeline in this order:

```text
target prefill / decode
  -> target auxiliary hidden
  -> draft prefill / first proposal
  -> draft decode substeps
  -> target verify
  -> accept and sample
  -> draft extend of accepted path
  -> next iteration
```

Find the earliest divergent stage. Final acceptance is a symptom, not a
location.

## Per-Phase Metadata Contracts

### Draft Prefill and Decode

Derive each substep from the current draft `ForwardBatch`:

- committed length: current `seq_lens`;
- substep context: committed length plus the explicit current substep contract;
- positions: current model inputs, including any model-defined RoPE offset;
- request rows: current `req_pool_indices`;
- KV mapping: current request/token pools and SGLang-assigned slots;
- batch width: `forward_batch.batch_size`.

Do not let a stale request row survive filter or merge. Assert that all
per-request fields have the authoritative batch width.

### Target Verify

`TARGET_VERIFY` is not ordinary prefill merely because a runtime helper reports
`is_prefill()`.

Build from current verify state:

```text
batch width = forward_batch.batch_size
query/tree width = official spec_info.draft_token_num
positions = current verify positions
KV writes = current out_cache_loc
request mapping = current req_pool_indices and pools
mask/retrieve layout = current official verify fields
```

Verify hidden/logit row count, custom mask capacity, `qo_indptr`, `kv_indptr`,
retrieve indices, and which rows feed acceptance.

### Accept and Sample

Separate verifier correctness from bookkeeping. Compare:

```text
draft candidates
target predictions
retrieve_index
accept_index
accept_lens
selected output ids
bonus token
```

TP ranks must agree on scheduler-visible `predict`, `accept_lens`, and
`accept_index`. Compare post-collective results, not local debug argmax alone.

### Draft Extend

Determine the current SGLang layout before translating it:

- fixed-width tree rows, often `bs * draft_token_num`; or
- compact accepted rows, often `sum(accept_lens)`.

Do not infer the layout from the mode name alone; inspect the imported worker
and graph runner. In the validated EAGLE V2 `DRAFT_EXTEND_V2` fixed-width
contract, query rows remain `bs * K`. `accept_lens` selects the row
`request_id * K + accept_len - 1` after the forward and limits effective KV
visibility; it does not compact the captured query shape. Older or different
workers may use a compact contract, but then all token-level tensors must be
compacted together.

All token-level tensors must use the same layout:

```text
input_ids
hidden_states
positions
out_cache_loc
extend_lens / extend_num_tokens
select_index
qo_indptr / kv_indptr
custom_mask / mask_indptr
```

Never compact only a subset. Do not cap active rows from a preallocated
`out_cache_loc` buffer. Standard current `extend_prefix_lens` is valid input;
plugin-private previous-phase metadata is not.

For sparse MLA/indexer paths, derive prefix/context and sparse KV rows from the
same current positions and pools. Keep scheduler allocator page size distinct
from any ATOM sparse/index page size.

## Debugging Strategy

### Use the Cheapest Discriminating Check

Before each edit, state one falsifiable hypothesis and one check that could
disprove it. Change one semantic variable at a time.

Recommended order:

1. runtime source and route;
2. target no-spec output;
3. target/draft weight coverage;
4. first draft component outputs and logits;
5. target auxiliary-hidden and wrapper semantics;
6. speculative token layout and KV metadata;
7. accept/sample bookkeeping;
8. filter/merge and concurrency;
9. graph capture/replay;
10. performance optimization.

Do not start broad tensor dumps or parameter sweeps before these gates.

### Use a Cost Ladder and Stop-Loss Rule

Spend machine and engineer time in this order:

| Tier | Check | Typical purpose |
| --- | --- | --- |
| 0 | source/config/unit contract | routing, shapes, formulas, hook identity |
| 1 | load-only or one deterministic request | weights, runtime route, first divergence |
| 2 | focused phase A/B and structural boundary | isolate owner and graph stage |
| 3 | short fixed workload | acceptance distribution and concurrency |
| 4 | long-context semantic test | sparse/KV correctness |
| 5 | full accuracy and performance suite | release evidence only |

Do not spend a Tier 4 or Tier 5 run to answer a question that a Tier 0–2 check
can falsify. Each experiment must change one semantic variable and end in one
of four states: `proved`, `falsified`, `invalid because shared dependency was
broken`, or `superseded`. Revert falsified probes promptly. Do not stack another
fix on an ambiguous run.

When an A/B shares a loader, wrapper, graph guard, or runtime path that is later
shown broken, invalidate the attribution explicitly. Preserve the data only as
historical evidence, not as support for the selected implementation.

### Component Bisection

If first draft logits differ, compare compact signatures at ownership
boundaries:

```text
input embedding / fused input
pre-attention norm
attention output
post-attention residual
MoE output
post-reduce hidden
final norm
logits top-k
```

The first zero, non-finite, or large divergence identifies the owning component
more reliably than comparing final proposal tokens across independent runs.

### Stable Dump Protocol

When dumps are required:

- include request id, call id, phase, substep, and TP rank;
- add request begin/end boundaries;
- distinguish raw pre-shift IDs from actual model input IDs;
- dump the scheduler-visible post-collective state;
- rate-limit and isolate each run in a new directory;
- disable GPU-to-CPU dumps during graph capture;
- use the same prompt, workload, and request ordering for comparisons.

Cross-run token equality is not a universal oracle. Different bonus-token or
proposal histories can be valid even under greedy sampling. Prefer invariants,
same-forward component signatures, acceptance distributions, and final quality.

### Symptom Routing

| Symptom | First checks |
| --- | --- |
| No-spec target is wrong | target weights, template/tokenizer, target attention, logits |
| Draft component output is zero | missing weights, expert dispatch, quant mapping, collectives |
| First draft token is already poor | target hidden handoff, draft prefill, wrapper/norm, draft weights |
| First token good, later tokens poor | draft decode positions, context, KV slots, indexer metadata |
| First iteration good, post-reject poor | draft-extend layout, accepted-row selection, KV writes |
| Row 0 good, later rows bad | multi-token width, masks, indptr, output-buffer rows |
| Single concurrency good, multi bad | filter/merge ordering, request rows, pool tables, padding |
| Eager good, graph bad | static shapes, fixed-address buffers, replay staging, captured launch bounds |
| Acceptance high, accuracy bad | verifier layout, selected token ids, output extraction, target quality |

## CUDA Graph Enablement

Freeze a clean eager baseline before graph work. Disable large dumps and verbose
debug logs for performance runs.

Enable graph one stage at a time:

| Stage | Scope | Gate |
| --- | --- | --- |
| G0 | all eager | accuracy and acceptance baseline |
| G1 | target decode graph | no-spec decode matches G0 |
| G2 | draft decode graph | proposal substeps and acceptance match G0 |
| G3 | target verify graph | verify rows/masks, tokens, and accept histogram match |
| G4 | draft extend graph | selected rows, hidden/logits, and KV layout match |
| G5 | all supported graph paths | quality, acceptance, coverage, throughput |

If a cumulative stage fails, run draft decode, target verify, and draft extend
graph one at a time against the same eager reference. Environment variables and
launch flags are not proof that a stage is disabled. Require capture/replay
logs, runtime counters, or graph-runner identity evidence for the actual stage
matrix.

Graph rules:

- persistent tensors keep stable addresses;
- replay updates contents with `copy_`, not object replacement;
- capture bounds include verify/draft token width, not only request batch size;
- padding rows are initialized and excluded from real attention/KV writes;
- capture code avoids `.item()`, `.cpu()`, `.tolist()`, synchronization, and
  host construction from GPU values;
- graph metadata is still derived from current `ForwardBatch`, then staged into
  static buffers;
- eager and graph compare the same request, phase, row, rank, and workload.

Terminology note: `actual_bs` and `bucket_bs` below are documentation-local
aliases, not stable SGLang or ATOM API names. In the current SGLang decode graph
runner they correspond to `raw_bs = forward_batch.batch_size` and the padded
local `bs` selected from `capture_bs`. Historical GLM plugin experiments called
the first value `live_bs`; that name originated in a defensive workaround and
must not be treated as an official execution field.

Distinguish these dimensions explicitly:

```text
actual_bs              authoritative requests in this ForwardBatch
bucket_bs              selected captured request bucket
tokens_per_request     1 for decode, often K for verify/extend
actual token rows      actual_bs * tokens_per_request
bucket token rows      bucket_bs * tokens_per_request
capacity columns       maximum blocks/indices captured per request
active columns         runtime blocks/indices for this request
```

For multidimensional graph buffers such as `block_tables`, never flatten-copy a
runtime `[actual_bs, live_cols]` tensor into a captured
`[bucket_bs, capacity_cols]` tensor when row strides differ. Copy the active 2D
region, preserve captured row stride, and neutralize unused rows and columns.
Keep the public metadata view live-sized even when its backing storage is
graph-sized unless the kernel contract explicitly consumes the bucket.

Tail values are semantic, not merely padding. Define neutral values separately
for indptr tails, lengths, slot mappings, block tables, masks, and last-page
lengths. A value that avoids a shape error can still cause an illegal read or a
valid-looking wrong proposal.

An eager acceptance gap of a few percentage points from native ATOM is not
automatically a graph blocker when accuracy, component health, and acceptance
distribution are stable. Freeze it as the plugin baseline and require graph not
to regress it.

### Boundary and Long-Context Gates

Derive structural thresholds from the implementation rather than choosing only
round-number prompts:

```text
sparse top-k threshold
page and block-table column transitions
graph workspace/index capacity
maximum captured context
graph bucket transitions and batch shrink
```

For a threshold $T$, test just below, at, and just above it, for example
$T-8$, $T$, and $T+8$. Include at least two active requests so row-stride bugs
cannot hide behind row 0, plus a case where `actual_bs < bucket_bs`. For a 2048
sparse transition, useful probes include 2040, 2048/2056, and 2304 total tokens.

Use both kinds of evidence:

- deterministic fixed-token eager/graph comparison to expose the first
  divergent position;
- a long-context semantic task such as passkey retrieval to prove that graph
  does not merely reject more drafts or commit a wrong target token.

Short GSM8K prompts, clean HTTP responses, and finite logits do not close this
gate. Record the exact prompt/token hash so eager and graph consume the same
cases.

### Performance After Correctness

Do not attribute throughput differences while acceptance is in a different
regime. Low acceptance causes more verify cycles and can dominate TPOT and
output throughput. First align output-token counts and acceptance, then profile
kernel/scheduler overhead.

Treat graph bucket expansion as a memory/startup/latency tradeoff. Measure
capture time and per-GPU memory as well as mean and tail latency; do not copy a
large bucket list from another model by default. Prefer a few buckets around the
expected concurrency or stage-specific lists when they provide the same tail
benefit.

## Model-Family Playbooks

Use the common gates above for every model. The following chapters add
family-specific contracts; they do not replace target no-spec, weight coverage,
eager acceptance, graph isolation, or long-context validation.

Select a chapter from runtime config and implementation capability, not the
marketing model name:

| Family | Typical target/draft architecture | Distinguishing contract | First family-specific proof |
| --- | --- | --- | --- |
| DeepSeek-R1 / V3 family | `DeepseekV3ForCausalLM` / `DeepseekV3ForCausalLMNextN` | standard DeepSeek MTP over MLA; optional sparse indexer by config | checkpoint/global layer ids are separated from draft-local KV ids |
| DeepSeek-V4 | `DeepseekV4ForCausalLM` / `DeepseekV4ForCausalLMNextN` | mHC hidden ABI plus SWA/CSA/HCA proxy cache state | hidden shape and every proxy cache view match native ATOM |
| GLM-5.x MTP | GLM DSA target / `GlmMoeDsaForCausalLMNextN` | DSA sparse MLA plus layer and iteration IndexShare | capability predicate, index ownership, and sibling isolation pass |

If a checkpoint shares an architecture name but does not satisfy the chapter's
distinguishing contract, remain on the generic flow or add a new chapter. Do not
force the closest family path.

### DeepSeek-R1 / DeepSeek-V3 Family

#### Recognition and Variants

Treat `DeepseekV3ForCausalLMNextN` as the SGLang-facing draft architecture and
ATOM `DeepSeekMTP` as the draft implementation. Determine from config whether
the target is classic MLA or a V3-family sparse-MLA/indexer variant. The
presence of `index_topk` or indexer fields adds sparse metadata and boundary
gates; it must not be inferred from the R1/V3 product label.

The draft may come from:

- MTP layers appended to the target checkpoint; or
- a standalone NextN checkpoint with local layer names and its own quantization
  metadata.

Record which form is active before loading or comparing weights.

#### Layer Identity and KV Ownership

ATOM keeps checkpoint/global MTP layer numbering so weight remapping can find
layers after the target stack. SGLang allocates the draft KV cache with
draft-local layer ids `0..num_nextn_layers-1`. Preserve both identities:

```text
parameter prefix / checkpoint mapping -> global target+MTP layer id
runtime attention and KV binding      -> draft-local layer id
```

Retag only runtime attention/indexer/cache ids. Do not rename parameter prefixes
to local ids after model construction. For a standalone NextN checkpoint, map
its local checkpoint layer names to the expected global MTP layer names during
loading, then bind runtime cache ids locally.

Prove for every draft layer:

- the expected checkpoint tensors loaded into the global parameter prefix;
- the attention and optional indexer use the matching draft-local KV entry;
- target and draft do not accidentally address the same layer slot unless the
  runtime contract explicitly shares that storage.

#### Draft Model Contract

Verify the draft-local configuration separately from the target:

```text
draft checkpoint path
num_nextn_predict_layers and global layer offset
draft quantization metadata and packed-module mappings
embed/lm_head ownership or sharing
shared-head norm and compute_logits semantics
2D target-hidden shape and row layout for each phase
```

Do not use raw `lm_head(hidden)` if `DeepSeekMTP` uses a shared-head norm or
another model-local logits contract. If target embedding/head weights are
installed into the draft, verify the replacement on every MTP layer and all TP
ranks.

For sparse V3-family variants, add indexer weight/scale coverage and sparse
KV metadata to this chapter's gates. For classic MLA, do not enable a sparse
bridge just because the shared `deepseek_v2` implementation contains one.

#### Fastest Diagnostic Order

1. Confirm target no-spec and the exact target/draft checkpoint form.
2. Compare loaded destination parameters, especially MTP layer prefixes,
   experts, projections, shared norm/head, and quant scales.
3. Assert global parameter ids and draft-local runtime ids for every MTP layer.
4. Probe first draft input, attention output, MoE output, normalized logits, and
   proposal id in eager mode.
5. Only for sparse variants, validate indexer output and the threshold boundary.
6. Stage target verify and draft extend graphs after eager acceptance freezes.

#### Additional Release Gates

- target-embedded and standalone-NextN checkpoint forms pass when both are
  supported;
- a multi-layer NextN configuration proves layer-id mapping beyond layer 0;
- prefix/radix-cache on and off preserve draft-local KV binding;
- classic MLA and sparse-MLA configurations route to their own metadata paths;
- target/draft quant config differences do not silently inherit from the wrong
  checkpoint.

### DeepSeek-V4 Family

#### Recognition and Hidden ABI

DeepSeek-V4 MTP consumes pre-hc/mHC target hidden state, not the ordinary 2D
hidden contract alone. The model-side form is rank 3:

```text
[token_rows, hc_count, hidden_size]
```

A graph runner may stage the same data flattened as
`[token_rows, hc_count * hidden_size]`. Reshape only at the wrapper boundary and
assert that the flattened width is divisible by `hidden_size`. Apply flattening
or expansion only to the specific draft/draft-extend runner that owns that
buffer; broadening it to another graph stage can create a valid-shaped but
wrong broadcast.

Verify target hidden export before draft attention. A standard hidden norm or
finite logits do not prove the mHC dimensions or row order are correct.

#### Proxy KV and Stateful Attention Contract

SGLang owns token allocation, while the DeepSeek-V4 proxy pool exposes a raw
arena sliced into ATOM-native views. Depending on `compression_ratios`, these
include:

```text
per-layer SWA state
CSA (ratio 4) main KV and indexer state
HCA (ratio 128) main KV state
optional FP8 NoPE and BF16 RoPE companion views
full-to-SWA mapping and per-request state slots
```

Validate view sizes, dtypes, strides, layer order, and byte bounds against the
native ATOM builder. Bind target and MTP blocks to the current proxy pool and
reset request state slots from current scheduler metadata. Do not carry state
slot mappings from a completed or reordered request.

Keep these sizes distinct:

```text
SGLang allocator page/SWA bookkeeping size
ATOM attention window (currently model-defined, often 128)
SWA ring stride = attention window + max speculative steps
CSA/HCA compressed-entry capacity
```

The speculative suffix needs its own SWA ring slots. Using only the attention
window aliases draft and verified-token writes.

#### Graph and Kernel-Specific Risks

- Draft-extend graph must use the same SWA write semantics as native ATOM. On
  the validated path, the write is fused into QK norm/RoPE/cache processing;
  an additional standalone post-attention `swa_write` caused HIP illegal
  memory access.
- Keep target-verify and draft-extend graph metadata/buffers separate even when
  they share an initializer. Branch on the actual forward mode.
- Capture/replay must update positions, cache locations, sequence lengths,
  compressor/indexer state, and state-slot resets in fixed-address buffers.
- FP8 proxy layout support is architecture-dependent. Prove the current GFX
  kernel support or validate the intended BF16 fallback; do not assume a
  requested FP8 dtype means the native FP8 path is active.
- A late HIP error in all-reduce, sampling, or cleanup may expose an earlier
  SWA/compressor/indexer write. Isolate V4 attention stages before blaming the
  synchronization site.

#### Fastest Diagnostic Order

1. Prove target hidden export shape and mHC row order.
2. Audit proxy arena slices and current target/draft cache bindings.
3. Check state-slot reset and full-to-SWA mapping on one deterministic request.
4. Run eager draft prefill/decode/extend and compare native component
   signatures.
5. Enable graph stages one at a time; if draft-extend crashes, isolate QK,
   compressor/indexer, sparse attention, SWA write, and output projection.
6. Test concurrent requests and batch shrink to expose stale state slots.

#### Additional Release Gates

- all configured dense/CSA/HCA layer ratios bind the expected cache views;
- SWA ring stride includes speculative steps and passes wraparound/boundary
  cases;
- rank-3 and graph-flattened hidden forms produce equivalent selected rows;
- state-slot reuse after request completion does not leak prior request state;
- requested FP8 and fallback modes report and validate the kernel/layout that
  actually ran;
- draft, target-verify, and draft-extend graph stages each have independent
  runtime proof and an all-graph validation.

### GLM-5.x DSA / IndexShare Family

#### Capability Recognition and Sibling Isolation

Do not route from `GlmMoeDsaForCausalLM` or `model_type=glm_moe_dsa` alone.
Require the MTP/IndexShare capability contract, such as:

```text
index_share_for_mtp_iteration is enabled
index_topk_freq > 1
indexer_types is present and structurally valid
MTP/NextN layer configuration is present
```

Keep the broader DSA target predicate separate from the narrower MTP predicate.
Add negative tests for GLM siblings, especially models that share the target
architecture but lack GLM-5.2 IndexShare semantics. The negative test must
cover backend selection, cache binding, graph hooks, and one no-spec request.

#### Two Different IndexShare Axes

GLM-5.2 has two sharing contracts that must not be conflated:

1. **Across target layers:** an `indexer_types` schedule marks `full` layers
   that compute/write top-k indices and `shared` layers that consume the prior
   shared result. Buffer ownership and layer ordering must remain stable in
   eager and graph execution.
2. **Across serial MTP iterations:** draft step 0 computes the MTP indexer;
   later steps may reuse the compacted selected-row indices. In native ATOM this
   can appear as `set_skip_topk(False)` for step 0, followed by
   `compact_topk_indices(last_token_indices)` and `set_skip_topk(True)` for
   later steps.

`skip_topk` is therefore not a generic performance flag. It is valid only when
the current request rows, selected last-token rows, sparse-index buffer, and
draft iteration all belong to the same live speculative cycle. Reset it for a
new cycle and never let graph capture state or a filtered batch inherit the
previous cycle's decision.

Under SGLang, prefer its official DSA reuse/seed fields and lifecycle when
available. Translate those fields into ATOM's compute/skip/compact contract at
the model boundary; do not create a second worker-level IndexShare state
machine or blindly copy native `skip_topk` mutation into a different scheduler
lifecycle.

#### DSA, Quantization, and Loader Contract

Keep allocator and kernel page ABIs explicit. The validated GLM DSA control
pool may use page 64 while selected sparse MLA physical indices use a different
kernel-level layout. Do not use one page size to derive the other implicitly.

Audit model-specific mappings:

```text
indexers_proj -> indexer.weights_proj
q_a_proj / kv_a_proj -> fused_qkv_a_proj quant excludes
indexer wk/projection weights and scales
routed-expert w13_weight / w2_weight materialization
```

A fast shard filter must run after, or understand, fused expert mapping. A
server with zero MTP MoE output and finite final hidden is a loader failure
until proven otherwise.

On ROCm, verify that the selected top-k kernel does not require unsupported CUDA
cluster/cooperative-group features. Use the supported fused fallback when
needed; filesystem/header workarounds do not implement missing execution
semantics.

#### Graph and Long-Context Risks

Target-verify graph is the highest-risk stage because it combines fixed-width
`bs * K` rows, sparse-index recomputation, block tables, selected physical KV
indices, and shared buffers.

For every captured 2D table, especially `block_tables`, preserve row stride by
copying the active 2D region. A flattened copy from runtime `[B, live_cols]` to
capture `[graph_B, capacity_cols]` corrupts request 1 and later when column
counts differ. This may remain hidden below `index_topk` and become severe only
after sparse selection begins.

Always include:

- total lengths immediately below/at/above the sparse threshold;
- at least two active requests and `actual_bs < bucket_bs`;
- target-verify-only, draft-decode-only, and draft-extend-only graph A/B;
- exact-token and semantic long-context checks;
- padding-tail and shared-index address/identity assertions.

#### Fastest Diagnostic Order

1. Prove the narrow GLM MTP capability predicate and sibling negative route.
2. Validate MTP expert/indexer weight materialization and nonzero component
   outputs.
3. Freeze eager acceptance and compare the full/shared layer schedule with
   native ATOM.
4. Validate step-0 compute and later-step reuse/compaction with stable request
   identity; disable reuse as a single-variable diagnostic only.
5. Isolate speculative graph stages and prove the stage flags at runtime.
6. Sweep the sparse boundary and compare 2D metadata strides before running a
   large accuracy or performance suite.

#### Additional Release Gates

- full/shared layer transitions and the first layer of each type are covered;
- MTP iteration 0 computes indices and each later iteration reuses exactly the
  selected current-request rows;
- reuse on/off A/B preserves output quality and has an explained acceptance
  delta;
- sparse-threshold, block-column, graph-bucket, and capacity transitions pass;
- long-context passkey/fixed-token graph results match the eager baseline;
- GLM sibling no-spec and default graph paths remain unchanged;
- post-rebase validation reruns capability routing because upstream model
  registration and graph hooks may have changed.

## Anti-Patterns

Reject these approaches during implementation or review:

- debugging metadata before proving weight coverage;
- treating launch success or finite logits as proof of complete loading;
- assuming a backend class name proves the actual compute path;
- treating `full_attention_backend.py` as necessarily dense attention;
- forcing native ATOM metadata's incremental lifecycle onto SGLang;
- using private cross-phase handoff to repair stale state;
- hiding lifecycle mismatches with `min()` or row truncation;
- mixing fixed-width and compact token layouts;
- modifying target, draft, wrapper, attention, and worker lifecycle in one A/B;
- judging an A/B whose shared loader or model core is already broken;
- comparing cumulative acceptance from different workloads;
- counting the guaranteed bonus token as accepted draft work;
- trusting only rank-0 local logits when TP collectives change visible results;
- enabling full CUDA Graph before eager phase contracts pass;
- keeping heavy debug instrumentation in capture or benchmark runs;
- permanently replacing upstream SGLang worker orchestration when a narrow
  plugin adapter can express the model-specific difference.

## Lessons from Recent Debugging

### GLM-5.2 MTP

- A fast loader omitted routed-expert `w13_weight` and `w2_weight`; this made
  MTP MoE output zero and invalidated attention A/B results until complete
  loading restored healthy acceptance. This is the evidence behind the
  weight-before-metadata gate.
- A target-verify graph flattened a narrower runtime `block_tables` tensor into
  wider captured storage. The row-stride defect hid below the sparse boundary
  and became an acceptance and semantic-accuracy failure above it. This is the
  evidence behind stage isolation, 2D graph copies, and boundary tests.
- Graph guards that missed GLM and routing based only on a shared architecture
  name produced invalid experiments and a sibling-model GPU fault. This is the
  evidence behind runtime graph proof and capability-scoped negative tests.

### MiniMax-M3 EAGLE3

- First-token health with later-token degradation pointed to draft KV metadata,
  context/slot semantics, and draft-extend suffix layout.
- Single-concurrency health with multi-concurrency degradation pointed to
  per-request lifecycle, filter/merge ordering, and TP-visible verify state.
- Eager health with graph degradation pointed to fixed-address dynamic-state
  staging and captured multi-token launch bounds.
- The reusable lesson is not to preserve model-specific private handoff. It is
  to identify the authoritative SGLang state at each forward and translate it
  completely into the ATOM contract.

## Validation Matrix

Minimum matrix:

| Test | Concurrency | Graph | Purpose |
| --- | ---: | --- | --- |
| capability routing unit tests | 0 | n/a | positive model and sibling negative paths |
| target/draft load coverage | 0 or 1 | off | required destination weights and component health |
| target no-spec | 1 | off | target correctness |
| MTP short deterministic | 1 | off | phase sanity |
| MTP workload | target concurrency | off | eager quality and acceptance |
| native ATOM same workload | same | off | reference distribution, not exact token oracle |
| graph stage isolation G1-G4 | at least 2 | one stage at a time | identify the owning graph stage |
| structural boundary matrix | at least 2 | eager and affected stage | sparse/page/stride/capacity correctness |
| long-context semantic task | target concurrency | eager and graph | committed-token correctness |
| sibling no-spec regression | representative | default graph mode | prove routing isolation |
| MTP workload G1-G5 | target concurrency | staged then full | graph equivalence and performance |
| rebased/merged candidate gates | same | full intended mode | prove integration, not only experiment branch |

For each meaningful run, record:

```text
commits and runtime source
launch flags and relevant envs
loader coverage summary
attention route and model-side class
accuracy / output quality
exact draft acceptance formula and counts
mean accept length and histogram
request count and completion tokens
graph coverage
active graph stages proved by runtime evidence
structural thresholds and boundary cases
throughput and latency, only with dumps disabled
```

## Completion Criteria

MTP enablement is complete when:

- target no-spec quality passes;
- all real target/draft parameters are loaded;
- target and draft runtime classes and attention routes are proved;
- draft component outputs are finite and expected nonzero;
- eager MTP accuracy passes the workload gate;
- eager acceptance is healthy and explained with the correct convention;
- token/layout invariants hold under target concurrency;
- scheduler-visible TP verify state is consistent;
- active backend and pools are resolved from the current runtime owner;
- graph stages are proved active/inactive and match the eager baseline;
- multidimensional graph buffers preserve row stride and neutral tails;
- sparse/page/capacity boundaries and long-context semantics pass;
- capability routing has positive and sibling negative coverage;
- sibling non-MTP/default paths do not regress;
- debug-only envs and dumps are off by default;
- private cross-phase metadata handoff and silent batch truncation are absent;
- custom SGLang worker patches are minimal, scoped, idempotent, and documented;
- the final rebased or merged candidate reruns the release gates rather than
  relying only on evidence from the experiment worktree.

## Experiment Record Template

```markdown
# Experiment

## Hypothesis
- Falsifiable claim:
- Cheapest disconfirming check:

## Frozen Inputs
- ATOM/SGLang commits and runtime paths:
- Worktree role, merge base, and dirty/product diff:
- Target/draft checkpoints and loader:
- Spec/parallel/KV/graph configuration:
- Active graph stages and runtime proof:
- Workload and sampling:
- Structural boundaries and prompt/token hash:

## Single Change
- File/function:
- Semantic variable:

## Evidence
- Weight coverage:
- Runtime attention route:
- First divergent component/phase:
- Accuracy/output:
- Acceptance count, rate, mean, histogram:
- Layout invariants:
- Graph shape/stride/tail invariants:
- Sibling negative regression:

## Decision
- Result status: proved/falsified/invalid/superseded
- Keep/revert:
- Invalidating shared dependency, if any:
- Next smallest check:
```