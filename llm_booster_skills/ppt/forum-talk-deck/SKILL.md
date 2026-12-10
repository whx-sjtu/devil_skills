---
name: forum-talk-deck
description: >-
  Build a public technical talk deck (ROCm Forum, AAI day, a conference or
  meetup) as code in the "Keep the Agent Warm" V19 style: black AAI-day
  palette, one message per slide, a diagram or native chart on 60 % of every
  page, click-stepped builds instead of GIFs, one principle page per
  optimization with the details on backup pages, Chinese speaker notes with
  public sources. Each slide is a python-pptx builder; merge.py assembles,
  lints and renders the deck. Use when the user asks for a forum talk, 大会演讲
  PPT, 技术分享 deck, keynote slides, or wants to turn a blog or a benchmark
  result into a talk. The template is in template/; reference pages are in
  examples/.
---

# Forum talk deck

A 20-minute public talk for engineers who know LLM serving but not your work: a workload they recognise, why it is hard, what you built, a measured result, one summary page. About 20 main pages, then an appendix of backup pages for Q&A.

The deck is code. Every slide is one `slides/<id>/build.py` with `build(prs)`; `merge.py` loads them in `ORDER`, renumbers, relabels backup pages, lints, renders a PDF and a contact sheet. Because each page is its own file, several agents can build pages in parallel, and a page can be moved, dropped or sent to the backup without touching the others.

Reference pages are style only. Open the matching image in [examples.md](examples.md) and the matching builder in `template/slides/`. Do not copy numbers or claims off the reference pages.

## Workflow

1. **Brief.** Copy `template/` to a working dir, fill [`BRIEF.md`](template/BRIEF.md): audience, length, the one-sentence message, the hardware and software, the public sources you may cite, the numbers you have. Every agent and every page builder reads it first.
2. **Plan.** Fill [`PLAN.md`](template/PLAN.md): one row per page with id, title (the takeaway), layout, visual, number + source. Read the titles in order. If they do not tell the story, rewrite them before drawing anything. Then set `ORDER` in `merge.py`.
3. **Samples first.** Build 3–5 pages that set the visual language (cover, one diagram page, one principle page, one chart, the summary), render them, get the owner's verdict. Only then fan out.
4. **Pages in parallel.** One agent per chapter or per few pages, each owning only its own `slides/<id>/` (never `kit/`). Each agent loops: build → `render.sh` → read the PNG → fix overlap, overflow, wrapping, empty areas. Expect 2–4 rounds per page.
5. **Merge and lint.** `python3 merge.py` (or `--wip` for the pages rendered so far). Fix every lint line: titles over 60 characters, text under 11 pt, shapes off the slide, notes without `Sources:`, private strings.
6. **Grill.** For each open decision ask the owner with options, the recommended one first, with an ASCII preview of the layout when it is about layout. Apply the answers, write the ruling and its date in the builder's docstring and next to the page in `ORDER`.
7. **Publish a new version.** `python3 tools/publish.py <deck>-wip.pptx v<N>` uploads `-v<N>.pptx` and `.pdf`. Every change gets a new version number, never an overwrite: OneDrive answers 423 Locked when the owner has the file open, and old links keep showing what they showed.

Repeat 5–7 per review round. Back up a builder (`cp -r slides/<id> /tmp/<id>.bak-<date>`) before a large rewrite.

## Page

