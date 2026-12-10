---
name: technical-deck
description: >-
  Write a technical slide deck in the ROCm Forum style: the page title is the
  claim, one subtitle carries the argument, the body is a few cards or one
  annotated chart, and the footer is the sentence to remember. Use when the
  user asks for a technical PPT, slides, a talk deck, 技术汇报, 组会, or a
  deck about inference, kernels, ROCm, or ecosystem. Reference pages are in
  examples/.
---

# Technical deck

Write the titles before any layout. Each title is the sentence that page exists to say. Read the titles in order. If they do not tell the story, rewrite them before drawing.

Reference pages are style only. Open the matching image in [examples.md](examples.md) and copy the structure. Do not copy numbers, names, or claims off those slides into a new deck.

## Page

1. **Title.** One line. A question or a claim, so a reader who sees only the title knows what the page is for. Shape: `为什么需要业务生态`, `当前差距：无锡运营中的真实挑战`, `GEAK Delivered Optimization`.
2. **Subtitle.** One line, in the accent color. The argument, not a second title.
3. **Body.** One layout from the list below.
4. **Footer.** One sentence to leave with, or a causal chain joined by arrows. It is not a restatement of the title and not a row of logos.

Black background. White title. One accent (gold on the ecosystem pages, one color per result card on the GEAK pages). A second color only when it marks a different card or a different series.

A bullet is a name plus one clause. A number sits on the same card as what it is compared with. Missing data is `待补`. Do not invent a metric, a speedup, a customer, or a citation.

## Layouts

Pick one. Do not mix two layouts on one page.

### 对比卡

Two to four equal cards. Each card has a short label, then one of: a large number plus a one-line gloss, a name plus one clause, or three bullets. A thin accent rule on the card. Footer is the chain `A → B → C`.

Use for why it matters, a gap, or a set of workstreams. See `examples/sean-zheng/`.

### 左论证右结论

Left: three blocks, two bullets each. Labels such as Problem / What it does / Outcome. Right: three cards, each one label and one sentence.

Use to introduce a system. See `examples/geak/01-what-geak-does.jpg`.

### 三数字

Three cards. The number is the largest text. Under it, one sentence of scope (what, versus what). A second line names the method or the qualifier. Footer says where the result landed.

Use for a result page. See `examples/geak/03-delivered-optimization.jpg`.

### 支柱加流水线

One row of named pillars, each a title and one sentence. Under that, the pipeline as named stages. A role may sit under a stage. No paragraph under the diagram.

Use for architecture. See `examples/geak/02-architecture.jpg`.

### 带注释的曲线

The subtitle states the whole result: start, end, speedup, and the baseline. Annotations on the curve state the mechanism (fewer reads, more parallelism), not only the point value. Axes have units. One curve per page.

Use for one case study. See `examples/geak/04-kernel-case-study.jpg`.

## Check

- The titles alone tell the story.
- The page has one claim.
- Each card has one job.
- Every number has its comparator on the same card.
- A chart annotation says why the point moved.
- The footer is the conclusion.
