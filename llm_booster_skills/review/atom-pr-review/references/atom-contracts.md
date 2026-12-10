# ATOM contracts and code navigation

Paths are search starting points, verified against ATOM checkout `35bcbc3a6d8962a4d3a03c500151d0421c369e8e`; relocate them at the reviewed revision. Read only sections relevant to the diff.

| Area | Starting points | Contract to inspect |
| --- | --- | --- |
| Runtime and scheduling | `atom/model_engine/`, `atom/utils/forward_context.py` | Actual vs padded tokens, prefill/decode classification, request lifetime, graph buffers |
| Attention and cache | `atom/model_ops/attention_mha.py`, `attention_mla.py`, `atom/model_ops/attentions/` | Query/KV lengths, masks, cache layout, scales, slot mapping, backend dispatch |
| GDN/recurrent state | `atom/model_ops/attention_gdn.py`, `atom/model_ops/attentions/gdn_attn.py`, `atom/model_ops/fla_ops/` | Read/write slots, cold state, checkpoint restore, output aliasing |
| Models and quantization | `atom/models/`, `atom/model_ops/linear.py`, `layernorm.py`, `atom/model_loader/`, `atom/config.py` | Weight mapping, quant exclusions, normalized/quantized outputs, scale consumers |
| Framework integration | `atom/plugin/vllm/`, `atom/plugin/sglang/`, `atom/plugin/rtpllm/` | Independent metadata builders, overridden forwards, framework-owned buffers |
| Kernel dependencies | Dependency pins, AITER/MORI imports, local/installed source version | Actual supported signatures, architectures, output layouts and behavior |
| Configuration/validation | `atom/utils/envs.py`, `recipes/`, `tests/`, `.github/workflows/` | Real defaults, import-time flags, selected test paths, hardware/checkpoint coverage |

## Metadata and recurrent state

Search every constructor and consumer when fields change. Check initialization in native prefill/decode, plugin extend/verify and graph capture, according to reachable paths. Do not demand fields on paths that never read them.

Distinguish incoming read slots from outgoing write slots during forks/checkpoint restores. Check padded/sentinel indices before replacing indexing operators: negative-index behavior differs among advanced indexing, `index_select`, `index_copy_` and custom kernels. Check state reset for a cold request, ownership across requests, and accepted/rejected speculative tokens.

For caller-provided output buffers check shape, dtype, strides, padding, aliasing and whether wrappers silently clone/convert them. Verify graph replay continues reading updated buffers rather than capture-time temporaries.

## Attention and quantization

Keep query length, full KV length and cached length distinct. On prefix hits/chunked prefill verify gather/dequantization, `cu_seqlens`, bottom-right causal alignment where expected, sliding windows and sinks. Verify the selected kernel supports the actual combination, not merely the head dimension.

Check Q/K normalization and RoPE exactly once, rotary dimension and text vs multimodal position layout. Distinguish interleaved M-RoPE from contiguous section selection.

Treat BF16/FP16, FP8 and MXFP4 weight paths independently from KV-cache dtype. Inspect per-tensor/per-token/per-group scales, transposed or shuffled storage, quant exclusions and BF16 consumers of fused norm outputs. A quantized cache writer is not an automatic substitute for an unquantized writer.

## Hardware, parallelism and compiled execution

Check affected and supported TP/DP/EP/CP/PP modes; do not invent support for an absent mode. Sharded heads, replicated KV heads, rank-local tokens and collective participation can invalidate a single-device assumption. Inspect uneven/padded batches and rank-dependent branches when relevant.

Resolve ROCm GPU dispatch through the actual AITER/kernel version. Do not transplant CUDA SM-version thresholds. Check eager, compiled and captured paths affected by changed control flow; dynamic batch choices must remain valid on replay. Inspect custom-op fake outputs for dtype/shape/stride agreement and mutation/alias declarations.

A file being compile-decorated is a reason to inspect tracing/replay behavior, not by itself proof that a PR is broken. Respect repository editing instructions when implementing or instrumenting, separately from review findings.