1. **Eyebrow.** `<chapter no> · <CHAPTER> / <TOPIC>`, caps, cyan, 11.5 pt: `2 · AGENTIC CHALLENGES / PREFIX CACHE`. Backup pages are relabelled `BACKUP B8 · MEMORY: DCP` by `merge.py`.
2. **Title.** The takeaway in one line, 28 pt, at most 60 characters. `DCP: each GPU keeps 1/8 of the KV, not a copy`, not `DCP overview`.
3. **Subtitle** (optional). One line, 16 pt, muted. Names what is drawn.
4. **Visual.** A diagram, a native chart, or a screenshot fills at least 60 % of the content area (y 2.0–6.9 in). Body text outside the visual: at most about 35 words.
5. **Source line.** 11 pt, dim, at y 6.96. At most one caveat, and the source of the number on the page. Everything else goes to the notes.
6. **Footer.** `ROCm Forum  |  <talk title>` and the page number, set by `add_slide`; `merge.py` renumbers.
7. **Notes.** Chinese, 3–6 sentences: how to walk the page, the caveats removed from the body, how a derived number was computed. End with `Sources:` and public URLs only.

## Style

Black 16:9 (13.333 × 7.5 in), Arial, left margin 0.62 in, content width 12.03 in. All tokens are in [`kit/style.py`](template/kit/style.py).

| Role | Size (pt) | Color |
| --- | --- | --- |
| Cover title | 48 | FFFFFF on the AMD cover image |
| Eyebrow | 11.5 bold caps | CYAN 00C8FF |
| Title | 28 bold | TEXT FFFFFF |
| Subtitle | 16 | MUTED C3CDD8 |
| Key number (principle page) | 36 bold | the family colour |
| Hero number (summary, result) | 30–54 bold | TEXT or the family colour |
| Body | 18 (never less) | TEXT / MUTED |
| Small body, card text | 14 | MUTED |
| Label | 12 (never less) | DIM 8796A8 |
| Source line | 11 | DIM |
| Footer, page number | 10 | DIM |

Colors carry meaning, the same on every page:

- **CYAN 00C8FF**: model compute, GPU work. Also the eyebrow.
- **AMBER FFB020**: waiting, cost, new tokens to prefill.
- **GREEN 00E676**: reuse, cache hit, saved work.
- **RED ED1C24** (RED_SOFT FF5A5F for text): AMD, the one hero element on the page. One per page.
- **VIOLET D070D0**: host memory, the CPU tier. Secondary series only.
- **DIM / gray**: context, other systems, what the page does not cover.

Background 05070D, cards PANEL 0A1220, raised cards PANEL_2 111C2E, hairlines 2A3B52. Family boxes use a `SOFT_*` tone: a dark tinted fill, a saturated border, saturated text (the AAI-day look; grey tints read as hazy on a projector).

The optimization families get one colour each (`SECTIONS`, at most three or four: Memory green, Scheduling amber, Compute cyan in V19). The agenda introduces them, the roadmap and the `tracker()` pills on every optimization page repeat them, the summary closes on them.

Rules the owner gave in review:

- **No solid red fills.** A red-filled box looks like an error. Mark the AMD part with a lit box and a thin red stripe (`lit_box` + `accent_stripe`).
- **Swirl backdrop only** on the cover, the summary and the appendix divider (`backdrop()`). Content pages stay plain black.
- **Filled rounded blocks**, never thin outline-only boxes.
- **Lucide icons** (`icon()`), at most 6 per page, to anchor a concept, not to decorate.
- **Charts are native** python-pptx charts, dark-styled, direct labels instead of a legend. No matplotlib PNGs. Draw with shapes when a chart type cannot express it.
- **Centre the text in diagram boxes.** Family chips sit on a box's top edge like badges (`family_chips`).

## Layouts

### 封面

The AMD template form: the cover background image, the title at 48 pt (about 24 characters on one line), a subtitle that names the workload, the method and the hardware, the speaker, the AMD logo. No eyebrow, no footer, no page number. See `examples/01-cover.jpg`, `template/slides/p01_cover`.

### 议程

Four numbered rows, one icon and one line each. The optimization row names the families in their colours. See `examples/02-agenda.jpg`, `p02_agenda`.

### 点击分步

A story told in steps (a request, a tool call, the context growing), one group per step, revealed one click at a time with `click_fade()`. The PDF shows every step. Use this instead of a looping GIF: the speaker sets the pace and can stop on a step. See `examples/03-click-steps.jpg`, `p03_steps`.

