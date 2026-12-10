---
name: crusoe-pool
description: Team GPU pool on the Crusoe cluster (crsuse2-m2m-v3-NNN, MI355X). Use whenever a task will use GPUs on one of the team's held nodes (004 005 011 013 034 035 and every node held in amd-agentx-0day-qos): before any test, benchmark, accuracy/perf/e2e run, server (vllm/sglang/atom serve), profiling or build that touches GPUs; before docker run/exec that uses GPUs there; when choosing a machine; or when the user says 测试 / 跑一下 / 压测 / 起服务 / 用卡 / 要卡 / 用机器 / 申请机器 / 释放机器 / 哪台机器空 / 哪台能开发 / 30分钟 / 空闲 / pool / cgp. Every GPU job on a pool node holds a cgp lease; release it as soon as the test ends. To see which machine has had no GPU task for 30 minutes, each person publishes only their own jobs (`cgp publish`) and anyone reads `cgp idle`.
---

# crusoe-pool (`cgp`): shared GPU leases + hold keeper

Slurm owns the machines. The team keeps them with `sleep infinity` hold jobs (amd-di QOS: six fixed nodes;
amd-agentx-0day QOS: a 5-node cap shared with other people). `cgp` does two things:

1. **Share.** A ledger on NFS: take GPUs from the free pool when a test starts, put them back when it ends,
   fair share and a queue when GPUs run short, idle GPUs are reclaimed. Every take and return is logged.
2. **Keep.** Queue a successor job behind every held job so the node is never lost when the job's walltime ends,
   claim a node that lapsed, top up the 0day claims, and shout when the team holds fewer than 10 nodes
   (target 11: six fixed + the 0day cap of five).

- CLI: `/shared_nfs/crusoe-pool/bin/cgp` (`cgp install` links it to `~/bin/cgp`)
- Shared data: `/shared_nfs/crusoe-pool/{config.json,state.json,events.jsonl,probe/}`. Never edit by hand.

## Login (crusoe-v3)

Every pool command and every login goes through one ssh alias, `crusoe-v3`, defined in your own `~/.ssh/config`:

```
Host crusoe-v3
    HostName 10.245.147.96
    User <your Crusoe username>
    IdentityFile ~/.ssh/<your own private key>
    ServerAliveInterval 30
    ServerAliveCountMax 3
    TCPKeepAlive yes
```

- The team's keys live in this skill's `ssh_key/` folder (`id_<name>`). You may use any of them: point `IdentityFile`
  at the key and set `User` to that person's Crusoe username to log in as them.
- Check it without a password prompt: `ssh -o BatchMode=yes crusoe-v3 hostname` should print `crsuse2-slog-005`.
- `crsuse2-slog-005` is the login node. Compute nodes are never reached with ssh; they are reached through Slurm
  (`srun --jobid=<your job> --overlap --pty bash`).
- Run pool commands from your PC with `ssh crusoe-v3 /shared_nfs/crusoe-pool/bin/cgp <command>`.

## First use on this PC

The pool runs on the Crusoe login node. From your own computer, every `cgp` command is
`ssh <your Crusoe host> /shared_nfs/crusoe-pool/bin/cgp <command>`, through any of the keys in this skill's
`ssh_key/` folder (any `id_<name>` works).

Before the first pool action on a PC, check the services. If `cgp-keep` or `cgp-publish` is not `active`, run the
installer once from this skill's folder and then carry on:

- Windows: `install.cmd` (check only: `install.cmd check`)
- Linux / macOS: `bash install.sh` (check only: `bash install.sh check`)

The installer writes the rule into your cluster-side agent memory, adds two reminder hooks to Claude Code
(`~/.claude/settings.json`: when a prompt is about GPU work, or a Bash command starts GPU work, the agent is told to
load this skill and hold a lease; they never block, `cgp install --no-hooks` skips them), links `cgp`, and starts the
keeper and the publisher as your own systemd user services. Both are restarted automatically if they fail. Stop them with
`cgp service stop`.

