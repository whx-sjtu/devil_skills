---
name: book-meeting
description: >-
  Book a Microsoft Teams meeting on Hattie's AMD calendar for the MLSE
  Performance Optimization / perf-workload team. Default attendees are that
  Teams group minus Willa Zhu and Heng Yi. Use when asked to 定会, 约会议,
  schedule/book a meeting, create a calendar event, or send a Teams invite,
  including when no attendee list is given.
version: 1.0.0
scope: MLSE Performance Optimization Team calendar invites (Asia/Shanghai)
last_updated: 2026-10-10
---

# Book a team meeting

Scripts live under `~/.cursor/skills/m365-calendar/scripts/` and
`~/.cursor/skills/m365-teams/scripts/`. One token at
`~/.config/microsoft-graph/token.json`. Run with `python3` from those
`scripts/` directories. **Always pass `--tz Asia/Shanghai`.** The script
default is `America/Los_Angeles`.

## Default roster

If the user does **not** name attendees, invite this list (required). It is
**MLSE Performance Optimization Team** minus Zhu, Willa and Yi, Heng.
Do not add those two unless the user names them. Do not put the organizer
(`Hattie.Wu@amd.com`) on `--attendees`.

```
Mengqing.Cao@amd.com,Xingjian.Chen@amd.com,Zejun.Chen@amd.com,Qianyun.Chu@amd.com,Yi.Gan@amd.com,Jiong.Gong@amd.com,Yuechao.Guo@amd.com,Rui.Li@amd.com,Zhen.Wan@amd.com,Hexiang.Wang@amd.com,Yutao.Xu@amd.com,Zhiwei.Yan@amd.com,Junyan.Yang@amd.com,Guanbao.Yu@amd.com,Ling.Zhang2@amd.com,Perry.Zhang@amd.com,Xiaobing.Zhang@amd.com,Yajie.Zhang2@amd.com,Yuhua.Zhu2@amd.com
```

| Name | Email |
| --- | --- |
| Cao, Mengqing | Mengqing.Cao@amd.com |
| Chen, Xingjian | Xingjian.Chen@amd.com |
| Chen, Zejun | Zejun.Chen@amd.com |
| Chu, Qianyun | Qianyun.Chu@amd.com |
| Gan, Yi | Yi.Gan@amd.com |
| Gong, Jiong | Jiong.Gong@amd.com |
| Guo, Yuechao | Yuechao.Guo@amd.com |
| Li, Rui | Rui.Li@amd.com |
| Wan, Zhen | Zhen.Wan@amd.com |
| Wang, Hexiang | Hexiang.Wang@amd.com |
| Xu, Yutao | Yutao.Xu@amd.com |
| Yan, Zhiwei | Zhiwei.Yan@amd.com |
| Yang, Junyan | Junyan.Yang@amd.com |
| Yu, Guanbao | Guanbao.Yu@amd.com |
| Zhang, Ling | Ling.Zhang2@amd.com |
| Zhang, Perry | Perry.Zhang@amd.com |
| Zhang, Xiaobing | Xiaobing.Zhang@amd.com |
| Zhang, Yajie | Yajie.Zhang2@amd.com |
| Zhu, Yuhua | Yuhua.Zhu2@amd.com |

**Never default-invite:** `Willa.Zhu@amd.com`, `Heng.Yi@amd.com`.

If the user names people, use that list instead. If they say add/remove names
on top of the default roster, start from the table and patch it.

## Defaults when the user omits a field

| Field | Default |
| --- | --- |
| Attendees | roster above |
| Timezone | `Asia/Shanghai` |
| Duration | 30 minutes |
| Online meeting | always create a Teams link (`--teams`) |
| Date for “3点 / 下午3点” with no day | **today**, resolved with `datetime.now` |
| Optional vs required | all required |

## Workflow

1. Auth: `python3 ~/.cursor/skills/m365-teams/scripts/auth.py --status`
   If `Authenticated: NO`, run device-code sign-in and stop for the user.
2. Resolve the calendar date in code. Do not guess weekdays from memory:

   ```bash
   python3 -c "from datetime import date, timedelta; print(date.today().isoformat())"
   ```

   Map “下周二” etc. with `date.today()` and `timedelta`, not training-set calendars.
3. `--start` / `--end` are local wall times for `--tz`, format `YYYY-MM-DDTHH:MM:SS`.
4. Check the organizer’s day: `python3 list_events.py --date YYYY-MM-DD --json`
5. Check free/busy on the invite list (and organizer) for the slot:

   ```bash
   python3 free_busy.py --users "<emails>" \
     --start "YYYY-MM-DDTHH:MM" --end "YYYY-MM-DDTHH:MM" \
     --tz Asia/Shanghai --interval 30 --json
   ```

   `availabilityView`: `0` free, `1` tentative, `2` busy, `3` OOF, `4` working elsewhere.
   Book anyway if the user gave a hard time; mention who is busy.
6. Create:

   ```bash
   python3 create_event.py --subject "<title>" \
     --start "YYYY-MM-DDTHH:MM:SS" --end "YYYY-MM-DDTHH:MM:SS" \
     --tz Asia/Shanghai --teams \
     --attendees "<comma-separated emails>" --json
   ```

7. Reply with subject, local time, duration, Teams join URL, and who was invited.
   Note Willa / Heng Yi were left off when using the default roster.

## Roster source

Live member list (only needed when the user asks to refresh who is in the group):

```
Teams group: MLSE Performance Optimization Team
thread: 19:1d57e41b195a4c30a40621ecbce9d38c@thread.v2
GET {messagingService}/v1/threads/{id}/members
```

Resolve each `8:orgid:<aad>` with Graph `/users/{id}`. Then drop Willa and Heng Yi.

## Cancel

```bash
python3 delete_event.py --event-id "<id from create/list --json>"
```

Only after the user asks to cancel.
