# E2E → 算子组 → 边界：方法层

> **来源与范围**：本文件是方法论，不含本仓内部硬件事实。核心结论来自 Together Compiler 两篇公开博客与本地 paper
> （`article-together-compiler-*/Together-Compiler.pdf`，2026-11-04），并结合 AMDGPU_RustDSL 的门禁纪律做了改写。
> 所有数字都带来源；本文件**没有**在任何 AMD 硬件上复现过，引用时按"外部证据"标注。

这套方法解决的问题：**给定一个端到端工况（模型 + 流量形状 + GPU 型号 + 并行配置），如何决定算子边界、如何给边界定价、如何把每个边界降到一个可验证的 stage。**

一句话结论：**融合的收益来自消除边界成本，不来自"变成一个 kernel"；而边界能否融合，最终由最优发射包络是否兼容决定。**

---

## 1. 六层决策链

| 层 | 问题 | 产出 | 失败模式 |
|---|---|---|---|
| L0 目标面 | 优化什么？ | 一个可复现工况 + 单一指标（TPS @ interactivity SLA，或 TPM/chip） | 用单算子 µs 代替 e2e 指标 |
| L1 归因 | 慢在哪一类？ | 四类浪费的预算表 | 用隔离 benchmark 归因 |
| L2 分区 | 边界画在哪？ | 算子组 DAG（每组带包络 + 同步契约） | 按 roofline 排序、按直觉融合 |
| L3 机制 | 边界上用什么？ | 每边界一个原语（graph / PDL / 多 kernel / copy engine） | 默认融合 |
| L4 组内设计 | 组内怎么排？ | stage 实例 + 发射包络 | 抄厂商指令编排但不抄寄存器计划 |
| L5 验证 | 凭什么说它对/快？ | 证书 + 同轮 A/B + 真实数据 | 合成输入、跨 session 比较 |
| L6 闭环 | 怎么持续？ | 高保真测量的迭代循环 | 每次实验重启引擎 |

### L0 — 目标面

必须同时钉死五个维度，缺一个就不是同一工况：

1. 模型（架构、层型、是否稀疏/MoE、head dim、精度）
2. 流量形状（ISL / OSL / batch / 并发 / prefix cache 命中率）
3. 硬件（**gfx target 必须确认而非假设**：gfx942 / gfx950 / gfx1250 的限值不同）
4. 并行配置（TP / EP / DP / CP、replica 大小、每卡布局）
5. SLA（TTFT、每用户 TPS）

指标取 **`TPS @ SLA`** 或 **`TPM/chip`**，不是某个 kernel 的 µs。

### L1 — 归因：四类结构性浪费

| 浪费 | 识别信号（AMD 上的看什么） | 处置 |
|---|---|---|
| 发射/调度开销 | host 侧 dispatch 时间 ≫ kernel GPU 时间；kernel 间 gap | CUDA/HIP graph capture、减少 launch 数 |
| 无重叠 | 生产者结束到消费者开始的 gap；HBM 空闲而 VALU 忙 | 异步拷贝 + 提前取数（TDM / `s_waitcnt` 定位） |
| 负载不均衡 | 有效 CU 数 ≪ 总 CU；尾部 CU 空转；wave 数不是整数倍 | 合组、改切分、persistent |
| 搬运/缓存 | LDS 带宽或 HBM 带宽打满；重复读同一数据 | 融合、缓存策略、布局 |

**关键**：归因必须在真实引擎、真实数据、真实 forward 内做。外部证据：Inductor 清 L2 的隔离 benchmark 比 live forward 高估 39–58%；`torch.embedding` 用全零 token id 时假快 2.1×；MoE grouped-GEMM 用随机输入偏差 4–21%。

### L2 — 分区：五条判据

对**每一条候选边界**逐条判定，任一不满足就不该融：

