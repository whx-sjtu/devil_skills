# Review fundamentals

These are recurring principles with illustrative sources, not a list of defects presumed to exist in every PR. Read linked remarks in their PR chronology when an interpretation affects the fix. The other references specialize these checks for particular subsystems.

## F1 — One reviewable purpose, bounded repair

**Trigger:** A feature PR also changes unrelated defaults, logging policy, public names, dependency behavior, or a second feature.

Compare each hunk with the PR's stated purpose and acceptance question. Keep changes necessary to make that purpose correct and verifiable. Propose splitting independently testable features or large cleanup; do not silently drop functionality or reset someone else's work. An adjacent change requested in one round can be withdrawn in a later round after its cost is understood.

**Check:** The reduced or repaired diff still fulfills the requested feature and its documented support envelope. Describe deferred work accurately rather than calling it implemented.

**Sources:** [#17: “one feature one PR”](https://github.com/ROCm/ATOM/pull/17#issuecomment-3588025306); [#2165: independently reviewable pieces](https://github.com/ROCm/ATOM/pull/2165#issuecomment-5595752183); [#2701: move unrelated behavior to its own PR](https://github.com/ROCm/ATOM/pull/2701#discussion_r4490194226).

## F2 — Repair the owner and reuse a real operation

**Trigger:** A caller works around a shared defect, model classes accumulate nearly identical branches, or ATOM reimplements an AITER operation.

Search the repository **and the actual dependency revision** for the existing owner/API. Trace its data and failure contract before reusing it. Put shared all-reduce, shuffle/layout, dispatch or allocation semantics at the layer that owns them, and repair equivalent affected callers within scope. Keep model-specific policy where the variation truly belongs.

Prefer a direct call or a small extension of an existing helper. Do not create an empty capability object, a forwarding module, a second implementation or broad compatibility probing to anticipate hypothetical future consumers. Conversely, do not force genuinely different layouts, numerical rules or ownership into one helper for line-count reduction. Shared GPU helpers can change generated code and spills: verify the consequence.

For a new API/subsystem, identify its first real consumer and observable behavior. A later test-only hub is not production integration: [#3257 asks to ship the decoder with its caller](https://github.com/ROCm/ATOM/pull/3257#pullrequestreview-5885643599), and [#3269 asks for a non-test index caller](https://github.com/ROCm/ATOM/pull/3269#pullrequestreview-5885710741). A concrete imminent stacked consumer or explicitly accepted independently useful kernel can justify staging; do not turn this preference into a universal ban on component-first work.

**Check:** The real production caller reaches the operation; all accepted callers still satisfy its preconditions. An upstream fix is a proposal or a separately authorized change, not permission to modify another repository.

**Sources:** [#57: use the utility in AITER](https://github.com/ROCm/ATOM/pull/57#discussion_r2621829534); [#1793: shuffle semantics belong in the shuffle operation](https://github.com/ROCm/ATOM/pull/1793#discussion_r3725517406); [#2641: root fix belongs in FusedMoE](https://github.com/ROCm/ATOM/pull/2641#discussion_r4415139800); [#2915: reuse the existing public capability query](https://github.com/ROCm/ATOM/pull/2915#pullrequestreview-5924263206).

## F3 — Compute one fact once, in its proper units

**Trigger:** New mirrored counters, equivalent booleans, duplicated dispatch conditions, configuration tables or independently reconstructed spans.

Identify the producer and every consumer. Make scheduling, metadata construction and execution read the same decision where it really is one fact. Do not recompute a kernel choice deeper in a runner, reconstruct request spans independently, or carry an alias whose only purpose is renaming another value.

Keep distinct values when they represent different things: allocated capacity versus valid rows, tokens versus requests, logical versus physical positions, target versus draft state, and admission estimates versus reservations. Name the difference and test cases where the values diverge. An estimator used for control must agree with actual admission or explicitly bound its error.

**Check:** Use ragged requests, partial chunks, mixed phases and disabled-feature configurations that make duplicated formulas disagree. A single homogeneous sample will often conceal drift.

**Sources:** [#2365: “One fact derived three ways drifts silently”](https://github.com/ROCm/ATOM/pull/2365#discussion_r4455596621); [#2569: both sides should read one predicate](https://github.com/ROCm/ATOM/pull/2569#discussion_r4273352483); [#2581: consume the existing decode spans](https://github.com/ROCm/ATOM/pull/2581#discussion_r4526650291).

## F4 — A regression test must observe production behavior

**Trigger:** A bug fix or contract change relies on new tests, extensive mocks, AST scans, source-string checks or copied calculations.

Follow what the test actually imports, calls and observes. Exercise the production helper and, when wiring matters, its production caller. Check that a double has the real signature, slots and lifecycle: a permissive mock can accept an argument or field that production rejects. Test the concrete failing input, negative path or transition; use unequal/sentinel data when shape-only checks cannot expose a wrong row or stale slot.

For a regression claim, establish that the test distinguishes the broken behavior; a targeted revert can demonstrate this when useful. Equivalence guards may legitimately pass on both base and head—label them correctly. Check collection and skips in the intended CI lane. Reuse existing fixtures instead of introducing another test framework or shaping production imports around a test technique.

If tests patch global clocks, architecture caches, imports or process state, or start workers/threads, inspect cleanup on both success and failed assertions. Restore the real state and retire test-owned resources; a leaked worker observing a later test's fake clock can make a suite order-dependent.

Remove assertions that merely repeat documented arithmetic, duplicate the implementation under review, or assert a source spelling. An independent reference/oracle, including a compact attributed upstream implementation needed for CPU tests, can provide real comparison evidence; check that it does not share the very mistake being tested. A structural check can supplement behavioral evidence when the structural property is itself the contract. Do not demand new tests for every comment or mechanical low-impact cleanup.

**Sources:** [#1961: “a paraphrase grades its own homework”](https://github.com/ROCm/ATOM/pull/1961#issuecomment-5386212364); [#2561: SimpleNamespace concealed the real object contract](https://github.com/ROCm/ATOM/pull/2561#discussion_r4356505669); [#2701: a test that never calls ATOM](https://github.com/ROCm/ATOM/pull/2701#discussion_r4436366941); [#2582: remove tests that grade documentation arithmetic](https://github.com/ROCm/ATOM/pull/2582#discussion_r4443213419).

## F5 — Finish applicable nits without manufacturing churn

**Trigger:** The changed area contains stale names, redundant branches/casts, dead parameters/state, debug output, repeated explanations or avoidable local imports.

Read the actual callers and initialization guarantees before deleting anything. Use direct fields where construction guarantees them; a defaulting `getattr` can hide a broken contract. Remove no-op conversions, unread fields, duplicate forwarding and obsolete fallback branches. Move imports to ordinary module scope unless a real optional dependency or cycle requires otherwise. Preserve the repository's current formatting rules, license/header convention and vendored-file exceptions.

Names should describe current behavior and units. Comments should preserve the reason or invariant needed to change code safely, not narrate the patch, review rounds or implementation steps. For a necessary temporary workaround, record its removal condition. Update nearby docs together with the code; avoid duplicating private implementation tables across guides.

**Check:** Search remaining readers and names, run focused formatting/lint and the affected behavior check. Keep genuine public compatibility and optional-dependency constraints. Do not use “valarLip might prefer it” to justify unrelated renames.

**Sources:** [#2678: guaranteed field makes getattr unnecessary](https://github.com/ROCm/ATOM/pull/2678#discussion_r4355857404); [#2581: dead parameter and two names with different contracts](https://github.com/ROCm/ATOM/pull/2581#discussion_r4526650424); [#2701: “Keep only the constraints”](https://github.com/ROCm/ATOM/pull/2701#discussion_r4436366948); [#1585: explain when a workaround can be removed](https://github.com/ROCm/ATOM/pull/1585#discussion_r3649921414).

## F6 — Recheck the fix and its new consequences

A reply saying “fixed,” a resolved thread, passing mocks or an earlier approval does not establish the current contract. Compare the concrete revised path against the failure scenario and test the new behavior. A change may remove the original wrong-result bug while adding repeated allocations, breaking another role or invalidating its measurement.

Do not repeatedly demand an already proved invariant. Read the author's counterexample and the reviewer's explicit withdrawal. Distinguish introduced failures from same-head noise, base failures, unavailable external resources and known accepted limitations.

**Sources:** [#2037: retract a requested change to a removed field](https://github.com/ROCm/ATOM/pull/2037#discussion_r4400713658); [#2582: revise an earlier request after it introduced extra work](https://github.com/ROCm/ATOM/pull/2582#pullrequestreview-5773016502); [#3217: pending relevant accuracy versus an unrelated main failure](https://github.com/ROCm/ATOM/pull/3217#pullrequestreview-5871540832). See [interpretation examples](evidence-and-interpretation.md) for more reversals.
