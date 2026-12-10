# Topology signatures

Use this file after the main workflow. Kernel names are GLM-5.2 / AITER examples; match by role on other models.

## Marker cheat sheet

| Kind | ATOM GPU annotation | Notes |
|---|---|---|
| Prefill | `prefill[bs=1 tok=T ctx=C sqsq=… sqsk=… sk=…]` | `tok` is the extend length; `ctx`/`sk` is cached context |
| Regular decode | `decode[bs=B tok=T d=D sqsq=… sqsk=… sk=…]` | No `spec=` |
| MTP target verify | `decode[bs=B tok=T d=D spec=N …]` or `eager_decode[… spec=N]` | Decoder-layer table uses this, not draft |
| MTP draft extend | `draft[0/K …]` or `propose_eagle[0/K …]` | First draft step; often not CUDA-graph |
| MTP draft | `draft[i/K …]` / `propose_eagle[i/K …]` with `i>=1` | Often `graph` in the name |
| SGLang prefill | `step[EXTEND …]` | Fallback if no `prefill[` |
| SGLang decode | `step[DECODE …]` | |
| SGLang verify | `step[TARGET_VERIFY …]` | Aligns with ATOM `decode[spec=N]` |
| SGLang draft extend | `step[DRAFT_EXTEND_V2 …]` | Aligns with ATOM `draft[0/K]` |
| SGLang draft replay | `eagle_draft_cuda_graph_runner.py: _replay` | Aligns with ATOM `draft[i/K], i>=1` |

Ignore coarse wrappers (`draft`, `verify`, `eagle_worker_v2.py: draft`) when a more specific span exists.

## Layer skeleton (all topologies)

```text
input_norm (+ quant)
attn GEMMs + qk_norm_quant
  [index only] indexer_qk_rope (+ cp_gather) + sparse_index_prep + logits + topk
  [DCP index only] NCCL + dcp_index_filter
rope/KV cache
  [DCP] attention NCCL + KV copy/metadata
MLA/MHA core + reduce
attn_postprocess + O-proj (+ quant)
  [DCP] a2a pack + NCCL + unpack
TP collective 1 (reduce-scatter / allreduce)
post_attn_norm + MoE gate/topk/sort/expert (+ moe_reduce)
TP collective 2
```

Shared-index skips the `[index only]` block. Pure TP skips every `[DCP]` block.

## Pure TP

Seen on `perf-tp4-mtp4` / `perf-tp8-mtp4` decoder-layer tables.

**Prefill index (steady MoE layer), typical ~40 kernels:**

- Start: `local_device_load_rmsnorm` or `add_rmsnorm_quant`
- Indexer: `indexer_qk_rope_quant_and_cache`, `cp_gather_indexer_k_quant_cache`
- Prefill logits: `_gluon_fp8_mqa_logits_kernel` (often **3** logits+topk chunks on long ctx)
- Prefill topk: `radix_topk_one_block_kernel` Phase 0
- Index convert: `_convert_req_index_to_global_index_dsa_prefill_kernel`
- MLA: `mla_a8w8_qh16_qseqlen1_*`, `kn_mla_reduce_v1_ps`
- Comm: `reduce_scatter_cross_device_store` twice (attn, then MoE)

**Prefill shared:** same without logits/topk/indexer; much cheaper (TP4 example: index 27.3 ms vs shared 1.5 ms when logits dominate).

**Decode index, typical 17–25 kernels:**

- Start at `kernel_gemm_0` then `fused_qk_rmsnorm`
- Decode logits: `_gluon_deepgemm_fp8_paged_mqa_logits_preshuffle` (one shot)
- Decode topk: `radix_topk` Phase 1
- Gather: `_gather_kv_indices_sparse_kernel`
- MLA: `mla_a8w8_qh16_qseqlen1_*` (not `qseqlen4` unless DCP)
- Comm: `allreduce_fusion_kernel_1stage` (decode) rather than prefill `reduce_scatter`

**Decode shared:** drop indexer/logits/topk/gather; ~17 kernels.

TP8 vs TP4: same skeleton; collectives and some GEMM tiles shrink; logits still dominate long-ctx prefill index.

## DCP + TP

Seen on `perf-dcp4-rep0-nospec` / `perf-dcp8-rep0-nospec`.

Extra kernels (do not fold into `all_reduce` or `misc`):

| Role | Names |
|---|---|
| Index NCCL | `ncclDevKernel_Generic_*` immediately after indexer / before logits |
| Index filter | `_count_owned_dcp_prefill_kernel`, `_compact_filter_dcp_prefill_kernel`, `select_kernel_0`, `pack_kernel_1`, rocprim scan |
| Attention NCCL | `ncclDevKernel_*` after `fuse_qk_rope` and before MLA |
| A2A | `_dcp_a2a_pack_kernel`, `ncclDevKernel_*`, `_dcp_a2a_unpack_combine_kernel` |
| Metadata | `kn_get_mla_metadata_v1_2_parallel` (often large in prefill) |

