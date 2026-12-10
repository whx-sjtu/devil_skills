"""GLM-5.2 NVFP4 on SGLang (B200, Blackwell kernels), DP-attention + EP8, PD-disaggregated.

Validated on InferenceX glm5.2 b200 1P1D (p: TP8/DP8/EP8+DPA, d: same, MTP/EAGLE 2 steps),
prefill-node and decode-node rank-0 traces.

Notes
  * Step annotations: prefill node `step[EXTEND bs=.. toks=.. c_sq=.. c_sqsq=.. c_sqsk=.. c_sk=..]`
    (c_sk = prefix + extend KV length), decode node `step[TARGET_VERIFY bs=N]` (no context
    fields), plus `step[IDLE bs=0]` on ranks with no work. Each step is emitted 2-3x nested;
    the engine keeps the outer span.
  * DPA + EP: the 8 DP ranks advance in lockstep (MoE all-gather/reduce or DeepEP each layer),
    so one rank's step time includes waiting for the busiest rank. Do not divide a step time
    by that rank's own token count.
  * Decode runs two streams (shared expert / indexer projections on a side stream):
    kernel-dur sum per layer > wall. Report both.
"""

NUM_LAYERS = 78
LAYER_BASE = 1
SKIP_LAYERS = 6
REPRESENTATIVE = {"dense_index": "last", "index": "first", "shared_index": "first"}
KIND_ORDER = ["dense_index", "index", "shared_index"]

PHASES = {"prefill": r"^step\[(EXTEND|MIXED)", "decode": r"^step\[(TARGET_VERIFY|DECODE)"}
GROUP_STRIP = r"\s+(c_sqsq|g_sqsq|c_sq|g_sq)=.*$"

# prefill: q_a/kv_a nvjet GEMM followed by q_a_layernorm (RMSNorm over 2048); decode: fused_a_gemm
LAYER_ANCHOR = {"prefill": r"RMSNormKernel.*oi642048", "decode": r"fused_a_gemm"}
ANCHOR_SHIFT = {"prefill": -1, "decode": 0}
WALK_BACK = r"FusedAddRMSNorm"
LAST_LAYER_END = r"deep_ep.*combine|ncclDevKernel_Reduce"

KINDS = [
    ("dense_index", lambda ns: any("mqa_logits" in n for n in ns)
     and not any(m in n for n in ns for m in ("GroupProblemShape", "grouped_gemm_masked", "deep_ep", "AllGatherV"))),
    ("index", r"mqa_logits"),
]
DEFAULT_KIND = "shared_index"

