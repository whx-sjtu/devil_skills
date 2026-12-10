# 系统优化博客结构：原理与实测分工

参照 [vLLM x AgentX: Optimizing for Real-World Agentic Serving](https://vllm.ai/blog/2026-09-08-vllm-agentx)（vLLM 官方，2026-09-08）提炼。这是一篇系统级优化文章，篇幅长、优化项多，但读起来不乱。主要原因是每类信息只放在一个固定位置。本文件记录这种分法，供写 serving / P/D / 缓存 / 调度类文章时参照。它不冻结 vLLM 的章节名、图号或数字。

## 参照文章怎么排

| 章节 | 放什么 | 实测数字 |
|---|---|---|
| TL;DR + 图 1 | 最好的端到端结果和一句话方法 | 只放 headline 结果 |
| Workload analysis | 负载统计：输入长度、缓存命中率、会话结构 | 只有负载统计，没有性能数据 |
| Challenges | 三个由负载造成的问题 | 没有 |
| Approach（按 data / execution / control 三个平面） | 每个优化：原理和设计选择 | 每节最多一个关键数字（如 2.65×、+93%、约 10%），或一张直接论证设计选择的实测图 |
| Performance | 官方 dashboard 截图开篇，然后是最佳配置表、成本表和复现链接 | 端到端结果集中在这里 |
| Lessons / Path ahead / Acknowledgments | 经验、后续工作、致谢 | lessons 基本是定性的 |

## 规则

### Solution 小节：原理加一个数字

- 每个方案小节按“对应哪个挑战 → 什么机制 → 为什么这样选 → 代价”展开，以原理收束。
- 最多带一个关键数字，或一张直接论证设计选择的实测图。数字要短，例如“5.1× the GPU time per token (Figure 4)”或“12 writes instead of 163,840”，不写推导过程。
- 一个数字只是给“这样设计是对的”提供量级。超过一个数字时，先问它是在论证设计，还是在报告结果；报告结果的移到 Results。
- 实测图留在机制旁时，毫秒拆解、各分项数值交给图，正文只写结论和图号。测量方法和推断条件（例如 trace 未记录 chunk 长度、按复制 kernel 推断）作为简短说明紧跟图后。
- kernel 优化列表每条一个数字（中位数或最能代表的那个），不并列多个 shape 的结果。
- 负载统计（中位输入长度、缓存可复用比例）属于 workload，不受这条限制，可以在 Solution 里引用来解释动机。
- 配置事实（阈值、池大小、层数切分）不是实测，可以留在机制描述里。但可调的部署参数（chunk 大小、TP/PP/DCP 的具体规模）不是原理：Solution 和原理图写“chunks”“N GPUs”，具体值只在 Results 的实验设置里出现一次。
- Solution 不放 PR 链接，实现段落也不放。读者要的是思路，不是 PR 历史。PR 只在 Results 中作为某个数字的来源出现；后续修复 PR 和没有对应数字的 PR 删掉。

### Results：端到端结果和实验设置

- 有官方 dashboard 结果（例如 InferenceX）时，以截图开篇。截图的使用规则见 SKILL.md 中“用户指定聊天中的某张性能截图”一条。
- 实验部署配置表放在 Results 开头，作为实验设置。Solution 里只用一句话说明有几种部署、差别在哪里。
- 以下内容都放 Results：A/B、吞吐/TTFT/interactivity、sweep 表、Pareto 图、容量推算（各 tier 需要多少、在多少并发时用完）、基线测量（例如旧路径的实际带宽）。
- 从 Solution 移来的数字，放进检验同一论点的 Results 小节，并补一句说明它测的是什么。没有对应小节时，不要把它塞进一个讲端到端排队或吞吐的小节里。那样会变成孤立的 profile 数字，不如作为唯一的关键数字留在 Solution。
- 移动后，Results 小节标题要覆盖新内容（例如原来只讲 chunked transfer，加入 batched re-layout 的 A/B 后改为“Batched and Chunked Transfer Cut TTFT Under Load”）。同时检查锚点和其它文件中的引用。
- Results 里的数字与 Solution 里保留的关键数字必须一致（同一来源、同一口径）。
- 每个数字全文只出现一次。Solution 保留了的数字，Results 只引用不重述；dashboard 截图已有的端到端点不再重画；姊妹篇已有的表格不复制，改为链接。截图之后紧接着读端到端结果，再进入解释这些结果的小节。
- 小节标题用主题式（“Prefill Performance with Different Parallelisms”），不用结论句当标题。
- 解读 dashboard 截图时只讲自己的曲线，不比较其他厂商或其他硬件。

### 一次改全文

- 用户认可这条分法后，对全文所有方案小节一次性执行。不要只改讨论中的那一两段。用户会追问“有没有按照这个改”。
- 改完逐节列出：保留了哪个数字或哪张图，移走了什么、移到哪里。

## 与本 skill 现有规则的关系

- **开篇是否放结果。** 已定（ATOMesh 博客，2026-11-15）：不加 TL;DR。Intro 依次写场景、三个问题、方案；接着用一句话交代“以 X 模型为例”和 headline 结果；最后以 “In this blog, you will learn:” 加三条原理 bullet 收尾，顺序与 Solutions 一致。headline 数字必须在 Results 中出现，口径一致。这样不重复，术语也都先定义再用。
- **Lessons 是否定性。** 已定：结尾用 Summary，先一句主线，再写 3–4 条方法论，不带数字。排障前后的对比数字留在 PR 或来源记录里。不写 Next Steps。
- **局部证据。** SKILL.md 中“直接验证机制收益的局部容量表可留在机制旁”与本规则一致：那张表就是这一节的那张实测图或表。

## 检查清单

- 每个 Solution 小节：数一数实测数字。多于一个的，逐个判定是“论证设计”还是“报告结果”。
- 每张留在 Solution 的实测图：正文只写结论 + 图号，不复述图中的分项数值。
- Solution：没有 PR 链接；没有具体部署规模或可调参数值。
- Results：有官方结果时以 dashboard 截图开篇，随后是 run 链接、术语定义和配置表；每个移来的数字都有说明测什么的句子。
- 全文：同一数字在两处出现时口径一致；没有 Solution 里写着“see Results”而 Results 里找不到对应数据的情况。

## 示例（GLM-5.2 ATOMesh P/D，2026-11 定稿）

| 小节 | Solution 里留什么 | Results 里放什么 |
|---|---|---|
| Intro | 三个问题 bullet、方案一段、一句 headline 结果（42.3K tokens/s per GPU、186 tokens/s per user） | 同两个数字，以及它们来自哪个点 |
| ATOMesh Architecture | 组件、归属、可插拔后端；不写本文选的部署 | — |
| Parallelism | 按“KV 怎么切 / 强项 / 弱项”对比 TP、DPA、DCP、PP 的表（N GPUs），然后按角色分小节；只讲原理 | CPP 的 3.68× KV blocks 及为什么不到 4×（#1552）；TP8 与 TP8 × DCP8 分别能常驻 53 和 413 个请求，以及 2.74× 吞吐（#2001） |
| KV Cache Storage and Transfer | 原理 + 一个数字：12 writes rather than 163,840（一个 20 层 stage 的 8K tokens） | #2431、#2425 的 A/B 及其条件 |
| 实验设置 | — | 截图（Figure 6）→ run 42972857386 → 按并发分档的 recipe 表（8,192-token chunks 只在这里出现） |

这些数字只是本例的取值，不是其它文章的默认值。整轮改稿的流程与裁决见[多轮改稿](revision-playbook.md)。
