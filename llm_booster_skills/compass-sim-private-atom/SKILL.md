---
name: compass-sim-private-atom
description: Simulate an ATOM serving configuration, PD-disaggregated xPyD included, with ATOM Compass from jgong5/ATOM's feature/atomcompass_new branch, aligned to real runs of a private ATOM fork that has no Compass. Builds one aligned tree (the fork merged with Compass) and uses it for real runs, calibration and simulation; a real A/B against the fork runs only when the user asks for one. Use when asked to predict, simulate or compare a deployment against a real run; to calibrate (fit) Compass laws; to check that a merged tree serves like the fork; or to explain a gap between a simulated and a real run.
---

# Compass simulation aligned to a private ATOM fork

## What Compass is, and why alignment matters

Compass replaces ATOM's forward pass and the KV transfer between instances. The scheduler, KV block manager,
prefix cache, API server and router run **unchanged, as real code**, on a simulated clock. Each forward step costs
what a **law** predicts. A law is fitted on step records that a real, Compass-instrumented server wrote on GPUs.
No GPU is used to simulate.

So a simulated run reproduces three things:

| What | Comes from | Must match the real run's |
|---|---|---|
| **Behaviour**: who is scheduled when, KV and prefix-cache hits, routing, preemption | the ATOM Python code and router binary the simulation runs | the private fork's control path |
| **Cost**: how long each forward step and each host segment takes | the laws, fitted on records the calibration made on GPUs | the private fork's kernels, model code, image and hardware |
| **KV transfer P→D** | Compass's simulated connector, priced on a network link file (`--network`) | the real link and Mooncake path |

The code under study is a **private ATOM fork that has no Compass**, and Compass lives only on
`https://github.com/jgong5/ATOM`, branch `feature/atomcompass_new`. So neither tree alone is aligned:

- jgong5's tree would simulate jgong5's scheduler and price it with jgong5's kernels;
- the private tree cannot record or simulate.

**The rule: build one aligned tree, the private fork's ATOM merged with Compass, and use that single tree for
every calibration record, every fit, every simulation and every real run.**

Then real runs, calibration and simulation all share one tree and one `atom_digest`. Code alignment stops being a
list of differences to track, and the comparison tools read the real run's server files directly. Compass is
designed to leave ATOM's own behaviour unchanged, so by default the aligned tree is taken to serve like the
private fork, with no real A/B. Step 2 lists every file Compass changes outside `atom/compass`; the
report names the real-path ones as limitations. Step 3's real A/B costs 6 to 9 GPU hours: it is optional, and
runs only when the user asks for it.

Compass enforces part of this for you. Laws are keyed by:

- the ATOM source digest (`atom_digest`);
- the image's stack;
- the engine arguments;
- the environment variables Compass keys: `PERFORMANCE_KEYS` in `atom/benchmarks/results/metadata.py`, and
  `READ_OFF_DEFAULT` in `atom/compass/run/step_grid.py`.

A run whose key differs is **refused**, naming the field. Never work around a refusal by editing keys: it means the
laws do not describe the code or configuration you are running. **Any other variable is not keyed:** Compass will
not refuse a difference in it, so you must match it by hand (Step 1).

## Step 0. Read first

On `origin/feature/atomcompass_new`:

| Doc | Why |
|---|---|
| `scripts/compass/USER_QUICKSTART.md` | predicting one configuration from committed laws, with no GPU; the `deploy.sh run` / `client.sh` shape, the traps table |
| `scripts/compass/QUICKSTART.md` | the developer path: environment, snapshot tree ("One tree"), memory and platform readings, calibration records, fits, simulated run, grading |
| `scripts/compass/DSV41_MI355.md` | a worked DeepSeek-V4.1-Flash example. Sections: "Environment" (building atomesh from the tree), "Cell B" (**1P1D with DP attention: record, fit, simulate, compare**), "CPU smoke without a GPU" |
| `scripts/compass/calibrate.sh` (header) | the calibration in one command, including the 1P1D form; for a prefill without DP ranks |
| `scripts/compass/deploy.sh`, `client.sh`, `snapshot.sh` (headers) | deployment, client and snapshot flags |
| `scripts/compass/ADVICE.md` | searching several configurations; step 3 "Calibrate what is missing" |
| `scripts/compass/README.md` | "The CPU gate container" (CPU tests), "The inter-node link — `rdma_link.py`", `step_linear_fit`, `validate.cost`, `validate.runs` |
| `atom/compass/design/README.md` | the design index; `07_calibration_toolchain.md`, `08_validation_protocol.md`, `09_fitting_and_law_selection.md`, `13_configuration_surface.md` |

Re-read a header before using a flag. These scripts change often, and the headers are kept current.

## Step 1. The alignment record

Before any GPU or simulation work, write `ALIGNMENT.md` in your data directory. It has one row per item below:
the real run's value, the simulation's value, and `same` / `different: <why>, <expected effect>`.

