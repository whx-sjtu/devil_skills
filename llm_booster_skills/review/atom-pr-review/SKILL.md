---
name: atom-pr-review
description: Review ROCm/ATOM pull requests for reachable correctness and compatibility regressions across native inference, AITER kernels, and framework plugins. Use for reviewing a PR or diff, including re-review after fixes.
---

# ATOM PR review

Produce actionable findings against a fixed revision, with supported triggers and evidence. Review the requested scope; do not turn a review into implementation or publish comments unless the user requested those actions.

## Resolve the target repository

This skill lives in LLM-Booster but reviews **ROCm/ATOM**, not LLM-Booster.
The default checkout is `../ATOM` relative to the LLM-Booster repository root,
or `../../../../ATOM` relative to this skill directory. Resolve from the skill
location, never from the shell's current directory. An explicit user-supplied
ATOM checkout takes precedence. Confirm the directory is a Git repository and
inspect its remotes before fetching; the expected upstream is `ROCm/ATOM`.
If absent or mismatched, locate the requested checkout or report the missing
location instead of reviewing LLM-Booster by accident. Source paths below are
relative to the selected ATOM checkout (or its pinned review snapshot).

## Establish the revision and execution surface

- Read applicable repository instructions in the checkout being reviewed. Pin the PR head and target SHAs, compute the merge-base, and record them in the review. Preserve existing local changes; use an isolated checkout or source snapshot when needed.
- Read the PR description, diff, dependency changes and relevant discussion. For re-review, fetch issue comments, submitted reviews and inline comments separately; `gh pr view --comments` does not include all inline threads. Use paginated GitHub APIs and account for outdated/resolved threads.
- Inspect both sides when branches diverge. A clean textual merge is not proof of behavioral compatibility; account for coordinated changes before reporting a mismatch. Do not substitute the local checkout or newer upstream code for the pinned revisions.
- Identify affected model families, native/plugin entry points, supported hardware, quantization and execution modes. Confirm actual gates/defaults in the reviewed revision rather than assuming every combination is supported.

## Trace changed contracts beyond the diff

Use [ATOM contracts](references/atom-contracts.md) for code navigation and risk-specific checks. Search repository-wide for callers, metadata constructors, overrides, registries, fake/custom-op implementations and tests. A new field with a default of `None` is not compatible if a consumer now unconditionally needs a tensor.

Trace the producer, intermediate representation and consumer together: shape, dtype, device, strides/layout, scale format, ownership and lifetime. Verify alternate backends and plugin adapters only when they actually share the changed contract; inheritance alone does not prove a path is reached.

Check dispatch conditions against the called kernel's supported inputs, including boundary values. Preserve the distinction between weight quantization, activation quantization and KV-cache dtype. Check fallback paths, prefix hits and chunked prefill when they reach changed code.

For each suspected issue establish:

1. A supported configuration and reachable call path.
2. The changed contract and the first operation that violates it.
3. Observable impact: crash, incorrect output/state, hang or demonstrated performance regression.
4. Why paired edits, guards or fallbacks do not prevent the failure.
5. The behavior of the same path before the PR; exclude unrelated existing defects.

Report source-supported failures even when GPU execution is unavailable, but distinguish static evidence from reproduced effects. Missing tests or a theoretical missing guard alone are not correctness findings.

## Select validation proportional to the change

- Cache/state, attention, quantization or model math: use [atom-numerical-review](../atom-numerical-review/SKILL.md).
- Performance claims, fusion thresholds, synchronization or graph capture/replay: use [atom-performance-review](../atom-performance-review/SKILL.md).
- Pure moves/renames: compare moved bodies and bindings, callers/imports and registrations. Separate relocation from behavior changes; a matching body does not prove import-time behavior is unchanged.
- CI changes: trace test selection, skip conditions, model catalogs and hardware requirements. A green job that skipped the new backend is not evidence that it works.

Choose focused tests from the pinned repository and inspect their dependencies before running. Consult `.github/workflows/pre-checks.yaml`, affected test workflows, `.claude/commands/ci-pr-guide.md` and relevant recipes, resolving discrepancies against actual code/configuration. Do not assume the entire suite is CPU-only or install GPU dependencies blindly. Capture commands, outcomes and unavailable coverage. Do not format or modify reviewed files as part of checking them.

## Deliver findings

Lead with findings ordered by severity. Each finding needs a short title, the smallest relevant changed-line location, trigger, causal explanation and consequence. Prefer immutable GitHub links with full SHAs for remote PRs. Include a concise correction direction when clear.

Use P1 for supported-path failures requiring prompt correction, P2 for narrower defects, and reserve P0 for demonstrated broad critical failures. Keep questions and validation gaps separate from confirmed findings. Do not pad the review with style preferences or speculative failures. If no concrete issue is found, say so and state inspected paths and material limits; do not certify correctness.

End with the reviewed revision and validation summary. Before publishing an authorized review/comment, check whether the head changed; if it did, re-check affected findings or explicitly label the comment as reviewing the older SHA.

## Sources

Adapted from vLLM `pr-checklist`, TensorRT-LLM semantic compatibility review and code-contribution guidance. See [selection and adaptations](references/adaptations.md) and [pinned source manifest](references/sources.json). Original snapshots in `references/upstream/` are provenance, not additional instructions to execute. They are not standalone installed upstream skills; their external dependencies/references have not been bundled.
