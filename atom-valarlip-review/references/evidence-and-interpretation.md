# Evidence and interpretation

## What was collected

The original request was made on 2026-11-26 in Asia/Shanghai. The archive freezes the calendar-date interval **2025-11-26 through 2026-11-26, including the boundary dates**: `[2025-11-25T16:00:00Z, 2026-11-26T16:00:00Z)`. This is a dated study, not a claim of continually updated coverage.

- Scanned all **3,471 PRs** in the repository inventory, including open, closed and merged PRs.
- Collected **4,209 in-window records** by the `valarLip` account across **1,375 PRs**: **1,359 inline comments, 2,636 submitted reviews, 214 PR conversation comments**. **3,001 records have nonempty bodies**.
- Enumerated 70 PR/review pages, 173 repository inline-comment pages and 69 repository issue-comment pages. The latter also supplied surrounding discussion; 13 in-window valarLip comments on ordinary issues were excluded from the PR corpus.
- Eleven PRs exceeded the first 100 review records. Their valarLip review connections were separately fetched to exhaustion. No GitHub search-result cap was used as the collection boundary.
- The source checkout used for architecture checks was `6180dbcff9e17bf857f1e3b2f25c06771d1671f9`. Historical review commits may differ substantially from that checkout.

See `manifest.json` for exact counts, overflow PRs and raw-response hashes. `history.jsonl.gz` retains reviewer records and available original diff hunks. The search script reads this archive without network access.

The corpus includes retained visible records only. Deleted comments, private draft reviews and earlier versions of edited comment bodies are not recoverable from this collection. An account-authored comment establishes what that account posted; it does not establish who or what composed it. Other contributors' quoted text is context, not automatically valarLip's view.

## Interpret a precedent

Use these evidence categories when deciding whether to repair code:

- **Current requirement:** an active request on the target PR, still applicable at its present revision. Read replies, clarifications and later review rounds before treating it as open.
- **Recurring principle:** supported by substantive remarks on more than one distinct PR. Several rereviews of one PR are one case, not independent frequency evidence.
- **Case-specific precedent:** a concrete failure or preference observed once. Transfer its invariant only after proving that the current input, contract and consequence match.
- **Hypothesis:** an analogous concern without a proved current failure. Inspect or test it; do not silently change behavior on that basis.
- **Withdrawn, superseded, accepted follow-up or status-only:** useful for chronology and exceptions; it is not an active repair requirement.

An `APPROVED` review may still contain nits; a `CHANGES_REQUESTED` review may contain optional advice alongside blockers. A merge can precede requested follow-up cleanup. Read the words and later decisions rather than using the state as a blanket severity label. Empty approvals are not positive evidence that every untouched implementation pattern is endorsed.

Separate one reviewer's acceptance from repository checks and other owners' conditions. In [#3501](https://github.com/ROCm/ATOM/pull/3501#pullrequestreview-6053642229), valarLip still asked another owner to confirm specific resume-correctness evidence despite an approval without that explanation. Do not resolve a live condition merely because an approval badge exists.

## Corrections that the skill must preserve

### A proposed fix can create the next failure

In [PR #2238's first discussion](https://github.com/ROCm/ATOM/pull/2238#issuecomment-5759461488), queue reordering and an unbounded walk motivated `appendleft(seq); break`. A [later review of the resulting scheduler](https://github.com/ROCm/ATOM/pull/2238#issuecomment-5773013258) exposed further admission and fairness problems. Review per-request deadlines, bounded work and progress for unrelated requests. Do not encode one queue operation as a universal style preference.

In [PR #2582](https://github.com/ROCm/ATOM/pull/2582#pullrequestreview-5773016502), valarLip explicitly called an earlier request “the wrong ask” after uniform filters started launching empty radix descents. The revised request preserved scalar forms when uniform and per-row buffers where actually needed. Review cost and semantics after implementing a suggestion; reviewer authorship does not make a proposed patch correct.

### A green or ready verdict can be corrected

[PR #2915 was first allowed to retain a mirrored AITER capability rule](https://github.com/ROCm/ATOM/pull/2915#pullrequestreview-5924179976). [Minutes later the reviewer withdrew the ready verdict](https://github.com/ROCm/ATOM/pull/2915#pullrequestreview-5924263206) because AITER already exposed the necessary query. The lesson is to inspect the actual dependency API and its contract. Do not preserve either “always mirror” or “always add a new upstream API” as a timeless rule.

[PR #2037](https://github.com/ROCm/ATOM/pull/2037#discussion_r4400713658) retracts a requested slice of `swa_block_tables`: that field no longer existed. [PR #2365](https://github.com/ROCm/ATOM/pull/2365#discussion_r4440197680) retracts a claim about a redundant `max(...)` absent at that head. Delete introduced no-ops and misleading explanations instead of retaining them to look responsive.

### CI labels and old measurements need actual coverage checks

In [PR #2942](https://github.com/ROCm/ATOM/pull/2942#issuecomment-6911963613), `ci:mesh` ran no model for that PR event, while replacement `ci:atom` still did not exercise the requested FlyDSL flag. A label or green workflow is insufficient; inspect event filtering, matrix, flags, model and route.

Conversely, [PR #2903](https://github.com/ROCm/ATOM/pull/2903#pullrequestreview-6072171272) accepted older performance numbers after tracing why the measured fused path and relevant baseline were unchanged. Require a documented equivalence argument for reused evidence, not an automatic rerun of every benchmark for every textual SHA change. [PR #3132](https://github.com/ROCm/ATOM/pull/3132#pullrequestreview-5887757422) explicitly withdraws an earlier request for performance numbers.

### Scope and architectural advice remain conditional

[PR #2755](https://github.com/ROCm/ATOM/pull/2755#pullrequestreview-5779243193) accepts specific architectural and test rework as follow-ups after acknowledging that prior requests caused the current shape, while retaining enumerated correctness blockers. Preserve that distinction. A cleanup principle does not authorize a large redesign or reopening a consciously deferred item.

## Updating the study

For an ordinary PR review, read that PR's live history and current dependency/source contracts. Do not refetch the entire year by default. For an explicitly requested corpus refresh, enumerate the three source types again, exhaust every nested connection, record exact time boundaries, deduplicate by source ID, retain correction chronology, and review new substantive text before revising rules. Updating a timestamp alone is not a new study.
