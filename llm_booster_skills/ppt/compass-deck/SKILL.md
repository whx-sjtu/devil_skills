---
name: compass-deck
description: >-
  Write a project status deck for leadership in the ATOMCompass style: dark
  cover, a dark WHY page with two hero numbers, light body pages on cards,
  teal for ours, red for the one thing to look at, amber for caution, every
  page sourced in the speaker notes. Use when the user asks for an exec
  update, 项目汇报, status and plan, roadmap, progress vs plan, risks, or a
  resource ask. compass_style.py builds the pages with python-pptx. Reference
  pages are in examples/.
---

# Compass deck

A status-and-plan deck for readers who will not open the links. Each page answers one question in order: why, what only we do, how far we got, what is next, are we on plan, what could slip, what we need.

Write the kicker and the title of every page before any layout. Read the titles in order. If they do not tell the story, rewrite them.

Reference pages are style only. Open the matching image in [examples.md](examples.md) and copy the structure. Do not copy numbers, names, dates, or claims off those slides into a new deck.

## Page

1. **Kicker.** Two to four words, spaced caps: `WHY`, `PROGRESS VS PLAN`, `THE ASK`. Red on a light page, teal on a dark page.
2. **Title.** The claim, one line, sentence case. `Stage 1 done three weeks early; v1 on track for mid-November`. Not a topic.
3. **Body.** One layout from the list below, between y 1.5 and 6.3 in.
4. **Source line** (optional). Italic, gray, at y 6.35. Says which numbers are measured and which are estimates.
5. **Footer.** `Project · subtitle · Mon YYYY` on the left, the page number on the right. An `As of <date>` stamp at the top right on a page about dates.

Every page carries its sources in the speaker notes: PR numbers, comment ids, dates, how a number was computed. The cover notes give the outline. A number with no source in the notes does not go on the page; write `待补`.

## Style

16:9 (13.333 × 7.5 in). Left margin 0.6 in, content width 12.1 in. All text boxes have zero inset.

| Role | Font | Size | Color |
| --- | --- | --- | --- |
| Cover title | Arial bold | 60 | FFFFFF |
| Kicker | Arial bold, caps, spacing 2 pt | 12 | C8102E light / 0E7C7B dark |
| Title | Arial bold | 28 | 2B2F36 light / FFFFFF dark |
| Hero number | Arial bold | 60–72 | red (problem) / teal (fix) |
| Ask number | Arial bold | 40 | teal, red for the hard one |
| Stat number | Arial bold | 22–24 | teal |
| Card title | Arial bold | 13–14 | 2B2F36 |
| Body | Calibri | 10.5–11 | 4A505B |
| Label, source, footer | Calibri | 9–10 | 6B7280 |

Colors carry meaning. Do not use them for decoration.

- **Teal 0E7C7B**: ours, measured, done, on track.
- **Red C8102E**: the one number, date, or card to look at (the current phase, today, the hardest ask), and `No`. One or two red marks per page.
- **Amber B26B00**: caution. A known gap, a projection, a lesser risk.
- **Grays**: ink 2B2F36, body 4A505B, muted 6B7280, faint 8B93A1, arrow A0A7B2, rule E1E4E8.

Light pages are white with cards: F4F5F7 neutral, F0F7F6 teal tint, FDF3F4 red tint, FBF4EA with an amber edge, rounded about 0.06 in, a soft shadow (blur 12 pt, down 2 pt, 10 % black). Dark pages are 16181D with cards 22252C edged 2E323B; the highlighted dark card is 1E2A2A edged teal.

Page rhythm: cover, WHY, and THE ASK are dark. Everything else is light. Backup pages go after the ask, kicker `BACKUP · <topic>`.

## Layouts

Pick one per page.

### 封面

Dark. Project name at 60 pt, a teal subtitle, one gray tagline, then a status pill: `PoC done · design approved · v1 by <date>`, first item teal. A dial graphic on the right. Date under the pill.

See `examples/01-cover.jpg`.

