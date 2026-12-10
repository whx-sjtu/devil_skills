---
name: amd-e2e-lowering
description: Lower an end-to-end inference workload onto AMD GPUs (gfx942 / gfx950 / gfx1250) by deriving fusion boundaries from e2e measurements instead of compiler heuristics — pricing every boundary by cost class (C0–C4) plus a communication axis, expressing each boundary as a resource-handoff contract, and gating it against AMD hard limits (LDS segments, TDM in-flight, register granularity, barrier budget) and cross-rank visibility rules (peer symmetric heap, tagged-pair stores, epoch fences, cross-generation reversals). Internal-only; it produces a lowering plan and runs nothing.
---

# AMD e2e → 算子 lowering

> **INTERNAL-ONLY.** 本 skill 由四个内部/外部来源合成，不得发布或安装到公开位置。
> 来源与证据边界见 [PROVENANCE.md](PROVENANCE.md)。**它不跑 GPU、不碰硬件、不执行测量**——它决定"边界画在哪、凭什么"，
> 采集/剖析分别交给 `mi355-profiling`、`rocprof-report`、`mi450-spmc-capture` 等 skill。

## 它解决的问题

从**端到端工况**出发，产出一份可施工、可验证、可回退的 **lowering plan**：

```
e2e 指标 (TPS@SLA / TPM/chip)
  → 归因（4 类结构性浪费）
  → 算子组图：每条边 = 搬移类 C0–C4 + 通信类
  → 五+一判据裁决：切 or 不切
  → 边界契约（布局 + 资源 + 同步 + 可见性 + 通信端点）
  → 组内 stage 设计与发射包络
  → 门禁（合法性 / 正确性 / 通信可见性 / 保真度 / 性能）
  → 闭环（何时重编译）
```

**它不做什么**：不替你选模型/并行策略的最终值，不写 kernel 代码，不宣布"融合一定更快"。
融合是**条件性**收益——本 skill 的价值是把这个条件写清楚并逐条验证。

## 四条不可违背的判据

1. **融合的收益来自消除边界成本，不来自"变成一个 kernel"。** 边界被异步/PDL 类机制压到 ~600 ns 后，剩余收益只存在于依赖是**细粒度而非 full barrier** 的边。
2. **边界能否融合，最终由"最优发射包络是否兼容"决定**（wave 数、寄存器预算、LDS 容量/段、占用、矩阵核模式）。包络冲突时，融合是负收益。
3. **判据必须来自真实引擎内的真实数据**；隔离 benchmark、随机输入、合成 shape 会系统性误导（见 [e2e-lowering-method.md](references/e2e-lowering-method.md) §L1/L5 的外部证据）。
4. **通信边界的正确形态是"写 + 计数/戳 + 等值等待"，不是"插入一个 collective 节点"。** 把它建模成 `(region, writer stage, poller stage, Space)`；
   融合的判据是"依赖能否表达成 per-tile counter / per-row stamp / per-token counter / generation barrier"。**不要按 ring/tree 估流量**——
   这些实现是 push-to-all，代价是 `N` 份写 + `N` 份读。见 [comm-fusion-amd.md](references/comm-fusion-amd.md)。

## 输入（缺一不可，缺则进"拒绝"分支）

| # | 必须明确 | 为什么 |
|---|---|---|
| 1 | **gfx target，且是确认过的**（`gfx942` / `gfx950` / `gfx1250`，含 stepping） | 三代的 LDS、TDM、累加器、barrier、wave 大小都不同；用错一代结论直接反转 |
| 2 | 工况：模型 / ISL / OSL / batch / 并发 / 精度 / 并行配置 / SLA | 同一 kernel 在不同工况下最优边界不同 |
| 3 | 引擎与可替换点（哪个 forward 函数、能否热替换并重捕图） | 决定实验吞吐，进而决定能否做够实验 |
| 4 | 真实数据分布（至少是生产采样） | MoE 路由、稀疏注意力、ReLU 零值都会改结局 |
| 5 | 可用的核实现（厂商库 / 自研 / DSL）与版本 | "重写 vs 调参"的选择依赖它 |
| 6 | 预算（GPU·小时、可接受的崩溃/重置次数） | 决定探索宽度与是否值得做第 5/6 级动作 |
| 7 | **通信拓扑与规模**：rank 数、单/多节点、link 类型、可用 collective 实现、peer 可达性 | 决定通信边能否融、以及资源上限（例：单节点 LSA、TP≤8、需全 grid 常驻） |

