# 多轮改稿：流程与收敛（ATOMesh P/D 个案）

来源：GLM-5.2 ATOMesh P/D 博客（`sharing/blogs/glm52-atomesh-pd`）。2026-11-04 写出 v1，11-05 经 #405 合入 v7，之后到 11-16 又有约 100 次本地修改，主要在 Intro、Solutions、Results 三处收敛。本文件记录这一轮的工作循环和用户逐条给出的裁决，供同类系统博客（serving / P/D / 缓存 / 调度）参照。模型、配置、图号和数字只属于本例。

## 一、工作循环

### 立项时先锁定

- 动笔前逐项确认：本篇范围（与姊妹篇怎么分工）、数据来源（官方 run + 各 PR 自己的 A/B）、栈和组件怎么命名、目标平台、作者。写进[写作任务单](../templates/blog-brief.md)，后续改稿不再重开这些问题。
- 同一系统写两篇时划清职责。本例 Mooncake 篇讲两条 KV 路径的细节，本篇只用一节讲原理，按文章标题引用对方（"ATOM Meets Mooncake"），不写成“某某网站的 blog”。

### 每轮修改

1. **一个 worktree，一条裁决一个本地提交。** 提交信息写清规则本身，例如 `no PR links in Solutions; #2001 sources the DCP Results`。用户说推送前不推。
2. **图从生成器改。** 改生成脚本和 CSV 后重新导出。删图时把生成器、CSV 和导出文件一起删掉，剩余图连续编号，正文图号同步。
3. **HTML 从 HEAD 构建。** 用单语（EN）构建器，图以 base64 内嵌。构建器做不到、只能手工补的内容（本例的作者 byline、删掉构建器自带的 Date/Author/Tags 行）要列出来，每次重建后重做。
4. **覆盖同一个在线文件。** 早期每版另存新文件名，已发出的链接停在旧稿上。后来固定一个文件（`…-main.html`），每次原地覆盖，链接不变。上传前把新构建与线上文件做 diff。两个会话同时改同一个 worktree 时，必须从最新 HEAD 重建，避免盖掉另一边的修改。
5. **交付到用户自己。** 文件卡片只发到用户的自聊窗口。发给技术审阅人的消息由用户本人发，或先给草稿。
6. **跟踪 issue 只放当前版本。** “当前版本”写 commit、链接和一行改动说明。旧版本折进顶层 `<details>`（不要缩进在列表项里，GitHub 会渲染坏），改完用 `gh api markdown` 看一遍。
7. **问“发的是哪版”时拿证据回答。** 用线上文件的修改时间和字节比对（`cmp`）证明它对应哪个 commit 的构建，不凭记忆。

### 收尾与投稿

- 正文接近定稿时，参照上一篇的 issue 开 rocm-blogs Blog Creation issue（本例参照 #516 开了 #669），细则见[ROCm 投稿流程](rocm-blog-submission.md)。
  - 目录名在 `develop` 上确认未被占用，且不超过 3 个词。
  - 下拉值只用模板原文。本例 Tags 里没有 “Agents”，只能删掉。
  - Description 重写，不沿用过时的 front-matter 描述。
  - 作者与稿件逐一核对。
  - 法律复选框留给用户自己勾。
- 后续流程（K3 “Keep the Agent Warm” 实际走过）：
  1. 骨架 PR 出来后，等用户同意再移植正文。
  2. 编辑审阅（inline 评论，外加新的免责声明段）。
  3. 逐条修改并回复。
  4. editorial approved。
  5. Legal。

## 二、结构怎么收敛

| 部分 | 早期稿 | 定稿 | 用户的理由 |
|---|---|---|---|
| 开头 | 栈介绍 + 范围 bullet；独立 Challenges 章（四个挑战、挑战图、和 S1–S4/R1–R4 一一对应）；后来加过 TL;DR | 负载与 benchmark 数据 → 三个问题 bullet → 方案一段（含代价）→ “以 X 模型为例” + 一句 headline 结果 → “In this blog, you will learn:” + 3 条原理 bullet | 不要死板的挑战编号；TL;DR 与正文重复；ROCm blog 开头以“读者能学到什么”收尾 |
| Solutions | 按挑战编号分节；有 Kernels 节；带 PR 链接、多处实测数字和具体配置（TP4/PP4/DCP4、8,192） | Architecture → Parallelism（一张对比表 + 按角色分小节）→ KV Cache Storage and Transfer；不放 PR；每节最多一个数字；配置值只在 Results setup 出现 | “这里讲原理，实测的结果尽量放到实验里面”；“讲原理的时候不应该插入 PR”；“kernel 不是重点” |
| Results | 每个挑战一个小节，各自数据源；结论式长标题；和其他硬件比较；2,054 词 | dashboard 截图开篇 → run 链接与术语定义 → 按并发分档的 recipe 表 → 只解读自己的曲线 → 主题式小节；每个数字只出现一次；1,346 词 | 结论式标题读不懂；不写 NV 和其他硬件；数字不重复 |
| 结尾 | Lessons（带改前改后数字）+ Next Steps | Summary：一句主线 + 4 条方法论，不带数字；删 Next Steps；致谢中每个团队单独一句 | Lessons 要定性 |

### 可迁移的结构规则