| # | 判据 | 通过条件 | 反例（外部证据） |
|---|---|---|---|
| 1 | **合法性** | 依赖可表达；无别名/竞态/越界；等待可证明 | 图编译器只能覆盖这一层 |
| 2 | **利用率修复** | 合并后有效 CU 数 ≥ 总 CU × 目标占用，且原算子有 CU 空闲 | 6 CTA 对 132 SM 的网格 |
| 3 | **包络兼容** | 两段的最优 (wave 数, VGPR/SGPR/AGPR, LDS, occupancy, cluster/CTA-pair) 不冲突 | 20 warps vs 12 warps → 1.2–1.5× 变慢；两种 tensor-core 累加模式 PTX 禁止同 kernel |
| 4 | **同步经济学** | 融合引入的 barrier 成本 < 保留边界的成本 | full grid sync 646 ns ≈ graph+PDL 645 ns → 融了白融 |
| 5 | **带宽饱和** | 生产者未打满带宽，提前取数才有净收益 | 边界处带宽已饱和：提前 2.2 µs 装权重只是把时间挪个位置，净零 |

判据 3 是最容易被人忽略、也最常解释"为什么 megakernel 在异构架构上崩掉"的一条：**一个算子的性能天花板由它的发射包络决定**，两个包络不兼容的段放进同一 kernel，必有一方降速。

**产出**：算子组 DAG。每个节点是一个三元组 **(算子组, 发射包络, 同步契约)** —— 这才是 lower 的输入规格，而不是一张算子图。

### L3 — 机制：给边界定价

| 机制 | 成本量级（外部证据，H100/B200） | 何时用 |
|---|---|---|
| 普通 launch | 2077 / 2496 ns | 基线 |
| CUDA/HIP Graph | 1051 / 915 ns | 必开 |
| PDL（programmatic dependent launch） | 731 / 814 ns | 相邻 kernel 有真实依赖 |
| Graph + PDL | **645 / 642 ns** | 目标态 |
| Cooperative grid.sync | 1043 / 1281 ns | 慎用 |
| 内核内 grid sync（megakernel 式） | 646 / 795 ns | 只在依赖是细粒度时才有收益 |

用法不是"选一个"，而是**给每条边界定价**，再与"融合后省下的同类型 barrier"比较。若定价后边界已 ≈ 600 ns，融合的剩余收益只存在于**依赖是细粒度（非 full barrier）**的边。

### L4 — 组内设计

组内是 stage 的组合与发射包络的确定：tile 形状、wave 组织、寄存器预算（含累加器落 VGPR 还是 AGPR/tensor memory）、LDS 分配与别名、异步拷贝的 in-flight 深度、epilogue 写回目标。

**三个非显然输入**：
- **数据分布**（不是 shape）：决定分支与负载均衡，必须写进 stage 的目标输入规格。
- **host 侧决策也是算子设计**：例如把长序列切到多个 thread block 的 metadata 规划发生在 kernel 之外，任何图 IR 都表达不了；改它本身是一个 1.7–2.5× 的算子级优化（外部证据）。
- **通信也是边界**：把 all-reduce 之类的集合通信融进邻近计算（写进同一个 LDS/共享 buffer 省一次 copy），往往比"让通信与计算并行"更赚。

### L5 — 验证

两件事必须分开：

- **正确性**：边界契约（布局转换、LDS 生命周期、等待协议、越界、别名）——这部分应当是**可证明的**，而不是"跑一遍看对不对"。
- **保真度**：真实数据 + 真实 forward + 同轮 A/B + 时钟受控。外部证据：同一 kernel 的隔离测与 live forward 差 39–58%，足以让 autotune 稳定选错（output-proj GEMM 选 Triton 7.4 µs 而非 cuBLAS 6.4 µs，慢 15%）。

**纪律（与本仓不变量一致）**：
- 一个性能声明必须带 code / binary / workload / environment / protocol / evidence；缺一项就不是声明。
- 缺失 ≠ 零；"定义了但没采到"是第三种状态。
- 拒绝是结果：说清楚缺什么、为什么、补什么能闭合。
- 实现不能自证：验收证据必须来自没有写这段改动的另一方。
- 不要跨 session / 跨机器 / 跨天比较；同轮 A/B。

