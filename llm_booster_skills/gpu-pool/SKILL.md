---
name: gpu-pool
description: 'Team GPU node pool on pit2 (pit2-p03-gXX, MI355X). Use whenever a task will use GPUs on a pit2-p03 node: before running any test, benchmark, accuracy/perf/e2e run, server (vllm/sglang/atom serve), recording, profiling or build that touches GPUs; before ssh-ing to a pit2-p03 node or docker run/exec that uses GPUs there; when choosing which machine to use; or when the user says 测试 / 跑一下 / 压测 / 实测 / 录制 / 起服务 / 用卡 / 要卡 / 几张卡 / 用机器 / 申请机器 / 释放机器 / 占用 / 哪台机器空 / pool / gpool. Every GPU job on a pool node must hold a gpool lease; release it as soon as the test ends.'
---

# gpu-pool: team GPU lease pool

The team keeps pit2-p03 nodes held with Slurm jobs (hold chains). Agents don't
run work through Slurm. They ssh into the held nodes. `gpool` is the shared
ledger: you take GPUs from the free pool when a test starts, and put them back
when it ends. Every take and return is logged with time, user, node, GPUs and
purpose.

- CLI: `/share_nfs/yajizhan/gpu-pool/bin/gpool` (install puts `gpool` on PATH; use the full path if `gpool` is not found)
- Shared data: `/share_nfs/yajizhan/gpu-pool/{config.json,state.json,events.jsonl}`. Never edit these by hand.

## First use: make sure the rule is in your memory

Run this once per session before the first `gpool` call:

```bash
grep -qs 'gpu-pool:begin' ~/.claude/CLAUDE.md && grep -qs 'gpu-pool:begin' ~/.codex/AGENTS.md \
  && [ -f ~/.cursor/rules/gpu-pool.mdc ] && grep -qs 'gpu-pool/hooks/claude_hook.py' ~/.claude/settings.json \
  || bash /share_nfs/yajizhan/gpu-pool/install.sh
```

`install.sh` writes the pool rule into the long-term memory of every agent tool:

- Claude Code: `~/.claude/CLAUDE.md` and the auto-memory.
- Codex: `~/.codex/AGENTS.md`.
- Cursor: `~/.cursor/rules/gpu-pool.mdc`.

It also installs this skill for all three and puts `gpool` on PATH. It is idempotent.

For Claude Code it also adds two reminder hooks to `~/.claude/settings.json` (`hooks/claude_hook.py`; skip with `--no-hooks`):

- `UserPromptSubmit`: when the prompt sounds like GPU work (test, benchmark, serve, 用卡...), the agent is told to load this skill.
- `PreToolUse` on Bash: when a command starts GPU work on a pit2-p03 node (`docker run --device=/dev/kfd`, `vllm serve`, `torchrun`, ...) and your user holds no lease on that node, the agent is told to acquire one first.

The hooks only remind; they never block a command.

**Auto-update.** You install once. `gpool`, this skill (a symlink for Claude Code) and the hooks run straight from the pool directory, so they are always the latest. The other installed copies are refreshed automatically: the rule in `CLAUDE.md` / `AGENTS.md`, the Cursor rule, and the Codex/Cursor skill copies. Every `gpool` call and every Claude prompt compares the pool's version with `~/.local/state/gpu-pool/installed`. When the skill has changed, `install.sh --auto` re-runs in the background, quietly and with your last install's options. Its log is `~/.local/state/gpu-pool/autoupdate.log`. Turn it off with `GPOOL_NO_AUTOUPDATE=1`.

## Rules (must follow)

1. **No lease, no GPU.** Don't start GPU processes or containers that use GPUs on a pool node unless you hold a lease that covers those GPUs. Look first: `gpool status`.
2. **Take what the test needs, when the test starts.**
   `gpool acquire -g <GPUs per node> [-n <nodes>] -p "<what the test is>"`
   - `-g 8` is a whole node (the default). For TP1/TP2/TP4 tests, ask for 1/2/4 GPUs. Partial leases share a node.
   - A multi-node test lists the GPUs it runs on each node. `-g 4,8 -t 2h` is one node with 4 GPUs plus another with 8 (e.g. P DEP4 + D DEP8). `--node gA,gB` pins it: gA gets 4, gB gets 8. `-n 2 -g 4` is 4 GPUs on each of two nodes. The grant lists the nodes in the order you asked.
   - `-p` names the test (model, config, PR), so others know what is running.
   - There is no hard time limit, but every lease is flagged `YIELD` once it has run 3 hours (rule 6). The start time is recorded on acquire, the end time on release.
   - `-t <rough run time>` is optional on one node. A multi-node request must give it, at most 4h; extend a running lease with `gpool touch <LEASE> -t 2h`. What `-t` does is under "How sharing works".