## 流程

### Step 0 — 固定工况与指标

钉死上表 7 项，写成一个可复现的工况卡；指标取 **TPS @ SLA** 或 **TPM/chip**。
**门禁**：任何人报告"变快了"，都必须能回到这张卡上比较。

### Step 1 — 在真实引擎内归因

把时间拆成四类浪费。AMD 上各自的识别信号：

| 浪费 | AMD 侧信号 | 查哪 |
|---|---|---|
| 发射/调度开销 | host dispatch 时间 ≫ kernel 时间；kernel 间 gap 明显 | §决策表 B / 时间线 |
| 无重叠 | HBM 空闲而 VALU 忙；TDM/async 未被 `s_waitcnt` 定位 | [amd-hw-gates.md](references/amd-hw-gates.md) §2 |
| 负载不均衡 | 活跃 CU ≪ 总 CU；尾部 CU 空转；wave 数非整数倍 | [amd-hw-gates.md](references/amd-hw-gates.md) §1 occupancy 行 |
| 搬运/缓存 | HBM 或 LDS 带宽打满；同数据被重复读 | 同上 §1 带宽行 |

**跨 rank 场景额外看一类**：通信未被计算掩盖 / 通信后重复落 HBM / 每 step 一次全量 peer 通信。
**门禁**：归因必须在真实请求 + 真实数据上做；用隔离 benchmark 归因视为无效。

### Step 2 — 建算子组图，给每条边定两类属性

节点 = 候选 stage（算子/融合块）；边 = 一个张量在片上的交接。
每条边有两个**正交**属性：**搬移类**（C0–C4）与**作用域类**（K）。

**搬移类**（不要先谈"融不融"，先定价）：

| 类 | 含义 | 默认结论 | AMD 执行手段 |
|---|---|---|---|
| **C0** Identity / Register | 每个 lane 已持有元素（允许消费者 K 置换，由另一操作数的读布局吸收） | **融，≈免费** | 寄存器改名；`v_perm_b32` 的字节重排 |
| **C1** Quad | 只在 lane 的 4 元组内重排 | **融** | DPP `quad_perm` + `cndmask`；无解时会降级 |
| **C2** CrossLane | GF(2) 线性跨 lane 置换 | **融，但要计入 `2·nreg+1`** | wave 私有 LDS 往返；无 `permlane32_swap` 时必走 LDS |
| **C3** LDS tile | 需要**块内其他 wave** 的数据（行列归约、转置给另一组 wave） | **只在 LDS 预算与带宽内融** | LDS 写 + barrier + 读；受段结构/bank/写带宽约束 |
| **C4** HBM | 不融合 | **切**，保留 kernel 边界 + 异步预取 | 跨 kernel 的边一律 C4 |

**作用域类**（决定同步原语与可见性，而不是搬移手段）：

| 类 | 作用域 | 能否同 launch 内融 | 执行手段 | 查哪 |
|---|---|---|---|---|
| **K-wave** | wave 内 | 是 | 寄存器 / LDS | 本文档 |
| **K-CTA** | 设备内跨 CTA | 是 | global（可选 uncached）+ device-scope mailbox / counter | [comm-fusion-amd.md](references/comm-fusion-amd.md) §1 |
| **K-rank** | 跨 rank | **只在"依赖能表达成计数/戳"时** | peer symmetric heap + tagged pair + 等值等待；或 generation barrier | [comm-fusion-amd.md](references/comm-fusion-amd.md) §1/§4/§5 |
| **K-host** | 需 host 可见 / 分配 / capture 禁忌 | 否 | 留 host 或独立 launch | 同上 §5.3 |

