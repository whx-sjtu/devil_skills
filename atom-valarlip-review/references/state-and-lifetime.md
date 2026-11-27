# State and lifetime

Use these checks for scheduling, KV/state storage, speculation, transfer, weight updates and asynchronous execution. Select reachable cases relevant to the changed contract; the examples are not a mandatory new feature or test matrix. Trace the concrete producer → publication → consumer → retirement path; a helper's local shape often hides the defect.

## S1 — Preserve identity, units and frozen batch state

**Trigger:** Changes to batching, metadata, slots/pages, mixed prefill/decode, PP/PCP/TBO or target/draft handoff.

Track request identity and row ranges through filtering, padding, sharding and publication. Distinguish real rows, captured capacity, requests, tokens, logical pages, physical blocks and checkpoint units. Verify that indices mask by allocated storage, not just a logical table's width. A mutable sequence field read after scheduling or a drafter call may no longer describe the batch whose data is being consumed.

Reuse the existing span/slot producer. Freeze the needed ownership before another phase mutates shared state. Initialize newly reused slots and padding according to the consumer's real sentinel semantics; do not infer `-1`, `0`, or a clamp's meaning without tracing legal producer values. Avoid fixing fields that no longer exist.

**Checks:** Unequal lengths; multiple requests sharing one step; partial/final chunks; exact capacity boundaries; reused slots seeded with another request's data; zero/padding rows; a real production metadata object. Check values and identities, not only shapes.

