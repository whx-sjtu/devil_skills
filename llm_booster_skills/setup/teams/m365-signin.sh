#!/usr/bin/env bash
# One-shot Microsoft Graph sign-in for the m365-* skills.
#
# Why this exists: auth.py is two steps, and step 2 blocks while it polls for
# your browser approval. Run by hand it looks like a hang, and an agent running
# it inline will hit its command timeout and abandon a half-finished sign-in.
# This does both steps, shows the code, and waits properly.
#
#   chmod +x m365-signin.sh && ./m365-signin.sh
#
# Looks for auth.py under ~/.claude/skills (Claude Code) then ~/.cursor/skills
# (Cursor). Override with M365_SKILLS_DIR=/path/to/m365-teams/scripts.
#
set -euo pipefail

TOKEN="${HOME}/.config/microsoft-graph/token.json"

if [ -n "${M365_SKILLS_DIR:-}" ]; then
  SCRIPTS="${M365_SKILLS_DIR}"
elif [ -f "${HOME}/.claude/skills/m365-teams/scripts/auth.py" ]; then
  SCRIPTS="${HOME}/.claude/skills/m365-teams/scripts"
elif [ -f "${HOME}/.cursor/skills/m365-teams/scripts/auth.py" ]; then
  SCRIPTS="${HOME}/.cursor/skills/m365-teams/scripts"
else
  echo "auth.py not found under ~/.claude/skills or ~/.cursor/skills" >&2
  echo "Clone the skills first. See SKILL.md." >&2
  exit 1
fi

if [ -f "${TOKEN}" ] && python3 "${SCRIPTS}/auth.py" --status >/dev/null 2>&1; then
  echo "Already signed in. Delete ${TOKEN} first if you want to re-auth."
  python3 "${SCRIPTS}/whoami.py" || true
  exit 0
fi

out=$(python3 "${SCRIPTS}/auth.py")
code=$(printf '%s' "$out" | python3 -c 'import json,sys; t=sys.stdin.read(); print(json.loads(t[t.index("{"):])["user_code"])')
dev=$(printf '%s' "$out"  | python3 -c 'import json,sys; t=sys.stdin.read(); print(json.loads(t[t.index("{"):])["device_code"])')

cat <<EOF

  Open      https://login.microsoft.com/device
  Enter     ${code}

  Expires in about 15 minutes. Waiting for you to approve...

EOF

# auth.py --complete polls for ~2 min per call; retry so a slow sign-in
# does not lose the device code.
for attempt in 1 2 3 4 5; do
  if python3 "${SCRIPTS}/auth.py" --complete "${dev}"; then
    chmod 600 "${TOKEN}"
    echo
    python3 "${SCRIPTS}/whoami.py"
    echo
    echo "Token: ${TOKEN} (mode 600)"
    exit 0
  fi
  echo "  still waiting (attempt ${attempt}/5)..."
done

echo "Timed out. Re-run to get a fresh code." >&2
exit 1