1. **Code.**
   - The private fork's commit, jgong5's commit, and the aligned tree's commit (Step 2).
   - Step 2's file classification, and Step 3's A/B result, or "not run".
   - The tree the real runs use.
2. **Router binary.** `atomesh --version-verbose` of each run's router: the private fork's for its runs, one built
   from the aligned tree for everything else (Step 2).
3. **Model.** The model and its revision; Compass reads `config.json` and the tokenizer.
4. **Per-instance engine arguments**, for every prefill and decode instance:
   - `-tp`, DP attention, EP;
   - `--kv-cache-dtype`, `--max-num-seqs`, `--gpu-memory-utilization`;
   - CUDA-graph capture sizes, prefix caching, `--max-model-len`;
   - speculative decoding;
   - all other flags.
5. **Environment variables per instance**, every one of them. Mark which are keyed (see above) and which you must
   match by hand, and which apply to one side only.
6. **Router.** The real router's arguments: policy for prefill and decode, cache-aware thresholds, `--dp-aware`,
   rank mapping. The simulated router takes the same arguments with two changes (Step 5):
   - it drops the ones `deploy.sh run` refuses;
   - it adds `--disable-health-check --disable-circuit-breaker --disable-retries`.

   **Encoding ingress.** Note whether the real deployment puts an encoding ingress in front of the router. If it
   does, the simulation needs one too, fitted on its own records. See DSV41_MI355.md "The encoding ingress in front
   of the router", `compass fit ingress` and `compass fit host --ingress`, and the worked example's `fit_x8.sh`.
7. **KV path.**
   - Same node or across nodes. Across nodes needs `deploy.sh --kv-over-network --network <link>`. The link file
     is `atom/compass/networks/nic-400g.json` (assumed values) until you measure your own with `rdma_link.py`
     (README "The inter-node link").
   - The KV offload / Mooncake Store configuration and capacity, if used (worked example `fit_x8.sh`).
8. **Hardware.**
   - The device SKU (`atom/compass/devices/`).
   - PTL state: `cat /sys/bus/pci/devices/*/ptl/ptl_enable`.
   - The node, the NICs, and the docker image of the real runs.
9. **Workload.**
   - The traces file and its sha256.
   - Concurrency, duration, warmup or railwarm.
   - The aiperf arguments (`AIPERF_EXTRA_ARGS`, `AIPERF_*` variables), the client harness version and the
     random seed.
10. **Client.** Drive every run with the aligned tree's `scripts/compass/client.sh`, real and simulated, with the
    same flags, so that exports are comparable.
    - Against a real server, `client.sh` runs aiperf through `compass_harness/session_ids.py`, which pins session
      ids, and so DP-rank placement. A hand-written aiperf command does not, so do not use one.
    - `client.sh` reads `OUT/server.json`. `compass record`, `compass run` and `deploy.sh` write it. For a server
      started another way, such as the private fork's own launch script, write it yourself once the router
      answers `/health`: `{"url": "http://<router host>:<port>", "pid": <router pid>}`.
      - `client.sh` reads only `url`, `pid` and `run_file` from it, and checks `$url/health`.
      - Run it without `--stop`, and stop that server with its own script.
      - Try this once on a short run before relying on it.
    - `HARNESS_PYTHON` for a real server is a venv **without** compass-harness: `client.sh` refuses one with it.
      For a simulated server, use one **with** compass-harness (QUICKSTART "Variables", `venv-sim`).
      - Both need agentx-harness's aiperf. The worked example installed aiperf 0.12.0, from agentx-harness
        56a0cf70, into its own `venv-sim` and `venv-client`.
      - Some images' `/opt/venv` has no aiperf, as README "The CPU gate container" says of the gate image. There,
        QUICKSTART's `venv-sim` recipe has nothing to build on; install aiperf yourself.
    - **One client run per OUT.** `client.sh` refuses a second run in one OUT ("`out: $OUT/client exists`"). For a
      warmup or railwarm client before the graded one:
      - copy `$OUT/server.json` into a separate directory;
      - run the warmup there without `--stop`;
      - then run the graded client on `$OUT`.

      The worked example's `sim_x8.sh` does this, and the same applies to real runs.

An item you cannot make `same` stays in the table with its expected effect. The final report cites this table.

## Step 2. Build the aligned tree

```bash
git clone https://github.com/jgong5/ATOM aligned && cd aligned
git remote add private <private fork URL> && git remote add rocm https://github.com/ROCm/ATOM
git fetch origin feature/atomcompass_new && git fetch private <branch> && git fetch rocm main
git checkout -b aligned/<name> origin/feature/atomcompass_new
git merge private/<branch>
```

If `git merge` refuses with "unrelated histories", the private fork was imported without upstream history. Do not
force it with `--allow-unrelated-histories`: every file would conflict. Instead:

1. Find the ROCm/ATOM commit the fork started from.
2. Recreate the fork's changes on that commit as one commit (`git diff` from that commit to the fork, then apply).
3. Merge that commit.

