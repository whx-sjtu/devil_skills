# LLM Inference / AI 技术报告 PPT Skills

整理日期：2026-10-11。

面向 LLM inference、GPU 性能优化、serving 架构、benchmark 和论文分享，汇总可参考的演示文稿 skills。

**评估边界：这是基于上游 README、SKILL.md 和使用文档的候选清单，不是生成效果实测排名。尚未安装这些第三方 skills，也未逐个生成 PPT 验证。这里只整理链接和使用建议，不复制或打包上游实现。** 上游目录、依赖和授权可能变化，实际安装前需重新检查。

## 快速选择

| 需求 | 优先候选 | 选择理由 / 注意事项 |
| --- | --- | --- |
| 从材料生成可编辑技术 PPT | PPT Master | 重点考察原生形状、连接线、图表和技术示例 |
| 套公司模板、修改已有 PPT | Anthropic `pptx` | 覆盖创建、读取、模板编辑和文件验证 |
| 论文精读、组会、研究报告 | `scientific-slides` | 重点在研究叙事、引用、时间分配和视觉检查 |
| 代码、公式、逐步演示 | Slidev skill | 适合网页演讲；不要把 PPTX 导出等同于原生可编辑对象 |
| 对外分享、视觉化概念介绍 | `frontend-slides` | 网页演示路线，不作为原生 PPT 交付的首选 |
| 图片型科普、阅读型分享 | `baoyu-slide-deck` | 整页图片路线，不适合频繁修改精确数据 |

建议先用同一份 inference 材料对比 **PPT Master 和 Anthropic `pptx`**，需要研究报告结构时再参考 `scientific-slides`。不要让多套 skill 同时控制整份报告的布局和生成流程。

## 1. PPT Master：完整的可编辑 PPT 候选