判定要点（可直接照做）：**有 producer/consumer 元素表才算得出 C0**，否则只能人工声明——而声明与算出的不符应报错。
`scope = none` 或 `grid` 的边**必须切**。细节与 schema 见 [fusion-handoff-contract.md](references/fusion-handoff-contract.md) §2/§6。

### Step 3 — 五+一判据裁决

对每条 C0–C3 / K-CTA / K-rank 的边逐条判定，任一不过就不融：

| # | 判据 | 通过条件 | 查哪 |
|---|---|---|---|
| 1 | 合法性 | 依赖可表达；无别名/竞态/越界；等待可证明 | [fusion-handoff-contract.md](references/fusion-handoff-contract.md) §4 |
| 2 | 利用率修复 | 合并后活跃 CU ≥ 总 CU × 目标占用，且原算子有 CU 空闲 | [amd-hw-gates.md](references/amd-hw-gates.md) §1 |
| 3 | 包络兼容 | wave 数 / 寄存器预算 / LDS / 占用 / 矩阵核模式不冲突 | 同上 §3（跨代反转） |
| 4 | 同步经济学 | 融合引入的 barrier < 保留边界的成本 | 同上 §2（`S_BARRIER` ≈11 cyc、cluster barrier 30–81 cyc） |
| 5 | 带宽饱和 | 生产者未打满带宽，提前取数才有净收益 | 同上 §1 |
| 6 | **通信合法性** | 每条跨 rank 边有完整四元组且过静态检查；分配 uncached 且 4 KiB 对齐；不用 collective 当 fence；整 grid 常驻前提成立 | [comm-fusion-amd.md](references/comm-fusion-amd.md) §1/§4/§5 |

**判据 3 是 AMD 上最容易翻车的一条**，因为 AMD 的"包络"是硬结构：LDS 按段分配、寄存器按 16(或 8) 粒度取整并决定 wave 数、wave 大小跨代不同（64 vs 32）。融合前**必须先把资源按粒度取整**再算 wave 数。

### Step 4 — 写边界契约

一条边 = 一份契约。最小 9 字段（其余可从这 9 项派生）；跨 rank 边再加  seasoning：`space` 与 `comm`。

```
prim+op/params   producer_table/consumer_table   store(vgpr|agpr|lds:<region>|global)+elem_bits
scope(wave|block|grid|none)   roles   sync.kind+counter+slack
barrier_phase(或 ANY)   resources 上界   lds.freed / lds.reused
[跨 rank]  space(scratch|peer)   comm{writer_stage, poller_stage, tag|counted, drain, exchange|concurrent}
```

**裁决顺序（照抄即可）**：算 `Movement → class` → 用 orient 搜索把中间结果压到 C0 → `scope=none/grid` 必切 → 逐 kernel 汇总 resources 与预算比 → 过合法性与等价检查。
完整 18 字段 JSON 形态、语义与坑见 [fusion-handoff-contract.md](references/fusion-handoff-contract.md) §6；通信四元组见 [comm-fusion-amd.md](references/comm-fusion-amd.md) §1。

**交接资源里最容易错的是 LDS，不是寄存器**：region 名是**字符串比较**（名字不一致即判不同存储）；`reused` 必须先 `freed`；环深/slot 代数与 barrier 相位绑定；且 LDS 决定占用但 per-CTA 固定，stage 契约改不了它。
**通信侧最容易错的是把"数据"与"就绪信号"分成两条 store**：能成对（payload+tag 同一条 8 B store）就不要分开；分开就必须显式 `s_waitcnt(vmcnt=0)` + `gpu.barrier()`，因为 workgroup release fence **不排 vmcnt**。

### Step 5 — 组内 stage 设计与发射包络

到这里才写 stage：tile 形状、wave 组织、寄存器预算（累加器落 VGPR/AGPR）、LDS 布局与别名、异步搬运、epilogue 写回目标。
**AMD 特有约束先过一遍**（详见 [amd-hw-gates.md](references/amd-hw-gates.md) §4，28 条）：
LDS 段与容量 → 双缓冲是否放得下；bank 映射与 pitch → 是否 32-way 冲突；TDM 在飞上限 → 多缓冲深度 ≤3/wave；
寄存器粒度 → wave 数悬崖；barrier 资源 → 能否同时活跃；矩阵核模式与数值 → 预算是否成立。
**通信侧**：peer 布置、tag/counter 布局、poll 批量（≤12 spec）、drain 点、co-residency 前提（见 [comm-fusion-amd.md](references/comm-fusion-amd.md) §6）。