**Sources:** [#2365: reused-slot failure](https://github.com/ROCm/ATOM/pull/2365#discussion_r4440187536); [#2365: frozen chunk state](https://github.com/ROCm/ATOM/pull/2365#discussion_r4455596528); [#2581: allocated-length bound](https://github.com/ROCm/ATOM/pull/2581#discussion_r4430002898); [#1910: stable graph storage and metadata contracts](https://github.com/ROCm/ATOM/pull/1910#issuecomment-5633190713).

## S2 — Cancellation, timeout and completion are different events

**Trigger:** A request is aborted, an asynchronous operation is abandoned, blocks are released early, or a transfer/staging owner changes.

For each changed resource identify its owner, last possible reader/writer, and positive proof permitting retirement. Request cancellation need not cancel queued DMA or a kernel. Pinning protects ownership but does not prove data is ready. A timeout, no-op `abandon`, missing notification or disappeared request is not proof that hardware stopped touching memory.

Keep source/destination buffers and host upload storage alive until their consumers finish. Release request-visible state separately from transport state. Preserve/quarantine unsafe storage or fail explicitly when stop cannot be proved; also bound recovery so a lost callback cannot silently leak forever. Use the owning stream/event protocol rather than adding a fence on an unrelated current stream. Unwind exceptions after partial submit and preserve statuses for work already posted.

**Checks:** Cancel before completion; completion after cancellation; timeout followed by a late reply; partial submission; failure then retry; repeated close; slot reuse with a new tenant. Assert no use-after-reuse, resurrection, lost terminal notification, double release or indefinite pin. For real device lifetime, CPU tests establish state logic only; retain any missing stream/DMA validation gap.

**Sources:** [#1894: source pins and queued restores](https://github.com/ROCm/ATOM/pull/1894#issuecomment-5300858152); [#2250: positive stop proof and quarantine](https://github.com/ROCm/ATOM/pull/2250#issuecomment-5856429933); [#2431: transfer timeout versus cancellation](https://github.com/ROCm/ATOM/pull/2431#issuecomment-6106307203); [#2509: retain statuses for partially posted work](https://github.com/ROCm/ATOM/pull/2509#discussion_r4343480450).

## S3 — Admission must preserve progress and honest capacity

**Trigger:** Prefill delays, admission estimates, reserves, prefix coalescing, lookup prefetch, preemption or waiting-queue changes.

Compare the estimator with real admission decisions and capacity after existing reservations/owners. A probe should not commit state, metrics or hash ownership unless that is its documented purpose. Avoid a second admission algorithm drifting on chunk limits, remote loads, cached prefixes or checkpoint boundaries.

Bound per-step work and check the documented progress/termination policy. Where a bounded wait is promised, maintain the correct per-request deadline rather than repeatedly renewing a shared slot's deadline. Event-driven waiting without a fixed timeout can be the intended contract; do not invent a timeout as a universal remedy. Moving a request to the tail may starve it; parking the head may block unrelated runnable work. Check actual progress for both. Include aborted tail requests, empty steps, resource pressure and remote/local precedence. Protection from preemption is not exemption from cancellation cleanup.

Prefer a shared admission fact or a small explicitly bounded approximation over mirrored policy and repeated whole-queue scans. Cache repeated calculations only when invalidation is correct; stale memoization can be worse than the original cost.

If only the tier lookup/hash is expensive, consider caching that input and re-deriving cheap current policy rather than memoizing a verdict together with its side effects. Cancellation, partial hits, no-answer retries and changing allocation can invalidate a frozen answer differently. [#2305 demonstrates permanent disarming and false watchdog state caused by that distinction](https://github.com/ROCm/ATOM/pull/2305#issuecomment-5789799544).

**Checks:** Two competing requests with different readiness; repeated skips; a head request that cannot fit; producer/consumer progress; expired deadlines; aborted requests; feature-off cost. State any knowingly accepted estimator limitation.

**Sources:** [#2238 first review](https://github.com/ROCm/ATOM/pull/2238#issuecomment-5759461488) and [later correction](https://github.com/ROCm/ATOM/pull/2238#issuecomment-5773013258); [#3106: bounded scope and stale-memo risk](https://github.com/ROCm/ATOM/pull/3106#pullrequestreview-5827580642); [#2037: scheduled requests must be protected appropriately](https://github.com/ROCm/ATOM/pull/2037#discussion_r4359504613).

## S4 — Recovery requires an explicit transaction and all participants

**Trigger:** A fail-stop operation becomes recoverable; RPC, weight sync, sleep/wake, reload or distributed error handling changes.

Trace success, partial writes, rejection, exception, timeout, retry and finalization. Keep transport scratch distinct from state needed to repair a partially changed model. Correlate every request/reply with the right session/generation; a late response must not satisfy a later call. An explicit refusal must reach the caller as an error, not a successful empty response.

Commit version/success only when the owning engine and required ranks agree. Keep serving fenced until weights and derived state are consistent. A worker-local status, same rank membership, or a mocked exception is not equivalent to the actual process-group behavior. Check that public RPC dispatch cannot bypass the owning state machine via arbitrary private method names.

**Checks:** Partial failure followed by retry, failed resume, late replies, one-rank refusal, staged work during teardown, idempotent session rejoin and real callable signatures. Preserve explicit accepted follow-ups; do not clear repair metadata merely to make a test report no remaining state.

**Sources:** [#2297: recovering an operation designed for fail-stop](https://github.com/ROCm/ATOM/pull/2297#issuecomment-6060643941); [#2297: session IDs and accepted follow-ups](https://github.com/ROCm/ATOM/pull/2297#issuecomment-6126798297); [#2297: private RPC bypass](https://github.com/ROCm/ATOM/pull/2297#discussion_r4230592851); [#3058: all-rank update transaction](https://github.com/ROCm/ATOM/pull/3058#pullrequestreview-5921118854).

## S5 — Budget memory over the serving lifetime

**Trigger:** New scratch, shape/plan caches, graph buffers, pinned weights, background lookups or retained handles.

Identify lifetime and maximum cardinality: per call, step, graph, runner, request or process. Varying prompt lengths can turn a harmless fixed-shape benchmark into unbounded cache/JIT growth. Include duplicated buffers, temporary high-water usage and allocations after KV sizing. A plan cache and its scratch cache must share compatible ownership and eviction rules.

Use an appropriate bounded capacity scheme or owner-scoped storage; do not evict storage still referenced by a graph or in-flight operation. Check stable allocation and pointer identity across capture/replay. Avoid resetting a dependency's private process-global allocator from one runner. Ensure sleep/wake, rebind and repeated initialization retire the old owner's resources safely.

**Checks:** Changing sizes, repeated capture/replay and sleep/wake, multiple owners/devices, long-running steady state, capacity boundaries, and the documented high-water budget. Different hardware can expose a path whose key set happened to be bounded on the original architecture.

**Sources:** [#2710: sparse prefill shapes cause unbounded planner/scratch growth](https://github.com/ROCm/ATOM/pull/2710#issuecomment-6486552000); [#2761: cached plans never evicted](https://github.com/ROCm/ATOM/pull/2761#discussion_r4412831364); [#1469: doubled pinned weights](https://github.com/ROCm/ATOM/pull/1469#discussion_r3526262771); [#2477: process-global cursor reset](https://github.com/ROCm/ATOM/pull/2477#discussion_r4269940605).

## S6 — Offload hits must restore a coherent model state

**Trigger:** KV cache namespaces, shared tiers, state-owning models, checkpoint layouts, lookup promises or load failure policy.

Trace cache identity, hash/layout units, actual quantization, topology/shard semantics and model/draft state. A KV prefix hit is unsafe if the matching recurrent/state checkpoint is absent or stale. Separate valid shared namespaces from fields that legitimately differ between scheduler and worker; do not salt by incidental configuration mutation.

Distinguish cache miss or declined optimization (normally recompute) from a true failed receive. Withdraw promises and complete the appropriate terminal protocol when requests disappear before load submission. Check whether native and plugin paths own blocks and restore fences differently. Validate an override against the model's actual natural layout rather than membership in a broad set of stateful layouts.

For composite connectors, route an operation through the connector that actually won/armed that request's load. The state-tier owner can be a different connector. A forwarding shell that defines every method unconditionally also makes `hasattr` insufficient to establish support; inspect the declared capability and forwarding chain. [#2053 corrected the reviewer's earlier owner-routing prescription on this distinction](https://github.com/ROCm/ATOM/pull/2053#issuecomment-5505425863).

**Checks:** Miss/decline/failure, aborted pre-admission lookups, multiple groups, prefix caching disabled, state-owning model mismatch, stale namespace, late saves, and bounded concurrent operations. Preserve deliberately shared replicas when their shard bytes and semantics are actually identical.

**Sources:** [#2598: declined loads, promises, state layout and namespace](https://github.com/ROCm/ATOM/pull/2598#issuecomment-6485510160); [#2250: model identity and native/plugin ownership](https://github.com/ROCm/ATOM/pull/2250#issuecomment-5852038302); [#2250: corrected shared-cache interpretation](https://github.com/ROCm/ATOM/pull/2250#issuecomment-5856429933).