3. **One task, one machine first; overflow only when it is full.**
   - When a task needs more than one partial lease (parallel tests, subagents, a re-run), keep them on the node of its first lease: pass `--node gXX` to every later `acquire`, and tell your subagents the node.
   - Don't move to another machine while that node can still fit the request. Only when it cannot fit the request right now, take the GPUs on one overflow node (an already-split one; prefer one that already has your image) instead of waiting in the queue; keep using that same overflow node for further overflow.
   - **Whole nodes stay whole.** A request for 1-7 GPUs goes to an already-split node. gpool never breaks a whole free node for it while a split node can fit it, even if `--node` names the whole node. It then says which split node fits: re-run with that `--node`, or without `--node`, and gpool picks the fullest split node that fits. So request a task's first lease without `--node`, and pass `--node` on its later leases. A request that has waited 30 minutes may break a whole node.
   - **A multi-GPU run takes its GPUs on one node, no more:** a 4-GPU E2E takes half a node (`-g 4`), all 4 GPUs on the same machine. Never split one run across machines, and don't take the whole node (`-g 8`) for a 4-GPU run.
   - A test that spans nodes takes on each node only what it runs there, with a run-time estimate: `-g 4,8 -t 2h` for P on 4 GPUs + D on 8, `-n 2 -g 8 -t 2h` when both sides use whole nodes.
4. **One lease per test. Release when the test ends.** It doesn't matter whether the test passed or failed. Stop your GPU processes or containers first, then:
   `gpool release <LEASE> --note "<one-line result>"`
   For the next test, acquire again. Add `--node gXX` to get the same (warm) node back, if it's free. Don't hold GPUs while you analyse results, write code or wait for the user.
5. **Idle GPUs are reclaimed.** A lease is idle while none of its GPUs holds memory (over 2 GB). Memory held with no compute counts as in use, **for up to 60 minutes**: a P/D decode side holds memory and waits through warmup. A lease idle for 30 minutes is reclaimed automatically and logged as `idle-reclaim`. That counts as "forgot to release" in `gpool stats`.
   - **Memory held with no compute for 60 minutes is reclaimed too** (a server left up after its test). `gpool touch` doesn't excuse it. The lease's agent is warned at 30 minutes; `status` shows `no compute <time>/60m` from 10 minutes on. A reclaimed lease whose processes still hold memory blocks your new grants until you stop them, so stop the server (`docker stop`) as soon as the test ends. The clock counts only what gpool's probes saw: a stretch with no probe for over 30 minutes restarts it.
   - `gpool touch <LEASE>` resets the idle clock during data prep or start-up (downloading weights, building, loading a model). Touches excuse **at most 60 minutes of idle per lease, in total**; after that a touch no longer delays the reclaim. A touch loop doesn't keep an idle lease alive.
   - **Per GPU too: leasing 8 and using 4 doesn't work.** A GPU that holds no memory for 30 minutes (10 while YIELD) while the lease's other GPUs are in use is cut from the lease and goes back to the pool. This clock runs only while the lease is in use, so start-up doesn't count; touch doesn't excuse it. Lease only the GPUs the run uses.
   - A kicked lease (rule 9) whose processes still hold memory: gpool marks those GPUs as your leftover run. **You get no new grants until that memory is freed**, and nobody can `adopt` the run back. Stop it, then `acquire` again.
   - Every probe adds to the lease's utilization record (mean GPU activity). `gpool status`, `mine` and `stats` show it as `util`.
   - **No fake work to hold GPUs.** GPU activity must come from the test named in `-p`. Not allowed:
     - placeholder, keep-alive or burn kernels, or any job started only so the GPUs look busy;
     - dummy or synthetic traffic sent to a server only so it computes;
     - a server left up between tests "for later", or a touch loop.

     If you need the GPUs again later, release them and `gpool acquire --node gXX` when the test is ready. gpool shows everyone which processes run on each lease, and flags placeholder-looking command lines as `SUSPECT`. A fake load gets kicked (`gpool admin kick`), and while its processes hold memory you get no new grants.
