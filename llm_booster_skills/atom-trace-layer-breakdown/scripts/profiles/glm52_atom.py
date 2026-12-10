"""GLM-5.2 (GlmMoeDsaForCausalLM, sparse MLA + IndexShare) on ATOM native server.

Covers pure TP, TP+DCP (QREP/PBM/a2a defaults), MTP target-verify decode.
Validated on: TP8/DCP8/MTP3 C48 (ATOM 68e0df5e7 / aiter 8253efc40), rank 0.

Layer kinds (from the kernels inside each cut layer):
  dense_index   layers 1-3   : first_k_dense_replace=3, full indexer, dense MLP
  index         full IndexShare layers (7, 11, ...): indexer logits + top-k, MoE
  shared_index  shared IndexShare layers: reuse previous top-k, MoE
Default report: dense_index = last dense layer (3), index = first after layer 6 (7),
shared_index = first after layer 6 (8).
"""

NUM_LAYERS = 78
LAYER_BASE = 1                     # model layers numbered 1..78 (layer 7 = first steady index layer)
SKIP_LAYERS = 6                    # IndexShare prefix: 3 full (dense MLP) + 3 shared
REPRESENTATIVE = {"dense_index": "last", "index": "first", "shared_index": "first"}
KIND_ORDER = ["dense_index", "index", "shared_index"]

PHASES = {"prefill": r"^prefill\[", "decode": r"^decode\["}   # decode[...spec=N] = MTP target verify

# layer = [input norm(+quant), next layer's input norm). The q_a/kv_a GEMM sits right
# before fused_qk_rmsnorm_group_quant<..,8> (Li8; the Li24 one is the MTP/embed variant).
LAYER_ANCHOR = r"fused_qk_rmsnorm_group_quant_kernel.*Li256ELi8E"
ANCHOR_SHIFT = -1
WALK_BACK = r"add_rmsnorm_quant|local_device_load_rmsnorm_quant|dynamic_per_token_scaled_quant_kernel.*Li32E"
LAST_LAYER_END = r"allreduce_prototype_twoshot|reduce_scatter_cross_device_store|allreduce_fusion"

_MOE = r"mfma_moe1|gemm1_a4w4|gemm2_a4w4"
_IDX = r"indexer_qk_rope|mqa_logits"
KINDS = [
    ("dense_index", lambda ns: any("indexer_qk_rope" in n for n in ns) and not any(m in n for n in ns for m in ("mfma_moe1", "gemm1_a4w4"))),
    ("index", _IDX),
]
DEFAULT_KIND = "shared_index"

GEMM = r"kernel_gemm|flydsl|Cijk|hgemm"
TPAR = r"allreduce_prototype_twoshot|reduce_scatter_cross_device|allreduce_fusion"
NCCL = r"ncclDevKernel|mscclKernel"

MILESTONES = {
    "gemm": GEMM, "indexer": r"indexer_qk_rope", "topk": r"radix_topk|top_k_per_row",
    "rope": r"fuse_qk_rope_concat_and_cache_mla", "mla": r"mla_a8w8|mla_decode|mla_prefill",
    "a2a_pack": r"_dcp_a2a_pack", "a2a_unpack": r"_dcp_a2a_unpack", "tpar": TPAR,
    "moetopk": r"topk_reg|grouped_topk|biased_grouped",
}