### Step 6 — 五类门禁

| 门禁 | 内容 | 标准 |
|---|---|---|
| 合法性 | 契约/越界/等待/生命周期/别名 | 可判定项全部通过；不可判定项显式列为信任项 |
| 正确性 | 数值、race、graph capture 安全、deadlock | 与未融合基线同输入对比；"合法但不等价"必须单列（例如重排累加序导致逐位不完全相同） |
| **通信可见性** | 跨 rank 写后读是否被正确排序；分配是否 uncached；是否有假 fence（如用 collective） | 每条跨 rank 边能追到一条同步原语与一个 scope；单边失败必须整块降级 |
| 保真度 | 真实数据、真实 forward、同轮 A/B、时钟受控 | 无实测数据的融合结论一律标"未验证" |
| 性能 | e2e 指标 + 分族回归 | 同轮 A/B；族不变慢；改变行为只接受测得收益 |

**纪律**：一个性能声明必须带 code / binary / workload / environment / protocol / evidence；缺失 ≠ 零；"定义了但没采到"是第三种状态；实现不能自证。

### Step 7 — 闭环

工况漂移（ISL/OSL/并发/专家分布/硬件/拓扑）就要重编译。优先把测量做成高吞吐循环（热替换 forward + 重捕图），并区分"快速层"（方差小、迭代快）与"保真层"（真实分布，验证是否 hold up）。
**通信相关改动必须先过"全 rank 一致"**：任一 rank 不可行 → 全体回退，不能部分执行。

## 决策表 B — AMD 硬门禁（摘要）

完整 28 条见 [amd-hw-gates.md](references/amd-hw-gates.md) §4。最常改变结论的：

| 主题 | 事实（按 gfx 代） | 对边界的影响 |
|---|---|---|
| LDS 容量 | mi350 160 KB/CU、1280 B 粒度；mi400 每 WGP 384 KB 池、LDS ≤320 KB、6×64 KB 段 | "三段各双缓冲"可能直接放不下；mi400 上 producer/consumer 必须在**不同 64 KB 段**否则读带宽腰斩 |
| LDS 写带宽 | mi350 写 64/85/102 B/cyc ≪ 读 256 B/cyc | 以"写后读"交接的 stage（转置/staging）按写带宽设计，不能按读带宽 |
| bank 映射 | mi400 `Bank=ADDR[7:2]`，256 B 重复 | LDS tile 行跨度为 256 B 倍数 → 32-way 冲突（32 cyc/指令） |
| TDM 在飞 | 3/wave 到 XACK、6/SIMD；63 到完成 | 多缓冲深度 ≤3/wave；**环深必须 ≥ 在飞深度**，否则静默数据错误 |
| TDM 就绪语义 | `S_WAIT_TENSORCNT` 才是完成；XACK 只是描述符槽释放 | 不能用 XACK 当交接就绪判据 |
| TDM 限制 | 不能进 clause；`EXEC` 被忽略；`workgroup_mask≠0` 在 cluster 外 = hang/损坏 | 尾块不能靠 EXEC 关掉；cluster 内外不能复用同一描述符 |
| async 拷贝 | 一对 load 的 LDS 写可乱序；峰值 16 threads/cyc/SIMD-pair（半速） | 两个 async load 不得写重叠 LDS 区域；用 async 换 VGPR 会让该 stage 带宽上限减半 |
| barrier | WG ≈11 cyc；cluster 30–81 cyc；资源 mi300 32/CU → mi350 16/CU | 单 tile 计算 <≈50 cyc 时不要每 tile 一次 barrier；cluster barrier 不进内层循环 |
| 寄存器/累加器 | mi350 Arch+Acc ≤512/wave（各 ≤256）；mi400 无 AGPR、1024/SIMD、16-VGPR 块、>256 用 VGPR-MSB 且 TDM/地址寄存器只能用 V0–255 | 双累加器不是免费的第二寄存器堆；"大累加器 + 同 wave TDM"可能不可行 |
| 矩阵/数值 | mi350 的 2× 只来自新双-K opcode；F8F6F4 混合会落到 32 cyc；mi400 A0 的 FP8/FP4 半速、无 F4 opcode | 按峰值表切 stage 前先锁 opcode 与 stepping |
| 分区/时钟 | mi350 SPX/DPX/CPX 改变可见 XCD/CU/L2 通道；跨 XCD 普通 store/load 不保证一致 | "全设备 8 XCD"的结论只在 SPX 成立；跨 XCD 交接必须走规定的可见性序列 |

