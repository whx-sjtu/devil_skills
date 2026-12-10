#!/bin/bash
# Install the team gpu-pool rule + skill for every agent the user runs:
# Claude Code, Codex, Cursor. Idempotent: re-run after the skill changes.
#
#   bash /share_nfs/yajizhan/gpu-pool/install.sh                  # global (all three tools)
#   bash /share_nfs/yajizhan/gpu-pool/install.sh --project ~/ATOM # also drop a Cursor project rule into a repo
#   bash /share_nfs/yajizhan/gpu-pool/install.sh --no-hooks       # skip the Claude Code reminder hooks
# Auto-update: install records the pool version in ~/.local/state/gpu-pool/installed. Every gpool call
# and every Claude prompt (hook) compares it with the pool and, when the skill changed, re-runs
#   install.sh --auto   (quiet, same options as the last install)
# in the background, so the copies below (CLAUDE.md / AGENTS.md rule, Codex/Cursor skill) stay current.
set -euo pipefail
POOL="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
STATE_DIR="$HOME/.local/state/gpu-pool"
STAMP="$STATE_DIR/installed"
SKILL_SRC="$POOL/skill"
BEGIN="<!-- gpu-pool:begin -->"
END="<!-- gpu-pool:end -->"
PROJECTS=()
HOOKS=1
AUTO=0
while [ $# -gt 0 ]; do
  case "$1" in
    --project) PROJECTS+=("$(realpath "$2")"); shift 2;;
    --no-hooks) HOOKS=0; shift;;
    --auto) AUTO=1; shift;;
    -h|--help) sed -n 2,12p "$0"; exit 0;;
    *) echo "unknown arg $1"; exit 1;;
  esac
done
if [ "$AUTO" = 1 ]; then  # re-apply the options of the last install
  if [ -f "$STAMP" ]; then
    HOOKS=$(sed -n 's/^hooks=//p' "$STAMP" | head -1); HOOKS=${HOOKS:-1}
    while IFS= read -r p; do [ -d "$p" ] && PROJECTS+=("$p"); done < <(sed -n 's/^project=//p' "$STAMP")
  else  # installed before stamps existed: keep hooks only if they were installed
    grep -qs 'gpu-pool/hooks/claude_hook.py' "$HOME/.claude/settings.json" || HOOKS=0
  fi
fi