### 挑战页

A diagram of the problem with the cost in amber and the one number that shows it. Before the challenges, show the examples they come from, and put a bridge sentence in the notes (`例子里看到的…就是挑战一`). See `examples/04-challenge.jpg`.

### 截图 + 读图卡

A public page as people see it (a leaderboard), captured with `capture.py`, cropped and bordered on the left; three cards on the right: what it is, how to read it, why it matters. Use a screenshot only when the artifact itself is the point. See `examples/05-screenshot-callout.jpg`, `p04_screenshot`.

The follow-up page points at one thing on the same chart, with a callout drawn in the site's own annotation style. See `examples/06-one-point.jpg`.

### 分层架构

The serving stack in rows: engine, libraries, platform, hardware; open source left and AMD right of a dashed divider. Only the boxes the talk covers are lit (name, one role line, family chips on the top edge); the rest are dimmed, name only. The GPU row is the one red-striped box. Opens the optimization chapter. See `examples/07-architecture.jpg`, `p05_arch`.

### 路线图

All techniques on one page, grouped by family colour, in the order the talk covers them. See `examples/08-roadmap.jpg`.

### 原理页

One optimization per page. Left: a schematic in `diagram_panel()`, usually before and after in the family colour. Right: `points()` with three numbered points (what it is, how it works, what it costs) and one key number with its source. `tracker()` top right. The token-level version goes to a backup page. See `examples/09-principle.jpg`, `examples/10-principle-lanes.jpg`, `p06_principle`.

### 结果曲线

A native XY chart: your curve red, the baseline dim, the concurrency on the points, a `better` arrow, no legend. Right column: one card per regime of the curve, each naming the bottleneck and the techniques that matter there. See `examples/11-performance.jpg`, `p07_chart`.

### 总结

Three columns read top to bottom: challenge → the family that answers it (icon, principle, one number already shown) → the measured result across the page. Then `Thank you · Q&A` and the credits. Links as plain text in the source line, clickable in Slide Show. No QR code. Swirl backdrop. Every number on it must appear earlier in the deck. See `examples/12-summary.jpg`, `p08_summary`.

### 附录目录 + 备份页

A quiet two-column index after the summary: B pages (the detailed version of each principle page, in the family colour) and A pages (how it works, how to deploy). Backup pages are built like content pages; list them in `BACKUP` in `merge.py` and the eyebrow becomes `BACKUP Bn · …`, so a page can move between the talk and the backup without edits. See `examples/13-appendix-index.jpg`, `examples/14-backup.jpg`, `a00_appendix`, `b01_detail`.

## Kit

`template/kit/style.py`, imported by every builder:

| Function | Use |
| --- | --- |
| `new_deck()`, `add_slide(prs, eyebrow, title, subtitle, page)` | blank black page with the named `eyebrow` / `title` / `subtitle` / `footer` / `page_no` shapes that `merge.py` lints and relabels |
| `text`, `box`, `pill`, `line`, `arrow`, `elbow` | the primitives; `text` takes a string, a list of lines, or runs `[{"t", "size", "color", "bold"}]` |
| `lit_box`, `dim_box`, `accent_stripe`, `family_chips` | architecture boxes: covered / context / the AMD mark / family badges |
| `tracker`, `diagram_panel`, `points(stat=)`, `hi` | the principle layout; `hi` colours measured numbers in a line |
| `backdrop`, `source_line`, `notes` | swirl image, the 11 pt source line, speaker notes |
| `click_fade(slide, shapes)`, `group` | one click per group in Slide Show |
| `icon(name)` | a Lucide icon, downloaded once and cached as PNG (needs `cairosvg`) |
| `style_chart_text`, `style_axis`, `mix` | dark native charts, tinted fills |

Edit `FOOTER_TEXT` and `SECTIONS` / `SECTION_TONE` per talk. Put extra helpers in the slide's own builder, not in the kit, while pages are being built in parallel.

