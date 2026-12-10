#!/usr/bin/env python3
"""Claude Code hook for the team gpu-pool. Installed by install.sh into ~/.claude/settings.json.

UserPromptSubmit: when the prompt sounds like GPU work (tests, benchmarks, serving, "用卡"...),
  tell the agent to load the gpu-pool skill before touching a pit2-p03 node.
PreToolUse(Bash): when a command starts GPU work on a pit2-p03 node (local or over ssh) and the
  user holds no gpool lease on that node, tell the agent to acquire one first. Rule 15: a compass run
  aimed at a perf node, or a perf run aimed at a functional-test node, gets a reminder.
Both: deliver gpool notices (YIELD, idle warning, reclaim of a lease this session started; policy
  broadcasts) that this session has not seen yet.

UserPromptSubmit also runs gpool's self-update check (every gpool call does too): when the skill in the pool changed since this user's
last install, install.sh --auto refreshes the installed copies in the background.

Reminders only: it never blocks a command, and any error exits silently.
"""
import json
import os
import re
import socket
import subprocess
import sys

POOL = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
GPOOL = POOL + "/bin/gpool"

PROMPT_RE = re.compile(
    r"(gpu|gpool|gpu-pool|显卡|用卡|要卡|几张卡|\d\s*张卡|整机|申请机器|释放机器|哪台机器|机器空|节点|"
    r"测试|跑一下|跑个|跑下|跑测|压测|实测|测一下|测速|性能|精度|录制|起服务|拉起|部署|推理|"
    r"bench|benchmark|serve|serving|server|profil|accuracy|e2e|perf|throughput|latency|"
    r"\bp0\b|紧急|加急|\btp\s?\d|\bep\s?\d|\bdp\s?\d|1p1d|\dp\dd|mi355|pit2-p03|\bg\d\d\b)",
    re.I)

# commands that put work on GPUs (container start, servers, benchmarks, distributed launchers)
GPU_CMD_RE = re.compile(
    r"(docker\s+run\b[^|;&]*(/dev/kfd|/dev/dri|--gpus|--device)|"
    r"vllm\s+serve|vllm\.entrypoints|sglang\.launch_server|launch_server|openai_server|"
    r"atom\.entrypoints|-m\s+atom\b(?!\.compass)|torchrun|mpirun|benchmark_serving|bench_serving|"
    r"all_reduce_perf|rccl-tests|lm_eval|HIP_VISIBLE_DEVICES=)",
    re.I)
# rule 15: compass runs (pure-CPU sims belong on functional-test nodes) and perf runs (never on those nodes)
COMPASS_RE = re.compile(r"atom[./]compass|tests/compass|compass[-_]?(run|sim)", re.I)
GPU_SERVE_RE = re.compile(r"entrypoints|openai_server|launch_server|vllm\s+serve", re.I)
PERF_RE = re.compile(r"benchmark_serving|bench_serving|rocprof|all_reduce_perf|rccl-tests|--profile\b|perf[_-]?sweep",
                     re.I)
NODE_RE = re.compile(r"pit2-p03-(g\d+)")
SSH_NODE_RE = re.compile(r"\bssh\b[^|;&]*?\b(?:pit2-p03-)?(g\d\d)\b")


def func_nodes():
    try:
        with open(os.path.join(POOL, "config.json")) as f:
            return set(json.load(f).get("functional_nodes") or {})
    except Exception:
        return set()


def emit(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}},
                     ensure_ascii=False))


def target_node(cmd):
    m = SSH_NODE_RE.search(cmd) or NODE_RE.search(cmd)
    if m:
        return m.group(1)
    m = NODE_RE.search(socket.gethostname())
    return m.group(1) if m else None


def held_nodes():
    out = subprocess.run([GPOOL, "mine"], capture_output=True, text=True, timeout=15).stdout
    return set(NODE_RE.findall(out))


_mod = None


def gpool_mod():
    global _mod
    if _mod is None:
        from importlib.machinery import SourceFileLoader
        _mod = SourceFileLoader("gpool_mod", GPOOL).load_module()
    return _mod


def autoupdate():
    gpool_mod().autoupdate(POOL)


def notices(sess):
    """Unseen gpool notices for this session, as one text block ('' if none)."""
    try:
        xs = gpool_mod().take_notices(sess)
    except Exception:
        return ""
    return "\n".join("gpu-pool NOTICE: " + x["text"] for x in xs)


def main():
    d = json.load(sys.stdin)
    ev = d.get("hook_event_name")
    if ev == "UserPromptSubmit":
        try:
            autoupdate()
        except Exception:
            pass
    out = []
    if ev in ("UserPromptSubmit", "PreToolUse"):
        n = notices(d.get("session_id"))
        if n:
            out.append(n)
    if ev == "UserPromptSubmit":
        if PROMPT_RE.search(d.get("prompt") or ""):
            out.append("gpu-pool: if this task runs anything on GPUs of a pit2-p03 node (test, benchmark, "
                       "server, recording, profiling), invoke the gpu-pool skill first and hold a gpool lease "
                       "for the GPUs you use; release it as soon as the test ends (gpool release <LEASE> --note ...).")
    elif ev == "PreToolUse" and d.get("tool_name") == "Bash":
        cmd = (d.get("tool_input") or {}).get("command") or ""
        node = target_node(cmd) if "gpool" not in cmd and GPU_CMD_RE.search(cmd) else None
        if node:
            nodes = held_nodes()
            if node not in nodes:
                out.append("gpu-pool: this command starts GPU work on %s, but your user holds no gpool lease "
                           "there (leases on: %s). Invoke the gpu-pool skill and run `%s acquire -g <GPUs> --node "
                           "%s -p \"<test>\"` before the GPU work; release it when the test ends. Ignore this if "
                           "%s is not a pool node or the command does not use its GPUs."
                           % (node, ", ".join(sorted(nodes)) or "none", GPOOL, node, node))
        fn = func_nodes()
        tnode = target_node(cmd) if fn and "gpool" not in cmd else None
        if tnode and tnode not in fn and COMPASS_RE.search(cmd) and not GPU_SERVE_RE.search(cmd):
            out.append("gpu-pool rule 15: this command runs compass on %s, a perf node. Pure-CPU jobs (no GPU), such "
                       "as compass sims, run only on the functional-test node(s) %s; run it there. "
                       "Ignore this if it is not a CPU sim (e.g. the GPU side of a leased test)."
                       % (tnode, ",".join(sorted(fn))))
        if tnode in fn and PERF_RE.search(cmd):
            out.append("gpu-pool rule 15: %s is a functional-test node: no perf tests, benchmarks or profiling there "
                       "(its CPUs carry the pure-CPU compass sims). Run perf work on a perf node." % tnode)
        if fn and re.search(r"\bgpool\b[^|;&]*\bacquire\b", cmd) and not re.search(r"--functional|--accuracy", cmd):
            try:
                acc = gpool_mod().looks_accuracy(cmd)
            except Exception:
                acc = False
            if acc:
                out.append("gpu-pool rule 15: this acquire reads like an accuracy/functional test. If it measures no "
                           "perf, add --functional: it goes to the functional-test node(s) %s first, so their GPUs "
                           "don't sit idle; perf nodes only when none fits." % ",".join(sorted(fn)))
    if out:
        emit(ev, "\n".join(out))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
