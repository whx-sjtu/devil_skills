# 技术文章提纲模板

本文件是结构提示，不是可直接发布的文章。方括号中的内容必须由真实资料替换；不需要的段落删除，不用模板制造未测数据。标题不编号，Figure编号独立维护。

<!-- 系统类文章（serving / P/D / 缓存 / 调度）也可以把 Workload 和 Challenges 合成一个 Introduction：负载与 benchmark 数据 → 三个问题 bullet → 方案一段（含代价）→ “以 X 为例” + 一句 headline 结果 → “In this blog, you will learn:” + 三条原理 bullet。见 references/revision-playbook.md。 -->

## Workload and motivation

**Why this workload matters.** [介绍场景与价值，不放PR清单。]

**Dataset or evaluation basis.** [来源、规模、口径与代表性。]

**Workload characteristics.** [对照适当的基线，列真正并列的特征。]

- **[Characteristic].** [行为与限制。]
- **[Characteristic].** [行为与限制。]

[必要的概览图及集中图注。]

## Challenges

[只写由负载造成的约束，不提前堆方案或硬件优势。]

## Solutions

### [Dominant mechanism]

**Challenge addressed.** [对应的问题。]

**Mechanism.** [关键对象、边界与执行关系。有独立 Results 时不放 PR，PR 放到 Results 中它支撑的数字旁边；没有 Results 的短文可放段末。]

[有必要才配机制图。]

**Local evidence.** [最多一个关键数字，或一张直接论证设计选择的实测图；分项留在图中。端到端结果放 Deployment and performance。]

### [Secondary mechanism]

[按贡献分配篇幅；非独有的通用优化简写，不强行配图。]

## Deployment and performance

### [Recipe and operating points]

[有官方 dashboard 结果（如 InferenceX）时，以截图开篇。]

[一个recipe入口、适用硬件/负载、固定快照。不要再写一个重复的Suggested deployment小节。]

| Serving band | Priority | Configuration | Scope and trade-offs |
| --- | --- | --- | --- |
| [Low] | [证据支持的优先级] | [核过的配置] | [条件] |
| [Medium] | [证据支持的优先级] | [核过的配置] | [条件] |
| [High] | [证据支持的优先级] | [核过的配置] | [条件] |

[必要的开关/检查点/运行和质量说明，不逐行复述表格。]

[自然过渡到性能；若是历史配置，明确不是上表当前recipe的测量。]

[性能图或表择优展示；提供完整数据链接，不丢绝对值。]

[一句概括收益与代价，不累计异构百分比。]

## Summary

[一句贯穿全文的主线，再写 3–4 条方法论：做法 + 为什么，不带数字，每条都能在前文找到依据。ROCm 博客的 Summary 是编辑的硬性要求。不写 Next Steps；确需交代的限制放进对应的 Results 小节。]

[按目标仓库保留作者、metadata、许可、致谢、免责声明和有效引用；法律/作者/编辑签署不自动代填。]