How to resolve conflicts:

- **ATOM engine, model and kernel code** (`atom/` outside `atom/compass/`): take the private fork's behaviour.
  That is what the real runs ran.
- **Compass code**: take jgong5's. That is:
  - `atom/compass/**`, `atom/utils/compass_loop.py`;
  - the `COMPASS_ONLY` names in `atom/utils/clock.py` and `atom/utils/zmq_shim.py`;
  - `compass_harness/`, `scripts/compass/`, `tests/compass/`;
  - the Compass parts of `atom/mesh` (`compass_router.rs`, `compass_clock.rs`).
- **The hooks Compass needs inside ATOM**: keep them and adapt them to the private code. These are the clock
  substitution, the step-record hooks and the simulated transport.

**Then review every changed file, not only the conflicts.** A file that merged cleanly can still carry a change
that is not the private fork's. jgong5's branch also carries upstream ATOM, on a base that may be newer or older
than the private fork's, and its own real-path changes. Two diffs show what to look at:

```bash
# what Compass's branch changes in ATOM outside atom/compass (about 96 files on 2026-11-26)
git diff --stat $(git merge-base origin/feature/atomcompass_new rocm/main) origin/feature/atomcompass_new -- atom ':!atom/compass'
# what the aligned tree changes in the private fork's ATOM
git diff --stat private/<branch> HEAD -- atom ':!atom/compass'
```

Put every file of the second diff into one class, and record the classes in `ALIGNMENT.md`:

| Class | Example | What to do |
|---|---|---|
| Compass hook | `atom/utils/time_shim.py`, `zmq_shim.py`, `forward_context.py`, step-record hooks | keep |
| Compass real-path change | router policies, `determinism.rs`, `worker_manager.rs`, scheduler or engine-core edits | keep, and list it: the report names it as a limitation, and Step 3, when asked for, measures whether it changes real performance |
| jgong5's non-Compass work | its `dsv41/dev` merges, `atom/model_ops/prewarm.py`, the Mooncake HCA fix (#3833), Qwen3 pipeline changes | put the private fork's version back, unless Compass needs the change |
| upstream drift | model ops or engine code that differ only because the two bases differ | put the private fork's version back |

Check the merge on CPU, in a container with no GPU:

- run `tests/compass`, at least the clock, runner, handoff and deploy tests (README "The CPU gate container");
- then a CPU smoke, as DSV41_MI355.md "CPU smoke without a GPU" describes. That section is prose, not a script.

`scripts/compass/smoke_cell.sh` needs one GPU and a model that fits on it.

**Snapshot.** Commit the merge and keep it checked out. `snapshot.sh` archives its own tree's `HEAD`.
`COMPASS_INTEGRATION_REF` only names the base for the snapshot's change stamp (QUICKSTART "One tree").

```bash
mkdir -p <data dir>/tree
COMPASS_INTEGRATION_REF=origin/feature/atomcompass_new scripts/compass/snapshot.sh <data dir>/tree
mkdir -p <data dir>/tree/<sha> && tar -x -C <data dir>/tree/<sha> -f <data dir>/tree/compass-<sha>.tar
```

`$T=<data dir>/tree/<sha>/ATOM` is the only tree from here on.

- **Run every `$T` script from `/`** (`cd /`), as QUICKSTART's "Variables" block does. Each script checks which
  checkout it runs from. Run from inside another checkout, such as the aligned clone, it exits with "Two different
  checkouts".
- A git worktree inside a root container fails git's ownership check; the snapshot avoids that.
- **Do not edit ATOM Python in `$T` after calibrating.** It changes `atom_digest`, and every law is then refused.
  A fix means: new commit, new snapshot, new atomesh, recalibrate.

**Build the router in a git checkout at the snapshot's commit, not in `$T`.**
- `deploy.sh run` checks the router binary (`atom/compass/run/__init__.py::router_binary`). It refuses one whose
  `--version-verbose` does not say `Git Status: clean`, and one whose commit differs from the tree's.
- A snapshot has no `.git`, so a router built in `$T` reports `Git Commit: unknown` and `Git Status: unknown`, and
  every xPyD simulation is refused. The worked example hit this, and built from a clone instead
  (`build/ATOM-git-<sha>`).
- `deploy.sh record` and `calibrate.sh` do not check: they silently fall back to the image's `atomesh`, which is
  not the aligned router.

Build it in the aligned clone at the merge commit, or in a fresh clean clone at that commit, with the image's
lockfile, as DSV41_MI355.md "Environment" does. `Cargo.lock` is ignored, so the checkout stays clean.

```bash
cp /app/ATOM/atom/mesh/Cargo.lock <clone>/atom/mesh/
(cd <clone>/atom/mesh && CARGO_TARGET_DIR=$DATA/mesh-target cargo build --release --bin atomesh)
export ATOMESH=$DATA/mesh-target/release/atomesh
$ATOMESH --version-verbose     # Git Commit = the start of $T/.compass-commit, Git Status = clean
```

