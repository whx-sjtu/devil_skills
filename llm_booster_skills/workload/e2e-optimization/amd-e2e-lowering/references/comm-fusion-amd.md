# 通信边界：从"集合通信算子"到"写 + 计数 + 等值等待"三元组

> **来源**：`plugin_poc` `main@ed58917`（2026-11-14）的三条通算融合实现——
> `ops/dsv41_mono/kernels/mono/**`（单 kernel push-to-all）、`ops/mega_moe/**`（fused MoE dispatch/combine）、
> `csrc/gemm_fusion/sp_qkv/**`（SM fusion driver/ABI）；硬件侧来自 `amd-hw-gates.md` 的同步/内存序表。
> 每条结论带 `file:line`（相对 `plugin_poc` 根）。**本文件没有在任何 GPU 上复现过**；性能数字必须带 scope 引用。

## 0. 一句话

**通信不是要"插进图里的一个 collective 节点"，而是一条"谁写、谁读、在哪个 stage"的边，其正确性由
`(region, writer stage, poller stage, Space)` 四元组 + 一条同步原语决定。** 把这条边建模对，融合就变成
"消费者能不能在同一个 launch 里等到数据"的问题；建模错，得到的是静默数值错误而不是编译错误。

## 1. 边界的四元组模型

| 元素 | 取值 | 含义 | 来源 |
|---|---|---|---|
| `region` | 命名区域（11 个 mailbox region） | 每个 put/poll 必须命名；未命名访问、未声明 region 都是非法 | `mono/plan/check.py:49-101`；`mono/plan/peer_layout.py:18-44` |
| `writer stage` | stage id | 谁写 | `plan/trace.py:26-31` |
| `poller stage` | stage id | 谁读；**程序序必须晚于 writer** | `check.py:86-95` |
| `Space` | `SCRATCH` / `PEER` | 见下 | `plan/trace.py:21-23` |

### 1.1 Space 是强制映射，不是提示

```
SCRATCH → CM_DEV (SC1)   → 设备内跨 CTA（同 GPU，可越过 per-XCD L2）
PEER    → CM_SYS (SC0|SC1) → 跨 rank（跨 XGMI）
且底层分配必须 uncached（fine-grained），不能从普通池切
```

来源：`mono/device/ops.py:41-51`（`CM_DEV=16`、`CM_SYS=17`）、`mono/device/sync.py:110`（分派）、
`mono/runtime/uncached.py:5-8`（缓存内存在跨 XCD 时会命中 producer 的 L2 → 读到旧值）。

**这条是 lowering 的显式属性**：`Space → cache modifier → 分配类型` 三者必须一起选，不能只在 load/store 上加修饰符而分配还是普通池。

> ⚠ **跨代陷阱：`sc` 字段的语义会反转。** mi350（gfx950）的 load/store 用 `sc0=wave / sc1=group / sc2=device / sc3=system`，
> 但 **atomic 的 SC 是另一套解码**（`SC0` = 是否返回旧值、`SC1` = device/system）；mi400（gfx1250）改成
> `SCOPE 0=WGP / 1=SE / 2=DEV / 3=SYS`。**同一个 lowering 产物里的 `sc` 字段换代会指向不同语义**——
> 契约里必须把 scope 写成枚举名（`system`/`device`）并让后端负责编码，不要直接存数值。
> 来源：`amd-hw-gates.md` §2「缓存修饰（CDNA4）/（MI300）」行。

### 1.2 两种 progress 论证，必须显式声明

| 标注 | 含义 | 典型 |
|---|---|---|
| `exchange=True` | writer stage 自己也 poll（先 push 再等别人） | all-reduce |
| `concurrent=True` | split grid 的两个 role 各自跑不同 stage，程序序不排序它们，**progress 靠 co-residency** | 双 role 融合 |

来源：`check.py:34,79-85`（exchange）、`:13-19,36-38`（concurrent）。
检查器看不见 grid 事实，所以 `concurrent` 是**布局必须自己兑现的承诺**——这是通信融合最容易被漏掉的前置条件。

## 2. 两种交接原语（决定要不要 fence）

| 原语 | 形态 | 正确性依据 | 代价 | 来源 |
|---|---|---|---|---|
| **tagged pair** | payload + tag 在**同一条 8 B store** 里 | 看到 tag 就等于看到 payload，**不需要 drain / flag / fence** | 空间 = payload 的 **2×** | `sync.py:118-127`；`layout.py:24-29` |
| **plain word + 单独 flag** | 普通 store，再写 flag | **必须** `s_waitcnt(vmcnt=0)` + `gpu.barrier()` 再写 flag | 一次 drain + barrier | `sync.py:227-236` |

