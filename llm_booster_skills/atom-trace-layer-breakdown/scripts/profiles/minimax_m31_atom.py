"""MiniMax-M3.1 (MiniMaxM3, lightning-indexer sparse attention) on ATOM native server, pure TP.

Validated on MiniMax-M3.1-Flash-Quark-MXFP4, TP4 prefill node of a PD / E/P/D deployment,
rank 0: layers 0-58 classified with no UNCLASSIFIED kernel.

Layer kinds (config.json moe_layer_freq; every layer has sparse attention + indexer)
  dense_sparse_attn  layers 0-2  (moe_layer_freq == 0): dense MLP
  moe_sparse_attn    layers 3-59: MoE (128 experts, top-4, 1 shared expert)
M3 tells its kinds apart by the indexer; M3.1 has the indexer in every layer, so the kind
is told by the MoE kernels. Layer cut and module rules are minimax_m3_atom's.

Notes
  * Layers 3, 17, 31, 45 carry 25 kernels instead of 23 (an extra triton add, moe_misc);
    the MoE representative is layer 10, not the first MoE layer.
  * The last layer is cut short: its o_proj, all-reduce and MoE (and lm_head) run in the next
    torch.compile region, outside the prefill[...] GPU annotation. It shows 8 kernels and is
    counted as dense_sparse_attn; read layers 0-58.
"""
import importlib.util
import os

_spec = importlib.util.spec_from_file_location(
    "minimax_m3_atom", os.path.join(os.path.dirname(os.path.abspath(__file__)), "minimax_m3_atom.py")
)
_m3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_m3)

NUM_LAYERS = 60
LAYER_BASE = 0
SKIP_LAYERS = 0
PHASES = _m3.PHASES
CORE, COLL, GEMMISH, COPY = _m3.CORE, _m3.COLL, _m3.GEMMISH, _m3.COPY
LAST_LAYER_END = _m3.LAST_LAYER_END
layer_starts = _m3.layer_starts
MILESTONES = _m3.MILESTONES
NORMALIZE = _m3.NORMALIZE

MOE_KERNELS = r"moe_sort|moe_sorting|gemm1_a4w4|gemm2_a4w4|mfma_moe1|mfma_moe2|topk_gating"
KINDS = [("moe_sparse_attn", MOE_KERNELS)]
DEFAULT_KIND = "dense_sparse_attn"
KIND_ORDER = ["dense_sparse_attn", "moe_sparse_attn"]
REPRESENTATIVE = {"dense_sparse_attn": 2, "moe_sparse_attn": 10}

MOE = ["moe_sparse_attn"]
DENSE = ["dense_sparse_attn"]
_KIND_OF_M3 = {"moe_full_index": "moe_sparse_attn", "dense_full_attn": "dense_sparse_attn"}
RULES = []
for _rule in _m3.RULES:
    if _rule["module"] == "attn_core_dense":
        continue  # every M3.1 layer runs the sparse core
    _rule = dict(_rule)
    if _rule["module"] == "attn_core_sparse":
        _rule.pop("kinds", None)
    elif "kinds" in _rule:
        _rule["kinds"] = [_KIND_OF_M3.get(k, k) for k in _rule["kinds"]]
    RULES.append(_rule)

EXPECT = {
    "moe_sparse_attn": ["sparse_index_score", "attn_core_sparse", "moe_expert_gemm1", "moe_expert_gemm2",
                        "all_reduce_attn", "all_reduce_mlp"],
    "dense_sparse_attn": ["sparse_index_score", "attn_core_sparse", "mlp_gemm", "all_reduce_attn"],
}
