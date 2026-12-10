# 编辑模式与 Agentic 个案

这些例子表达可迁移的编辑方法，不冻结某次模型配置、图号或性能结果。引用机制前重新核对目标实现；用户明确的新结构优先。

## 开头：背景 → 数据依据 → 负载特点

对 Agentic serving，可用三个加粗段首标签而不是额外标题：

- **Agentic serving.** 交代编码/多步骤任务为什么需要高效服务，再引入测试框架的作用。
- **Trace dataset.** 解释来源、规模、长度统计与 replay 方式，区分真实轨迹来源和合成输入。
- **Workload characteristics.** 用一句与独立单轮请求的对比，再列所属子 bullet：多轮与前缀复用、子代理扇出与依赖、空闲间隔与节奏。

不要把第三点拆成若干与它并列的新章节，也不要让 idle intervals 成为游离的第四段。

可选过渡：
>
> Unlike isolated, single-turn inference, agentic workloads link requests through shared history and task dependencies.
>
> Later turns often extend the same history prefix; when matching state is retained, prefix-cache reuse limits prefill to the uncached suffix.
>
> The workload is shaped not only by request structure, but also by when each request arrives.

每个过渡只连接相邻的真实关系；没有缺口时不要机械加入全部句子。

## 挑战只写压力，优势和实现留给方案

把长期历史容量、扇出瞬时需求、状态匹配正确性分开解释，避免 Memory budget 和 More concurrency 重复一件事。挑战的同级条目深度要协调，但不为了字数齐整删掉机制条件。

大容量 HBM、实际缓存池设计和并行配置是解决问题的资源与方法，不是负载本身。除非有测量，不把“峰值状态需求增大”写成“已分配显存立即增长”，也不创造显存 P90。

## 方案顺序与篇幅

对 Agentic/LLM 负载，优先解释内存与 prefix cache，再讲调度，最后简述通用计算配套。缓存小节可采用：

- **Cache pool design**：预算、归属、共享引用、私有可写状态与释放生命周期。
- **History recovery with LMCache**：恢复依赖、共同边界、pending/失败/成功出口。
- **Speculative-state compression with ReplaySSM**：checkpoint 与有效记录如何替代完整快照。
- **Additional concurrency choices**：按需要简述 DCP 等已有方案及通信代价。

这些不是运行时依次执行的四步。DCP 等非原创重点技术无需强行配图。把一般编译、精度选择、通用图捕获等写成 Agentic 特有创新是错误；删去非重点内容时仍保留历史测量的真实依赖。

## 原理与 recipe 之间的边界

不佳：几个原理 bullet → 图 → 突然出现“本 recipe 关闭某个 checkpoint 开关”。

更好：原理 bullet → 图与必要说明即结束；开关移至部署配置表后的简短说明。

不佳：原理图 → “For the reported experiment...” → 一张没有解释用途的表。

更好：先说明机制如何释放资源，再引出局部容量证据。例如：
>
> **Capacity benefit.** Replacing full-state snapshots with compact records leaves more capacity for KV caching. The following reported experiment measures this trade-off under its stated configuration.

这句话只有在源码和测量支持时才使用；不把省状态容量扩成任意性能收益。

## 结果章节形成连续叙事

推荐在一个连续单元中组织：

**recipe 介绍 → 并发档位配置表 → 必要配置说明 → 性能图 → 一句取舍结论**。

配置表已经解释小/中/大并发，就不再在相邻段落逐行复述。Recipe 与 Suggested deployment 不是两个独立主题。局部 ReplaySSM 质量检查若打断结果主线，可把原文、来源、配置与限制存到来源文件，不单独占据一个结果小节。

最新 recipe 和旧图不能组合成“按此配置获得该性能”。历史结果可用过渡：
>
> Earlier measurements illustrate the throughput–latency trade-offs that these deployment choices must balance.

紧邻图明确历史配置、基线与非当前测量；不能只靠遥远免责声明修复错误归因。

## 图下导读与段末 PR

图前只需可选短桥梁；图下集中图号、短标题和读图顺序。长图注及列表左对齐，图片容器在解释文本前关闭。

正文要点结尾可以有一个或多个实现 PR。若一个是前置基础、另一个是新增集成，明确各自角色。固定源码行范围存来源记录，而不是在正文堆代码目录。

图注保留读图必要的语义，不重复整个机制段。如下边界有实际必要时应保留：

- 完成请求不等于立刻淘汰缓存；引用归零不等于字节被擦除。
- parent 接收的是子任务返回的新输入文本，不是合并分支 KV；只等待真正需要的结果。
- KV 命中不等于模型所需的其他状态已恢复；共同边界和全部依赖就绪才可继续。
- 多路 pending 等待与任一路失败不是同一出口；“共享存储管理器”不自动意味着原子恢复。
- 逻辑 block/layer 视图不保证物理连续；checkpoint 索引不等于可写执行槽。
- 重建机制的 checkpoint 和 committed records 是共同输入，未提交尾部不能被画成有效记录。
- DCP 比较固定总 GPU 数，明确哪部分被分摊、哪部分仍属 TP-local；不把两个并行维度相乘当作新增硬件。

## 最小修改与结构审计

先定位同级/更高级标题边界，不要用 `str.index('## ...')` 去匹配可能嵌在 `### ...` 中的字符串。改锚点会改变字符长度，后续切片要重新定位语义边界，不能继续复用旧偏移。

对只插入过渡的修改，逆向删除新增句后应还原原文；对重排修改，比对段落、表格与图引用的集合及归属。仅允许归一明确授权的空白、标题、脚注和锚点，不用宽泛归一掩盖语义变更。