**为什么第二条必须显式 drain**：workgroup-scope 的 release fence 在 AMDGPU 的内存模型里**不排 vmcnt**（`sync.py:229-233`）。
这是"看起来加了 fence 其实没等"的经典坑。

**混用是静默数值错误**：上一步/上一 launch 残留的 plain word 可能正好等于本次 tag，poll 会把未到的 pair 当已到（`layout.py:24-29`）。

## 3. 集合通信的形状：push-to-all + 本地定序求和

**不是 ring，也不是 tree。**

- 每个 rank 向全部 `tp` 个目的地各写一份 partial（含自己），然后从自己的 buffer 读回 `tp` 份，按固定 rank 序在 fp32 累加再 round 到 bf16。
- 建模通信量要按 **`N` 份写 + `N` 份读**，不是一次 all-reduce。
- **求和顺序是数值契约的一部分**：改顺序 → 逐 bit 不同（`mono/device/ranks.py:20`、`v41/kernels/attn_post.py:28-32`）。
- reduce-scatter 只是"只 push 给 token owner"；all-gather 是"读回 N 份"。
- MoE 的 dispatch/combine 语义上是 all-to-all，实现同样是 peer store 直写对端 symmetric heap，**不是库级 collective**（`mega_moe/dispatch.py:540-574`、`mega_moe_stage2.py:253-276`；`ops/mega_moe/` 内无 `torch.distributed`/`all_to_all`）。

> ⚠ `lane_reduce_scatter` / `lane_all_gather`（`mono/device/ops.py:237-273`）**不是跨 GPU 通信**，只是 wave 内 64 lane 的寄存器配对交换（要求 n 为 2 的幂、offset ≤ 16）。别把它当集合通信原语。

## 4. 同步协议

### 4.1 step 开头顺序不可换

`step_begin` 一次 launch 干三件事（`step_begin.py:155-182`，docstring `:1-13`）：

1. 全 grid 清零**本 rank** 的 peer data（`CM_SYS` store）→ `s_waitcnt(vmcnt=0)` → `gpu.barrier()`；
2. 各 CTA 写 arrive flag（`CM_DEV`），CTA0 等满 `BLOCKS=256` 个 flag——保证本 GPU 的 zero 已全部落地；
3. **全 rank epoch fence**：每 rank 把 epoch 写进**每个** rank 的 tail `slot[rank]`，再轮询自己的 tail 直到所有 source 都到——保证所有 rank 都清完，才允许写本 step 的第一个 pair。

**不能用 TP collective 代替第 3 步**：graph capture 的 warmup forward 里，aiter 的 custom all-reduce 会**跳过通信**，那种 fence 是假的（`step_begin.py:6-12`）。

### 4.2 放行机制一览

| 机制 | 粒度 | 语义 | 来源 |
|---|---|---|---|
| epoch fence | 全 TP 组 / 每 step | 所有 rank 都完成上一步清理 | `step_begin.py:108-140` |
| CTA arrive 计数 | 单 GPU / 每 step | 本 GPU 的 CTA 全部到齐 | `step_begin.py:85-105` |
| per-(dest, tile) `TILE_READY` | tile | 消费者只等自己 tile 涉及的数据 | `mega_moe_stage1.py:150-171,612-620` |
| per-row `ROW_ARRIVED` stamp | token row | wire 级粒度，可只让一个 wave 做 acquire（`one_row_acquire`） | `mega_moe_large_m.py:1132-1135,2454-2473` |
| generation barrier | layer | 所有 CTA 关掉 GEMM2，最后一个 CTA 向 peers 发布 generation | `mega_moe_large_m.py:2935-2976` |
| per-token counter（`tok_done`） | token | 达到 `valid_routes × g2_n_blocks` 即 reduce；更快但破坏"等所有 rank"语义 | `mega_moe_large_m.py:3004-3009`；`mega_moe_config.py:219-226` |
| grid ticket + 每 WG flag | grid | combine 原语：atomic 取 ticket，WG 写 flag 到所有 peer，reducer 等所有 peer flag + `invalidate_l1` | `mega_moe_small_m.py:557-580,601-699` |

### 4.3 in-flight = 1 个 step