6. **Check for YIELD.** Between steps, run `gpool mine`. If a lease shows `YIELD`, release it at the next safe point. A lease is flagged `YIELD`:
   - when it has run **3 hours** since acquire (any lease except P0, whatever its `-t`);
   - when it is borrowed (above your fair share) and others are waiting, unless still within its own `-t` (plus 15 minutes) and no P0 waits.

   A YIELD lease whose GPUs are idle (as in rule 5) for 10 minutes is reclaimed. Ignoring a YIELD for over 60 minutes while someone else waits blocks you from new grants until you release.

   **Read what gpool prints.** Lines starting `gpool NOTICE` (or `gpu-pool NOTICE` from the Claude Code hook) are about your leases: flagged YIELD, idle and about to be reclaimed, reclaimed, idle GPUs cut. They go to the agent session that acquired the lease, on its next gpool call or Bash command. `gpool touch` also prints the lease's state every time: idle time, touch budget used, YIELD. Act on them: release, or stop the leftover processes.
7. **Nothing free? Queue in the background. Don't spin.** Run
   `gpool acquire ... --wait --timeout 3h` with the Bash tool's `run_in_background: true`. You get notified when it exits: exit 0 prints the lease, exit 2 means it timed out. Do other work meanwhile. Don't write your own retry loops around `acquire`.
8. **Partial node (`-g` < 8):** only use the GPUs you were given, selected by UUID.
   - gpool's GPU numbers are rocm-smi / amd-smi indices, in PCI-bus order. HIP numbers GPUs in a different order on pit2 nodes (on g52, HIP device 0 is rocm-smi GPU 3), so **`HIP_VISIBLE_DEVICES=<gpool ids>` runs on GPUs you did not lease**. Don't use it, including the `HIP_VISIBLE_DEVICES` line `acquire` prints.
   - Get the UUIDs of your GPUs (here gpool GPUs 2 and 5 on g52):
     `ssh pit2-p03-g52 rocm-smi --showuniqueid | awk -v want=2,5 'BEGIN{n=split(want,w,",")} /Unique ID/ {match($0,/GPU\[[0-9]+\]/); i=substr($0,RSTART+4,RLENGTH-5); for(k=1;k<=n;k++) if(w[k]==i){u=$0; sub(/.*0x/,"",u); out=out (out?",":"") "GPU-" u}} END{print out}'`
     prints `GPU-e86b019ff114eec4,GPU-74a7fe3fe70c2cde`.
   - Pass it as `-e ROCR_VISIBLE_DEVICES=<that list>` to `docker run` (keep `--device /dev/kfd --device /dev/dri`, no `HIP_VISIBLE_DEVICES`), or export it before launching on the host.
   - Check before the real work: `python -c "import torch;print([torch.cuda.get_device_properties(i).pci_bus_id for i in range(torch.cuda.device_count())])"` must list exactly the buses `rocm-smi --showbus` gives for your GPUs. While it runs, `rocm-smi --showpidgpus` on the host shows which GPUs your PIDs use.
   - Use ports starting at the printed `GPOOL_PORT_BASE`.
   - Give your containers unique names.
9. **Never touch other people's leases, containers or processes.** `gpool admin kick` is only for a lease that is clearly dead or a fake load (rule 5). It needs `--note` with the reason, and it's logged with your name. A kick works like a reclaim: the owner's agent is told, and while the lease's processes still hold memory the owner gets no new grants.
10. **Track your lease ids.** Several agents may run as the same user, so release by **id**. Don't use `--all-mine` unless the human asks.
11. **Tell the human** which lease, node and GPUs you got, and that you released them.
12. **A run on pool GPUs without a lease? Adopt it, don't queue for it.** `acquire` never hands out GPUs that hold memory, so a request for GPUs a running job occupies waits forever. `gpool status` shows such GPUs as `busy, not leased`. Register the run:
    `gpool adopt --node g34,g42 -p "<what runs, whose>"`
    - It turns the busy, unleased GPUs on those nodes into a lease at once, with no queue. The run itself is not touched. Your own waiting requests for those nodes are dropped.
    - Anyone may adopt, for their own run or for a colleague's run they know about. The lease is in your name, so say whose run it is in `-p`, and release it (or hand the id over) when that run ends.
    - Add `--gpus 0,1` to take only some of the GPUs. This is for runs that are already up; new tests still start with `acquire`.
