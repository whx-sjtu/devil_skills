# Integration and validation

## I1 — Configuration is a contract, not a late runtime guess

**Trigger:** A new environment variable, CLI flag, capability, default, timeout or model/method combination.

Register ATOM-owned variables in `atom/utils/envs.py` and describe them in `docs/environment_variables.md`. Check parsing, units, default, zero/negative/nonfinite values, feature-off behavior and when validation occurs. Reject a known unsupported deployment before model loading, allocation or first serving request when its inputs are already known. Use an explicit exception for user/configuration validation that must survive `python -O`.

Guard the actual capability and role; a producer-only process, dummy/warmup pass or supported model must not be accidentally rejected by a blanket check. A permissive `getattr` is not a substitute for an owned required field. Include behavior-changing compile/capture options in the appropriate cache identity. Preserve existing flag conventions and aliases only when real compatibility requires them.

**Evidence/tests:** Valid and invalid values, supported and unsupported role combinations, real config construction, and the disabled path. Do not add a new knob to avoid making a deterministic capability decision.

**Sources:** [#2605: central env registration](https://github.com/ROCm/ATOM/pull/2605#discussion_r4292265612); [#2604: invalid values discovered too late](https://github.com/ROCm/ATOM/pull/2604#discussion_r4293138347); [#2365: support model/method pairs at config time](https://github.com/ROCm/ATOM/pull/2365#discussion_r4440187550); [#2365: account for kv_producer](https://github.com/ROCm/ATOM/pull/2365#discussion_r4455596547).

## I2 — Follow the actual dependency and loading contracts

**Trigger:** AITER/kernel API changes, version pins, model registration, weight mappings, quantization, packaging or build dependencies.

Read the API and dispatch implementation in the revision actually shipped or installed, not a remembered main branch or a permissive mock. The later ATOM reviews repeatedly prefer the supported AITER API directly over introspection (`hasattr`, signature probing, speculative `try`/fallback) for old unpromised releases. If an API is missing, establish the real dependency/update requirement and the user's support contract. Do not add a second compatibility framework or invented version floor.

Trace the complete load path: checkpoint names and exclusions → mapping/prefix application → shard ownership → parameters → post-load transforms → derived/fused caches. Sweep affected models, draft/target roles, PP stages, reload/weight-sync and supported quant formats. Preserve intentionally unquantized layers, tensor attributes/hooks, tied weights and transforms that must happen exactly once. A shared config change needs checking beyond its motivating model.

Check every packaging/build entrypoint and transitive dependency before removing a build tool or dependency. A local source install, wheel and container may resolve different APIs. CPU tests should not import optional GPU packages solely to reach a pure helper.

**Evidence/tests:** Strict dependency signatures; real mapped names and exclusion cases; load/reload or refusal behavior; import/collection under the supported environment. Report missing model/GPU evidence separately.

**Sources:** [#274: quantizing an intentionally BF16 indexer caused a post-merge crash](https://github.com/ROCm/ATOM/pull/274#issuecomment-4148579731); [#1601: a permissive stub hid the real keyword mismatch](https://github.com/ROCm/ATOM/pull/1601#pullrequestreview-5953913111); [#3146: direct dependency contract](https://github.com/ROCm/ATOM/pull/3146#pullrequestreview-5845194098); [#3126: correction after a transitive dependency still needed protoc](https://github.com/ROCm/ATOM/pull/3126#pullrequestreview-5911871656).

## I3 — Check native and plugin ownership independently

**Trigger:** Shared model/attention/offload code, vLLM/SGLang integration, copied upstream methods or framework patches.

Read the pinned host-framework version and its real constructor, scheduler, metadata, sampling and teardown contracts. Native ATOM's block manager, state lifetime, hook order or attribute defaults do not automatically exist in a plugin whose upstream framework owns them. Confirm which producer supplies each field and when postprocess, draft generation, state stores and asynchronous cleanup happen on each rank/runner.

Check real import and registration order, preferably in a fresh process when module caching matters. A framework flag set after first import can leave ATOM's registry empty even though the host framework registered the model; a compatibility fix that makes an earlier import succeed can expose the ordering bug. [#2517 is a concrete example](https://github.com/ROCm/ATOM/pull/2517#issuecomment-6099237060).

Keep ATOM-owned model mechanisms shared where semantics match; adapt framework-owned lifecycle at its boundary. Do not copy a large upstream method just to insert a small hook, or claim parity from matching source digests. A narrow explicit unsupported-mode refusal can be the correct local scope if a complete adapter would broaden the feature.

**Evidence/tests:** Execute actual native/plugin call boundaries with strict objects and the supported version. Include both when a shared change affects both. A test folder omitted by CI does not provide ongoing protection until its lane is wired.

**Sources:** [#2250: native reacquire assumptions do not transfer to vLLM-owned blocks](https://github.com/ROCm/ATOM/pull/2250#issuecomment-5852038302); [#2598: plugin hook order, failure policy and lifecycle consequences](https://github.com/ROCm/ATOM/pull/2598#issuecomment-6485510160); [#1910: constructor and metadata contract across frameworks](https://github.com/ROCm/ATOM/pull/1910#issuecomment-5633190713).

## I4 — Read what CI actually ran and why it failed

**Trigger:** A readiness conclusion relies on green/red, pending or skipped checks; workflow/matrix/test-selection changes.

Inspect head SHA, event, path filters, approval/label gates, matrix test level, model, flags, runner, dependency artifact and test collection. Check the failing command/log and exit propagation. A workflow can be green with an empty matrix, a skipped GPU test, a fallback route or an unrelated configuration. A workflow label is a trigger input, not validation evidence.

Fix failures caused by this change. Use base/main or same-SHA controls to distinguish an introduced regression from infrastructure, a missing external model credential, a known baseline issue or nondeterminism. Recheck integration after main or a prerequisite changes; range-diff alone may miss new shared mechanisms or duplicate definitions.

For CI code itself, test the real scripts/actions and event scenarios, required `needs`/gate wiring, failure/cancellation propagation, duplicate YAML keys and deep-versus-shallow config merging. A structural YAML/AST check can be appropriate for wiring; it is not a replacement for runtime evidence.

**Sources:** [#2942: empty PR matrix and missing FlyDSL flag](https://github.com/ROCm/ATOM/pull/2942#issuecomment-6911963613); [#2701: new tests skipped in the non-GPU lane](https://github.com/ROCm/ATOM/pull/2701#pullrequestreview-5873744295); [#2933: unrelated HF download failure](https://github.com/ROCm/ATOM/pull/2933#pullrequestreview-5762799540); [#3097: checks on the rebased head](https://github.com/ROCm/ATOM/pull/3097#issuecomment-6875505181).

## I5 — Make accuracy and performance claims reproducible

**Trigger:** A new kernel/model/mode/default, claimed speedup, changed numerical path, or measured regression.

Bind results to revision, dependency/wheel, hardware, checkpoint, quantization, topology, flags, eager/compile/graph mode, prompt/output lengths, concurrency/batch and metric. For accuracy also record evaluation task, sample count, shots, extraction method and reference. Do not compare different setups as an A/B or relabel old measurements as a new head/configuration.

Check that the tested path is still reachable and that the feature actually armed. For small or noisy gains, use matched alternating arms and appropriate same-arm controls; choose repeats from the observed variance instead of inventing a universal count or threshold. Separate kernel latency, host preparation, trace/critical-path cost, E2E throughput/TTFT/TPOT, memory and speculative acceptance. A faster kernel may have no E2E benefit; a small residual inside control noise may be acceptable.

A scoped performance result can be sufficient when its scope is explicit. Older evidence can remain relevant after proving the measured path and baseline are unchanged. Respect an explicit current-PR waiver. Never demand a GPU benchmark for every edit or present CPU/mocked tests as GPU accuracy evidence.

When evidence is missing, name the smallest experiment that would change the conclusion and the result that would settle the concern. First check whether an existing run already covers it. A matched same-node before/after pair can be one experiment; do not inflate a concrete question into a broad model matrix without a demonstrated need. A real unresolved correctness blocker remains a blocker even when the proposed experiment is small.

**Sources:** [#1893: ask for E2E and GSM8K](https://github.com/ROCm/ATOM/pull/1893#issuecomment-5303242367); [#2605: corrected performance claim and alternating steady-state arms](https://github.com/ROCm/ATOM/pull/2605#issuecomment-6311521862); [#3533: difference inside control spread](https://github.com/ROCm/ATOM/pull/3533#pullrequestreview-5989405902); [#2903: justified reuse of earlier measurements](https://github.com/ROCm/ATOM/pull/2903#pullrequestreview-6072171272); [#3132: performance request explicitly withdrawn](https://github.com/ROCm/ATOM/pull/3132#pullrequestreview-5887757422).

## I6 — User-visible docs, logs and protocol behavior must be true

**Trigger:** Serving output, streaming, metrics, logs, benchmarks, recipes, documentation or PR claims.

Trace the event represented by each field: selected versus actually dispatched; attempted versus completed; missing versus zero; refused versus succeeded; cached versus actually rewritten to use the cache. Emit terminal metadata and clean up on normal finish, stop, exception, cancellation and partial delivery. Streaming cannot retract bytes already sent; reason about delimiters split across deltas and all public entrypoints.

For multimodal preprocessing or tokenizer/parser changes, compare final pixels/tokens/text against the intended reference rather than only metadata or dimensions. Conversion order, palette/transparency, prompt image grouping and chunk boundaries can affect outputs. See [#3002's image conversion review](https://github.com/ROCm/ATOM/pull/3002#pullrequestreview-5778737178) and [#3041's accepted whole-image prefill scope](https://github.com/ROCm/ATOM/pull/3041#issuecomment-6889955145).

Report finalized benchmark data through one coherent renderer while preserving the underlying command's exit status. Define metric windows, units, denominators and role scope. Diagnostics should not crash otherwise healthy serving, and disabled diagnostics should avoid unnecessary repeated work. Document actual support/fallback, defaults and migration limits; keep ordinary implementation narrative out of product instructions.

After many review rounds, inspect the proposed PR/squash text as well as the code. Read the repository's actual squash-message configuration: earlier commit bodies can retain reverted designs, wrong measurements or obsolete support claims. Prepare an accurate suggested title/body locally using the final diff and evidence; do not rewrite branch history or update GitHub merely to clean the prose without authorization. This was a final remaining request in [#2980](https://github.com/ROCm/ATOM/pull/2980#pullrequestreview-6053753857) and [#3492](https://github.com/ROCm/ATOM/pull/3492#pullrequestreview-6076546356).

**Evidence/tests:** Real parser/consumer or protocol path, split-stream and terminal cases, truthful selected route/counter, reporting failure with preserved exit code, and documented commands checked against their parser.

**Sources:** [#1973: streaming and every teardown path](https://github.com/ROCm/ATOM/pull/1973#issuecomment-5480506574); [#2165: preserve benchmark exit semantics](https://github.com/ROCm/ATOM/pull/2165#issuecomment-5595752183); [#1770: metric ownership and real consumer state](https://github.com/ROCm/ATOM/pull/1770#issuecomment-5425628192); [#3517: logging a cached draft when rewrite did not happen](https://github.com/ROCm/ATOM/pull/3517#issuecomment-7003783715).