Export `ATOMESH` for every later step: calibration, every real run on the aligned tree, and every simulation.

If a merge is truly infeasible, the second-best path is to port the behaviour-relevant private changes into a
branch of `feature/atomcompass_new`, and list the rest as known error sources. Say so plainly in the report.

## Step 3 (optional). Check that the aligned tree serves like the private fork (real A/B)

**Skip this step unless the user asks for it.** Without it, the aligned tree stands for the private fork (the
rule above), real runs go as Step 6's case 1, and the report says no A/B was run.

When asked for, this answers one question: do the Compass real-path changes and hooks you kept (Step 2) change
real performance? It uses GPUs. Hold your allocation for the runs, and release it as soon as they end.

1. **Fix everything except the code.** Use the same node and GPUs, image, weights, engine arguments, environment,
   router arguments, workload, warmup and `client.sh` flags (Step 1).
2. **A = the private fork, B = the aligned tree `$T`.**
   - Start both with the private fork's usual launch script; only the code directory and the router binary
     differ. A uses the private fork's atomesh, B uses `ATOMESH` from Step 2.
   - At each switch of tree, clear ATOM's compile cache in the container (`rm -rf /root/.cache/atom/*`,
     QUICKSTART).
   - Check that `python -c "import atom; print(atom.__file__)"`, inside the container, names the intended tree:
     the image has its own copy in `/app/ATOM`.
   - Drive each run with `client.sh` and a hand-written `server.json` (Step 1, item 10).
3. **Order and count.**
   - Run A, B, A, B, A, B on the same node, each with a fresh server. Alternating guards against drift such as
     node warm-up.
   - Three runs per side: with two, the spread estimate is too noisy to decide on.
   - Use a 1P1D deployment with the xPyD's per-instance arguments exactly. It goes through the scheduler, model
     runner, engine core, KV transfer and router, and you need the node for calibration anyway. It cannot exercise
     routing across several instances; if Step 2 kept router-policy changes, note that as a limit.
   - Warm each run up as the real runs do, then measure the window at the per-instance concurrency. A run whose
     window holds a JIT compile is void: run it again.
4. **Compare with your own script, not `one_real.py`.** `one_real.py` reads each run's engine records
   (`steps/dp0.engine.json`, `atom/compass/validate/curves.py`). A server started by the private launch script
   writes none, so it fails on these runs.
   - Read each run's aiperf exports from `client.sh`: `profile_export_aiperf.json` for the aggregates and
     `profile_export.jsonl` per request.
   - Take output throughput per GPU, TTFT p50/p99, TPOT p50/p90, E2E p50, completed requests and errors.
   - **The test, written in `ALIGNMENT.md` before the runs:** a tolerance per metric for |mean(B) − mean(A)| ÷
     mean(A). For example ±3% for throughput, the p50s and TPOT p90, and a wider one for the p99s, which a few
     bursts decide.
   - B serves like A when every metric is inside its tolerance.
   - If a metric is outside its tolerance but inside the min–max range of all six runs, the result is
     inconclusive: add an A/B pair and test again. Do not compare B's runs with A's run-to-run range one by one.
     With few runs that fails most of the time even when the trees are identical.
5. **C = the aligned tree with `deploy.sh record`**, same arguments and client, twice. It is needed before real
   runs move to `deploy.sh record`.
   - C − B is what recording and `deploy.sh`'s launch cost.
   - Laws are fitted on recorded servers, so they price a C-like server. `calibrate.sh`'s records also run under
     the blocking-call tool (`ROCP_TOOL_LIBRARIES`), which C does not.
   - A C run made exactly as Step 4 Path 1's record can also serve as that calibration record: the per-instance
     concurrency, `--kv-over-network` and the same client. That saves a GPU run.

| Result | What to do |
|---|---|
| B ≈ A and C ≈ B | Make every real run on the aligned tree with `deploy.sh record`. Its results stand for the private fork. |
| B ≈ A, C not run | Make real runs on the aligned tree with the usual launch script (Step 6, case 2), or run C first. |
| B ≈ A, C clearly slower than B | Recording slows the server, so laws fitted on records predict a slower server than B. Record C − B as a known bias in `ALIGNMENT.md` and the report. Make comparison real runs B-style, on the aligned tree with the usual launch script. |
| B differs from A | Find the cause before going on. Look at the files you kept in Step 2's classification, Compass real-path changes first. Real-path behaviour follows the private fork: fix the aligned tree, snapshot it again and repeat the A/B. |

Cost: each run is a server start, a warmup and a window. For DeepSeek-V4.1 1P1D a start with railwarm can take up
to an hour, so budget 1 to 1.5 hours per run: 6 to 9 hours for 3+3, more with C. If the user wants the A/B kept current,
repeat it whenever the private fork moves and is merged again.