### 双数字 + 依据

Dark. Left: a red hero number for the problem today, a teal one for what it becomes, each with one line under it. Right: four stat rows on dark cards, number left, why on the right. The one measured row is the teal-edged card. Source line says which rows are estimates.

Use for WHY. See `examples/02-why-big-numbers.jpg`.

### 对照表

A table: dark header, our column's header teal. Cells are `Yes` in teal or `No` in red plus a short qualifier. The rows only we have go first, tinted teal and bold. Under the table, two shadow cards on the closest alternatives: `<name> · merged <date>` and one sentence on what it validates for us.

Use for what only we do. See `examples/03-comparison-table.jpg`.

### 阶段卡 + KPI

Four numbered phase cards with ▸ between them. Done phases get a teal badge and teal date. The current phase is red-tinted with a red badge. Under them, a `PROVEN IN THE POC` section label and four teal-tint KPI tiles (number, metric, scope). At the bottom, an amber `KNOWN GAP` callout and a teal-edged `CRITICAL PATH` callout.

Use for progress. See `examples/04-progress-cards.jpg`.

### 里程碑

Three numbered milestones on a horizontal line, the last one red. A bullet card under each: what is in it, how it is checked. Below, a dark callout for the gate and an amber callout for any projection, with an italic note on what the projection assumes.

Use for the roadmap. See `examples/05-roadmap.jpg`.

### 甘特：进度对计划

One card per stage, the current stage red-tinted, with the stage name and scope on the left. A date axis across the top and a solid red `Today · <date>` line. Teal bars for work done, a gray dashed line from the bar to a gray diamond at the plan date (`Plan: <date>`), and a teal dotted arrow labelled `N weeks early` where actual beat plan. On the right, a status pill (`DONE` filled teal, `ON TRACK` teal outline) and one sentence. A dark teal-edged `RESOURCES` bar at the bottom.

Use for progress vs plan. See `examples/06-progress-vs-plan.jpg`.

### 风险网格

Six cards, 2 × 3. Each card: a red or amber dot, the risk in one line, one sentence on why with the fact behind it, then a teal bold `Mitigation` and what we do.

Use for risks. See `examples/07-risks.jpg`.

### 三个请求

Dark. Three cards, each a big number, what and until when, two or three bullets, an italic line on what happens without it. The hardest ask is red. A teal-edged bar at the bottom: the condition the dates assume, and what is not an ask.

Use for the ask. See `examples/08-the-ask.jpg`.

### 分层架构

Light. Layered rows of boxes with a legend: gray for existing code, teal for ours, dashed for outside the process, red outline for calibration. A dark pillar on one side for what spans the layers, a column on the other side for what sits around it.

Use as a backup page. See `examples/09-architecture.jpg`.

## Build

[`compass_style.py`](compass_style.py) has the tokens and the pieces: `Deck.cover`, `Deck.page` (kicker, title, footer, notes), `card`, `stat`, `section`, `callout`, `badge`, `pill`, `table` with `yes()` / `no()` cells, `source`, `line`, `box`.

```bash
python3 SKILL/ppt/compass-deck/compass_style.py demo.pptx
```

The demo builds the cover, WHY, the table, progress, risks, and the ask with placeholder text. Start from the function that matches the page and replace the text. Draw the roadmap, Gantt, and architecture from `box`, `line`, and `pill` with the geometry in the reference images.

Render before handing over. Without LibreOffice, upload to OneDrive and fetch `/drives/{d}/items/{i}/content?format=pdf` through Graph, then delete the upload.

Do not draw an `AMD General` label. That is the Office sensitivity label and Office adds it.

## Check

- The titles alone tell the story.
- Each page has one claim and at most two red marks.
- Teal means ours or done, red means look here, amber means caution, everywhere.
- Every number has a source in the notes or is `待补`.
- Plan dates and actual dates are both on the progress page.
- Each risk has a mitigation.
- Each ask is counted and has an end date.
- Nothing overflows the 12.1 in content width or the footer line.