Text-box gotcha: in a rounded rectangle PowerPoint insets the text by about 0.29 × the corner radius on each side. Short chips and pills need `pad=0` or a smaller radius, or the label wraps.

## Screenshots

`p04_screenshot/capture.py` drives headless Chromium (Playwright) on a public page:

1. Wait for the page to settle and close the first-visit popups (found by a text inside them).
2. Hide decorations that must not reach a slide (animated canvases, cookie bars) with CSS.
3. Click the series and tabs the slide needs, closing any popup each click opens.
4. For a callout, clone one of the site's own SVG annotation groups and change only the text and the target, so it looks native.
5. Record the CSS boxes of the labels to crop by, take a full-page screenshot at device scale 2.

`build.py` crops by CSS box × device scale, so a re-capture after the site moves keeps the same framing. Check the crop: the largest SVG on a page may include a header or a sidebar; tune `PAD`. Put the URL and the capture date in the source line.

Playwright's headless shell may need extra shared libraries and a fonts.conf on a machine without a desktop: set `LD_LIBRARY_PATH` and `FONTCONFIG_FILE` to a no-root extract.

## Render

`kit/render.sh deck.pptx [dpi]` writes `deck.pdf` and `deck_pN.png` (parallel-safe). It uses LibreOffice when it finds one, otherwise `render_graph.py`: upload to OneDrive, fetch `?format=pdf` through Graph, delete the upload. The Office converter is the closest to PowerPoint. Both need python-pptx, pymupdf and Pillow (`export PATH=/usr/bin:$PATH` when the default python lacks them) and, for the Graph route, the `m365-onedrive` skill and a token.

The PDF draws every click step at once; click animations only play in Slide Show. Check them in PowerPoint before the talk.

## Public only

The talk is public. Nothing private on a page or in the notes: no private repo names or links, no chat or drive links, no internal branch names, no home paths, no unreleased commit ids, no internal prompts or scripts. Cite only public pages (upstream repos, public benchmark pages, public datasets, published blogs). `PRIVATE` in `merge.py` greps every page and note; extend it with the talk's own internal names.

Do not invent numbers. Every number comes from a public measurement or from the brief's data; a derived number shows its computation in the notes. Make no competitive claim beyond what the data literally shows. Say when a technique is existing work you integrated, not your invention.

## Naming

Decide the vocabulary once, early, and grill it like a layout. V19's ruling (2026-10-27):

- the generic adjective stays lowercase and generic everywhere it describes the workload: `agentic` in the agenda, the chapter eyebrows, `Agentic challenge 1`, the summary;
- a benchmark's proper name only where you mean that benchmark: `AgentX` on its dashboard and result pages and in its sources;
- UI labels are quoted exactly as the site shows them (`Agentic` in the InferenceX dropdown);
- a recipe or a doc is called by its heading, not its file name; the file name appears only in the URL;
- the talk title is short and memorable (`Keep the Agent Warm`), the subtitle carries the keywords; change the footer with it.

## Story

- Examples before challenges: the audience sees the bug-fix and code-review sessions first, then the two challenges named from what they just saw.
- One page per optimization in the talk; every token-level detail goes to a B page.
- Merge pages that make the same point; when the owner says two pages duplicate each other, drop one into the appendix rather than delete it.
- Keep the dropped pages in `ORDER` as comments with the date and the reason. The comment history is the record of the owner's rulings.

## Check

- The titles alone tell the story; each is at most 60 characters.
- `merge.py` prints no lint lines.
- Each page has one message, a visual on most of it, at most one red hero element, nothing under 11 pt.
- The family colours are the same on the agenda, the roadmap, the trackers and the summary.
- Every number on the summary appears earlier in the deck.
- Every page's notes are in Chinese and end with public `Sources:`.
- No private string on any page or in any note.
- The contact sheet reads as one deck: same margins, same title line, no page busier than its neighbours.
- A new version number for every upload.