## Step 4. Calibrate. For PD disaggregation, 1P1D gives the step and host laws

Laws are per **instance configuration**, one for the prefill side and one for the decode side. An xPyD deployment
whose instances all share one prefill configuration and one decode configuration needs only a **1P1D**
calibration with exactly those per-instance arguments and environment for its **step and host laws**.

The KV link between nodes is not part of these laws: measure it, or take `nic-400g`, per Step 1 item 7.

Evidence: DeepSeek-V4.1 8P16D, which is 4 prefill instances (`-tp 2` DPA2 EP2) and 4 decode instances (`-tp 4`
DPA4), at C1228. The 1P1D laws came from one `deploy.sh record --kv-over-network` 1P1D run at c=307 (= 1228 / 4),
fitted as in DSV41_MI355.md "Cell B" (worked example `rec_1p1d.sh` + `fit_x8.sh`). Against the real 4P4D run:

| Metric | 1P1D laws | in-sample laws (fitted on the 4P4D run) |
|---|---|---|
| TTFT p50 | −6.6% | −10.2% |
| TPOT p50 | −9.6% | −6.1% |
| E2E p50 | −5.6% | −4.6% |
| throughput per GPU | +2.8% | +2.4% |
| D's KV-receive wait p90 | −72.0% | −72.4% |

- **The evidence has limits.** It rests on one real run, with no run-to-run spread. TPOT p90 with 1P1D laws
  (−5.7%) falls outside that run's own 95% interval (−2.8% to +2.2%).
- **The KV-wait gap is not a calibration gap.** Laws fitted on the 4P4D run itself show the same −72%, so the gap
  is in the simulator's KV-transfer model, and an xPyD calibration would not close it. Report it as a known model
  gap (Step 6).

**Per-instance concurrency.** Prefill instances see C ÷ (number of prefill instances); decode instances see
C ÷ (number of decode instances). When the two counts differ, record at both concurrencies and check each side's
rungs.

Prerequisites:

- **Run on GPUs only under your team's GPU allocation rules.** On pit2, that means a `gpool` lease covering the
  GPUs, released when done.
- **Run the calibration alone on its node.** A busy node's load is fitted into the laws.
- **`ATOMESH`** exported: built in a clean git checkout at `$T`'s commit (Step 2).
- **Platform readings.** Once per node and image stack, on two or more idle cards:
  `compass measure device --gpu <a>,<b> --store $STORE --out $R/device`, then
  `compass fit device <token> --store $STORE --out $R/readings`. `compass` is `$T/scripts/compass/compass`.

Then take the path that fits the prefill instance.

**Path 1. The prefill instance runs DP ranks** (DP attention, as in the DeepSeek-V4.1 recipes). Follow
DSV41_MI355.md "Cell B", with your arguments in place of its own:

1. Memory readings per side, each on its own cards: `compass measure memory ... -- <side args> --kv-transfer-config ...`.
2. One real 1P1D record, from `/`: `ATOMESH=$ATOMESH deploy.sh $OUT record --kv-over-network --store ... --prefill --gpu ...
   -- <prefill args> --decode --gpu ... -- <decode args> --router -- <real router args>`. Then `client.sh $OUT`
   with the real run's flags at the per-instance concurrency, and `--stop`.
3. The fits per side. Step laws:

   ```bash
   COMPASS_PREFILL_LABEL=record COMPASS_FIT_GRADED_ONLY=1 compass fit steps --backend step-linear \
     --form history --model $MODEL $OUT/<side> --client-run $OUT/<side> $OUT/artifacts/client_run.json ...
   ```

   Host laws:

   ```bash
   COMPASS_FIT_GRADED_ONLY=1 compass fit host $OUT/<side> --client-run $OUT/<side> $OUT/artifacts/client_run.json ...
   ```

   On the prefill side, add `--stated-hop router_s=0.0015 --stated-hop kv_write_req_s=0.000106` to `fit host`
   (see below).

`calibrate.sh` does not fit this case. Its `trace` record runs `compass record --trace`, which refuses DP ranks
(`atom/compass/drive/record.py::refuse_trace`), and without a trace run the prefill law stays `unfitted`.

**Path 2. The prefill instance runs no DP ranks.** Use `calibrate.sh`'s 1P1D form; see its header for every
variable:

```bash
export MODEL=<model dir with weights> TRACES=<traces.jsonl> AIPERF_PYTHON=<python with agentx-harness's aiperf>
export PREFILL_GPU=<cards> DECODE_GPU=<cards> STORE=<store dir> ATOMESH=<from Step 2>
export PREFILL_ARGS="<the prefill instance's ATOM args after --model, exactly as the real run>"
export DECODE_ARGS="<the decode instance's ATOM args after --model, exactly as the real run>"
export PREFILL_ENV="<NAME=VALUE ... prefill side only>" DECODE_ENV="<NAME=VALUE ... decode side only>"
export ROUTER_ARGS="<the real router's args, as deploy.sh takes them after --router -->"
$T/scripts/compass/calibrate.sh <out> \
  "<per-instance concurrency>" \
  "8 --trajectory-start-min-ratio 0 --trajectory-start-max-ratio 0" \
  "trace 16"
```

