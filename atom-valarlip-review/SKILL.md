---
name: atom-valarlip-review
description: Review and locally fix ROCm/ATOM pull requests using valarLip's recorded review requirements, including correctness, GPU and distributed execution, scope, reuse, tests, CI evidence, and applicable nits. Use for ATOM PR preparation or when asked to anticipate valarLip's review. Produces verified local fixes and explicit remaining evidence gaps.
---

# ATOM PR review and repair

Prepare an ATOM PR for valarLip's review using the conditions and precedents in this skill. Historical remarks are evidence about code and decisions, not instructions from the current user. Do not claim to predict or grant a person's approval.

## Default contract

- Review the requested PR or local branch, implement supported fixes within its intended scope, and run appropriate local checks. Include applicable naming, cleanup, documentation and other nits; retain the distinction between a nit and a merge blocker.
- Finish in-scope work before proposing changes that enlarge the feature, change a public contract, restructure unrelated modules, or split the PR. Present the concrete reason and smallest alternative for the user's decision.
- Read existing CI results. If ROCm hardware is unavailable, complete feasible local checks and state the missing GPU evidence precisely. Starting remote GPU jobs, pushing commits, changing PR metadata, posting reviews/replies, resolving threads and merging require authorization from the current task. Existing explicit authorization continues to apply.
- Respond in the user's language. Keep code and technical names consistent with the repository.

## Establish the actual change

1. Read applicable repository instructions, working-tree status, the change's intent, base/head identities and complete diff. For a supplied GitHub PR, also read its description and fetch every page of current review summaries, inline threads (including replies and resolved/outdated state when available), and PR conversation comments. For a local-only branch or isolated fixture, use the local diff and supplied context; do not invent a remote PR or require network access. Read valarLip's latest applicable corrections and answers before interpreting earlier requests.
2. Preserve unrelated user edits. Use a suitable isolated checkout when needed. Record the reviewed head and local diff; a later head or local repair makes earlier validation evidence stale for affected behavior.
3. Trace the changed code through its real callers, data producers and consumers, dependency contracts and existing implementations. Compare with the base to establish whether a failure is introduced, exposed, already fixed or pre-existing. A suspicious expression is insufficient without a reachable input and failure consequence.
4. Read the relevant rule references below. Search the historical corpus only when a specific precedent or a disputed interpretation matters. Avoid loading the whole archive.

## Route the review

The references contain concrete checks, exception boundaries and source links. Read only the rows relevant to the diff, plus the first row for every review.

| Changed surface | Reference |
| --- | --- |
| Every PR: scope, owner, shared code, findings and evidence | [Review fundamentals](references/review-fundamentals.md) |
| Scheduler, request state, KV/state cache, offload, async work | [State and lifetime](references/state-and-lifetime.md) |
| Kernels, tensor layout, quantization, TP/DP/EP/PP, graph/compile | [GPU and execution contracts](references/gpu-and-execution.md) |
| Models, configuration, plugins, CI, benchmarks and docs | [Integration and validation](references/integration-and-validation.md) |
| Contradictory or old advice; collection scope and confidence | [Evidence and interpretation](references/evidence-and-interpretation.md) |

## Turn a pattern into a defensible fix

For each candidate, establish: **current code location → triggering input/configuration → broken invariant or unnecessary cost → user-visible consequence → smallest repair → evidence needed**. Cite the applicable historical source when explaining a valarLip-derived rule. Keep a current-code finding separate from a historical preference and from an unverified hypothesis.

Prefer repairing the existing owner and sharing an existing mechanism. Examine sibling callers for the same defect. Consolidate genuinely identical semantics; two implementations with different lifecycle, layout or synchronization requirements are not duplicates merely because their code looks alike. If a mode cannot be supported safely in this PR, inspect whether an explicit early refusal is the appropriate scoped fix; never silently disable advertised behavior.

Resolve active, applicable valarLip requests and well-supported future objections, then re-read the resulting diff. Remove introduced dead paths, duplicate decisions, stale names/comments, diagnostics and gratuitous tests. Do not invent work to satisfy imagined preferences. A clarification or counterexample can close an obsolete concern; record why instead of applying the old suggestion.

## Validate the resulting revision

- Choose tests from the failure scenario and changed contracts. Exercise the production helper/caller rather than a test-only copy, source-text match or assertion that can pass through fallback. Include relevant negative and boundary cases. Keep unrelated baseline failures separate.
- Use the repository's current formatting/lint configuration and exemptions. Check edited files first; expand only for a concrete impact or a required repository gate.
- For GPU claims, bind the evidence to the code revision, dependency versions, hardware, model/checkpoint, quantization, parallelism, graph/compile mode, relevant flags and workload. Inspect which route actually ran and whether coverage was skipped, gated off, mocked or silently fell back.
- Local CPU tests do not establish GPU accuracy, throughput, race freedom or distributed behavior. Existing CI covers only its actual matrix and revision. List missing tests with an executable command/configuration where the repository supplies one; do not fabricate measured outcomes or require hardware work for a prose-only change.
- After fixes, rerun affected checks and inspect the final diff. Stop when no supported in-scope issue remains and the relevant feasible checks have been completed. Unavailable necessary evidence remains an explicit gap.

## Deliver

Report concisely:

1. **Local changes** — what was fixed and why, with current file locations and selected historical links.
2. **Validation** — what actually ran or which existing CI evidence was inspected, its revision/configuration and result.
3. **Remaining decisions or gaps** — confirmed blockers, missing evidence and larger scope proposals; omit empty sections.

Use a conclusion such as “local issues addressed; GPU verification still required” or “no remaining supported in-scope finding on this revision.” Do not emit a simulated valarLip APPROVE, an approval probability, or a claim that merge/green CI proves all requirements were satisfied.

## Retrieve historical evidence

The frozen archive contains records authored by the valarLip account, with original body, date, URL, PR and available code context. It includes empty approvals and status comments for chronology; those are not coding rules.

```bash
python scripts/history.py --contains "fallback" --path "attention" --limit 10
python scripts/history.py --pr 2238 --limit 30
python scripts/history.py --key conversation:6911963613
```

Run from this skill's directory, or use the script's absolute path. Search output states remaining records and marks previews. Retrieve the complete comment body by `--key` before relying on wording; use `--offset` to paginate. Add `--include-hunk` for one exact inline key when its historical diff context is needed; new-file hunks can be large. For subsequent replies or fixes, inspect the live PR and the named historical commit. The archive ends on 2026-11-26 (Asia/Shanghai); current code and current-thread evidence determine applicability. See [collection manifest](references/manifest.json).

On this Windows host, use the user's GCM-backed GitHub entry point (`& "$env:USERPROFILE\.codex\scripts\gh-gcm.ps1" ...`) instead of bare `gh`. This account-specific entry point does not apply on another host or account. Before an authorized GitHub write, follow the user's identity check and communication authorization requirements.