## Rules for agents and humans

1. **No lease, no GPU.** Don't start GPU processes or containers on a pool node without a lease covering those GPUs.
   Look first: `cgp status`.
2. **Take what the test needs, when it starts:** `cgp acquire -g <GPUs per node> -p "<what the test is>"`.
   `-g 8` is a whole node (default). TP1/2/4 tests ask for 1/2/4 GPUs; partial leases share a node.
   `-t 40m` is an optional rough run time (no YIELD before it ends; time past it counts double in your GPU-hours).
   A multi-node request needs `-t` (at most 4h).
3. **One task, one machine first.** Keep a task's partial leases on the node of its first lease (`--node 011`), and
   tell subagents the node. Overflow to another node only when the first cannot fit the request. A multi-GPU run
   takes all its GPUs on one node. A test that needs more GPUs than a node has takes whole nodes with `-n 2 -g 8 -t 2h`.
4. **One lease per test. Release when the test ends**, pass or fail: stop your GPU processes/containers first, then
   `cgp release <LEASE> --note "<one-line result>"`. Don't hold GPUs while analysing results or writing code.
5. **Safety net, not a habit.** A lease whose GPUs hold no memory for 30 minutes is reclaimed (`idle-reclaim`).
   Before a long CPU-only phase run `cgp touch <LEASE>`.
6. **Check for YIELD.** Between steps run `cgp mine`. A lease marked `YIELD` means others are waiting and you are over
   your fair share: release it at the next safe point. Ignoring YIELD for over 60 minutes blocks new grants for you.
7. **Nothing free? Queue in the background, don't spin:** `cgp acquire ... --wait --timeout 3h` (Bash tool with
   `run_in_background`). Exit 0 prints the lease, exit 2 = timed out.
8. **Partial node (`-g` < 8): use only the GPUs you were given**, selected by UUID. `cgp` numbers are
   rocm-smi/amd-smi indices; HIP orders GPUs differently, so `HIP_VISIBLE_DEVICES=<ids>` can run on GPUs you did not
   lease. Use `ROCR_VISIBLE_DEVICES=<uuids>` (`rocm-smi --showuniqueid`, "GPU-" + the hex id), keep
   `--device /dev/kfd --device /dev/dri`, use ports from `CGP_PORT_BASE`, give containers unique names.
9. **Never touch other people's leases, containers or processes.** `cgp admin kick` only for a clearly dead lease, with `--note`.
10. **Track your lease ids** and release by id; don't use `--all-mine` unless the human asks.
11. **A run on pool GPUs without a lease? Adopt it, don't queue for it:** `cgp adopt --node 011 -p "<what runs, whose>"`.
    Busy GPUs are never granted, so a request for GPUs a running job occupies waits forever.
12. **Never `scancel` a hold job.** Hold jobs are the nodes. They are renewed by successor jobs; to give a node back,
    tell the team and use `cgp admin reserve/exclude`.
13. **Tell the human** which lease, node and GPUs you got, and that you released them.

## Getting onto the node

Entering a node goes through Slurm, not ssh: the job's owner uses `srun --jobid=<JOB> --overlap --pty bash` (the job
id is printed by `cgp acquire` and shown in `cgp status`). If the hold belongs to a colleague, the lease is the shared
record; log in as the holder with their `ssh_key/` key and run the work through their allocation.

### Running in a colleague's hold without their key (`slex`)

`srun --overlap` only lets a job's own owner attach, so the usual way onto a colleague's node is to log in as them
with their `ssh_key/` key. `slex` is the keyless alternative, and it makes the pool fully symmetric: whoever holds a
node — yuhzhu, ygan, xiaobizh, anyone — can let the rest of the team run on it under their own leases, without ever
handing out a key.

- **Holder, once:** `slex serve` (as yourself, on the login node; runs until stopped). It creates
  `/shared_nfs/crusoe-pool/exec/<you>/` and polls it. Keep it alive past logout with a `systemd --user` unit, the
  same way `cgp service` keeps the keeper.