**Prefill index, typical 54–57 kernels.** DCP4 example (tok=7444, ctx=52244): index 12.57 ms, shared 6.82 ms. Logits no longer 80% of the layer; A2A + attention NCCL + metadata are first-class.

**Decode index, typical 38–39 kernels vs shared 21.** DCP4 bs=48: index 0.65 ms, shared 0.30 ms. Extra vs TP decode: `sparse_index_prep` burst, DCP NCCL, `select`/`pack`, `kn_get_mla_metadata`, A2A, `qseqlen4` MLA.

Classify NCCL by **previous kernel**:

- After indexer / top-k / filter → `dcp_index_communication`
- After `fuse_qk_rope` / KV copy, before MLA → `dcp_attention_communication`
- Between `_dcp_a2a_pack` and `_dcp_a2a_unpack` → `dcp_all_to_all`
- `reduce_scatter_*` / `allreduce_prototype_twoshot` → `all_reduce`

## TP + MTP

Two different deliverables. Do not mix them in one table.

### A. Decoder-layer breakdown of target verify

Use `decode[… spec=N …]` (ATOM) or `step[TARGET_VERIFY]` (SGLang). Cut layers the same way as regular decode. `spec=4` means verify width 5 tokens (`tok=5 d=1` on tp4-mtp4), not batch 5 independent requests.

Skip layers 1–6. Index vs shared still applies inside verify.

### B. MTP stage breakdown

Aggregate GPU events inside each **stage span**, not one transformer layer.

| Stage | ATOM | SGLang | What it is |
|---|---|---|---|
| `mtp_target_verify` | `decode[spec=N]` | `step[TARGET_VERIFY]` | Target forward + accept |
| `mtp_draft_extend` | `draft[0/K]` / `propose_eagle[0/K]` | `step[DRAFT_EXTEND_V2]` | First draft step (extend) |
| `mtp_draft` | `draft[i/K], i>=1` | CUDA-graph `_replay` | Later draft steps |

Rules:

- Prefer the most specific span (tier 0 over wrappers).
- Filter by `bs=` when the user specifies concurrency. SGLang draft replay may omit `bs=`; keep it.
- Skip the first few verify spans (helper default: skip 4) so CUDA-graph / cache warmup is out.
- For repeated `propose_eagle[i/K]`, take the **median-duration** representative.
- Draft spans include memcpy/memset, argmax, KV-index, and comm tails — keep them.
- `draft[0]` kernel mix differs from `draft[1+]`. Never average them.
- Scheduling order differs: SGLang often draft → verify → draft_extend; ATOM often verify → draft. Compare **same stage**, not the sum of three stage totals.

## Prefill vs decode kernel pairs

| Role | Prefill | Decode |
|---|---|---|
| Input norm | `add_rmsnorm_quant_kernel<…256, 24…>` common | `local_device_load_rmsnorm` common |
| Index logits | `_gluon_fp8_mqa_logits_kernel` (chunked) | `_gluon_deepgemm_fp8_paged_mqa_logits_preshuffle` |
| Top-k | `radix_topk` Phase 0, often 3 chunks | Phase 1, usually 1 |
| MLA | `qseqlen1` on TP; `qseqlen4` + LSE on DCP | `qseqlen1` on TP; `qseqlen4` on DCP |
| MoE GEMM | `mfma_moe1_*` + `gemm2_a4w4_*` + `moe_reduction` | `gemm1_a4w4_*` + `gemm2_a4w4_*` (no prefill sort p0/p1/p23) |
| Comm | `reduce_scatter` or twoshot allreduce | `allreduce_fusion` (TP) or reduce-scatter + A2A (DCP) |

CUDA graph on decode can hide CPU ops and shrink the CPU annotation; GPU kernels are still in the GPU annotation window.

## Indexer `elementwise` / `mul` / `add`

On DCP decode full-index, a burst sits **after** `indexer_qk_rope` and **before** paged-MQA logits:

```text
indexer_qk_rope_quant
elementwise / mul / mul / add / elementwise / elementwise / add
paged_mqa_logits
radix_topk
```

Label that burst `sparse_index_prep`. The same names after MLA reduce are `attn_postprocess`. Name collision is why sequence position wins over kernel-name-only classification.

## GLM-5.2 ATOM TP8/DCP8 + MTP3 (QREP / PBM / a2a defaults)

What each DCP kernel is (ATOM 68e0df5e7):

