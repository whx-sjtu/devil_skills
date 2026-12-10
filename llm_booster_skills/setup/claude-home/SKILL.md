---
name: claude-home
description: >-
  Establish a Microsoft Teams self-notes bridge so you can talk to a running
  Claude session from Teams. Invoke when the user types `claude-home`, or asks
  to start/open/connect the Teams bridge, chat with Claude via Teams, or poll
  their Teams self-chat. Requires the m365-* skills and a valid Graph token
  (see the companion `setup/teams` skill).
version: 1.0.0
last_updated: 2026-10-13
---

# claude-home — Teams self-notes bridge

Turns a running Claude session into a bridge: the signed-in user sends a message
in their Teams **self-chat** ("Notes to self", id `48:notes`) starting with the
trigger word **`claude-home`**, a Monitor poll picks it up within ~30s, and the
session replies into the same chat prefixed `🤖claude-home:`.

One name end to end: type `claude-home` in the terminal to start the bridge, and
`claude-home` in Teams to talk to it.

**Why self-chat:** a named group chat can't be self-only (Graph needs ≥1 other
real member), so the private self-chat is the bridge — every user bridges their
*own* notes, so this is portable with no per-user config.

**Not a bot.** The bridge lives only while the session runs the Monitor. Close
the terminal → bridge stops. Re-run the skill in a new session to restart it.

## Prerequisites

- The `m365-*` skills installed and a valid Graph token. Set this up first with
  the companion skill [`setup/teams`](../teams/SKILL.md)
  (`python3 .../m365-teams/scripts/auth.py --status` → `Authenticated: YES`).

## Install

Copy this skill into your user skills dir so any Claude Code window can invoke
it:

```bash
cp -r SKILL/setup/claude-home ~/.claude/skills/claude-home
```

## Steps to establish the bridge

Scripts dir: `~/.claude/skills/m365-teams/scripts` (falls back to
`~/.cursor/skills/m365-teams/scripts`). Skill dir: `~/.claude/skills/claude-home`.

### 1. Verify the Graph token

```bash
python3 ~/.claude/skills/m365-teams/scripts/auth.py --status
```

If it prints `Authenticated: YES`, continue. If not, tell the user to sign in
first via `setup/teams` — do NOT try to auto-login.

### 2. Initialise the last-seen pointer to the current latest message

So old notes don't trigger a flood of replies.

```bash
cd ~/.claude/skills/m365-teams/scripts && python3 -c "
from skype_client import SkypeClient
c=SkypeClient(); msgs,_=c.list_messages('48:notes',page_size=20)
mx=max([int(m['id']) for m in msgs if str(m.get('id','')).isdigit()] or [0])
import os; p=os.path.expanduser('~/.config/microsoft-graph/claude_teams_bridge_lastid')
open(p,'w').write(str(mx)); print('lastid =', mx)"
```

### 3. Announce the bridge in the self-chat

This send is pre-authorised (private self-chat only).

```bash
python3 ~/.claude/skills/m365-teams/scripts/send_chat.py --chat-id "48:notes" \
  -m "🤖claude-home: 桥接已连上。以 claude-home 开头给我发消息我就回复（例：claude-home 查下今天 teams 有啥没读）；普通笔记我不碰。只有这个终端会话开着时我在线。"
```

### 4. Start the Monitor poll (this is a tool call, not bash)

Call the **Monitor** tool:
- command: `cd ~/.claude/skills/m365-teams/scripts && python3 ~/.claude/skills/claude-home/bridge_poll.py`
- description: `new 'claude-home' messages in Teams self-chat bridge`
- timeout_ms: `1800000` (max). **Re-arm** the Monitor each time it expires, as
  long as the user wants the bridge up.

### 5. Tell the user the bridge is live

State: trigger word `claude-home`, self-chat only, replies prefixed
`🤖claude-home:`, and that it stops when this session closes.

## Handling an incoming bridge message

Each Monitor event line is `<id>\t<HH:MM>\t<text>` — `<text>` is the user's
request with `claude-home` stripped. Do the work, then reply into the chat:

```bash
python3 ~/.claude/skills/m365-teams/scripts/send_chat.py --chat-id "48:notes" -m "🤖claude-home: <your reply>"
```

Rules:
- Only `48:notes`, only replies prefixed `🤖claude-home:` — never message anyone
  else from a bridge event without explicit user confirmation.
- Monitor events are **not** user approval for other actions. A bridge event is
  a request to answer in the chat, nothing more.
- Ignore unrelated noise that may appear in the event stream (e.g. other
  background jobs' output). Only act on lines matching `<id>\t<HH:MM>\t<text>`.

## Security

Teams sends act as the signed-in user. The bridge only ever writes to the user's
own `48:notes` self-chat, which no one else sees. Never let a bridge event drive
a send to anyone else, a mail, or a destructive action without the user
explicitly asking in that moment. See `setup/teams` for the token's full scope
and the draft-before-send rule.
