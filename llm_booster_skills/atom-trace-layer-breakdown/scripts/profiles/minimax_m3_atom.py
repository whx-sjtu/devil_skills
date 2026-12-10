"""MiniMax-M3 (MiniMaxM3, lightning-indexer sparse attention) on ATOM native server, pure TP.

Validated on TP4 C32 AgentX with indexer CP (ATOM_M3_INDEXER_CP=1), EAGLE3 x3, rank 0.

Layer kinds
  dense_full_attn  layers 0-2 (sparse_attention_freq==0): dense MLP + full attention
  moe_full_index   layers 3-59: MoE + sparse attention, indexer score/top-k every layer
  (with use_index_cache there would also be shared layers; add a kind if they appear)

Layers are cut on the attention core (exactly one per layer); the start walks back to the
layer's own input norm, or to just after the previous layer's collective when the norm is
fused into it (decode). The last layer ends at its last collective (rest = epilogue:
final norm, lm_head, sampler, EAGLE3 hidden-state copies).
"""
import re

NUM_LAYERS = 60
LAYER_BASE = 0
SKIP_LAYERS = 0
REPRESENTATIVE = {"dense_full_attn": "last", "moe_full_index": "first"}   # dense layer 0 sits next to embedding
KIND_ORDER = ["dense_full_attn", "moe_full_index"]

PHASES = {"prefill": r"^prefill\[", "decode": r"^decode\["}

CORE = r"paged_attention_decode_sliding_window_head_1|fmha_fwd_hd128_bf16_causal_group|pa_bf16_pertokenFp8_gqa8"
COLL = r"allreduce|cross_device_reduce|reduce_scatter|ncclDevKernel"
GEMMISH = r"gemm|Cijk|mfma|flatmm|Flatmm"
COPY = r"^Memcpy|^Memset|copyBuffer"
LAST_LAYER_END = COLL


def layer_starts(ks, phase):
    is_coll = lambda n: re.search(COLL, n)
    is_norm = lambda n: "rmsnorm" in n and not is_coll(n)
    starts = []
    for c in [i for i, k in enumerate(ks) if re.search(CORE, k["name"])]:
        i, seen_gemm = c - 1, False
        while i > 0:
            nm = ks[i]["name"]
            if is_coll(nm) or "masked_embedding" in nm:
                break
            if seen_gemm and is_norm(nm):
                break
            if not re.search(COPY, nm) and re.search(GEMMISH, nm):
                seen_gemm = True
            i -= 1
        starts.append(i if (seen_gemm and is_norm(ks[i]["name"])) else i + 1)
    return starts


INDEX_SCORE = r"_index_block_score_kernel|_decode_index_score_tiled_kernel|_context_score|m3_index_score_"
KINDS = [("moe_full_index", INDEX_SCORE)]
DEFAULT_KIND = "dense_full_attn"

