---
name: atom-numerical-review
description: Review numerical and state correctness of ROCm/ATOM changes to attention, quantization, prefix caches, chunked prefill, GDN/Mamba or speculative decoding. Use when a PR changes model math or state reuse, not for unrelated documentation changes.
---

# ATOM numerical and state review

Resolve ATOM as `../../../../ATOM` relative to this skill directory, or use the user's explicit checkout. Confirm its Git identity and pin the review revisions as described in [atom-pr-review](../atom-pr-review/SKILL.md). All source paths here refer to ATOM, not the hosting LLM-Booster repository.

## Separate arithmetic from state semantics

A token can differ between prefill and decode for two independent reasons:

- The operators use different numerical algorithms at different batch sizes, shapes, dtypes or hardware dispatches.
- The paths consume different logical state: missing cached KV, incorrect sliding window, stale conv/SSM state, wrong checkpoint or rejected speculative tokens.

Determinism for a fixed shape is not batch invariance across shapes. Passing GSM8K does not prove cache/state equivalence. Conversely, nonzero KL or changed generated text alone does not prove a state bug.

## Choose a small discriminating comparison

Use the supported configurations reached by the diff; do not build an exhaustive cross-product.

| Changed path | Compare |
| --- | --- |
| Attention/cache | Fresh full prefill vs chunked prefill of identical token IDs; cold execution vs restored prefix at the same prediction position |
| GDN/Mamba | Fresh recurrence vs chunk/checkpoint restore, including a cold state, reused slot and separate read/write slots where supported |
| Quant/fusion | Unfused vs fused outputs/scales, plus the downstream consumer; relevant weight/activation/KV dtypes independently |
| Shape dispatch | A token alone vs batched; cases just below, at and above the changed dispatch threshold |
| Speculative decoding | Accepted/rejected-token state transitions and target-model reference; validate with forced acceptance disabled |
| Multimodal RoPE | Text positions plus distinct temporal/height/width positions when the changed model supports them |
| Compiled execution | Eager vs compiled/captured execution; replay with updated contents and supported batch buckets |

For cache-hit claims confirm a real hit and restored state, not just repeated requests. Verify the same tokenization, prompt prefix, prediction position, mask and sampling settings. Confirm the intended kernel/backend executes. For graph issues compare multiple replays, not just capture/warmup.

Prefer teacher-forced logits or aligned token logprobs when available. Generated strings diverge after the first different token and are weak local diagnostics. A chosen-token logprob comparison is not full-distribution KL: true KL requires aligned normalized distributions over the same vocabulary. If ATOM exposes only limited logprobs, name the measured statistic accurately and state its limits.

## Calibrate numerical expectations

Record dtype, hardware, AITER/framework versions, normalization/quantization order and the reference path. Use dtype- and operation-appropriate tolerances supported by the reference and baseline variability, not a universal zero-KL or bit-identity requirement. Check NaN/Inf, absolute/relative errors and scale layout where relevant. Do not relax thresholds merely to make a candidate pass.

For purportedly bit-identical arithmetic, test that claim directly on representative inputs, including strided views and tail/padded shapes. For approximate kernels, distinguish expected rounding from systematic context/state loss using a smaller controlled case. MoE routing can amplify small arithmetic differences; localize before assigning the cause to cache logic.

## Validate using ATOM's actual surfaces

Find model recipes under `recipes/`, relevant tests under `tests/`, and affected code via [ATOM contracts](../atom-pr-review/references/atom-contracts.md). Native and vLLM/SGLang/RTP-LLM plugin entry points can have different metadata builders and quantization plumbing. Test the changed shared path through an affected adapter when possible.

Use existing ATOM tensor-dump/debug utilities when appropriate; inspect their current instructions and overhead. Do not inject ad-hoc instrumentation into traced model code if a call-site hook or eager reproducer suffices. Preserve graph-sensitive failures rather than assuming eager parity rules them out.

If resources are unavailable, document the exact untested comparison and provide source evidence for any reportable defect. Do not claim a GPU reproduction based on mocks, syntax checks or a source-only harness. Keep validation gaps distinct from findings.

Report configuration, token/state setup, command, baseline vs candidate metric and uncertainty. Attach a minimal reproducer when actually run; otherwise label it as a proposed validation.

## Source and adaptation

Based on SGLang `kl-consistency-test`; the unmodified snapshot and original license are in `references/upstream/`, with immutable URLs/hashes in [sources.json](references/sources.json). Adapted on 2026-10-12: replaced SGLang-specific helpers with ATOM path discovery, made observability limits explicit, and separated calibrated numerical error from state correctness. Upstream snapshots are provenance, not executable instructions or fully installed upstream packages.