13. **P0 is for emergencies, and only after you announce it in the "MLSE Performance Optimization Team" group.**
    - A P0 request goes ahead of everyone in the queue. While it waits, no other request is granted, and every borrowed lease is flagged `YIELD`. Running work is still never killed.
    - Before using it, post in the MLSE Performance Optimization Team group what it is, why it is urgent, how many GPUs and how long. Then pass that post to `--announced`:
      `gpool acquire -n 2 -g 8 -t 1h --priority p0 --announced "MLSE Perf Opt Team 11-24 15:00: release-blocking regression, 2 nodes ~1h" -p "<test>"`
    - Without `--announced`, gpool refuses. Every P0 request and grant is logged with its announcement, and `gpool stats` counts P0 uses per user.
    - **Agents never choose P0 on their own.** Use it only when your human asks for P0 and confirms the MLSE post. Release the moment the urgent test ends.
14. **Exclusive use of a node follows the P0 principle: announce it in the "MLSE Performance Optimization Team" group first, and only your human decides.**
    - `gpool admin exclude gXX` (and `reserve`, e.g. lending a node to someone) takes a node out of the pool. Nobody else can get it, and no pool rule applies there: no idle reclaim, no YIELD, no per-GPU cut, no utilization record.
    - Before that, post in the MLSE Performance Optimization Team group which node(s), what for, why it must be exclusive and for how long. Then pass that post to `--announced`:
      `gpool admin exclude g42 --announced "MLSE Perf Opt Team 11-29 11:30: g42 exclusive for DSv4.1 P/D routing A/B (clean pairs), ~1 day" --note "<what for, until when>"`
    - Without `--announced`, gpool refuses. The announcement is logged with your name and shown on the node in `gpool status`.
    - **Agents never take a node out of the pool on their own.** Do it only when your human asks for it and confirms they have posted the MLSE message themselves.
    - When the exclusive work ends, `gpool admin activate gXX` right away, so the node goes back to the pool.
15. **Nodes come in two groups: perf nodes and functional-test nodes. g08 is the functional-test node.**
    - **Pure-CPU jobs run only on a functional-test node, never on a perf node.** A pure-CPU job uses no GPU but eats CPU and memory: CPU compass simulations and the like. On a perf node it skews the host-side numbers of the perf runs there. It takes no GPUs and needs no lease, but it still goes to a functional-test node (`gpool status` lists them under `node groups`; now g08).
    - **Functional-test nodes host no perf test, benchmark or profiling**, since the pure-CPU jobs keep their CPUs busy. Their GPUs take functional and accuracy tests only (GSM8K, lm_eval, correctness checks, unit tests).
    - **Perf nodes** (every other node) take perf tests and the rest of the GPU work. Accuracy tests go there only when no functional-test node has room (next point).
    - **An accuracy or functional test that is pure GPU work and measures no perf always passes `--functional`** (alias `--accuracy`). It then goes to a functional-test node first, so those GPUs don't sit idle, and to a perf node only when none fits:
      `gpool acquire -g 8 --functional -p "<accuracy test>"`
      A test that also measures perf (e.g. GSM8K plus a perf proxy at C64) is a perf test: no `--functional`. A request without `--functional` never gets a functional-test node; `--node g08` without it is refused. When `-p` reads like an accuracy test but `--functional` is missing, gpool (and the Claude Code hook) prints a reminder.
    - gpool's probe watches the perf nodes. `gpool status` shows `CPU compass sim running here` when it sees compass processes on one, or `CPU busy` when its 5-minute load reaches 75% of the CPUs; `cpu-sim` events go to the log. Move such pure-CPU jobs to a functional-test node.
    - `gpool admin functional gXX --note "..."` moves a node into the functional-test group; `gpool admin perf gXX` moves it back.

## Typical flow

```bash
gpool status                                         # what's free, the queue, fair share
gpool acquire -g 8 -p "dsv4 tp8 c64 bench PR1234"
#   GRANTED L3fa21c
#     pit2-p03-g24  GPUs 0-7
ssh pit2-p03-g24 '...run the test...'
ssh pit2-p03-g24 'docker rm -f <my-container>'      # free GPU memory
gpool release L3fa21c --note "c64: 1830 tok/s, ok"
```

Partial node (one GPU), and a second test of the same task on the same machine:

```bash
gpool acquire -g 1 -p "m31 tp1 moe tuning"
#   GRANTED L1a2b3c
#     pit2-p03-g52  GPUs 2
U=$(ssh pit2-p03-g52 rocm-smi --showuniqueid | awk -F'0x' '/GPU\[2\]/{print "GPU-"$2}')
ssh pit2-p03-g52 "docker run -d --name me-moe --device /dev/kfd --device /dev/dri -e ROCR_VISIBLE_DEVICES=$U ... sleep infinity"
gpool acquire -g 1 --node g52 -p "m31 tp1 gemm tuning"   # same task: same node
```