tag = `layer + 1`、每 step 清零 ⇒ 跨 step 的 pipeline/overlap 在语义上被排除（`mailboxes.py:1-11`、`step_begin.py:164-182`）；
host 侧 `StepCursor` 强制顺序，违反则整个 step 回落原生路径（`policy.py:171-219`）。

## 5. 边界规则：可融 vs 必拆

### 5.1 可融的判据（依赖能表达成"计数/戳"）

依赖只要能表达成 **per-tile counter / per-row stamp / per-token counter / generation barrier** 之一，通信就能留在同一 launch 内：

- all-reduce 融进产生 partial 的 kernel 尾部：push 在 `wo_b`/`down`，poll+sum 在同一 launch 的 `slice`/`reduce`，中间没有 launch 边界（`v41/kernels/attn_post.py:20-27`、`v41/kernels/moe.py:35-44`）。
- K1 一个 launch：`slice → norm → wqkv_a → gate → qkv → wq_b`；K2a+K2b 合成一个 launch（`layer_post.py:1-28`）。
- MoE：GEMM1→GEMM2 只等"喂它的那个 m-tile"的完成计数，不等整个 GEMM1（`mega_moe_large_m.py:2593-2613`）。
- MoE：combine 可融的原语 = 加权求和（`out[t] = bf16(sum_k f32(inp[t*topk+k]))`，`-1` 贡献 0）（`mega_moe_small_m.py:578-580`）。

### 5.2 必拆的判据（四条，都有注释动机）

| # | 判据 | 证据 |
|---|---|---|
| 1 | **需要一次全局 metadata 交换**（histogram/plan）→ 独立 `prepare` kernel，它是 "single synchronization edge" | `dispatch.py:1709-1711`；`mega_moe_prepare.py:3,43` |
| 2 | **输入格式要整体先转换**（persistent kernel 只读量化后的 FP8 行 → quant 单独 kernel） | `mega_moe_large_m.py:6,3623-3630` |
| 3 | **融合所需同步原语要求整 grid 常驻，而当前 grid 不满足**（2 CTA/CU、≤256 VGPR、半 160 KiB LDS） | `mega_moe_small_m.py:983-985` |
| 4 | **协议放宽为"提前离场"**（`tok_done`/`comb_tok_wait`）→ 该 runtime 不能把 payload arena 共享给别的 route | `mega_moe_v2.py:399-413`；`mega_moe_small_m.py:1677-1698` |

另外：**step 边界、层边界、step_meta** 也是必拆的（见 §4.1 / `v41/step_meta.py:1-9`）。

### 5.3 SM fusion 的边界判据

`sm_gemm_v1 → sm_ran_v3` 一对 kernel（capture 恰 2 node）覆盖 **fp8 split-K GEMM + Ulysses token↔head all-to-all + head 级 RMSNorm/RoPE/KV-index cache**：

- 进 kernel 的条件：**payload 恰好是上游的私有输出列块**（不需要 host 可见、不需要分配、不触犯 capture 禁忌）；
- 留 host 的：collective 调用、分配、host 可见状态、capture 禁忌；
- 稳态**无全局同步**：flag/tag/epoch 单边可自证（`sm_fusion_driver.cpp`、`sp_qkv/interface/sm_abi_v3.h`、`SP-QKV.md`）；
- world=4 单节点 LSA 是硬约束，跨节点无路径。

## 6. 资源契约（每 rank，示例为 TP4 / 48 行）

| 项 | 量 | 约束 | 来源 |
|---|---|---|---|
| symmetric peer buffer | ≈10.6 MiB（按 `peer_layout` 公式**手算**，非实测） | 每 region 8 B 对齐 | `mono/runtime.py:158-165`；`peer_layout.py:50-55`；`layout.py:11-19` |
| 分配对齐 | **4 KiB 整页** | `hipIpcGetMemHandle` 拒绝"小于 2 MiB 且非整 4 KiB 页"的 uncached 分配 | `hip_ipc.py:15,170-177` |
| step fence slots | `FENCE_SLOTS=8` × int64 | `1 <= tp <= 8` | `step_begin.py:43-45,151` |
| step state | `137` int64（EPOCH + MISSING + BLOCKS/2） | — | `step_begin.py:50-54` |
| 每次 poll 批量 | ≤ `POLL_MAX=12` spec | 受 live registers 限制 | `sync.py:20,190-191` |
| in-flight | 1 个 step | buffer 只装一份 partial | `mailboxes.py:1-11` |
| 执行模型 | `BLOCKS=256`（一 CU 一 CTA，**必须全 co-resident**）、`THREADS=512`、LDS 160 KiB | 违反则 spin 永远不前进 | `plan/execution.py:5-13` |
| 形状上限 | rows ≤ 48、topk ≤ 512、keys ≤ 1024、TP ∈ {2,4,8} | 不满足应整体拒绝 | `contract.py:159-162` |
| 生命周期 | 构造期 collective 建、**永不 `hipFree`**、只关远端映射 | 被 poll 过的 uncached 页复用后会 rank 间读到不一致 | `uncached.py:10-14`（sgl-amd-mono #76） |
| 堆对称性 | 同相对偏移跨 rank | 有硬断言 `tok_done is not heap-symmetric` | `mega_moe_small_m.py:108,1928-1934` |