RULE="## pit2 GPU nodes: use the team GPU pool (gpu-pool)
All GPU work on pit2-p03-gXX nodes goes through the shared lease pool. CLI: \`$POOL/bin/gpool\`
(full rules: $SKILL_SRC/SKILL.md, read it before first use).
- Before starting a test that uses GPUs: \`gpool acquire -g <GPUs> -p \"<what the test is>\"\` (whole node = -g 8; no duration needed on one node; multi-node: GPUs per node, \`-g 4,8\` = 4 on one node + 8 on another, or \`-n 2 -g 8\`, plus \`-t <rough run time, at most 4h>\`).
- Use only the GPUs/node you were granted. Partial node: select them by UUID, \`-e ROCR_VISIBLE_DEVICES=GPU-<hex>\` with <hex> from \`rocm-smi --showuniqueid\` (skill rule 8). Never \`HIP_VISIBLE_DEVICES=<gpool ids>\`: HIP numbers GPUs in another order on pit2 nodes.
- One task, one machine first: keep a task's leases (its subagents' too) on one node with \`--node gXX\`; only when it cannot fit the request, use one overflow node instead of waiting. A 4-GPU E2E takes half a node (-g 4) on one machine, never split across machines. Whole nodes stay whole: a 1-7 GPU request never breaks a whole free node while a split node fits, even with --node; request a task's first lease without --node and gpool picks the split node.
- The moment the test ends (pass or fail): stop your GPU processes/containers, then \`gpool release <LEASE> --note \"<result>\"\`.
  Next test = acquire again (\`--node gXX\` to get the same node back). Never keep GPUs idle while analysing or waiting.
- Nothing free: \`gpool acquire ... --wait --timeout 3h\` in the background; no hand-written retry loops.
- Check \`gpool mine\` between steps; if a lease says YIELD, release it at the next safe point. Every lease is flagged YIELD after 3h (borrowed ones also when others wait); a YIELD lease idle 10 min is reclaimed.
- A run already on pool GPUs without a lease (status: \`busy, not leased\`): don't queue for those GPUs; \`gpool adopt --node gXX -p \"<what runs>\"\` registers it (anyone may, for their own run or a colleague's).
- Idle = no GPU memory in use (memory held without compute counts as in use, e.g. P/D decode during warmup): reclaimed after 30 min idle. Memory held with no compute for 60 min is reclaimed too (touch doesn't excuse it): stop the server when the test ends. Per GPU too: GPUs without memory while the lease's others are in use are cut from it (lease 8, use 4 = 4 taken back). During data prep / start-up \`gpool touch <LEASE>\`; touches excuse at most 60 min of idle per lease. A kicked lease whose processes still hold memory blocks your new grants until you stop them.
- No fake work to hold GPUs: no placeholder/keep-alive/burn loads, no dummy traffic to keep a server computing, no server left up between tests, no touch loops. Need them later? release, then \`gpool acquire --node gXX\` when ready. gpool shows everyone what runs on each lease; fake loads get kicked and block your grants.
- Read what gpool prints: \`gpool NOTICE\` / \`gpu-pool NOTICE\` lines (YIELD, idle warning, reclaim) are about your leases; act on them.
- P0 (\`--priority p0 --announced \"...\"\`) jumps the whole queue: only when your human asks for it AND has announced it in the \"MLSE Performance Optimization Team\" group first. Never choose P0 yourself.
- Exclusive use of a node (\`gpool admin exclude/reserve gXX --announced \"...\"\`) follows the same principle: only when your human asks for it AND confirms they have announced it in the \"MLSE Performance Optimization Team\" group first. Never take a node out of the pool yourself; \`gpool admin activate gXX\` as soon as the exclusive work ends.
- Two node groups (skill rule 15): functional-test nodes (now g08; \`gpool status\` lists them) and perf nodes (all others). Pure-CPU jobs (no GPU, but heavy on CPU and memory, e.g. CPU compass sims) run only on functional-test nodes, never on perf nodes. Functional-test nodes never host perf tests, benchmarks or profiling. An accuracy/functional test that is pure GPU work and measures no perf always passes \`gpool acquire ... --functional\`: it goes to functional-test nodes first (so their GPUs aren't wasted), perf nodes only when none fits. A test that also measures perf is a perf test: no --functional.
- Never touch other people's leases, containers or processes. Release by lease id, not --all-mine."

# replace (or add) the marked block in a markdown file, keeping everything else
put_block() {
  local f="$1"
  mkdir -p "$(dirname "$f")"
  touch "$f"
  python3 - "$f" "$BEGIN" "$END" "$RULE" <<'PY'
import sys, re
f, b, e, rule = sys.argv[1:5]
s = open(f).read()
s = re.sub(r"\n*" + re.escape(b) + r".*?" + re.escape(e) + r"\n?", "\n", s, flags=re.S).rstrip("\n")
s = (s + "\n\n" if s.strip() else "") + b + "\n" + rule + "\n" + e + "\n"
open(f, "w").write(s)
PY
}

copy_skill() {  # real copy: not every tool follows symlinked skill dirs
  local dst="$1"
  mkdir -p "$(dirname "$dst")"
  if [ -L "$dst" ]; then rm -f "$dst"; else rm -rf "$dst"; fi
  cp -r "$SKILL_SRC" "$dst"
}

done_list=()

# ---------------- PATH
mkdir -p "$HOME/.local/bin"
ln -sf "$POOL/bin/gpool" "$HOME/.local/bin/gpool"
done_list+=("cli          ~/.local/bin/gpool -> $POOL/bin/gpool")

# ---------------- Claude Code (skill symlink = always current)
C="$HOME/.claude"
mkdir -p "$C/skills"
[ -e "$C/skills/gpu-pool" ] && [ ! -L "$C/skills/gpu-pool" ] && rm -rf "$C/skills/gpu-pool"
ln -sfn "$SKILL_SRC" "$C/skills/gpu-pool"
put_block "$C/CLAUDE.md"
KEY=$(printf '%s' "$HOME" | sed 's/[^A-Za-z0-9]/-/g')
MEM="$C/projects/$KEY/memory"
mkdir -p "$MEM"
cat >"$MEM/gpu-pool.md" <<EOF
---
name: gpu-pool
description: Team rule — every GPU test on pit2-p03 nodes goes through the shared gpool lease pool (acquire per test, release right after)
metadata:
  type: feedback
---

$RULE

**Why:** the team (yajizhan, junyan.yang, mengqing.cao, zwan) shares its held nodes; idle-but-held nodes and
one person holding everything during busy periods both waste the pool. Every acquire/release is logged in
$POOL/events.jsonl.

**How to apply:** before ssh-ing to a pool node to run GPU work, load the gpu-pool skill and hold a lease.
EOF
touch "$MEM/MEMORY.md"
grep -qF "(gpu-pool.md)" "$MEM/MEMORY.md" || \
  echo "- [GPU pool rule](gpu-pool.md) — pit2 GPU work must hold a gpool lease; release right after each test" >>"$MEM/MEMORY.md"
done_list+=("claude code  skill ~/.claude/skills/gpu-pool, rule ~/.claude/CLAUDE.md, memory $MEM/gpu-pool.md")

# Claude Code hooks: remind the agent to load the skill / hold a lease when a prompt or a Bash command
# looks like GPU work (reminder only, never blocks). Merged into settings.json; other settings untouched.
if [ "$HOOKS" = 1 ]; then
  python3 -I - "$C/settings.json" "$POOL/hooks/claude_hook.py" <<'PY'
import json, os, sys
f, hook = sys.argv[1:3]
s = {}
if os.path.exists(f):
    try:
        s = json.load(open(f))
    except Exception as e:
        sys.exit("  skip hooks: %s is not valid JSON (%s); fix it and re-run" % (f, e))
cmd = "python3 -I %s" % hook
H = s.setdefault("hooks", {})
for ev in list(H):  # drop our previous entries, keep everyone else's
    H[ev] = [g for g in H[ev] if not any(hook in (h.get("command") or "") for h in g.get("hooks", []))]
    if not H[ev]:
        del H[ev]
H.setdefault("UserPromptSubmit", []).append({"hooks": [{"type": "command", "command": cmd, "timeout": 10}]})
H.setdefault("PreToolUse", []).append({"matcher": "Bash", "hooks": [{"type": "command", "command": cmd, "timeout": 20}]})
tmp = f + ".gpu-pool.tmp"
json.dump(s, open(tmp, "w"), indent=2, ensure_ascii=False)
open(tmp, "a").write("\n")
os.replace(tmp, f)
PY
  done_list+=("claude code  hooks UserPromptSubmit + PreToolUse(Bash) in $C/settings.json (skip: --no-hooks)")
fi

# ---------------- Codex (global AGENTS.md is its long-term memory/instructions)
X="${CODEX_HOME:-$HOME/.codex}"
copy_skill "$X/skills/gpu-pool"
put_block "$X/AGENTS.md"
done_list+=("codex        skill $X/skills/gpu-pool, rule $X/AGENTS.md")

# ---------------- Cursor
U="$HOME/.cursor"
copy_skill "$U/skills/gpu-pool"
mkdir -p "$U/rules"
{ printf -- '---\ndescription: Team GPU pool rule for pit2 nodes\nalwaysApply: true\n---\n\n'; printf '%s\n' "$RULE"; } >"$U/rules/gpu-pool.mdc"
done_list+=("cursor       skill ~/.cursor/skills/gpu-pool, rule ~/.cursor/rules/gpu-pool.mdc")
for P in "${PROJECTS[@]+"${PROJECTS[@]}"}"; do
  mkdir -p "$P/.cursor/rules"
  cp "$U/rules/gpu-pool.mdc" "$P/.cursor/rules/gpu-pool.mdc"
  if [ -d "$P/.git" ]; then
    grep -qxF ".cursor/rules/gpu-pool.mdc" "$P/.git/info/exclude" 2>/dev/null || \
      echo ".cursor/rules/gpu-pool.mdc" >>"$P/.git/info/exclude"   # never shows up in git status / PRs
  fi
  done_list+=("cursor proj  $P/.cursor/rules/gpu-pool.mdc (git-excluded)")
done

VERSION=$(cd "$POOL" && cat install.sh skill/SKILL.md hooks/claude_hook.py | sha1sum | cut -c1-40)
mkdir -p "$STATE_DIR"
{ echo "$VERSION"; echo "hooks=$HOOKS"; for P in "${PROJECTS[@]+"${PROJECTS[@]}"}"; do echo "project=$P"; done
  echo "at=$(date '+%F %T')"; } >"$STAMP.tmp" && mv -f "$STAMP.tmp" "$STAMP"
if [ "$AUTO" = 1 ]; then
  echo "$(date '+%F %T') auto-updated to ${VERSION:0:8}: ${done_list[*]}"
  exit 0
fi

echo "gpu-pool installed for $USER:"
printf '  %s\n' "${done_list[@]}"
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) echo "  note: ~/.local/bin is not on PATH; agents use the full path $POOL/bin/gpool";; esac
cat <<EOF

Cursor keeps its global "User Rules" and "Memories" inside the app, not on this server.
To be sure Cursor always follows the rule, also paste this into Cursor Settings → Rules → User Rules:
----------------------------------------------------------------
$RULE
----------------------------------------------------------------
EOF
"$POOL/bin/gpool" mine || true