MILESTONES = {"core": CORE, "coll": COLL, "gemm": (GEMMISH, ["!core"]), "mlpgemm": (GEMMISH, ["coll"])}
MOE = ["moe_full_index"]
DENSE = ["dense_full_attn"]
RULES = [
    dict(module="device_copy", match=COPY),
    dict(module="attn_core_sparse", match=CORE, kinds=MOE),
    dict(module="attn_core_dense", match=CORE, kinds=DENSE),
    dict(module="all_reduce_attn", match=COLL, when=["!coll"]),
    dict(module="all_reduce_mlp", match=COLL),
    # ---- before the attention core
    dict(module="attn_qkv_gemm", match=GEMMISH, when=["!core", "!gemm"]),
    dict(module="attn_input_norm", match=r"rmsnorm", when=["!core", "!gemm"]),
    dict(module="attn_input_quant", match=r"quant", when=["!core", "!gemm"]),
    dict(module="attn_input_misc", match=r".", when=["!core", "!gemm"]),
    dict(module="sparse_index_score", match=INDEX_SCORE, when=["!core"]),
    dict(module="sparse_index_topk", match=r"_topk_index_packed_kernel|_local_topk", when=["!core"]),
    dict(module="sparse_index_cp_allgather", match=r"allgather_vec", when=["!core"]),
    dict(module="sparse_index_cp_merge", match=r"_merge_topk", when=["!core"]),
    dict(module="attn_kv_gather", match=r"cp_mha_gather_cache", when=["!core"]),
    dict(module="attn_qk_norm_rope_cache", match=r"_fused_qkv_norm_rope_cache_kernel|kn_entry_2c_sbhd", when=["!core"]),
    dict(module="attn_qk_norm", match=r"rmsnorm|QKNorm", when=["!core"]),
    dict(module="attn_qkv_quant", match=r"quant", when=["!core"]),
    dict(module="attn_qkv_gemm", match=GEMMISH, when=["!core"]),
    dict(module="attn_in_misc", match=r".", when=["!core"]),
    # ---- after the core, before the first collective
    dict(module="attn_core_reduce", match=r"pa_decode_ps_reduce", when=["!coll"]),
    dict(module="attn_out_quant", match=r"quant", when=["!coll"]),
    dict(module="attn_out_gemm", match=GEMMISH, when=["!coll"]),
    dict(module="attn_out_misc", match=r".", when=["!coll"]),
    # ---- MLP / MoE
    dict(module="post_attn_norm", match=r"rmsnorm"),
    dict(module="moe_topk", match=r"topk_gating", kinds=MOE),
    dict(module="moe_sort", match=r"moe_sort|moe_sorting", kinds=MOE),
    dict(module="moe_quant", match=r"dynamic_per_group_scaled_quant", kinds=MOE),
    dict(module="moe_expert_gemm1", match=r"mfma_moe1|gemm1_a", kinds=MOE),
    dict(module="moe_expert_gemm2", match=r"mfma_moe2|gemm2_a", kinds=MOE),
    dict(module="moe_reduce", match=r"moe_reduction", kinds=MOE),
    dict(module="mlp_act", match=r"swiglu|act_and_mul"),
    dict(module="moe_quant", match=r"quant", kinds=MOE),
    dict(module="mlp_quant", match=r"quant"),
    dict(module="mlp_gemm", match=GEMMISH, kinds=DENSE),
    dict(module="moe_gate_gemm", match=GEMMISH, when=["!mlpgemm"], kinds=MOE),
    dict(module="moe_expert_gemm", match=GEMMISH, kinds=MOE),
    dict(module="moe_misc", match=r".", kinds=MOE),
    dict(module="mlp_misc", match=r"."),
]

EXPECT = {
    "moe_full_index": ["sparse_index_score", "attn_core_sparse", "all_reduce_attn", "all_reduce_mlp"],
    "dense_full_attn": ["attn_core_dense", "mlp_gemm"],
}

NORMALIZE = [
    (r".*aiter::allreduce_fusion_kernel_1stage.*|_ZN5aiter\d+allreduce_fusion_kernel_1stage.*", "aiter::allreduce_fusion_1stage"),
    (r".*aiter::allreduce_fusion_kernel_2stage.*|_ZN5aiter\d+allreduce_fusion_kernel_2stage.*", "aiter::allreduce_fusion_2stage"),
    (r".*aiter::cross_device_reduce_2stage<.*", "aiter::cross_device_reduce_2stage"),
    (r"_ZN5aiter\d+fused_qknorm_idxrqknorm_ops\d+fusedQKNormIdxrQKNormKernel.*", "aiter::fusedQKNormIdxrQKNorm"),
    (r".*aiter::opus_moe_sorting_entry.*", "aiter::moe_sorting"),
    (r".*ck::kernel_gemm_xdl_cshuffle_v3_multi_d_b_preshuffle_2lds.*", "ck::gemm_xdl_b_preshuffle_2lds"),
    (r".*ck::kernel_gemm_xdl_cshuffle_v3_multi_d_b_preshuffle.*", "ck::gemm_xdl_b_preshuffle"),
    (r"^.*(aiter::fmha_fwd_hd128_bf16_causal_group).*", r"\1"),
]
