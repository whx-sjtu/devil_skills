# Reference pages

Pages of Hattie Wu's ROCm Forum deck "Keep the Agent Warm", wip-v34, 2026-10-27. Provenance is in [SOURCE.md](SOURCE.md).

Copy the layout. Do not reuse the numbers or the claims. The builder column is the generic version in `template/slides/` to start from.

Black page, cyan eyebrow, 28 pt takeaway title, a visual on most of the page, an 11 pt source line, the footer. Swirl backdrop only on the cover, the summary and the appendix divider.

| Page | Eyebrow / title on the slide | Layout | Builder |
| --- | --- | --- | --- |
| [01-cover.jpg](examples/01-cover.jpg) | Keep the Agent Warm / Serving AgentX workloads with ATOM on AMD Instinct GPUs | 封面：AMD 模板背景，48 pt 标题，副标题写负载、方法、硬件，演讲人和 logo | p01_cover |
| [02-agenda.jpg](examples/02-agenda.jpg) | AGENDA / From agentic workload to performance in four steps | 议程：四行编号，每行一个图标一句话；优化那行用各家族颜色点名 | p02_agenda |
| [03-click-steps.jpg](examples/03-click-steps.jpg) | 1 · AGENTIC EXAMPLES / BUG FIX — Fixing a bug: every call re-sends a longer history | 点击分步：一次调用、一次工具、一根上下文条为一组，每次点击淡入下一组；PDF 显示全部 | p03_steps |
| [04-challenge.jpg](examples/04-challenge.jpg) | 2 · AGENTIC CHALLENGES / PREFIX CACHE — Agentic challenge 1: Every call re-sends a growing history | 挑战页：一个请求从到达到最后一个 token 的时间线，琥珀色标出代价，一个数字说明问题 | – |
| [05-screenshot-callout.jpg](examples/05-screenshot-callout.jpg) | 2 · AGENTIC CHALLENGES / INFERENCEX — InferenceX: the public leaderboard for inference systems | 截图 + 读图卡：左边公开看板截图（关弹窗、勾选系列、按 CSS 框裁剪），右边三张卡讲是什么、怎么读、为什么重要 | p04_screenshot |
| [06-one-point.jpg](examples/06-one-point.jpg) | 2 · AGENTIC CHALLENGES / ONE POINT — One point on the chart, and what moves it | 截图标注：同一张图圈出一个点，标注克隆网站自己的 SVG 样式；右边讲往上、往右分别靠什么 | p04_screenshot |
| [07-architecture.jpg](examples/07-architecture.jpg) | 3 · ATOM OPTIMIZATIONS / ARCHITECTURE — Where the optimizations live | 分层架构：引擎、库、平台、硬件四行，开源在左、AMD 在右；讲到的框点亮并在上沿贴家族 chip，其余变暗只写名字；GPU 行是唯一的红条 | p05_arch |
| [08-roadmap.jpg](examples/08-roadmap.jpg) | 3 · ATOM OPTIMIZATIONS / ROADMAP — Five ATOM techniques across memory, scheduling, and compute | 路线图：全部技术按家族颜色分组，按讲的顺序排；右上 tracker 从这里开始 | – |
| [09-principle.jpg](examples/09-principle.jpg) | 3 · ATOM OPTIMIZATIONS / MEMORY: DCP — DCP: each GPU keeps 1/8 of the KV, not a copy | 原理页：左边示意图（前后对比，家族色），右边三点（是什么、怎么做、代价）加一个关键数字 | p06_principle |
| [10-principle-lanes.jpg](examples/10-principle-lanes.jpg) | 3 · ATOM OPTIMIZATIONS / SCHEDULING: PREFILLDELAYER — PrefillDelayer: fewer stalls for every decode stream | 原理页变体：左边是多条 decode 流的时间泳道，前后对比停顿；右边同样三点一数 | p06_principle |
| [11-performance.jpg](examples/11-performance.jpg) | 4 · PERFORMANCE / INFERENCEX — Up to 17.5k tok/s/chip: Kimi-K3 AgentX on MI355X + ATOM | 结果曲线：原生 XY 图，自家红线、对照灰线、点旁标并发、better 箭头、无图例；右边每个并发区间一张卡讲瓶颈和起作用的技术 | p07_chart |
| [12-summary.jpg](examples/12-summary.jpg) | SUMMARY / Q&A — From agentic workload to 17.5k tok/s/chip | 总结：三列从上往下读，挑战 → 家族方法（图标、原理、一个前面出现过的数字）→ 横跨的实测结果；致谢一行，链接写在来源行，无二维码，旋涡背景 | p08_summary |
| [13-appendix-index.jpg](examples/13-appendix-index.jpg) | APPENDIX / CONTENTS — The main talk ends here; these pages back up Q&A | 附录目录：左栏 B 页（各优化详细版，家族色标签），右栏 A 页分组（原理、部署）；旋涡背景 | a00_appendix |
| [14-backup.jpg](examples/14-backup.jpg) | BACKUP B8 · MEMORY: DCP — DCP: each GPU keeps 1/8 of the MLA KV, not a full copy | 备份页：原理页的逐 token 详细版，眉标由 merge.py 改成 BACKUP Bn | b01_detail |
