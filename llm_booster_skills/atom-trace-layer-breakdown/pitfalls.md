# Pitfalls

## CPU annotation is not the GPU window

ATOM emits the same `prefill[…]` / `decode[…]` string on both `user_annotation` (CPU) and `gpu_user_annotation`.

| Marker (DCP4 example) | CPU `dur` | GPU `dur` | GPU kernels |
|---|---:|---:|---:|
| `decode[bs=48 tok=48 … sk=6761636]` | ~2.5 ms | ~33.2 ms | ~2079 |
| `prefill[bs=1 tok=7444 … ctx=52244]` | ~143 ms | ~651.5 ms | ~3212 |

Slicing with the CPU span drops most of the layer (DCP A2A, NCCL, MoE). **Always** use `cat == "gpu_user_annotation"` for the time window, then take `kernel` events with `ts` inside `[gpu_ts, gpu_ts + gpu_dur]`.

If only CPU annotations exist (older traces), fall back to CPU windows but say so; layer inference from kernel sequence is required.

## Helper script traps

`generate_trace_breakdown.py` is useful after you already know the marker and topology. Known failure modes:

1. **CPU windows by default** via `build_indices()` annotations. DCP/MTP decode layers look empty or truncated.
2. **`select_first_duration` / first candidate** lands on layers 1–6 — the ones we skip.
3. **Prefill input-norm heuristic** looks for `add_rmsnorm_quant_kernel<…256, 24…>`. Decode uses `local_device_load_rmsnorm`; DCP prefill may start mid-layer so the first complete norm is layer 2.
4. **Layer length cap** (`len(seg) <= 45`) drops DCP index layers (~54 kernels).
5. **All `ncclDevKernel` → `all_reduce`**. Wrong on DCP (index NCCL, attention NCCL, A2A).
6. **GEMM after MLA → `o_gemm` vs `gate_gemm`** needs “seen first collective / seen MoE”, not only “seen MLA”.
7. **Median duration** can pick a short shared layer when you wanted a specific model layer index.

Use the helper for name normalization, MNK, and summary math. Cut layers yourself.

## Skip the first six decoder layers

GLM-5.2: `first_k_dense_replace=3`, IndexShare prefix is three `full` then three `shared`, then the repeating `full, shared, shared, shared` pattern. Layers 1–6 are not the steady MoE + IndexShare pair.

Default: report **layer 7 (index)** and **layer 8 (shared_index)** in both prefill and decode.

On another model:

- Read `indexer_types` / `mlp_layer_types`.
- List the first 10 layer signatures (has logits? has MoE? kernel count?).
- Skip the prefix until the repeating pair (or the user’s requested layer).

Do not use “first index layer in the window” — that is usually layer 1.

## Marker started mid-layer (alignment offset)

Prefill GPU markers often begin **inside** layer 1 (embedding / partial attn already running). Then:

- q-start count is `num_hidden_layers - 1` (77 starts for 78 layers)
- `starts[0]` is model layer 2, not layer 1
- Alignment offset = 1 → model layer L maps to `starts[L-2]` for complete layers

Decode DCP8 has shown offset 3 (window started after a few layers). Compute offset by:

```text
offset = num_hidden_layers - n_qstarts   # if window is one full forward
```

or by counting index-layer cadence (`full` every 4 layers after the prefix) until it matches `indexer_types`.

State the offset in the report. Never assume q-start index == model layer.

## Exact marker matching

`tok=7444` and `tok=16384` are different prefills. `sk=` / `ctx=` distinguish cached context. `spec=` distinguishes MTP verify from regular decode.

If the user pastes a full annotation, require `name == that string` on `gpu_user_annotation`. Closest-`tok=` fallback only when they did not.

## Two collectives, not one

A complete MoE layer ends at the **second** TP collective. Stopping at the first `reduce_scatter` / `allreduce` drops MoE.

DCP adds NCCL **before** that first TP collective. The first NCCL is not the layer end.

## Streams overlap

CSV `kernel_time_us` is `dur` summed. Concurrent kernels (NCCL vs compute) make the sum **larger** than wall time. Report both:

- GPU annotation wall (`dur` of the marker)
- Sum of selected kernel `dur`

Do not treat the sum as step latency.

## MTP mixed into a decoder-layer table

`propose_eagle[*]` and `draft[*]` are not decoder layers of `decode[spec=N]`. If the user asked for a decoder-layer breakdown, stay inside the verify/decode marker. If they asked for MTP, emit a **stage** table (`mtp_target_verify` / `mtp_draft_extend` / `mtp_draft`).

`tok=5` with `spec=4` is verify width, not concurrency 5.

## Generic PyTorch names collide