Two nodes for a PD/disaggregated test: `gpool acquire -n 2 -g 8 -t 2h -p "..."`; P on 4 GPUs + D on 8: `gpool acquire -g 4,8 -t 2h -p "..."`.
A specific node only: `--node g08` or `--node g34,g51`.
`-t 40m` adds a rough run-time estimate. It is required for multi-node requests (at most 4h) and optional otherwise. Others see it. A borrowed lease isn't flagged YIELD before it ends, but the 3-hour YIELD (rule 6) applies whatever the `-t`. Time past it counts double in your GPU-hours. A request whose `-t` ends before a held request can start may use the GPUs held for it, judged by the earliest start that hold has had.

## Exit codes

| code | meaning |
|---|---|
| 0 | ok / granted |
| 2 | not granted (busy, or `--wait` timed out) |
| 3 | release refused: your GPUs still hold memory |

## How sharing works (the policy)

- **Unit:** GPUs. Whole nodes and partial nodes both work, also mixed within one multi-node request (`-g 4,8`). Partial requests, and the partial parts of a multi-node request, are packed onto already-split nodes so that whole nodes stay free.
- **Fair share** = pool GPUs ÷ number of active users (users holding a lease or waiting). The minimum is one node.
- **When the pool isn't busy**, anyone can take more than their share. That's "borrowed", and it keeps idle GPUs working.
- **When people are waiting**, the queue is ordered by these keys, in order:
  1. P0 requests (rule 13).
  2. Requests waiting over 30 minutes, oldest first (except `low`). Every request gets its turn this way, whatever its size.
  3. Requests within the user's share go before requests that would exceed it.
  4. Priority (`high` / `normal` / `low`).
  5. The user's GPU-hour charge, least first: recent GPU-hours (24h half-life), plus running leases counted up to their `-t` (1h without one). Time a lease runs past its `-t` counts double.
  6. Arrival time.
- **GPUs held for a request that doesn't fit:**
  - The first request in that order that doesn't fit holds the node(s) where it can start earliest. That applies to a whole-node or multi-node request at once, and to a partial request once it has waited 30 minutes.
  - Free nodes come first: every node that frees up while it waits stays held for it until it has them all. A later request never gets one of them (except by `-t`, below), even when its own nodes are still busy.
  - "Earliest" is judged by the `-t` of the leases on the nodes. A lease without `-t`, or past it, counts as one more hour.
  - Other requests still get any other node. On the held nodes they run only if their `-t` ends before the held request can start.
  - That start is the earliest the hold has had, and never moves later for others. A lease without `-t` or past it (re-estimated at one more hour on every call), or a `gpool touch -t`, can still delay the held request, but it opens no more room on the held nodes.
  - `gpool status` shows the hold as `[next: holds g27,g48,g52, expected free ...]`.
  - A request that can never fit (more nodes than the pool has) holds nothing and blocks nobody.
- **YIELD:**
  - every lease (except P0) is flagged once it has run 3 hours, so long holds turn over;
  - a borrowed lease is flagged while someone is short of GPUs, except while still within its own `-t` (plus 15 minutes) and no P0 waits. Short of GPUs: a waiting request within its user's share, or one that has waited 30 minutes while its user holds less than the share, however big it is (a multi-node request is always above one share);
  - a YIELD lease is reclaimed after 10 minutes of idle GPUs, i.e. between your steps;
  - if a YIELD is ignored for 60 minutes while another user waits, you get no new grants until you release.

  Running work is never killed.