## 决策表 C — 配方速查（什么该融 / 该拆）

来源是内部 kernel zoo 的**结构证据**（无实测，见 [fusion-recipes-amd.md](references/fusion-recipes-amd.md) §0）。按类别：

| 类别 | 该融（边界在片内） | 该拆（边界回 HBM） |
|---|---|---|
| GEMM | epilogue：反量化/类型转换、mul+add、split/concat；prologue：norm+量化（需同 CTA 覆盖 A tile） | 跨 CTA 归约：split-K 的 reduce（独立 reduce kernel 或 atomic） |
| attention | 一次 KV 遍历内 QK^T→softmax→PV；RoPE 进 prologue；+residual | split-KV 的 partial/combine；plan/kernel/reduce 三段；**output projection 无融合证据** |
| MoE | stage2 内"GEMM 结果 × 路由权重"求和 | dispatch/combine、sorting、route map、scatter（默认拆） |
| norm | +前一个 residual add；+后一个量化 | 跨行块归约（必须单 CTA 行块内完成） |
| RoPE | norm→RoPE→KV cache 写（+量化）同 kernel | attention 主体另起 kernel 读 cache |
| top-k | 激活（softmax/sigmoid）+ top-k 同 kernel | top-k 与后续 indexer/logits 之间 |
| 通信 | 集合通信内部完成 norm/quant（RS→norm→quant→AG） | 单独再起 norm kernel（多两趟 HBM） |
| elementwise | 纯 elementwise 链只值一个 kernel、无需 LDS | — |

## 决策表 D — 通信边界

| 问题 | 结论 | 依据 |
|---|---|---|
| 用 ring/tree 建模？ | **不要**。实现是 push-to-all + 本地定序求和：`N` 份写 + `N` 份读 | [comm-fusion-amd.md](references/comm-fusion-amd.md) §3 |
| 用库 collective / NCCL 语义？ | 这些实现全部是 peer store 直写对端 symmetric heap，不是库 collective | 同上 §3 |
| 什么时候能融 | 依赖能表达成 per-tile counter / per-row stamp / per-token counter / generation barrier 之一 | 同上 §5.1 |
| 什么时候必拆 | ① 需一次全局 metadata 交换；② 输入格式要整体转换；③ 同步原语要求整 grid 常驻而 grid 不满足；④ 协议放宽为"可提前离场"导致资源不可复用 | 同上 §5.2 |
| 就绪怎么判 | 能成对（payload+tag 同一条 store）就不要分开；分开必须 `s_waitcnt(vmcnt=0)` + barrier | 同上 §2 |
| 用什么内存 | 跨 rank / 跨 XCD 必须 uncached（fine-grained）；`Space→cache modifier→分配类型` 三者同选 | 同上 §1.1 |
| 容量怎么估 | payload 的 **2×**（tag 同写）；4 KiB 页对齐、region 8 B 对齐 | 同上 §6 |
| 怎么给通信定价 | `N×bytes/link_bw + visibility_latency + sync`；无本机跨 rank 实测则**不给收益估算** | 同上 §7 |
| 能 pipeline 吗 | 不能跨 step：in-flight = 1 个 step，tag 每 step 清零 | 同上 §4.3 |

## 反模式