- **挑战可以并入 Intro。** 系统类文章写成三个问题 bullet 就够了，不另开 Challenges 章，也不画挑战图。问题只描述负载造成的压力，不预设方案。本例第二个问题只对比 prefill 和 decode 的负载差异，没有点名任何并行方式。GPU 怎么划分、KV 怎么交接，是方案带来的代价，不算挑战。
- **通用方法，模型只是例子。** 用一句话交代清楚，例如 “We use GLM-5.2/GLM-5.3 … as the example to show how to optimize P/D disaggregation for agentic workloads, and point out where a choice depends on the model's attention”。模型事实（如 MLA 只有一个 KV head）全文只说一次。
- **用通用变量代替具体配置。** Solutions 写 N GPUs、M decodes per prefill、every Nth token，具体配置只在 Results 的 recipe 表里出现。同一个字母全文只代表一个量。
- **对比表按影响瓶颈的维度组织。** 本例的列是 KV 怎么切 → 强项 → 弱项，表本身与角色无关，每个角色需要什么放在表后的小节里讲。
- **Architecture 只讲系统。** 写组件、各自负责什么、哪些可插拔。本文选的部署方式（并行方式、worker 数）放到讲选择的那一节，用 “for agents we chose …” 的口吻，以免读者误以为是系统的硬性要求。
- **Results 用主题式标题。** 例如 “Prefill Performance with Different Parallelisms”、“KV Transfer Performance with Different Optimizations”，不用一句结论当标题。
- **recipe 表按并发分档。** 列只放随并发变化的项，各档共用的设置合成一段写在表前。
- **A/B 的条件写在结果旁边。** 例如这组 A/B 没有 prefix-cache hit；1P1D 和 1P2D 除了比例，还有哪些设置不同。
- **Summary 写方法论。** 先用一句点出贯穿全文的主线，然后每条写“做法 + 为什么”，不带数字。每条要能在 Solutions 或 Results 里找到依据。

## 三、句子与用词

| 不写 | 写 |
|---|---|
| parallel layout，或用 layout 指并行方式 | parallelism；layout 只指 KV 在内存中的排布（KV re-layout） |
| prefix reuse（指缓存效果时） | prefix-cache hit / hit rate；证据优先给实测命中率 |
| CUDA graph | HIP graph |
| “(challenge 1)”、“answers the second challenge” | 承接上文的自然过渡 |
| 以 “Which …” 开头的小节首句 | 陈述句 |
| lone request、no KV twice 这类自造说法 | 平实描述发生了什么 |
| 未定义的 c32、cN | 首次出现时定义（“cN means N sessions in flight”） |
| 图注末尾的 “; schematic.” | 删掉 |
| 图注或图内的 PR 号 | PR 放在讨论这张图的正文里 |

- **数字全文只出现一次。** 唯一例外是 Intro 里的 headline 结果，它必须在 Results 中出现且口径一致。Results 不重画 dashboard 已有的点，也不从姊妹篇复制表格，改为链接过去。
- **PR 只出现在 Results，作为数字的来源。** 后续修复 PR、没有对应数字的 PR 一律删掉；库或项目的入口放 Related Links。
- **不讲基础。** 读者懂 TP、PP、DCP、MLA，写它对瓶颈的影响，不讲机制定义。
- **概览不用叙事表。** 表只用于真正的同维度比较。
- **公开信息。** 不出现私有分支、内部路径、调试日志。

## 四、每轮门禁

- **一条规则认可后全篇执行。** 改完逐节列出：改了什么、保留了哪个数字、什么东西移到了哪里。用户会追问“有没有按照这个改”。
- **先核对用户贴来的段落。** 它可能来自旧版 HTML。先和当前 HEAD 对照，再决定改哪里。
- **连续局部修改后做一次通读（coherence pass）。** 检查四件事：
  - 术语先定义再使用。
  - 相邻段落承上启下。
  - 删掉重复内容。
  - 开头的每个问题，在 Solutions 和 Results 里都有对应。
  
  本例做过四次（Solutions、Intro+Solutions、Results 两次），其中 Solutions 一次修了 15 处，Intro+Solutions 一次修了 12 处。
- **交付前 grep。** 至少检查这些：
  - `layout`
  - `prefix reuse`
  - `CUDA`
  - Solutions 中的 `/pull/`
  - `B200|B300|GB[0-9]|TPU`
  - `challenge`
  - `schematic`
  - 图生成器和 SVG 里的同类用词（含 alt）
- **改完走一遍交付流程。** 重建 HTML → 与线上文件 diff → 覆盖上传 → 读回核对 → 更新跟踪 issue 和记录。

## 五、图怎么收敛

- **架构图前后改了四版：**
  1. 部署图。
  2. 拆成架构图加一张单独的部署图。
  3. 分层图。
  4. 镜像对称图：P | KV connector | D，下方是全宽的 prefix pool。
  
  规则：架构图表达组件归属和数据流。结构对称就画成对称（用户原话“对称”）。可插拔的后端画成并列的标签。进行中的组件用虚线加脚注，正文不再重复写 “in progress”。
- **只保留论证设计选择或结果的图。** 挑战图、用不上的容量图都删掉，生成器一并删。
- **dashboard 截图用原图。** 图注写截取日期；解读时只看自己那条曲线。