## 7. 定价（estimate only）

```
t_comm ≈ N_write × bytes / link_bw + visibility_latency + sync_cost
融合净收益 ≈ 省下的 HBM 往返 (2 × bytes / hbm_bw) + 省下的 1 次 launch − 上面两项
```

- **唯一可引用的跨 GPU 可见性数字：gfx1250 上 uncached peer store 约 80–100 µs 才被 poller 看到**
  （`mono/runtime/uncached.py:58-61`；scope = gfx1250、单 launch step、docstring 追述）。
  **不是 MI355X 的数字**，也不能外推到别的代。
- 其余 µs 数字都是**同 GPU device-scope poll/调度改动**的相对增量，不是跨 rank：
  S=48 下 table 可用 5 µs（其中 3.3 µs 是 wave0 串行）、`ROUTE_COPIES=8` −0.5 µs、`RED_COLS=32` −1 µs、
  512 线程 spinning −1 µs、固定放置曾让 CTA 间差 64 µs（`moe.py:459-461,486-488`；`dims.py:35-37`；`moe.py:157-160,1196-1202`；`attention.py:590-594`）。
- **跨 rank collective 的绝对延迟 / 有效带宽 / GB/s：整个 `ops/dsv41_mono` 零命中 → `unknown`。**
- **XGMI 每链路带宽与延迟：`unknown`（待测），不得用 HBM 带宽或推断值替代。**

因此本 skill 的规则是：**没有你所在机器上的跨 rank 实测，就不许给"通信融合能快多少"的估算**，只能给出"省了几趟 HBM + 几次 launch"的结构性判断。

### 7.1 硬件侧：能用的锚点与明确查不到的项

**能当锚点的（kernel-wiki，experimental 标记，scope 均为单 device/agent，不是跨 GPU 实测）：**

| 锚点 | 值 | 代 | page-id |
|---|---|---|---|
| DEV-scope load 延迟 vs 普通 load | 319–347 cyc vs 101–105 cyc（≈3×） | mi400 | `mi400-reference-rates` |
| SCOPE_DEV atomic 速率 | 620–680 G/s | mi400 | `mi400-reference-rates` |
| atomic 速率 | 385–398 G/s | mi350 | `mi350-reference-rates` |
| HBM 读带宽 | 19.39 TB/s（mi400）vs ≈7.0 TB/s（mi350）vs 5.12 nameplate（mi300） | 三代 | `mi400/350-reference-rates`、`mi300-soc-topology` |
| MALL 延迟 | 544–553 cyc | mi350 | `mi350-reference-rates` |

**明文但不是互连带宽**：片内 L2↔fabric 是 B/cycle（mi300 1024 B/cyc/XCD、mi350 TCC–EA 读/写各 1024、mi400 仅 64 B 宽且勘误**明令不得换算 GB/s**）；
EA 的 per-target 分类里 "Remote Node = XGMI/UALink" 只有定性 "Very high"，**没有数字**。

**明确查不到（已检索 4 份本地 PDF 722 页 + MI400 三源，检索词记录在提取轨迹中）→ `unknown`：**
XGMI/UALink 每链路带宽与延迟、每 GPU 链路数与全连接拓扑、P2P 带宽/延迟、system-scope fence / acquire-release 成本、
system-scope atomic 语义与速率、跨 GPU probe/snoop 协议、uncached 路径带宽、in-network reduction、SDMA/RDMA。
**不得用 HBM 带宽或推断值替代。**

**集合通信硬件能力（决定"通信能否融"的硬件前提）：**