- **只抄指令编排、不抄寄存器计划**——这是本仓实测的负收益方向（同源文档 `design-to-kernel.md` §6）。
- **把融合当默认**：每一步都要有代价类与判据支撑。
- **用合成数据 autotune**：MoE 专家激活、稀疏注意力、ReLU 零值都会改结局。
- **按 roofline 排序后串行优化**：会陷入 phase-ordering 局部最优；并行探索多组边界方案。
- **跨代套用**：mi350 的事实不能当 mi450 用；三代只并列、不互推。
- **把"合法"当"等价"**：融合可能合法但数值不等价（重排累加序），必须单列门禁。
- **用 collective 当 fence**：graph capture 的 warmup 里 custom all-reduce 会跳过通信，那种 fence 是假的。
- **跨 rank 用 `s_barrier`**：barrier 只保证同 workgroup 到达，不能给跨 GPU 排序。
- **把数据与就绪信号拆成两条 store 却只加 fence**：workgroup release fence 不排 vmcnt。
- **对 peer buffer 用缓存内存 / free 后复用被 poll 过的 uncached 页**：前者读到旧值，后者 rank 间不一致。
- **假设通信可以跨 step pipeline**：tag 每 step 清零，in-flight 恒为 1。

## 拒绝条件（refusal is a result）

出现下列任一情况，**停止给方案**，输出"缺什么 / 为什么 / 补什么能闭合"：

1. gfx target 或 stepping 未确认；2. 无法在真实引擎内测量；3. 无真实数据分布；4. LDS/寄存器/占用无法建模；
5. 目标架构的异步搬运（如 gfx1250 TDM）不在契约模型覆盖内却要依赖它；6. 需要跨代推断才能得出结论；
7. **通信拓扑不可知**（rank 数、单/多节点、peer 可达性）；8. **要给出通信融合的收益估算但没有本机跨 rank 实测**——只能给结构性判断（省几趟 HBM / 几次 launch）。

## 产出物（lowering plan 的固定目录）

1. 工况卡（7 项输入）
2. 归因表（4 类浪费 + 通信项 + 证据指针）
3. 算子组 DAG + 每边搬移类与作用域类
4. 每边契约（9 字段 + 跨 rank 的 `space`/`comm`）+ 资源预算结算
5. 通信清单：每条跨 rank 边的四元组、同步原语、scope、drain 点、容量（2×）、失败降级路径
6. 门禁清单（5 类，含"未验证"标记）
7. opt-in 与回退路径（哪些改动默认关、如何回滚、如何全 rank 一致降级）
8. 信任项清单（哪些是假设、谁负责验证）

## 工具

- `scripts/boundary_budget.py` — **只做算术**：LDS 求和与段冲突、寄存器粒度→wave 数、barrier 数、环深 vs 在飞、TDM 写带宽配平，
  以及**通信预算**（payload 2× 容量、4 KiB 页对齐、poll 批量、in-flight、跨 rank 可见性前提）。
  它是筛查工具，**不是证明**：真正的裁判是寄存器分配器与语义验证器。
  ```bash
  python scripts/boundary_budget.py --self-test
  python scripts/boundary_budget.py --plan plan.json --gfx gfx950
  ```

## 参考索引

| 文件 | 内容 |
|---|---|
| [references/e2e-lowering-method.md](references/e2e-lowering-method.md) | 方法层：六层决策链、五判据、机制定价、ROI 阶梯、外部证据与数字 |
| [references/amd-hw-gates.md](references/amd-hw-gates.md) | 硬件门禁：三代硬限制/速率、同步机制、跨代反转、28 条"硬事实→边界" |
| [references/fusion-handoff-contract.md](references/fusion-handoff-contract.md) | 边界契约：C0–C4 定价、资源交接清单、可判定检查项、通用 schema、已知坑 |
| [references/comm-fusion-amd.md](references/comm-fusion-amd.md) | 通信边界：四元组模型、两种交接原语、push-to-all、同步协议、可融/必拆、资源契约、定价与失败模式 |
| [references/fusion-recipes-amd.md](references/fusion-recipes-amd.md) | 配方：28 条结构证据配方、按类别的融/拆规则、空白清单与反向清单 |