- **Anyone holding a lease on that node:** `slex run --owner <holder> --lease <your lease> -- <command>`. The
  command runs on the holder's node *as the holder*; stdout/stderr stream back, the exit code is passed through, and
  the lease's GPU indices are in `$SLEX_GPUS`. Denied requests exit 77 with the reason.

Authorization is the cgp lease ledger plus Unix file ownership, nothing else: a request is a file in the holder's
spool whose uid the OS sets (so the sender cannot be forged), and that user must hold a cgp lease on a node the
holder holds. Every request is logged to `exec/<holder>/agent.log`.

**This is full trust by design.** A command running as the holder can do anything the holder can, including read the
holder's keys and files — `slex` does not sandbox or restrict commands. It removes the need to copy a key and gives
the holder one central log and an off switch (stop the agent), but it does not reduce what an authorized teammate can
do: only `serve` for people you would already lend your key to.

## Keeping the node count up

- `cgp keep` (one pass, safe to run any time; `--dry-run` shows the plan): for every held node without a successor it
  submits `--dependency=afterany:<running job> -w <node>` with the node's pool settings; claims a fixed node that
  lapsed or is held by someone outside the team; tops up unpinned 0day claims while the team is below the target.
  It cancels nothing, except with `--prune` the caller's own duplicate pending 0day claims.
- Every hold job `cgp keep` submits runs a sidecar (`cgp agent`): GPU telemetry every 30 s to `probe/<node>.json`
  plus a keeper pass every 4 minutes. The sidecar is part of the hold's batch script, not an srun step.
- A hand-made hold has no sidecar. Its owner publishes samples with `cgp publish --watch` (started by
  `cgp service start`). Each sample is a short `srun --overlap` that exits; never leave one running. Spur only allows the job owner to attach, so each person publishes only their
  own jobs. A node nobody has published stays unknown. Unknown is not free.
- `cgp service start` (once per holder, harmless to repeat) runs `cgp keep --watch` as a restarting `systemd --user`
  unit (processes started from an ssh session die with it; this cluster lingers user managers);
  `cgp service status|stop` to inspect or remove it.
- `cgp status` shows `HOLD ENDS` with `+` = successor queued, `!` = none (the node drops out when that job ends),
  plus the team node count against the target.

## Automatic release

The skill never cancels a hold job, so a machine is never released by it. What is reclaimed automatically is a
lease: on a node with fresh telemetry, a lease whose GPUs hold no memory for 30 minutes is ended (`idle-reclaim`).
Nodes without telemetry are never reclaimed. Running work is never killed.

## Which machine is free to develop on

A node is open for development when fresh telemetry shows every GPU at or below `idle_util_pct` and at or below
`busy_vram_mb` (2 GB) for 30 minutes, and it has no lease. The hold and its owner stay. Nothing is cancelled.
0% utilization with tens of GB still allocated is a job between steps, not an open machine.

Each teammate pulls this skill and runs it as themselves:

```bash
# on the Crusoe login node, as yourself
cgp service start    # once: keeps `cgp keep` and `cgp publish --watch` (every 60 s) running as systemd units
cgp publish          # one manual sample of YOUR running jobs, if you want it now
cgp idle             # nodes quiet for >= 30 min; "可以开发" means no lease
```

`cgp service start` runs `cgp publish --watch` (every 60 s) next to the keeper. Logs: `~/logs/cgp-publish.log`.
Stop both with `cgp service stop`. Samples older than 3 minutes count as unknown, so the watcher must stay on.

ssh with a Host in `~/.ssh/config` whose IdentityFile is one of this skill's `ssh_key/` keys; any of the team's
keys works.

```bash
ssh <your-host> /shared_nfs/crusoe-pool/bin/cgp publish
ssh <your-host> /shared_nfs/crusoe-pool/bin/cgp idle
```