| kernels | role |
|---|---|
| decode: `pa_mqa_logits_fp4` -> `radix_topk` -> `ncclDevKernel` -> `copy_` -> `select_kernel_0` -> `pack_kernel_1` | indexer candidate exchange: score local 1/dcp context, local top-2048, all-gather scores, `flydsl_dcp_topk_merge` emits this rank's owned KV slots |
| prefill: copies/index -> 2× `ncclDevKernel` -> gather -> staging copies -> `_prefill_row_plan` / `pa_mqa_logits_fp4_prefill` / `radix_topk` (chunked) -> `_count_owned_dcp` / rocprim / `_compact_filter_dcp` | index K **all-gathered back to the full context**, every rank scores the full context (not split by DCP), then filters owned slots |
| prefill: `ncclDevKernel` + `copy_fp8` after `fuse_qk_rope_concat_and_cache_mla` | sparse-prefill **Q all-gather** (local heads -> all heads) + head-dim reorder after pynccl dim-0 gather |
| `kn_get_mla_metadata_v1_2_parallel` (index layers only) | persistent MLA work plan rebuilt after each full IndexShare layer re-filters owned top-k; one workgroup, rows = query tokens (16384 in prefill -> ~2.6 ms/layer) |
| `mla_a8w8_qh16_qseqlen4_gqaratio16_lse_v3_ps` + `kn_mla_reduce` | MLA over all heads × owned KV, with LSE |
| `_zero_nonfinite_rows` | zero rows whose LSE is -inf (rank owns none of the token's top-k) |
| `_batched_gemm_a8w8` before / after MLA | W_UK absorb / W_UV up-projection (decode: all heads via QREP `W_K_qrep` / PBM `W_V_dcp`; prefill: local heads) |
| `_dcp_a2a_pack` -> `ncclDevKernel`/`mscclKernel` -> `_dcp_a2a_unpack_combine_quant` | output merge: one all-to-all replaces all-gather LSE + reduce-scatter; LSE combine + per-token fp8 quant fused |
| `allreduce_prototype_twoshot` (prefill) / `reduce_scatter_cross_device_store` + next `local_device_load_rmsnorm` (decode) | TP all-reduce after o_proj and after MoE; decode splits it, second half fused into the next norm |

QREP makes q_b effective TP = tp/dcp (=1 at TP8/DCP8): decode computes all 64 heads on every
rank (no Q gather); prefill uses a row view (local heads) + Q all-gather.

## GLM-5.2 SGLang B200, DPA + EP8 (PD-disaggregated)

Prefill node layer: `FusedAddRMSNorm` -> nvjet (q_a/kv_a) -> RMSNorm(2048) / RMSNorm(512) ->
nvjet q_b -> [index: indexer nvjets, `fused_q/k_indexer_*`, `_get_k_and_s`, DeepGEMM
`sm100_mqa_logits`, `topk_transform_prefill`] -> nvjet W_UK -> `RopeQuantize` ->
`set_mla_kv_buffer` -> `fmhaSm100f..Sparse` -> nvjet W_UV -> nvjet o_proj (all 64 heads, no
attention collective) -> `FusedAddRMSNorm` -> shared expert (nvjet, act_and_mul, nvjet) ->
router `nvjet_sm100_tss` + `_router_triton` -> `nvfp4_quantize` -> 4× `AllGatherV` ->
trtllm sort/expand -> cutlass grouped FP4 GEMM ×2 (+ `doActivationKernel`) ->
`finalizeMoeRouting` -> `ncclDevKernel_Reduce` -> add.

Decode node layer: `fused_a_gemm` replaces the q_a nvjet; MoE uses DeepEP low-latency
`dispatch` ×2 / `combine` ×2 and `grouped_gemm_masked` ×2 with `cvt_fp16_to_fp4_expert`;
shared expert and indexer projections run on a side stream.

## MiniMax-M3 ATOM TP4 (+ indexer CP)

Layer = input norm/quant -> qkv GEMM -> [moe_full_index: `fusedQKNormIdxrQKNorm`,
`_index_block_score_kernel` / decode `_decode_index_score_tiled_kernel`, `_topk_index_packed`
or CP `_local_topk` -> `allgather_vec` -> `_merge_topk`] -> rope/cache -> attention core
(`fmha_fwd_hd128_bf16_causal_group` dense prefill, `pa_bf16_pertokenFp8_gqa8` sparse prefill,
`paged_attention_decode_sliding_window_head_1` decode, + `pa_decode_ps_reduce`) -> out quant/GEMM
-> all-reduce -> norm -> MoE (topk_gating, sorting, per-group quant, mfma_moe1/moe2,
moe_reduction) or dense MLP -> all-reduce. Cut on the core (one per layer); dense layers 0-2.