- 仓库：[hugohe3/ppt-master](https://github.com/hugohe3/ppt-master)
- Skill 入口：[skills/ppt-master/SKILL.md](https://github.com/hugohe3/ppt-master/blob/main/skills/ppt-master/SKILL.md)
- 示例：[在线示例集](https://hugohe3.github.io/ppt-master-examples/)

上游主打原生、可编辑 PowerPoint，包含形状、连接线、数据图表、表格、模板和演讲备注；还提供了《Attention Is All You Need》技术讲解示例，可用于初步判断其对技术内容的支持。

**建议场景：** LLM serving 架构、prefill/decode 流程、KV cache 管理、GPU inference 优化、技术评审及 benchmark 汇报。

**试用重点：** 检查复杂连接线、公式和图表是否真正可编辑，确认公司模板、字体和渲染效果。上游功能描述不代表所有导出路径都能保留同样的原生对象能力。

## 2. Anthropic `pptx`：通用 PPT 制作与编辑底座

- 仓库：[anthropics/skills](https://github.com/anthropics/skills)
- Skill 入口：[skills/pptx/SKILL.md](https://github.com/anthropics/skills/blob/main/skills/pptx/SKILL.md)

覆盖 PPT 创建、读取、修改、模板复用和验证。已检查的说明采用 PptxGenJS 创建新稿，通过 OOXML 编辑已有稿，并要求在支持的情况下优先使用 PowerPoint 原生图表。

**建议场景：** 公司模板汇报、周期性性能报告、实验数据更新、已有技术 PPT 的增删和重排。

**试用重点：** 它是制作工具箱，不是 inference 专家；仍需明确技术叙事、指标口径和数据来源。安装时确认 Node.js、Python、字体及渲染工具依赖，不要照搬上游对预装环境的假设。使用或再分发前检查该 skill 自身的许可证。

## 3. `scientific-slides`：研究报告结构与表达

- 仓库：[K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills)
- Skill 入口：[skills/scientific-slides/SKILL.md](https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/scientific-slides/SKILL.md)
- 使用指南：[scientific-slides.md](https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/docs/skill-guides/scientific-slides.md)

重点覆盖研究报告的叙事、引用、时间分配和视觉检查，提供 PowerPoint 与 LaTeX Beamer 路线。已检查的说明将图片型概念页与可编辑定量结果区分开，建议精确公式、定量结果和已有模板使用可编辑 PowerPoint 或 Beamer。

**建议场景：** 论文精读、组会、conference talk、推理优化方法、消融实验和局限性分析。

**试用重点：** 可让它先负责“问题 → 方法 → 实验 → 局限”的内容规划，再选择一个生成工具制作页面。图片生成分支涉及外部 API 和额外配置；未经允许不要发送内部 benchmark、未公开论文或公司材料。

## 4. Slidev skill：代码与公式驱动的技术演讲

- 候选仓库：[antfu/skills](https://github.com/antfu/skills)
- 检索到的 Skill 入口：[skills/slidev/SKILL.md](https://github.com/antfu/skills/blob/main/skills/slidev/SKILL.md)
- Slidev 文档：[导出说明](https://sli.dev/guide/exporting.html)

面向 Markdown、Vue、代码高亮、公式、图解和逐步演示，适合用源码管理演讲内容。

**建议场景：** Attention、KV cache、speculative decoding 原理讲解，以及 CUDA/HIP、Triton、kernel 优化的代码 walkthrough。

**试用重点：** 优先把浏览器演示或 PDF 作为交付目标；检查所用版本的 PPTX 导出是否为整页图片，不要默认其文字和图形可编辑。网页交互不一定能保留到导出文件中。

**入口核验状态：** 搜索索引中存在该 skill，但此前直接获取其原始 SKILL.md 返回 404；安装前需从仓库确认当前目录，不能将该路径视为已验证可安装。

## 5. `frontend-slides`：视觉化网页演示

- 仓库与使用说明：[zarazhangrui/frontend-slides](https://github.com/zarazhangrui/frontend-slides)

主打网页演示和视觉预览选择，适合先看风格再确定设计方向。

**建议场景：** AI 技术概览、对外技术分享、概念介绍和演示开场。

**试用重点：** 不作为必须交付原生可编辑 PowerPoint 的首选。检查离线播放、字体、投影分辨率以及复杂技术内容的可读性。

## 6. `baoyu-slide-deck`：图片型幻灯片

- 仓库：[JimLiu/baoyu-skills](https://github.com/JimLiu/baoyu-skills)
- Skill 入口：[skills/baoyu-slide-deck/SKILL.md](https://github.com/JimLiu/baoyu-skills/blob/main/skills/baoyu-slide-deck/SKILL.md)

先规划内容与视觉风格，再生成整页幻灯片图片并合并输出，设计目标偏阅读和分享。

**建议场景：** AI 科普、概念介绍、视觉化文章摘要。

**试用重点：** 图片包装成 PPTX 不等于文字、图表可编辑。含精确数字、公式、图例、性能曲线的页面应逐项核验；不建议作为需要反复修改 benchmark 数据的主工具。使用前确认图片后端、费用和材料外传范围。

## LLM inference 报告的统一要求

以下是本仓库建议的制作与验收标准，不代表上述 skills 自动具备这些能力。

### 数据与复现

- 只使用提供或可追溯的真实数据；缺失项标注“待补”，不得编造性能数字、加速比或引用。
- 记录模型版本、GPU 型号与数量、精度/量化方式、引擎版本或 commit、驱动与运行时版本。
- 记录 TP/PP/DP/EP 等并行配置、输入输出长度、并发或请求速率、缓存状态、warmup 和计时方式。
- 明确 TTFT、TPOT、ITL、端到端延迟及吞吐的定义和统计口径，标注 P50/P90/P99 等分位数；不要混用 TPOT 和 ITL。
- 区分 output token throughput 与 total token throughput，标明 per GPU、per node 或 whole system。
- 不同硬件、精度或软件配置的对比必须披露差异；标注 baseline、speedup 计算方式和适用范围。
- 每张实验图保留源 CSV/JSON、生成脚本和来源标识；内部路径与链接在对外发布前脱敏。

### 页面与交付

- 每页围绕一个结论，标题表达发现，正文给证据，细节放备注或附录。
- 优先使用可编辑文字、原生图表和形状；复杂图可使用矢量图，但不能将矢量图等同于原生可编辑对象。
- 架构图明确组件、箭头方向、数据流和控制流，区分 prefill 与 decode。
- 性能曲线标出轴名称、单位、统计口径、图例和实验条件，避免仅靠颜色区分系列。
- 公式、关键标签和精确数值不要依赖生成图片，必要时使用支持编辑的公式对象。
- 用目标 PowerPoint 或实际演示环境检查字体替换、溢出、裁切、重叠、图表和备注。
- 同时交付演示文件、PDF 预览、生成源码、数据和素材来源；只有图片型输出时明确说明。

## 推荐的小样对比方式

让 PPT Master 和 Anthropic `pptx` 使用相同材料分别制作以下 5 页，不预设胜者：

1. 问题与关键结论。
2. Serving 架构或 prefill/decode 流程图。
3. 硬件、软件、模型和 workload 配置。
4. 基于真实数据的性能曲线或对比图。
5. 结论、局限与下一步。

比较技术准确性、数据可追溯性、文字/图表可编辑性、版式质量、生成耗时与成本，以及“换一批数据后重新生成”的修改成本。需要套公司模板时，两份小样都使用同一模板。

## 可复用的任务描述

```text
请根据我提供的技术材料和 benchmark 数据制作一份 LLM inference 技术报告。

受众：[推理系统工程师 / GPU kernel 工程师 / 技术管理者]
主题：[填写主题]
时长与页数：[填写]
语言：[中文 / 英文]
交付：[可编辑 PPTX + PDF 预览 + 生成源码 + 图表源数据]
模板：[提供模板；未提供时采用简洁技术报告风格]

先提交逐页大纲：每页写出结论、证据、拟用图表与缺失材料。
确认内容后，再使用一个选定的生成工具制作，不要混用多套布局流程。
只使用提供或可追溯的数据；不编造加速比、实验配置或文献引用。
每张性能图标明硬件、模型、精度、软件版本、并行配置、输入输出长度、
并发/请求速率、统计口径和单位。缺失信息标注待补。
图表和架构图优先可编辑；不要把整页生成图片当作可编辑 PPT。
补充演讲备注、引用、局限性与复现条件。
交付前渲染检查字体、溢出、重叠、公式和图表，并说明尚未验证的项目。
未经确认，不向新的外部服务上传内部数据或材料。
```

## 本仓库相关入口

- [技术 PPT 版式](technical-deck/SKILL.md)：页标题即结论。参考页是 Sean Zheng 的生态组与 Dong Li 的 GEAK 组。
- [项目状态汇报版式](compass-deck/SKILL.md)：给 leadership 的状态与计划汇报，深浅页交替，来源写在备注里。参考页是 Jiong Gong 的 ATOMCompass 汇报，附 `compass_style.py`。
- [论坛演讲版式](forum-talk-deck/SKILL.md)：公开技术演讲（ROCm Forum、AAI day、大会），黑底、一页一个结论、点击分步、每个优化一张原理页、备份页留给 Q&A。参考页是 Hattie Wu 的 ROCm Forum 演讲 "Keep the Agent Warm"，附可运行的逐页 python-pptx 模板、合并检查与渲染脚本。
- [InferenceX 风格性能曲线](../workload/inferencex-curves/SKILL.md)：准备与核验 serving 对比图及指标口径。
- [LLM benchmark workflow](../workload/llm-benchmark-workflow/SKILL.md)：准备实验流程和 benchmark 输入材料。
- [LLM profiling workflow](../workload/llm-profile-workflow/SKILL.md)：准备性能分析材料。

上面的条目是生成工具索引，不是本仓库的版式规范。写技术汇报时用 [technical-deck](technical-deck/SKILL.md)，写项目状态汇报时用 [compass-deck](compass-deck/SKILL.md)，写论坛或大会的公开技术演讲时用 [forum-talk-deck](forum-talk-deck/SKILL.md)。安装第三方 skill 前，应先核对上游完整目录、依赖、许可证与脚本，不要只复制 SKILL.md 或自动执行未经检查的安装命令。
