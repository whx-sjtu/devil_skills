---
name: teams-setup
description: >-
  Sign Claude Code or Cursor into Outlook, calendar, and Microsoft Teams with
  one Microsoft 365 device-code token, then read mail, chats, and meetings.
  Use when setting up Teams or Outlook access, M365 sign-in, device code,
  m365-* skills, or when mail works but Teams chat reads fail.
version: 1.0.0
scope: Claude Code and Cursor m365-* skills (Outlook, calendar, Teams)
last_updated: 2026-10-10
source: https://amd.atlassian.net/wiki/spaces/AMDGPU/pages/1960840364/Giving+Claude+Code+access+to+Outlook+and+Teams+M365+sign-in+that+works
---

# Outlook and Teams sign-in

One browser device-code sign-in. No config file, no token to paste, no MCP
server. No VPN: this talks to Microsoft, not to anything internal.

Companion for Jira and Confluence (different service, different token):
[Giving Claude Code access to Jira and Confluence](https://amd.atlassian.net/wiki/spaces/AMDGPU/pages/1933706497/Giving+Claude+Code+access+to+Jira+and+Confluence+working+MCP+token+setup).

The token inherits every permission the Microsoft Teams desktop app already
has in the AMD tenant, including **Mail.Send** and **ChatMessage.Send**.
You cannot request a read-only token. Draft and confirm before any send.

## Where the scripts live

| Client | Skills directory |
| --- | --- |
| Claude Code | `~/.claude/skills/m365-*` |
| Cursor | `~/.cursor/skills/m365-*` |

Sign-in script is always `m365-teams/scripts/auth.py`, even if you only want
mail. One token at `~/.config/microsoft-graph/token.json` covers every
`m365-*` skill.

## 1. Install the skills

```bash
ls -d ~/.claude/skills/m365-* ~/.cursor/skills/m365-*
```

You should see the `m365-*` directories (email, teams, calendar, people,
onedrive, sharepoint, onenote, and the rest of the family). If you see none,
clone them. The repo is public on the internal Gitea; no login. Python
stdlib only, nothing to pip install.

```bash
git clone http://amir-devpc:3002/ashetaia/claude-m365-skills.git
cp -r claude-m365-skills/m365-* ~/.claude/skills/    # Claude Code
# or: cp -r claude-m365-skills/m365-* ~/.cursor/skills/   # Cursor
```

## 2. Sign in

Prefer [`m365-signin.sh`](m365-signin.sh) in this directory. It runs both
steps, prints the code, waits through the poll, and `chmod 600`s the token.
It looks in `~/.claude/skills` first, then `~/.cursor/skills`.

```bash
chmod +x m365-signin.sh
./m365-signin.sh
```

By hand, from the `m365-teams/scripts` directory:

```bash
python3 auth.py
#   URL:  https://login.microsoft.com/device
#   Code: XXXXXXXXX
#   ...and a long device_code in the JSON at the end
```

Open the URL, enter the short code, approve with the AMD account. Then:

```bash
python3 auth.py --complete "<the long device_code>"
chmod 600 ~/.config/microsoft-graph/token.json
```

**`--complete` polls for up to two minutes and looks like a hang.** It may
print one "Polling..." line and then nothing. It is not stuck. If an agent
or script has a command timeout, run it in the background. An inline call
will time out and abandon a sign-in that was about to succeed.

The short code expires in about 15 minutes. Miss the window: re-run
`auth.py` for a fresh code.

Check first with `python3 auth.py --status`. `Authenticated: YES` means skip
sign-in.

## 3. Verify

The first check proves the token. The second proves mail. The third proves
the Teams read path, which is a different mechanism and can fail on its own.

```bash
python3 ~/.cursor/skills/m365-teams/scripts/whoami.py
python3 ~/.cursor/skills/m365-email/scripts/list_mail.py
python3 ~/.cursor/skills/m365-teams/scripts/list_chats.py
```

Use `~/.claude/skills/...` on Claude Code. Expect the signed-in name and
`@amd.com` address, a list of real inbox messages, and a table of chat
threads. If `whoami` works but `list_chats` is empty or errors, that is the
Skype path below, not a bad Graph token.

Chat ids are truncated in the table. Full id, then messages:

```bash
python3 list_chats.py --json
python3 list_messages.py --chat-id "19:...@thread.v2"
```

## What one sign-in gets you

Eleven skills, one token. Green is read. Amber writes to the outside world.

| Skill | What it does | Path | Risk |
| --- | --- | --- | --- |
| m365-email | read inbox, search, read a thread | Graph | read |
| m365-email | send and reply, as you | Graph | send |
| m365-teams | list chats, read messages | Skype API | read |
| m365-teams | post to a chat or channel | Graph | send |
| m365-calendar | agenda, free/busy, create meetings | Graph | send |
| m365-meeting-transcript | pull a Teams meeting transcript by name | Skype API | read |
| m365-people | look up colleagues, manager chains, org | Graph | read |
| m365-onedrive / sharepoint | browse, download, upload, share links | Graph | send |
| m365-onenote | read and create notebook pages | Graph | send |
| m365-protected-docs | open sensitivity-labeled / RMS-encrypted files | Graph + MIP | read |

Anything that can run scripts as this user can send mail and post in Teams
under their name. Treat every send as confirm-first.

Do not run `send_mail.py`, `reply_mail.py`, `send_chat.py`, or any other
send, post, or delete script unless the user explicitly asks to send or
delete in the current message. Show the draft and wait.

## Two things that are not obvious

### You do not get to pick the permissions

The skills authenticate as the Microsoft Teams desktop first-party client,
pre-approved in this tenant. They request a narrow scope string. The token
comes back with everything that app registration is already authorized for.
"Read-only to start with" is not an option. What you actually get includes:

```
Mail.ReadWrite      Mail.Send           MailboxSettings.ReadWrite
Calendars.ReadWrite ChatMessage.Send    ChannelMessage.Send
ChannelMessage.Read.All   People.Read   Files.ReadWrite.All
Notes.ReadWrite.All Sites.ReadWrite.All Team.ReadBasic.All   ...
```

The mitigation is behavioural. Tell the agent to draft and confirm rather
than send, and keep the token file mode `600`.

### Reading Teams chats does not go through Graph

`ChatMessage.Send` is granted. `Chat.Read` is not. The AMD tenant does not
grant it. Through Graph alone you can post a message and never read one.

Reads swap the Graph token for a Skype token and use the same
`api.spaces.skype.com` API the Teams web client uses. Automatic, nothing to
configure. When Teams reads break and mail still works, this is why. Re-run
sign-in to refresh both.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `--complete` appears to hang | Polling for browser approval, up to 2 minutes | Not a bug. Approve in the browser, or run it in the background |
| Sign-in never completes, no error | Device code expired, about 15 minutes | Re-run `auth.py` for a fresh code |
| Agent gave up mid sign-in | Inline command hit its timeout while polling | Use `m365-signin.sh`, or background `--complete` |
| `token.json` not found | Never signed in, or the file was deleted | Sign in. Token is `~/.config/microsoft-graph/token.json` |
| Mail works, Teams reads do not | Skype token swap, not the Graph token | Re-run sign-in |
| `list_messages.py` errors on arguments | Chat id is a named flag, not positional | `list_messages.py --chat-id "19:...@thread.v2"` |
| Chat id is cut off in `list_chats.py` | Table view truncates long ids | `list_chats.py --json` |
| Works today, fails in a month | Refresh token revoked, or conditional access changed | Sign in again |

## Morning brief

[`morning-brief-agent.md`](morning-brief-agent.md) is a read-only agent:
today's calendar, the last day of mail, active Teams chats, and only what
is actually blocked on the user. Drop it at
`~/.claude/agents/morning-brief.md`.

```
BLOCKED ON YOU
  <name> in <chat or thread>: "<the actual sentence asking you for something>"

TODAY
  10:00  <meeting>            you organize this one
  14:30  <meeting>            conflicts with the above

WORTH A LOOK
  <one line each, at most five>

NOISE
  9 bulk mails, 4 quiet chats
```

Three rules, because this one reads colleagues' words:

1. **Read-only, named in the prompt.** The token can send. The agent must not. Name `send_mail.py`, `reply_mail.py`, and `send_chat.py` as forbidden.
2. **Quote, do not paraphrase.** "Kent wants an update" is useless. "Kent: are we good to talk to DevOps to get it merged?" is actionable.
3. **A quiet day is a valid brief.** "Nothing blocked on you" is a good answer. Do not manufacture urgency.

## Security

This token acts as the user, to real colleagues.

- `chmod 600 ~/.config/microsoft-graph/token.json`. It holds a refresh token.
- Never commit it, sync it, or copy it to a shared machine. It cannot be scoped down.
- A mistaken send lands in a colleague's inbox or a team channel. Keep sends confirm-first.
- To revoke: delete the token file and remove the session from the Microsoft account security page. Deleting the local file stops this machine only.
- Mail and chat content is company data. Be deliberate about what goes into prompts.
