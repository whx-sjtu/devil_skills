# 来源与工具选择

本 skill 将技术博客的制图需求整理为独立流程，没有内嵌或重新分发第三方脚本，也不要求用户预先安装全部候选。以下来源用于解释选型；实际使用时阅读目标版本的说明，检查许可证、依赖和输出能力。

## 可编辑机制图

[coleam00/excalidraw-diagram-skill](https://github.com/coleam00/excalidraw-diagram-skill) 提供自然语言到 `.excalidraw` 的工作流，强调关系与因果、真实技术细节、渲染后视觉迭代和可调整色板。其默认清晰线条并不要求手绘效果。

采用前核对其 README、SKILL.md 和 renderer 的实际版本。完整渲染流程需要相应 Python/Playwright/浏览器依赖，不能把生成 JSON 当作生成了图片。若没有该工具，可在当前任务明确选择直接编辑 SVG 的独立路径，而不是声称运行了 Excalidraw。

[Sunwood-ai-labs/draw-io-skill](https://github.com/Sunwood-ai-labs/draw-io-skill/blob/main/SKILL.md) 提供 `.drawio` 编辑、导出和 SVG 布局检查流程，适合复杂组件连接、系统边界和拓扑。其导出 helper 使用 Node，并查找 draw.io CLI；自动检查的覆盖范围必须以实际输出为准，仍需视觉检查。

## 可追溯数据图

[K-Dense 的 scientific-visualization](https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/scientific-visualization/SKILL.md) 提供 Matplotlib/Seaborn/Plotly 的科学制图流程，强调原始数据、变换、缺失值、不确定性、诚实坐标、冗余颜色编码及导出检查。本 skill 借鉴这些原则，不照搬期刊专用尺寸或依赖版本作为博客要求。

Matplotlib 适合静态图；Plotly 的交互图与静态图是不同交付物，静态导出可能另需 Kaleido 和浏览器。不要为了可视化引入未确认的远程数据上传。

仓库内的 [inferencex-curves](../../workload/inferencex-curves/SKILL.md) 负责 serving sweep 的数据转换、指标定义与比较曲线。优先复用它已有的实际路径，不另建含义不同的指标；本 skill 补充跨图一致性、机制表达、文章嵌入与视觉验收。

## 插画与文章配图规划

[宝玉的 baoyu-article-illustrator](https://github.com/JimLiu/baoyu-skills/blob/main/skills/baoyu-article-illustrator/SKILL.md) 提供文章配图位置分析和类型、风格、色板的统一流程。它的栅格生成路径依赖可用的图片后端；适合封面或概念插画，不代替精确机制源图、原始 profiler 图或 benchmark 数据图。

如采用外部图片后端，先确认输入是否允许外传、所需账号及费用，再保存提示词和素材来源。修改文字需要重新生成或回到适当的可编辑制图路径，不能把扁平 PNG 宣称成可编辑的组件图。

## 许可与验证范围

本 skill 是基于公开说明和仓库需求编写的原创工作流，按仓库 MIT 许可发布；链接到上游不授予额外复制权。未来若复制实质性模板或脚本，应核查并保留上游适用的许可证和署名。

引用某个候选不等于已经安装、完整运行或证明其质量。安装结果、数据正确性、导出成功和最终视觉验收必须分别以实际执行记录为准。