- **Decode rungs.** A decode rung N comes from a record at concurrency N that starts every trajectory at its first
  turn (`--trajectory-start-min-ratio 0 --trajectory-start-max-ratio 0`). Add records at the concurrencies whose
  rungs the check reports missing.
- **The prefill law** is fitted from the trace runs (`trace <C>`).
- **No `--kv-over-network`.** `calibrate.sh`'s 1P1D form cannot pass it. If the real KV path crosses nodes, take
  Path 1's `deploy.sh record --kv-over-network` instead.
- **Calibration traces** default to 256–392. Grade on other traces (0–255) so the check stays out of sample.
- **Afterwards, refit the prefill host laws with the stated hops**, as below. `calibrate.sh` does not pass them.

**Stated hops, both paths.** In every xPyD simulation the router runs as a simulated process. `deploy.sh run` does
so whenever there is more than one prefill or decode instance, or `--dp-aware`. That process needs prefill host
laws that state the router's forward time, or the run refuses with `0 < router_in_s < router_s`
(`atom/compass/clock/channels.py`). Only `compass fit host --stated-hop` writes it (`atom/compass/fit/host.py`,
`STATED_HOPS`). Use DSV41_MI355.md's values unless you measured your own: `--stated-hop router_s=0.0015
--stated-hop kv_write_req_s=0.000106`.

**Verify each side before simulating**; no server starts:

```bash
$T/scripts/compass/compass run <laws flags> --device <sku> --ptl <enabled|disabled> --store $STORE \
  [--network <link>] --check prefill -- <prefill args>     # under the prefill side's environment
$T/scripts/compass/compass run <laws flags> --device <sku> --ptl <enabled|disabled> --store $STORE \
  [--network <link>] --check decode  -- <decode args>      # under the decode side's environment
```

`--check` reads the environment it runs in, so export that side's variables first. Each check lists what its side
lacks and the command that makes it. Anything listed other than a rung the workload never reaches is a blocker.
Fix it with that command; do not loosen the check.

## Step 5. Simulate the xPyD deployment

Use a container **with no GPU device**, from the image the laws' stack was measured in (USER_QUICKSTART
"Environment"). Give it **dedicated CPU cores**:

- A simulation is CPU-bound and serial on its critical path; sharing its cores slows it by 2–3x.
- Never run fits or other work on the simulation's cpuset.
- An 8P16D C1228 run with a 900 s window took 6.6 h on 32 cores on a tree from before the speed-ups. With the
  speed-up switches the command below turns on, a whole simulated run took 1.7 to 1.9 times the real run's wall time.

The deployment repeats `--prefill` / `--decode` once per instance. Run it from `/`.
- `set -f` keeps the argument strings' CUDA-graph capture lists from expanding as shell globs.
- A large xPyD deployment needs `WAIT_S=3600` (the default 600 s is too short for many instances to answer) and a
  high `ulimit -n`, as in `sim_x8.sh`.

```bash
cd / && export WAIT_S=3600 && ulimit -n 1048576
set -f
prefills=(); for k in $(seq 0 $((NP-1))); do prefills+=(--prefill <per-instance --env ...> -- $PREFILL_ARGS); done
decodes=();  for k in $(seq 0 $((ND-1))); do decodes+=(--decode -- $DECODE_ARGS); done
ATOMESH=$ATOMESH $T/scripts/compass/deploy.sh $OUT run [--kv-over-network --network <link>] \
  --step-linear <prefill step law> --step-linear <decode step law> \
  --host-laws <prefill host law> --host-laws <decode host law> \
  --device <sku> --ptl <enabled|disabled> --store $STORE [--mooncake-store <entry.json>] \
  --wide-local-grants --ids-by-ref --stream-bypass --select-serve --rare-full-gc \
  "${prefills[@]}" "${decodes[@]}" \
  --router -- <real router args, less the refused ones> --disable-health-check --disable-circuit-breaker --disable-retries \
  > $OUT.log 2>&1 &
DPID=$!; set +f
until [ -s $OUT/server.json ]; do kill -0 $DPID 2>/dev/null || { tail $OUT.log; exit 1; }; sleep 10; done
# a warmup or railwarm client, if the real run had one: in its own directory (Step 1, item 10)
mkdir -p $OUT.warm && cp $OUT/server.json $OUT.warm/
HARNESS_PYTHON=<venv-sim python> AIPERF_EXTRA_ARGS="<the real warmup's aiperf args>" \
  $T/scripts/compass/client.sh $OUT.warm <the real warmup's flags>