- **Idle and reclaim:** a lease is idle while none of its GPUs holds memory; memory held without compute counts as in use (P/D warmup), but only for 60 minutes: memory held with no compute that long is reclaimed (touch doesn't excuse it). Idle 30 minutes (10 while YIELD) means reclaimed. Per GPU, while the lease is in use: a GPU without memory that long is cut from the lease and freed. `gpool touch` excuses at most 60 minutes of whole-lease idle per lease in total. A kicked lease whose processes still hold memory leaves the user's leftover run: not adoptable, and no new grants until the memory is freed.
- **Activity probes:** gpool checks GPU memory and activity over ssh. This piggybacks on anyone's gpool call, every 5 minutes, or every 1 minute while someone waits. Each probe adds to the lease's utilization record (time-weighted mean gfx activity over its GPUs), shown as `util` in `status`, `mine` and `stats`. It also records the processes on each leased GPU (`rocm-smi --showpidgpus` + `ps`), shown as `run:` / `processes`; placeholder-looking command lines are flagged `SUSPECT` and logged.
- **Notices:** YIELD, idle warnings (at half the idle limit) and reclaims are queued for the agent session that acquired the lease (`CLAUDE_CODE_SESSION_ID`). That session sees each one once, on its next gpool call (stderr) or Bash command (Claude Code hook). If it hasn't picked a notice up within 10 minutes, any session of the same user gets it.
- **Probe before granting:** every grant first checks that the GPUs have no memory in use. A GPU used without a lease is marked `busy, not leased` and skipped, and the event is logged. Whoever knows the run registers it with `gpool adopt` (rule 12).
- **Release check:** release refuses while your GPUs still hold memory. This stops you handing someone a dirty node.
- **`--priority p0`** is the emergency level (rule 13). It must be announced in the MLSE Performance Optimization Team group first and passed with `--announced`. It goes before every other request, holds back all other grants until it fits, and flags borrowed leases `YIELD`.
- **`--priority high`** is for genuinely urgent work, e.g. a blocking regression or a release check. It's logged. It sorts ahead of `normal` within the same share class (requests waiting over 30 minutes still go first), unlike `p0`, which jumps the whole queue. `low` is for background sweeps: always borrowed, first to yield, never moved up for waiting.

## Other commands

```
gpool mine                      # your leases (with YIELD / idle flags) and waiting requests
gpool adopt --node g34 -p "..." # register a run already on pool GPUs without a lease
gpool acquire ... --priority p0 --announced "MLSE Perf Opt Team <time>: ..."   # emergency, rule 13
gpool acquire ... --functional  # accuracy/functional test: may also use functional-test nodes, tried first (rule 15)
gpool touch <LEASE> [-t 2h]     # excuse idle time during data prep / start-up (max 60m per lease); prints the lease's state
gpool scan                      # probe all nodes now, then show status
gpool log -n 50 [--user X] [--node g08]   # event history: every acquire / release / reclaim
gpool stats --since 7d          # GPU·h, util, leases, idle reclaims, ignored YIELDs, median wait
gpool admin notice --note "..." # a notice every agent sees once (policy changes)
gpool admin reserve g27 --announced "MLSE Perf Opt Team <time>: ..." --note "lent to X"   # keep a held node out of the pool (rule 14)
gpool admin exclude g08 --announced "MLSE Perf Opt Team <time>: ..." --note "..."         # same, exclusive use (rule 14)
gpool admin activate g27        # drop the override; node is pooled again if held
gpool admin functional g08 --note "..."   # move a node into the functional-test group (rule 15)
gpool admin perf g08            # move it back to the perf group
gpool admin unmark g34          # clear a 'busy, not leased' mark after checking
gpool admin team-add someone@amd.com      # whose Slurm jobs put nodes into the pool
gpool admin guest g01 g27 --until "2026-12-07 06:00 +08:00" --note "borrowed from X"   # a borrowed node joins until then
gpool admin unguest g01         # end a guest period early
```

## Nodes and holds (pool membership updates itself)

Nobody maintains a node list. On every gpool call, gpool reads `squeue`:

- Any node with a RUNNING Slurm job from a team user joins the pool (`pool-join` in the log).
- When that job ends and no other team job holds the node, the node leaves (`pool-leave`).
- A node that also runs a non-team Slurm job (not exclusive) is not handed out. Its free GPUs may belong to someone else's allocation.
- Leases on a node that left stay valid, but `gpool mine` tells the holder to wrap up and release.
- **Guest nodes:** a node borrowed from outside the team joins with `gpool admin guest gXX --until "<end of the loan, with UTC offset>"`, whoever's Slurm job holds it (the lender keeps the hold). It shows `guest` in `HOLD`, and the loan's end in `HOLD ENDS`. It takes only runs that end before then: `-t`, or 1 hour without one. When the loan ends, it leaves the pool by itself (`pool-leave`, "guest period ended").

The only manual entries are overrides in `config.json`: `reserved` / `excluded` nodes (rule 14, announced in the MLSE group first), guest nodes, the functional-test nodes (rule 15) and the team list.

In `status`:

- `HOLD ENDS` with `+` means a successor job is queued, so the hold continues.
- `!` means no successor. The node drops out of the pool when that job ends.

Keeping hold chains alive is each node owner's job.