`elementwise`, `mul`, `add`, `fill_`, `copy_fp8`, `ncclDevKernel_Generic_1`, `kernel_gemm_0` appear in several modules. Classify by neighbors:

| Neighbors | Module |
|---|---|
| After `indexer_qk_rope`, before logits | `sparse_index_prep` |
| After MLA reduce, before O-proj GEMM | `attn_postprocess` |
| After `_dcp_a2a_pack`, before unpack | `dcp_all_to_all` |
| GEMM after first TP collective, before `grouped_topk` | `moe_gate_gemm` |
| GEMM after MLA, before first TP collective | `attn_out_gemm` |
| `flydsl_bpreshuffle` before O-proj quant | `attn_gemm`; after `attn_out_quant` → `attn_out_proj` |

## Weighted full-model totals

Only when asked. GLM-5.2 `indexer_types`: 21 `full` + 57 `shared` (78 layers).

```text
phase_ms = index_layer_us * 21 / 1000 + shared_layer_us * 57 / 1000
```

Do not average index and shared. Do not use 78 × index.

## Rank

Use the rank the user named (usually `rank_0`). DCP ranks are not identical; A2A and NCCL times differ. If they ask “the run”, say which rank.

## Capture quality

Breakdown cannot fix a bad trace:

- Need `ATOM_ENABLE_DETAILED_ANNOTATION=1` (or equivalent) for `prefill[` / `decode[` GPU names
- Capture after warmup (steady decode `bs=` / `sk=`)
- CUDA-graph decode still has GPU kernels; missing names usually means the wrong annotation category, not a missing layer

## Lessons from the GLM-5.2 DCP8 / B200 / M3 breakdowns

### Keep the full marker

The CSV `marker` column must be the complete annotation (`... sqsq= sqsk= sk=]`). Stripping
the context fields to group steps is fine for selection (`shape_key` in `markers.csv`) but
the output must show the representative step's full string; `selected_steps.csv` lists every
averaged step. Batch size and context length change kernel times a lot (decode indexer
scales with context, MLA metadata with query rows).

### `sk=` vs `sqsk=`

`re.search(r"sk=(\d+)")` on an ATOM label returns **sqsk**. Use `\bsk=`. With MTP verify
`sqsk = (spec+1)·sk`, so the mistake inflates context 4x silently.

### Nested step spans

SGLang emits `step[...]` 2-3 times nested (outer ~569 ms, inner ~537 ms for the same step).
Use the outer GPU span; the inner one starts after some kernels. The engine keeps the longest
span among same-named overlapping annotations.

### Decode: average steps, but watch synchronisation stalls

Average the same-shape decode steps per kernel position (only steps whose layer has the same
kernel sequence). On DCP8 three of six bs=26 steps waited 3.5-4.9 ms in the **first collective
of layer 1** (inter-rank skew); kernels elsewhere were identical. Report min/max, and when
picking a representative whole step use the median (the engine does).

### Lockstep waiting in DPA + EP

With DP-attention + EP, every rank waits for the slowest rank at each MoE collective. A rank-0
`step[EXTEND toks=267]` and even `step[IDLE bs=0]` take ~0.5 s when another rank prefills
8K tokens. Per-step duration on one rank is not that rank's cost; per-token efficiency must use
all ranks' work over the same time. Communication kernels (AllGatherV, ncclReduce, DeepEP)
include this waiting.

### Overlapping streams

SGLang decode runs shared-expert / indexer GEMMs on a side stream: layer kernel sum 392 µs vs
~330 µs wall. ATOM is single-stream (sum within 0.7% of wall). Always print both.

### Trace truncation

A 120 s profiler window had CPU events for 120 s but GPU events only for 77.7 s (buffer
limit). Use the GPU span for any per-time statistic, or capture shorter windows.

### Layer 1 / prologue in decode

ATOM decode windows start at the embedding (`_masked_embedding_kernel`), so layer 1 is complete
but contains the step's first collective (where stalls land). Prefill windows usually open
mid-layer-1 (77 starts for 78 layers). Prefer steady layers (GLM 7/8) as representatives.

### Don't over-read kernel template names

`mla_a8w8_qh16_qseqlen4_gqaratio16` is the attention kernel's own tiling (aiter mla_asm.csv
row Gqa=16, qSeqLen=4); the metadata planner for the same call uses `max_seqlen_qo=1` with one
"batch" per query token. Check the call site before quoting a shape.

### Communication cost models need a micro-benchmark

Link-count scaling (7 xGMI links in an 8-rank group, 3 in a 4-rank group) predicted 2x for the
prefill TP all-reduce at TP4; a UT measured 1.10x (QuickReduce INT4 is not link-bound at this
size). Measure collectives at the breakdown shape before projecting another layout.