One sample starts the idle clock. "Open" appears only after later samples, at most `probe_gap_s` (15 min) apart,
stay quiet. A longer gap starts the clock over.

To develop on an open node you hold: `cgp acquire --node NNN -g 8 -p "dev"`, then
`srun --jobid=<your job> --overlap --pty bash`. Release when you stop. To develop on a node someone else holds,
log in as that holder with their `ssh_key/` key and attach their job.

Copy this skill to `~/.cursor/skills/crusoe-pool/` (on the cluster it lives at `/shared_nfs/crusoe-pool/SKILL.md`).

## Typical flow

```bash
cgp status
cgp acquire -g 8 -p "dsv4 tp8 c64 bench PR1234"
#   GRANTED L3fa21c
#     crsuse2-m2m-v3-011  GPUs 0-7   (Slurm job 304027 of yuhzhu)
srun --jobid=304027 --overlap --pty bash   # as the job's owner; run the test
cgp release L3fa21c --note "c64: 1830 tok/s, ok"
```

## Other commands

```
cgp publish                       # sample YOUR jobs' GPUs into the shared probe dir
cgp idle [--min 30m]              # nodes with no GPU task that long; does not release anything
cgp mine                          # your leases (YIELD / idle flags) and waiting requests
cgp touch <LEASE> [-t 2h]         # reset the idle clock; -t moves the estimate
cgp scan                          # re-read telemetry now, then show status
cgp log -n 50 [--user X] [--node 011]
cgp stats --since 7d              # GPU·h, leases, forgotten releases, ignored YIELDs, median wait
cgp keep [--dry-run] [--prune] [--watch]
cgp service start|stop|status     # your keeper watcher as a systemd --user unit
cgp admin reserve 011 --note "lent to X"   # keep a held node out of the pool; activate to undo
cgp admin team-add someone        # whose Slurm jobs count as the team's
cgp install                       # write this rule into Claude Code / Codex / Cursor memory

slex serve                        # (holder) let lease-holders run in your hold, as you, keyless
slex run --owner X --lease L.. -- CMD   # run CMD in X's hold, as X, under your lease on X's node
```

Exit codes: 0 ok / granted, 2 not granted (busy, or `--wait` timed out), 3 release refused (your GPUs still hold memory).

## Pool board (看板)

When anyone asks about the pool's current state, refresh the board and show its output in a code block:

```bash
ssh crusoe-v3 python3 /shared_nfs/crusoe-pool/bin/grid.py
```

It prints one row per team node, one letter per GPU (the letter is the lease owner's, `.` free, `#` busy with no lease,
`?` no telemetry), the hold and who is using it, then the summary lines: free GPUs, nodes in use, unknown nodes, and the
waiting queue. Use it as is; do not hand-edit the table. If a node shows `?`, its owner has no `cgp publish` running, so the
pool cannot see whether it is busy.

## How sharing works

- **Unit:** GPUs; whole and partial nodes both work; partial requests are packed onto already-split nodes.
- **Fair share** = pool GPUs / active users (holding or waiting), at least one node. With free GPUs anyone may borrow
  above their share; when people wait, the queue order is: requests waiting over 30 min (oldest first), in-share before
  borrowing, priority (`high` / `normal` / `low`), the user's recent GPU-hours (24 h half-life), arrival.
- A whole-node (or aged partial) request that does not fit holds the GPUs that free up first for it; others may use
  those only if their `-t` ends first. Borrowed leases are flagged `YIELD` when others wait, and are reclaimed after
  5 idle minutes. Running work is never killed.
- **Probe before granting:** the telemetry must show the GPUs idle (VRAM under 2 GB). A node without fresh telemetry is
  "blind": nothing is judged there (no busy check, no idle reclaim) and `status` says so.
- **Team nodes:** any node a team user runs a job on joins the pool if it is one of the six fixed nodes or the job is in
  `amd-agentx-0day-qos`; a node that also runs a non-team job is not handed out.
