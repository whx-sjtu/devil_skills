#!/usr/bin/env python3
"""Claude Code hook for the Crusoe GPU pool (cgp). Reminder only: it never blocks a prompt or a command,
never runs cgp, and always exits 0 so a bug here cannot break a session.

UserPromptSubmit: if the prompt sounds like GPU work, tell the agent to load the crusoe-pool skill.
PreToolUse (Bash): if the command starts GPU work, remind the agent to hold a lease first.
"""
import json
import re
import sys

GPU_PROMPT = re.compile(
    r"测试|跑一下|压测|实测|起服务|用卡|要卡|几张卡|用机器|申请机器|释放机器|哪台机器|可以开发|空闲|"
    r"benchmark|bench\b|accuracy|e2e|vllm|sglang|\batom\b|torchrun|docker run|\bgpu|\bpool\b|\bcgp\b|\bGPU\b",
    re.I)
GPU_CMD = re.compile(
    r"docker\s+run.*(/dev/kfd|--gpus)|vllm\s+serve|sglang\.launch_server|sglang\s+serve|atom\s+serve|"
    r"torchrun|python3?\s+-m\s+(vllm|sglang)|\bamd-smi\b|\brocm-smi\b", re.I)

REMIND_PROMPT = ("The team's Crusoe GPU nodes are shared through cgp. Load the crusoe-pool skill before GPU work. "
                 "Check `cgp status` and take GPUs with `cgp acquire -g <n> -p \"<what>\"` before starting; "
                 "release with `cgp release <LEASE> --note \"...\"` when the test ends.")
REMIND_CMD = ("This command starts GPU work. If it runs on a Crusoe pool node, first hold a cgp lease for those GPUs "
              "(`cgp mine` to see yours, `cgp acquire -g <n> -p \"<what>\"` to take them). Do not start GPU processes "
              "on a pool node without one. Hooks remind; they do not block.")


def emit(event, context):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}))


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    event = data.get("hook_event_name") or ""
    if event == "UserPromptSubmit" or ("prompt" in data and not event):
        if GPU_PROMPT.search(data.get("prompt") or ""):
            emit("UserPromptSubmit", REMIND_PROMPT)
    elif event == "PreToolUse" or data.get("tool_name"):
        if (data.get("tool_name") or "") == "Bash":
            cmd = (data.get("tool_input") or {}).get("command") or ""
            if GPU_CMD.search(cmd):
                emit("PreToolUse", REMIND_CMD)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