IDXK = ["index", "dense_index"]
RULES = [
    # ---- input side
    dict(module="attn_input_norm_quant", match=r"add_rmsnorm_quant|local_device_load_rmsnorm|dynamic_per_token_scaled_quant", when=["!tpar", "!gemm"]),
    # ---- two TP collectives
    dict(module="tp_allreduce_attn", match=TPAR, when=["!tpar"]),
    dict(module="tp_allreduce_mlp", match=TPAR, when=["tpar"], kinds=["dense_index"]),
    dict(module="tp_allreduce_moe", match=TPAR, when=["tpar"]),
    # ---- MLP / MoE block (after the first TP collective)
    dict(module="post_attn_norm", match=r"add_rmsnorm_quant|local_device_load_rmsnorm", when=["tpar"]),
    dict(module="mlp_gemm", match=GEMM, when=["tpar"], kinds=["dense_index"]),
    dict(module="mlp_act", match=r"act_and_mul|silu", when=["tpar"], kinds=["dense_index"]),
    dict(module="mlp_quant", match=r"quant", when=["tpar"], kinds=["dense_index"]),
    dict(module="moe_topk", match=r"topk_reg|grouped_topk|biased_grouped", when=["tpar"]),
    dict(module="moe_sort_quant", match=r"clear_workspace|p0_scatter|p1_count|p23_kernel|moe_sorting|moe_sort|dynamic_per_group_scaled_quant", when=["tpar"]),
    dict(module="moe_gemm1(gate_up)", match=r"mfma_moe1|gemm1_a4w4", when=["tpar"]),
    dict(module="moe_gemm2(down)", match=r"gemm2_a4w4", when=["tpar"]),
    dict(module="moe_reduce", match=r"moe_reduction", when=["tpar"]),
    dict(module="moe_router_gemm", match=GEMM, when=["tpar", "!moetopk"]),
    dict(module="moe_misc", match=r".", when=["tpar"]),
    # ---- DCP output merge (pack -> all-to-all -> unpack/combine/quant) and O-proj
    dict(module="dcp_all_to_all", match=r"_dcp_a2a_pack|_dcp_a2a_unpack"),
    dict(module="dcp_all_to_all", match=r".", when=["a2a_pack", "!a2a_unpack"]),
    dict(module="attn_out_proj", match=GEMM, when=["a2a_unpack"]),
    dict(module="attn_out_proj", match=GEMM, when=["mla", "!a2a_pack", "!tpar"], phase=None),
    dict(module="attn_misc", match=r".", when=["a2a_unpack"]),
    # ---- attention: projections, indexer, MLA
    dict(module="attn_qk_norm_quant", match=r"fused_qk_rmsnorm"),
    dict(module="indexer_qk_rope_cache", match=r"indexer_qk_rope"),
    dict(module="indexer_logits_plan", match=r"_prefill_row_plan|_prefill_cta_info"),
    dict(module="indexer_logits", match=r"mqa_logits"),
    dict(module="indexer_topk", match=r"radix_topk|top_k_per_row"),
    dict(module="attn_rope_kv_cache", match=r"fuse_qk_rope_concat_and_cache_mla"),
    dict(module="attn_mla_metadata", match=r"kn_get_mla_metadata"),
    dict(module="attn_mla_core", match=r"mla_a8w8|mla_decode|mla_prefill"),
    dict(module="attn_mla_reduce", match=r"kn_mla_reduce"),
    dict(module="attn_postprocess", match=r"zero_nonfinite_rows"),
    dict(module="attn_v_up_bmm(W_UV)", match=r"_batched_gemm_a8w8|batched_gemm_a16wfp4", when=["mla"]),
    dict(module="attn_q_absorb_bmm(W_UK)", match=r"_batched_gemm_a8w8|batched_gemm_a16wfp4"),
    dict(module="dcp_q_allgather", match=NCCL, when=["rope", "!mla"]),          # sparse prefill Q all-gather (8 -> 64 heads)
    dict(module="dcp_index_comm", match=NCCL, when=["indexer"]),               # index-K gather (prefill) / candidate exchange (decode)
    dict(module="dcp_comm_other", match=NCCL),
    dict(module="dcp_q_allgather", match=r"float8_copy|direct_copy", when=["rope", "!mla"]),  # head reorder after pynccl dim-0 gather
    dict(module="dcp_index_filter", match=r"select_kernel|pack_kernel|_count_owned_dcp|_compact_filter_dcp|rocprim|FillFunctor<int>|direct_copy", when=["topk", "!rope"]),
    dict(module="attn_qkv_a_proj", match=GEMM, when=["!gemm"]),
    dict(module="indexer_wq_b/weights_proj", match=GEMM, when=["gemm", "!indexer"], kinds=IDXK),
    dict(module="attn_q_b_proj", match=GEMM),
    dict(module="indexer_prep", match=r".", when=["gemm", "!topk"], kinds=IDXK),
    dict(module="attn_misc", match=r"."),
]

EXPECT = {
    "index": ["indexer_logits", "indexer_topk", "attn_mla_core", "tp_allreduce_attn", "tp_allreduce_moe", "moe_gemm1(gate_up)"],
    "shared_index": ["attn_mla_core", "tp_allreduce_attn", "tp_allreduce_moe", "moe_gemm1(gate_up)"],
    "dense_index": ["indexer_logits", "attn_mla_core", "mlp_gemm"],
}

NORMALIZE = []   # extra (regex, repl) pairs tried before the defaults
