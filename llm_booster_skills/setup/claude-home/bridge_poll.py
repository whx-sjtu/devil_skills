#!/usr/bin/env python3
"""Poll the Teams self-chat (48:notes) for new 'claude-home ...' trigger messages.

Part of the `claude-home` skill. Emits one stdout line per NEW user message
whose text starts with the trigger word `claude-home` (case-insensitive) and is
not one of the bot's own replies. Advances a persistent last-seen pointer past
ALL messages each poll so nothing is re-emitted.

Stdout line format:  <id>\t<HH:MM>\t<text>
"""
import sys, os, re, html, time, datetime

# locate the m365-teams scripts (claude skills symlink -> cursor skills)
for cand in (
    os.path.expanduser('~/.claude/skills/m365-teams/scripts'),
    os.path.expanduser('~/.cursor/skills/m365-teams/scripts'),
):
    if os.path.isdir(cand):
        sys.path.insert(0, cand)
        break
from skype_client import SkypeClient

STATE = os.path.expanduser('~/.config/microsoft-graph/claude_teams_bridge_lastid')
BOT_PREFIX = '\U0001F916claude-home'          # 🤖claude-home
TRIGGER = re.compile(r'^\s*@?claude-home\b[:,\s]*', re.I)
CHAT = '48:notes'
POLL_SECONDS = 30


def clean(t):
    if not t:
        return ''
    t = re.sub(r'<blockquote.*?</blockquote>', ' [引用] ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t)
    t = html.unescape(t)
    return re.sub(r'\s+', ' ', t).strip()


def read_last():
    try:
        return int(open(STATE).read().strip())
    except Exception:
        return 0


def write_last(v):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        open(STATE, 'w').write(str(v))
    except Exception:
        pass


def main():
    c = SkypeClient()
    while True:
        try:
            msgs, _ = c.list_messages(CHAT, page_size=20)
        except Exception as e:
            print(f'[poll-error] {e}', flush=True)
            time.sleep(POLL_SECONDS)
            continue
        last = read_last()
        new_max = last
        hits = []
        for m in msgs:
            try:
                mid = int(m.get('id'))
            except Exception:
                continue
            if mid <= last:
                continue
            new_max = max(new_max, mid)
            if m.get('messagetype') not in ('RichText/Html', 'Text'):
                continue
            txt = clean(m.get('content'))
            if not txt or txt.startswith(BOT_PREFIX):
                continue
            if not TRIGGER.match(txt):
                continue                      # a normal self-note, ignore
            body = TRIGGER.sub('', txt, count=1).strip() or txt
            hits.append((mid, body))
        if new_max > last:
            write_last(new_max)
        for mid, body in sorted(hits):
            hhmm = datetime.datetime.now().strftime('%H:%M')
            print(f'{mid}\t{hhmm}\t{body}', flush=True)
        time.sleep(POLL_SECONDS)


if __name__ == '__main__':
    main()