### L6 — 闭环

- 把"改 forward → 测 → 回滚"的循环做成高吞吐：热替换 forward 并重捕图，而不是每次重启引擎（外部证据：实验吞吐 252×、agent 空转 11×↓）。
- 两层测量：快速层（层数少、方差小、迭代快）+ 保真层（层数多、真实分布、验证是否 hold up）。外部证据：fast tier 方差 0.05% vs slow tier 0.14%。
- 配置先验用成本模型给 top-k 起点，而不是全网格搜：`T_pass = Σ_L max(TC_L, D_L/BW) + T_comm_L`，再按 HBM 容量与 SLA 取最大 batch。

---

## 2. 优化阶梯：按 ROI 从小到大

从 e2e 出发，"先动什么"有稳定次序（外部证据，来自 agent trace 归纳）：

| 级 | 动作 | 典型收益 | 备注 |
|---|---|---|---|
| 0 | **删掉无用工作**（dead copy/memset、padding、多余同步） | 最高 ROI，通常改动最小 | 先做，且不改变数值 |
| 1 | **换并行/切分布局**（TP/EP/DP/CP、replica 大小） | 全局杠杆 | 用成本模型先验，再用实测确认 |
| 2 | **驱动级原语**（graph capture、async copy 提前、减少 launch） | 669→975 TPS（外部证据，+46%） | 普适、低成本 |
| 3 | **把通信融进计算** | 结构性收益最大 | 优先于"通信与计算并行" |
| 4 | **调现成 kernel 的参数**（tile/切分/调度选项） | 中等 | 比重写便宜得多 |
| 5 | **写新 kernel** | 只在有非对称优势时 | 厂商实现已接近带宽上限时通常不划算 |
| 6 | **把整层融成一个 persistent kernel** | 默认不做 | 只在"依赖细粒度 + 包络兼容"时成立；某些架构（如整层融合的加速器）例外 |

### 反模式（外部证据，两个平台都验证过）

- 把 norm / RoPE / output-proj 强行融进 attention、改 split-KV —— 无明显收益。
- "通信与计算并行" —— 在多个并发度上更慢；把通信融进计算才是对的。
- 重写厂商的 GEMM/attention/MoE —— 几乎总是输（厂商已在 78–100% 带宽）。
- 只抄厂商的指令编排、不抄它的寄存器计划 —— 这一条与本仓实测一致（见 `design-to-kernel.md` §6：测得为负的方向）。
- 按 roofline 给 kernel 排序后逐个优化 —— 会陷入 phase-ordering 局部最优；应并行探索多组边界方案。

---

## 3. 与 AMD 硬件的接合点

方法层到 AMD 硬件之间需要一张"判据 → 资源"的查表。本 skill 的分工：

- **判据 2/3 的资源上限**（CU/SIMD 数、wave 占用、VGPR/SGPR/AGPR、LDS 容量与带宽、MFMA 形状）见
  [`amd-hw-gates.md`](amd-hw-gates.md)。
- **判据 4 的同步原语与成本**（`s_barrier`、`s_waitcnt` 的 `vmcnt/lgkmcnt`、异步拷贝完成、last-arriver）见
  [`amd-hw-gates.md`](amd-hw-gates.md) §2 与 [`fusion-handoff-contract.md`](fusion-handoff-contract.md)。
- **边界契约怎么表达、怎么被证明**见 [`fusion-handoff-contract.md`](fusion-handoff-contract.md)。
- **哪些组合已经被验证过** 见 [`fusion-recipes-amd.md`](fusion-recipes-amd.md)。

> 判据的**权重**在 AMD 上会变：例如累加器落 AGPR 还是 tensor memory、LDS 容量是否够双缓冲、是否存在 XCD 分区与独立时钟域——这些会直接让"能融/不能融"的结论反转。查表时必须按 gfx target 分别取，不得跨代套用。