GEMM = r"nvjet|TgvGemm|fused_a_gemm"
MILESTONES = {
    "addnorm": r"FusedAddRMSNorm",
    "gemm": r"fused_a_gemm|nvjet",
    "idx_rope": r"fused_q_indexer_rope|fused_k_indexer_norm_rope",
    "fmha": r"fmhaSm100",
    "pf_gemm": (r"nvjet|TgvGemm", ["fmha"]),
    "grouped": r"GroupProblemShape|grouped_gemm_masked",
}
IDXK = ["index", "dense_index"]
POST = ["addnorm>=2"]
RULES = [
    dict(module="attn_input_norm", match=r"FusedAddRMSNorm", when=["!addnorm"]),
    dict(module="post_attn_norm", match=r"FusedAddRMSNorm"),
    # ---- MoE / MLP block (after the post-attn norm)
    dict(module="moe_dp_gather(comm)", match=r"AllGatherV", when=POST),
    dict(module="moe_dp_reduce(comm)", match=r"ncclDevKernel_Reduce", when=POST),
    dict(module="moe_ep_dispatch(comm)", match=r"deep_ep.*dispatch", when=POST),
    dict(module="moe_ep_combine(comm)", match=r"deep_ep.*combine", when=POST),
    dict(module="moe_router_gemm", match=r"tiny_n_gemm|nvjet_sm100_tss", when=POST, kinds=["index", "shared_index"]),
    dict(module="moe_topk", match=r"_router_triton", when=POST),
    dict(module="moe_gemm1(gate_up)", match=r"GroupProblemShape|grouped_gemm_masked", when=POST + ["!grouped"]),
    dict(module="moe_gemm2(down)", match=r"GroupProblemShape|grouped_gemm_masked", when=POST),
    dict(module="moe_act_quant", match=r"doActivationKernel|cvt_fp16_to_fp4_expert", when=POST),
    dict(module="moe_unpermute_reduce", match=r"finalizeMoeRouting", when=POST),
    dict(module="moe_sort_quant", match=r"nvfp4_quantize|NVFP4Quantize|block_scale_interleave|PrefixSum|expandInputRows|computeStrides|triton_poi_fused__to_copy_index|mask_topk_ids|direct_copy", when=POST),
    dict(module="mlp_gemm", match=GEMM, when=POST, kinds=["dense_index"]),
    dict(module="mlp_act", match=r"act_and_mul", when=POST, kinds=["dense_index"]),
    dict(module="shared_expert", match=r"act_and_mul|nvjet|TgvGemm|splitKreduce", when=POST),
    dict(module="moe_shared_add", match=r"CUDAFunctor_add", when=POST),
    dict(module="moe_misc", match=r".", when=POST),
    # ---- attention (DPA: full-head weights, only this rank's tokens, no attention collective)
    dict(module="attn_qkv_a_proj", match=r"fused_a_gemm"),
    dict(module="attn_qkv_a_proj", match=r"nvjet", when=["!gemm"]),
    dict(module="attn_qk_norm", match=r"RMSNormKernel"),
    dict(module="indexer_qk_rope_cache", match=r"fused_q_indexer_rope|fused_k_indexer_norm_rope"),
    dict(module="indexer_logits", match=r"mqa_logits"),
    dict(module="indexer_topk", match=r"topk_transform|topk_small_batch"),
    dict(module="indexer_prep", match=r"_get_k_and_s|FillFunctor<int>"),
    dict(module="indexer_prep", match=r"Memcpy", when=["idx_rope", "!fmha"]),
    dict(module="attn_rope_quant", match=r"RopeQuantize"),
    dict(module="attn_kv_cache_write", match=r"set_mla_kv_buffer"),
    dict(module="attn_mla_core", match=r"fmhaSm100"),
    dict(module="attn_mla_reduce", match=r"fmhaReduction"),
    dict(module="attn_v_up_bmm(W_UV)", match=r"nvjet|TgvGemm", when=["fmha", "!pf_gemm"]),
    dict(module="attn_out_proj", match=r"nvjet|TgvGemm|splitKreduce", when=["fmha"]),
    dict(module="attn_q_b_proj", match=r"nvjet", when=["gemm==1"]),
    dict(module="indexer_wq_b/wk/weights_proj", match=r"nvjet|TgvGemm|splitKreduce", when=["gemm>=2", "!idx_rope"], kinds=IDXK),
    dict(module="attn_q_absorb_bmm(W_UK)", match=r"nvjet|TgvGemm"),
    dict(module="attn_misc", match=r"."),
]

EXPECT = {
    "index": ["indexer_logits", "indexer_topk", "attn_mla_core", "moe_gemm1(gate_up)"],
    "shared_index": ["attn_mla_core", "moe_gemm1(gate_up)"],
}

NORMALIZE = [
    (r".*FusedAddRMSNormKernel.*", "flashinfer::FusedAddRMSNorm"),
    (r".*RMSNormKernel.*oi642048.*", "flashinfer::RMSNorm(2048)"),
    (r".*RMSNormKernel.*oi64512.*", "flashinfer::RMSNorm(512)"),
    (r".*NVFP4QuantizeLinearKernel.*", "flashinfer::nvfp4_quantize"),
    (r".*grouped_gemm_masked_blackwell.*", "flashinfer::grouped_gemm_masked(fp4)"),
    (r".*GroupProblemShape.*", "cutlass::GroupedGemm(fp4)"),
    (r".*TgvGemmCuteExtKernel.*", "flashinfer::TgvGemm"),
    (r".*CUDAFunctor_add.*", "add"),
    (r"^tensorrt_llm::kernels::(?:cutlass_kernels::)?(\w+).*", r"trtllm::\1"),
]