# the graded client
HARNESS_PYTHON=<venv-sim python> AIPERF_EXTRA_ARGS="<the real run's aiperf args>" \
  $T/scripts/compass/client.sh $OUT <same flags as the real run> --concurrency <C> --duration <D> --stop
```

- **Router arguments `deploy.sh run` refuses** (`scripts/compass/_lib.sh::compass_sim_router_refusal`):
  - `--request-timeout-secs` and `--prepare-*-timeout-ms`;
  - `--max-concurrent-requests` and `--rate-limit-tokens-per-second`;
  - `--prefill` and `--decode` among the router's own arguments.

  Strip them for the simulation only, as the worked example's `sim_x8.sh` does, and note it in `ALIGNMENT.md`.
- **Same client.** Use the same `client.sh` flags, aiperf arguments, seed and warmup as the real run. If the real
  run warmed the deployment first (a railwarm or an earlier client run), replay that client run first on the same
  simulated deployment, in its own directory as above.
- **Laws.** Each fit prints the store token it published as its last line starting `published `. Take that, as
  DSV41_MI355.md's `token()` does.
- **Mooncake Store entry** (`--mooncake-store`) and the KV link fit, if the real run used the Store. The worked
  example built both with its own tools, which exist only on the team NFS:
  - `$DATA/tools/store_entry_x8.py` and `writes_fit.py`, run on records made with `OFFLOAD_PROFILE=1`;
  - `sim_x8.sh` also rescales the Store's capacity for xPyD.

  Read `fit_x8.sh` and `sim_x8.sh`, and expect to adapt those tools.
- **Speed-up switches.** Each is off unless given, so the command above turns on all five: `--wide-local-grants`,
  `--ids-by-ref`, `--stream-bypass`, `--select-serve` and `--rare-full-gc`. In a paired 8P16D C1228 run, the five
  took the profiling window from 5.84 to 3.93 wall seconds per simulated second, with a byte-identical client CSV
  (jgong5/ATOM#4246). They are meant to keep client metrics the same, with documented exceptions:
  - `--stream-bypass` needs the router as a simulated process, so drop it for a 1P1D run without `--dp-aware`:
    the run file refuses it there before any server starts. It can shift arrivals by an ulp or two.
  - `--rare-full-gc` can let a cancelled stream decode to its end (jgong5/ATOM#4243).
  - `--ids-by-ref` works only in a PD run.

  `compass run --help`, `deploy.sh`'s header and `atom/compass/design/13_configuration_surface.md` describe them,
  the last all but `--ids-by-ref`. Use one set on every simulated run you compare with another.
- **Where to look when it fails.** `deploy.sh` exits 0 once its report is written. On failure, look at `$OUT.log`,
  `$OUT/*/server.log` and the authority log. A `ClockAbort` or `BackdatedEvent` is a simulator defect: report it,
  do not retry around it.

## Step 6. Compare with the real run

Make the real xPyD run on the aligned tree: as case 1 by default, or the way Step 3 decided when it ran. Give
the router the real arguments in full, and `client.sh` the same flags as the simulation.

**Case 1: the default (no Step 3), or Step 3 found B ≈ A and C ≈ B.** Run on the aligned tree with `deploy.sh record`: `ATOMESH=$ATOMESH deploy.sh $OUT
record ...`, with the same instances as the simulation.
- A multi-node deployment starts each remote instance with `--on "<ssh to its node> docker exec <container>"`
  and `--host <its IP>`. See the worked example's `rec_x8.sh`, and `deploy.sh`'s header.
- The run writes step records and server files. That lets you:
  - compare with `one_real.py` directly;
  - run `python -m atom.compass.validate` and `validate.cost` on its own steps;
  - fit in-sample laws on it, to separate law error from model error.

**Case 2: Step 3 found C clearly slower than B, or ran without C.** Run on the aligned tree with the usual launch script and a
hand-written `server.json`. Cite the C − B bias, if measured, next to every error.

**Case 3: a real run from the private fork itself**, such as one that predates this work. It wrote no step records,
so `validate` cannot grade step cost on it.

For a case 1 run:

```bash
PYTHONPATH=$T python3 $T/scripts/compass/one_real.py <real run dir> <sim OUT> [<sim OUT> ...]
```

- `one_real.py` prints each metric (throughput, TTFT p50/p99, TPOT p50/p90, E2E p50, request count) and its
  error, the real run's 95% interval on the tails, and requests paired by conversation and turn.
- It needs the real run's engine records (`steps/dp0.engine.json`). A case 2 or 3 run has none, so compare the
  aiperf exports (`profile_export_aiperf.json`, `profile_export.jsonl`) with the same script as Step 3, and say so.
- **Two or more real runs of the same configuration give the real spread.** An error inside that spread is not a
  simulator error. `python -m atom.compass.validate` refuses a cell with only one real run.

Report the following:

- the alignment table, including Step 2's classification and Step 3's A/B, or that it was not run;
- the laws: tokens, calibration records, fitted coverage, stated hops;
- the simulation's `summary.json`, specifically `coverage_report`, `seconds_by_method`, `treatments` and
  `refusals`;
- the metric table with errors and the real spread;
- known model gaps. One example from the 8P16D C1228 study: the P→D KV transfer wait p90 was about 72% low in
  simulation, with 1P1D and in-sample laws alike, which put decode TTFT p90 about 38% low.

## Traps

| Symptom | Cause | Fix |
|---|---|---|
| `refused: ... fitted under another ['atom']` / `host laws: stale` | `$T`'s ATOM source differs from the calibration's (an edit, or another tree) | the same snapshot for calibration and simulation; recalibrate after any ATOM change |
| `no ... entry was fitted under this engine config`, naming `env.X` or an argument | the simulation's args or keyed env differ from the calibration's | copy them exactly; side-only variables go in `PREFILL_ENV` / `DECODE_ENV` and deploy.sh's per-instance `--env` / `--on` |
| a difference in an unkeyed variable, and nothing refuses | only `PERFORMANCE_KEYS` and `READ_OFF_DEFAULT` are keyed | match every variable by hand (Step 1, item 5) |
| `--trace ... ATOM's arguments run DP ranks` | `compass record --trace` refuses a DP prefill; `calibrate.sh`'s `trace` record hits it | Step 4, Path 1 |
| `0 < router_in_s < router_s` | the simulated router needs prefill host laws stating `router_s` | refit prefill host laws with `--stated-hop` (Step 4) |
| `deploy.sh run`: router binary "built from an uncommitted tree" or "at no commit" | `ATOMESH` built in the snapshot (no `.git`), from a dirty checkout, or at another commit | build it in a clean git checkout at the snapshot's commit (Step 2) |
| a `$T` script exits with "Two different checkouts" | it was run from inside another checkout | `cd /` first (Step 2) |
| `client.sh`: `out: $OUT/client exists` | a second client run in one OUT | run the warmup client in its own directory with a copied `server.json` (Step 1, item 10) |
| `one_real.py` fails on a run's missing `steps/dp0.engine.json` | the server was not started by Compass, so it wrote no engine records | compare the aiperf exports with your own script (Step 3) |
| `deploy.sh run` refuses router arguments | timeouts and concurrency limits are wall-clock controls | strip them for the simulation (Step 5) |
| `lacking memory readings` | an argument the readings are keyed by (e.g. `--max-num-seqs`) differs | measure readings for that configuration on its GPUs (the check prints the command) |
| a step `refused` at a rung, `coverage_report: true` | the calibration never recorded that batch rung | add a record at that concurrency with trajectory start ratio 0 |
| a record's `run.json` lists `aiter_jit_builds` | a kernel compiled mid-run; the fits cut those steps, grading refuses the run | sweep or warm the container first (QUICKSTART step 0); keep a container warm |
| `client.sh`: `no $OUT/server.json` | the server was not started by Compass | write `server.json` by hand (Step 1, item 10) |
| `client.sh`: `the server is real, and ... has compass-harness installed` | the real run's `HARNESS_PYTHON` has the simulated harness | a separate venv without compass-harness for real servers |
| aiperf "coverage check" failure | no first token in the duration's last 5% at low concurrency | `client.sh` reports it and keeps the export; the run is complete |
| the simulation is several times slower than expected | shared CPUs or other work on its cpuset | dedicated cores; no fits beside it |
| the aligned tree's real metrics differ from the private fork's (Step 3) | a kept real-path change, or drift Step 2 missed | Step 2's classification; keep the private fork's behaviour, snapshot again, recalibrate |
| A/B results jump between runs of the same tree | stale compile cache, or the wrong `atom` imported | clear `/root/.cache/atom` at each switch; check `atom.__file__` |

## Worked example

A full xPyD study, DeepSeek-V4.1 4P4D at C1228 with a 900 s window, real run vs 1P1D-calibrated and in-sample
simulations, is on the team NFS at `/share_nfs/xingjche/x8p16d/`. Its tree is ROCm/ATOM merged with Compass, the same
shape as an aligned tree.

| Script | What it does |
|---|---|
| `go_x8.sh`, `rec_x8.sh` | the 3-node 4P4D real run on the merged tree with `deploy.sh record`: GPU allocation, remote instances, Mooncake Store |
| `go_1p1d.sh`, `rec_1p1d.sh` | the 1P1D calibration record (`deploy.sh record --kv-over-network`, DP prefill) |
| `fit_x8.sh` | the fits (`COMPASS_PREFILL_LABEL=record`, stated hops), the KV link fit and the Mooncake Store entry |
| `sim_x8.sh` | the 4P4D simulated deployment, railwarm and graded client, router arguments stripped |
| `results/` | the comparison tables (`one_real_r8_oos.txt`, `one_real_r8_both.txt`) |

Read them for concrete argument lists. Do not run them as they are: paths, nodes and NICs are that study's.