| 能力 | mi300 | mi350 | mi400 | 对 lowering 的影响 |
|---|---|---|---|---|
| cluster multicast | 无证据 | **明确无 TMA multicast** | 有：≤16 WG、同 SE、GL1 合并 ≤5× | **仅 intra-SE，不能当跨 GPU broadcast**——跨 rank 广播仍要靠 push-to-all |
| in-network reduction | 无页 | 无页 | 无页 | 不能假设交换机内归约 |
| 跨 XCD | 一致/Bypass（无 L2-L2 协议） | 同 | 同 + `MEM_ORDERED` 已取消、barrier 未定义为 fence | 跨 XCD 排序只能靠显式 scope 序列 |

> **一个结构性推论**：mi400 的 HBM 读 19.4 TB/s vs mi350 7.0 TB/s ≈ 2.8×，而互连带宽没有对应的公开数字。
> 因此**同一套集合通信结构在新代上占的 e2e 时间比例会显著下降**——"通信融合"的收益结构会随代变化，不能沿用上一代的结论。

## 8. 失败模式（精选，全部有注释出处）

1. **单边关掉融合 → 对端 GPU 永久 spin**；所有跨 rank 决策必须先 CPU 组一致（`consensus.py:4-8,14-36`）。
2. **poll 循环被编译器改坏**：Triton 3.7 曾把 poll 编成"唯一重载的 lane 被 mask 掉"→ 永久 spin；wait 全部走 FlyDSL（`step_begin.py:10-12`）。
3. **缓存内存跨 XCD 读到旧值**（`uncached.py:5-8`）；**release fence 不排 vmcnt**（`sync.py:229-233`）。
4. **uncached 页 free 后复用 → rank 间不一致**（`uncached.py:10-14`）→ 永不 free。
5. **plain word 与 tagged pair 混放 → 把未到的当已到**（`layout.py:24-29`）。
6. **用 TP collective 当 fence 是假的**（graph warmup 跳过通信，`step_begin.py:6-12`）。
7. **co-residency 前提**：spin wait 只有被等的 CTA 在跑才前进；CU 数不同的 GPU 被 runner 拒绝（`execution.py:5-8`）。
8. **spinning 抢带宽**：只让 wave 0 poll 再 `gpu.barrier()`（`attention.py:590-594`）。
9. **两个 peer buffer 实现合并 = 静默数值错误**（不是 import 失败，`peer_memory.py:108-119`）。
10. **地址在 kernel 里算错**：queue word 偏移必须 host 算好当常量传入（LLVM IR 对、ISA 错的实例，`queue.py:7-11`）。
11. **ABI 演进的教训**：SM fusion 四轮 r19→r23 里**结构体与 `SM_ABI_VERSION=3` 一字未变**，变的都是编译期几何/布局/开关
    （r19 建 ABI v3 + per-comm ERR/STEP + tag；r20 MP64 + 单 push 形状 + 强制 RX_BYPASS；r22 MP128 + RX3 + B_QUAD；
    r23 MP256 + SM_ITERS + BN128 **实测亏→回退**）。→ 通信契约应把"几何"放编译期常量、把"协议"放布局级，别把两者混进 ABI。

## 9. 给 lowering 的可执行规则

1. **每条通信边写成 `(region, writer stage, poller stage, Space)`**，并对它跑"未命名/未声明/space 不符/非 writer 写/
   自读未声明 exchange/poll 早于 write 未声明 concurrent"六条静态检查。
2. **`Space → cache modifier → 分配类型` 三者同选**；只加修饰符不改分配是错的。
3. **先选交接原语再选粒度**：能成对（payload+tag 一条 store）就不要"数据+单独 flag"；用后者必须显式 `s_waitcnt(vmcnt=0)` + barrier。
4. **容量按 2× 估**（payload + tag），并按 4 KiB 页与 8 B region 对齐取整。
5. **建模通信量按 `N` 份写 + `N` 份读**（push-to-all），不要按 ring/tree 估。
6. **把"整 grid 常驻"写成合法性条件**：不满足就拆，而不是指望 spin 能前进。
7. **显式建模 step/epoch**：in-flight = 1、step 开头清零、跨 step 不重叠；用一个 `step_begin` 伪算子表达，且不要用 collective 实现 fence。
8. **失败语义是一等公民**：整块拒绝 + 全 rank 一致降级（先 CPU 组 `group_agree`，任一 rank 不行则全体回退）；产物要能表达"这个融合可被整体 fallback"。
9. **没有本机跨 rank 实测就不给通信性能估算**，只给结构性判断（省几趟 HBM、省几次 launch）。
