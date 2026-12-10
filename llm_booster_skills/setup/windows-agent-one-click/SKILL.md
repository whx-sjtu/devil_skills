---
name: windows-agent-one-click-setup
description: >-
  One-shot setup of a fresh Windows machine for AMD agent work: GitHub CLI
  login (gh + git), Python, Node, Claude Code on the AMD LLM Gateway with
  Opus 5.5 as the default model, and Outlook / Teams (m365-*) skills. Use when
  setting up a new Windows box or Cursor, "configure everything", gh login,
  claude not found, claude-code + Teams setup, or when MSI installs are blocked.
version: 1.0.0
scope: Windows 10/11, PowerShell, no admin rights, AMD network
last_updated: 2026-11-28
---

# Windows agent one-click setup

One script, `setup-windows.ps1`, does what the individual setup skills do by
hand, in the order that works on locked-down AMD Windows machines:

| Step | What | Detail skill |
| --- | --- | --- |
| 1 | gh, git, Python, Node, per-user, from portable zips | this file |
| 2 | `gh auth login` (browser device flow) + `gh auth setup-git` | this file |
| 3 | Claude Code (`npm i -g @anthropic-ai/claude-code`) | [`../claude-code/SKILL.md`](../claude-code/SKILL.md) |
| 4 | `m365-*` skills into `~/.claude/skills` and `~/.cursor/skills` | [`../teams/SKILL.md`](../teams/SKILL.md) |
| 5 | Microsoft 365 device-code sign-in (Outlook + Teams, one token) | [`../teams/SKILL.md`](../teams/SKILL.md) |
| 6 | Find your gateway key (your saved `[Saved] LLM API Gateway ...` draft first, then a notice addressed to you), set `ANTHROPIC_*` env vars, `~/.claude.json` | [`../claude-code/SKILL.md`](../claude-code/SKILL.md) |
| 7 | Verify `claude -p` in a fresh PowerShell | this file |

After it finishes, `claude` in a terminal opens straight into `claude-opus-5.5`.

## Run it

```powershell
git clone https://github.com/wuhuikx/LLM-Booster.git   # or gh repo clone once gh works
cd LLM-Booster\SKILL\setup\windows-agent-one-click
powershell -ExecutionPolicy Bypass -File .\setup-windows.ps1
```

Flags:

| Flag | Effect |
| --- | --- |
| `-ApiKey <key>` | Use this gateway key instead of searching the mailbox |
| `-Model <name>` | Default model, default `claude-opus-5.5` |
| `-SkipGh` / `-SkipM365` / `-SkipClaude` | Skip that part |

The script is idempotent: anything already installed or signed in is skipped,
so re-running after a failure is safe.

Two steps need you in a browser, and the script prints the code for each:

1. GitHub: `https://github.com/login/device`
2. Microsoft: `https://login.microsoft.com/device`

Codes live about 15 minutes. `auth.py --complete` polls for up to two minutes
and looks like a hang. It is not. The script retries five times.

**Finish by fully quitting Cursor and reopening it.** Terminals inherit the
environment Cursor started with, so "Reload Window" and new terminal tabs
still show `claude : The term 'claude' is not recognized`. Until then, in an
already-open terminal:

```powershell
$env:Path=[Environment]::GetEnvironmentVariable('Path','Machine')+';'+[Environment]::GetEnvironmentVariable('Path','User')
foreach($n in 'ANTHROPIC_BASE_URL','ANTHROPIC_API_KEY','ANTHROPIC_MODEL','ANTHROPIC_DEFAULT_OPUS_MODEL','ANTHROPIC_CUSTOM_HEADERS'){ Set-Item "env:$n" ([Environment]::GetEnvironmentVariable($n,'User')) }
```

## If an agent runs this for you

- Run `setup-windows.ps1` in the background and read the terminal file. Two
  steps wait for the human, and a foreground command will time out and
  abandon a sign-in that was about to succeed.
- Show the user the URL and the one-time code in chat, then wait.
- The gateway key and the M365 token are credentials. Never echo the key,
  never commit it, never put it in a skill, issue, or PR.
- Only use a key from a mail whose `To:` is the signed-in user. The mailbox
  also holds `LLM API Gateway - New API Key` notices addressed to colleagues.
  Those are not yours. The script filters on recipient for this reason.
- The M365 token can send mail and Teams messages as the user. This setup only
  reads. Do not run `send_mail.py`, `reply_mail.py`, or `send_chat.py`.
- `gh auth setup-git`, `setx`-style environment variables, and the `ANTHROPIC_*`
  headers are global, persistent changes. Say so before doing them and let the
  user confirm.
- Key lookup order: (1) a draft in Drafts whose subject contains
  `LLM API Gateway`, e.g. `[Saved] LLM API Gateway - New API Key - Experimental
  (llm_<alias>)`; (2) a received notice whose `To:` is the signed-in user. To
  make step 1 work on a new machine, keep that draft in your mailbox.
- A saved draft copies the plaintext key into Drafts, which syncs to every
  device. That is the user's choice; mention it once, and offer a redacted
  draft or a flag on the original mail as the safer alternative.

## What the script does, and why it is built this way

| Choice | Reason |
| --- | --- |
| Portable zips under `%LOCALAPPDATA%\Programs`, user PATH | No admin. `msiexec` often fails with **1625** ("forbidden by system policy"), and `winget` is usually absent |
| Latest version from the `/releases/latest` redirect | The GitHub API rate-limits shared corporate IPs (`API rate limit exceeded`) |
| gh and Node: SHA256 against the published checksum file | Official release assets |
| Git: SHA256 against the digest on the release assets page | Git for Windows publishes no `sha256sum.txt` |
| Python: Authenticode signature (Python Software Foundation) | python.org lists no hash for every embeddable build |
| `python3.exe` copy | The m365 skills call `python3` |
| `ANTHROPIC_API_KEY=dummy`, real key in `ANTHROPIC_CUSTOM_HEADERS` | The gateway authenticates with `Ocp-Apim-Subscription-Key`, not an Anthropic key |
| `ANTHROPIC_MODEL=claude-opus-5.5` | Replaces the bash `alias claude='claude --model ...'`, which does not exist in PowerShell |
| `~/.claude.json` merge with `hasCompletedOnboarding` | Skips the Anthropic OAuth login |
| One M365 token for Outlook, calendar and Teams | The `m365-*` skills share `~/.config/microsoft-graph/token.json`. Teams reads go through the Skype API, not Graph |

Gateway: `https://llm-api.amd.com/Anthropic`. Skills repo (internal Gitea, AMD
network only): `http://amir-devpc:3002/ashetaia/claude-m365-skills.git`.

## Verify by hand

```powershell
gh auth status
git ls-remote https://github.com/cli/cli.git HEAD
python  $HOME\.claude\skills\m365-teams\scripts\whoami.py
python  $HOME\.claude\skills\m365-email\scripts\list_mail.py
python  $HOME\.claude\skills\m365-teams\scripts\list_chats.py
claude -p "reply with OK only"
```

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `claude : The term 'claude' is not recognized` in a Cursor terminal | Cursor started before PATH changed; new tabs inherit the old environment | Fully quit and reopen Cursor, or run the refresh snippet above |
| `msiexec` exit **1625** | System policy blocks MSI | Use this script (portable zips) |
| `winget` not found | Not installed on managed images | Same |
| `API rate limit exceeded` from `api.github.com` | Shared corporate IP | The script avoids the API |
| PowerShell blocked with "malicious content" | Antivirus (AMSI) flags long chained one-liners | Run the script file, not a pasted one-liner |
| `git clone` of a big repo: `Filename too long`, `unable to checkout working tree` | Windows 260-char path limit | `git config core.longpaths true`, then `git reset` to rebuild the index. Do not commit before the index matches `HEAD`, or the missing files show as deleted |
| Gitea clone fails | Internal host | Connect to the AMD network or VPN |
| No key found in mailbox | No notice addressed to you | Pass `-ApiKey`, or request one from LLM Gateway Ops and re-run |
| `claude -p` returns 401/403 | Wrong or expired key | Replace the key: re-run with `-ApiKey <new key>` |
| Mail works, Teams chat reads fail | Skype token swap | Delete `token.json` and sign in again |
| Works today, fails in a month | Refresh token revoked | Re-run; the script signs in again |

## Security

- The key and the Graph token sit in your user profile. Do not commit, sync,
  or copy them to a shared machine.
- Treat the key as exposed if it ever appears in a chat log, issue, or draft
  that others can read. Ask LLM Gateway Ops for a new one and re-run with
  `-ApiKey`.
- To revoke Microsoft access: delete `~/.config/microsoft-graph/token.json`
  and remove the session from the Microsoft account security page.
