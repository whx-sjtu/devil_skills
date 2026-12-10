# AMD 硬件门禁表（gfx942 / gfx950 / gfx1250）

> **来源**：`MI_Kernel_Agent/skills/kernel-wiki`（INTERNAL-ONLY；全部经 `scripts/query.py` / `get_page.py` 检索，page-id 可复核）。
> **arch 映射**：`mi300` = gfx942 / MI300X · `mi350` = gfx950 / MI355X·MI350X · `mi400` = gfx1250 / MI450·MI430。
> **不得跨代套用**：本文只并列三代，不互相推导；wiki 没有的写 `unknown`。
> confidence 字段照抄 wiki 原值（source-reported / experimental / inferred），未自行升级。
>
> **怎么用这张表**：先读 **§4「硬事实 → 边界禁止/允许」**——它是 [`e2e-lowering-method.md`](e2e-lowering-method.md) 判据 2/3/4 的查表入口；
> 需要复核具体数值时再回 §1/§2；任何"把某一代的设计搬到另一代"的方案，必须先过 §3 的跨代反转检查。

---
# AMD kernel 融合边界与算子设计的硬件硬事实（kernel-wiki 只读提取）

> 单一数据源：`MI_Kernel_Agent/skills/kernel-wiki`，全部经 `scripts/query.py` / `scripts/get_page.py` 取得（检索记录见 §5）。
> confidence **照抄页面字段**（source-reported / experimental / inferred / cross-checked），未自行升级；`experimental (M)` 表示该行是页面自带实测行、页面 confidence 仍是 experimental。
> `mi300` = MI300X(MI300A) / CDNA3；`mi350` = gfx950 = MI355X/MI350X / CDNA4；`mi400` = MI450/MI430 / gfx1250 / CDNA4-GFX12。
> **mi350 的事实不当 mi450 用**；两代只并列、不互推。wiki 没有的写 `unknown`。

## 1. 硬限制与速率表

| 项目 | 值 | arch | page-id | confidence |
|---|---|---|---|---|
| CU/SIMD 布局 | 4 SIMD/CU，16 lanes/SIMD，wave64，8 wave slots/SIMD、32 waves/CU | mi300 | mi300-soc-topology | source-reported |
| XCD/封装 | MI300X：4 AID、8 XCD、38 CU/XCD（304 CU）；L2 4MB/XCD、16 通道；8 HBM stack | mi300 | mi300-soc-topology | source-reported |
| CU/SIMD 布局 | 4 SIMD/CU，wave64，8 wave slots/SIMD；每 XCD 36 物理/32 active CU；8 XCD → 256 active CU/封装 | mi350 | mi350-arch-topology, mi350-arch-cp-spi | source-reported |
| barrier 资源 | 32/CU；named barrier 64/CU（粒度 4） | mi300 | mi300-occupancy-resources | source-reported |
| barrier 资源 | 16/CU；bulky flag 1/CU | mi350 | mi350-arch-cp-spi | source-reported |
| WGP 组成 | WGP = 2 CU = 4 SIMD32；256 active WGP/socket = 512 CU = 1024 SIMD；17 物理/16 active WGP/SE | mi400 | mi400-soc-topology | source-reported |
| wave 大小/槽 | wave32 only；16 wave slots/SIMD（另处写 0..9，C2 冲突未决） | mi400 | mi400-soc-topology, mi400-occupancy-resources | source-reported |
| Workgroup/cluster | 32 WG/WGP、1024 work-items/WG；cluster ≤16 WG（同 SE，每 WG 独占一 WGP）；单-wave WG 不占 32 上限且不分配 barrier | mi400 | mi400-occupancy-resources | source-reported |
| VGPR 预算 | 512/SIMD，分配粒度 16 | mi300 | mi300-occupancy-resources | source-reported |
| VGPR 预算 | 512/SIMD，粒度 8；Arch VGPR ≤256 + AccVGPR ≤256，wave 合计 ≤512 | mi350 | mi350-arch-registers-occupancy, mi350-isa-register-resources | source-reported |
| VGPR 预算 | 1024/SIMD = 64 block × 16 VGPR，粒度 16；单 wave ≤1024；无 Dynamic VGPR | mi400 | mi400-occupancy-resources | source-reported |
| SGPR | 表列 1024/SIMD、128/wave，另表 112/SIMD，两表冲突，不能精确建模 occupancy | mi350 | mi350-arch-registers-occupancy | source-reported |
| SGPR | 固定 106 + 16 TTMP/wave → 降 SGPR **不**提升 occupancy | mi400 | mi400-occupancy-resources | source-reported |
| LDS 容量/粒度/bank | 64KB/CU，512B 粒度，32 banks | mi300 | mi300-occupancy-resources | source-reported |
| LDS 容量/粒度/bank | 160KB/CU（另一表写 126KB，冲突保留），1280B 粒度且对齐，64 banks × 640 DWORD × 4B | mi350 | mi350-arch-lds, mi350-isa-register-resources | source-reported |
| LDS 池（WGP） | 384KB 共享池 = LDS 0–320KB + WGP$ ≥64KB；按 64KB 段划分；6 segments × 64KB；64 banks，`Bank=ADDR[7:2]`；per-WG 分配粒度 2KB（Perfmon 1KB 冲突） | mi400 | mi400-occupancy-resources, mi400-lds-gl0 | source-reported |
| LDS 读带宽 | 256 B/cycle/CU（两 SIMD pair 各 128） | mi350 | mi350-arch-lds | source-reported |
| LDS 写带宽 | 64/85/102 B/cycle/CU（dword×1/2/4，**未**随读翻倍） | mi350 | mi350-arch-lds | source-reported |
| LDS 实测带宽 | 读 b128 247.8 / b64 230.8 / b32 115.4；写 b32 62.5 / b64 84.4 / b128 78.0 B/cyc/CU | mi350 | mi350-reference-rates | experimental (M) |
| LDS 带宽（per WGP） | 单 pipe 上限 b128 256.1、b32 128.0、st128 170.9 B/clk；两 pipe 各在**不同** 64KB 段 → b128 512.1、st128 341.4；同段只有单 pipe 量 | mi400 | mi400-reference-rates, mi400-soc-topology | experimental (M) |
| LDS bank 冲突 | 最坏 32-way 同 bank = 32 cycles/wave-instruction；冲突按 pipe 串行；跨段只让两 pipe 重叠、不让单条指令变短 | mi400 | mi400-reference-rates, mi400-occupancy-resources | experimental (M) |
| LDS atomic | F32 add 1 单元/CU，`DS_ADD_F32` repeat 96；Int32 32 单元 | mi350 | mi350-reference-rates | experimental (SR) |
| TD→LDS / async 峰值 | TD→LDS 总线 128B；async load/store 峰值 16 threads/cycle/SIMD-pair（半速） | mi350, mi400 | mi350-arch-lds, mi400-async-multicast-paths | source-reported |
| TDM 在飞上限 | 每 wave 3 op 到 XACK、63 到完成；每 SIMD 6 到 XACK；TDM 不占 XCNT | mi400 | mi400-tdm-sync | source-reported |
| TDM 实测速率 | 单 stream ≈186–204 cyc/op（codegen 变体 ≈134）；每 WGP 上限 ≈250 B/clk；4×16KB 251.8 B/clk（≈604 GB/s @2.40 GHz） | mi400 | mi400-reference-rates | experimental (M) |
| 矩阵 dtypes | FP16/BF16 2048、F8/INT8 4096、TF32 1024（DOT4）、INT4 4096、F6/F4 N/A、DGEMM FP64 256 FLOP(IOP)/cyc/CU（取自 mi350 页的 MI300X 对比列） | mi300 | mi350-arch-compute-mfma | source-reported |
| 矩阵 dtypes | FP16/BF16 4096、F8/INT8 8192、F6/F4 16384、TF32 删除、DGEMM 128；**2× 仅新双-K opcode**；F8F6F4：A/B 任一为 F8 → 32 cyc，否则 16 | mi350 | mi350-arch-compute-mfma | source-reported |
| 矩阵 dtypes | WMMA repeat：F16 16x16x32=8；FP8/BF8 16x16x64=4；16x16x128=8；F8F6F4 16x16x128 FP4-only=4 / 含 FP6/FP8=8；IU8 16x16x64=16；F32 16x16x4=16；F64 n/a | mi400 | mi400-reference-rates | experimental (SR/M) |
| 矩阵实测吞吐 | F16/BF16 4.39 PFLOPS、FP8/BF8 16.15、F8F6F4(FP4) 30.69、F32 0.295（B0 单 SKU） | mi400 | mi400-reference-rates | experimental (M) |
| 累加器位置 | AccVGPR AV0–255；ACC/ACC_CD 选 A/B/C/D 池；F8F6F4 输入 F8=8/F6=6/F4=4 VGPR，16×16 输出 4 F32、32×32 输出 16 | mi350 | mi350-isa-register-resources, mi350-isa-mfma-layouts | source-reported |
| 累加器位置 | WMMA 累加器在 vdst VGPR；>256 用 VGPR-MSB（替代 MI300 的 ACCUM_OFFSET/ACCUM VGPR）；TDM VADDR3-4 / VBUFFER RSRC **只能用 V0–255** | mi400 | mi400-occupancy-resources | source-reported |
| vL1D | 32KB、128B line、4 tagram、64 ways、4 lookup/cycle；client↔TCP 各 64 B/cyc | mi300/mi350 共用 | mi350-arch-vector-l1 | source-reported |
| WGP$ / GL2 line | WGP$ ≥64KB（384KB 池的一部分）；GL2 line 256B、1MB/channel、96 channel/4 XCD、192MB/封装 | mi400 | mi400-soc-topology, mi400-reference-rates | source-reported |
| L2 | 4MB/XCD、16 通道、128B line；client→TCC 读 2048 B/cyc 聚合、写 1024 B/cyc | mi350 | mi350-arch-l2-paths | source-reported |
| HBM | MI350X HBM3Gen2 288GB、名目 8192 GB/s；实测读 ≈7.0 TB/s、写 6.0–6.2、copy 5.4–5.8 | mi350 | mi350-arch-topology, mi350-reference-rates | source-reported / experimental (M) |
| HBM | 12-stack HBM4；wiki **无名目带宽**；实测读 19.39 TB/s、写 18.97、copy 17.61（8GiB 随机数据） | mi400 | mi400-soc-topology, mi400-reference-rates | source-reported / experimental (M) |
| 延迟 | LDS 55.5 cyc；global L1 128.5–132.5 / L2 216–222 / MALL 544–553 / HBM 899–905 cyc | mi350 | mi350-reference-rates | experimental (M) |
| 延迟 | LDS dep repeat B32/B64 ≈52、B96/B128 ≈58；global load→XCNT 46（store 55）、LOADcnt 68；store commit ≈300；WG barrier ≈11；cluster barrier ≈30–81 | mi400 | mi400-reference-rates, mi400-instruction-latency | source-reported / experimental |
| 时钟/计时器 | 实测 SCLK 2372 MHz；`s_memtime` 跟 SCLK、`s_memrealtime` 固定 100 MHz；rocprofv3 `GRBM_GUI_ACTIVE`/8 XCC ≈2.41 GHz | mi350 | mi350-reference-rates | experimental (M) |
| XCD 分区 | SPX=8 XCD 当作一个逻辑设备；DPX=4、QPX=2、CPX=1（mi_gpu_spec.yaml）；CPX 可见 CU/L2 通道更少；GRBM 计数跨 8 XCD 求和须 /num_xcd | mi350 | mi350-bottleneck-triage | inferred |
| 计时器（mi400） | in-kernel REALTIME 100 MHz、`s_get_shader_cycles_u64`、event timer 三者互校 | mi400 | mi400-reference-rates | experimental (M) |
| 依赖计数位宽 | VM_CNT 6bit、LGKM_CNT 4bit、EXP_CNT 3bit（unused） | mi350 | mi350-isa-waitcnt-hazards | source-reported |
| 依赖计数位宽 | LOADcnt/STOREcnt/DScnt/ASYNCcnt/TENSORcnt/XCNT 6bit、KMcnt 5bit | mi400 | mi400-reference-rates | source-reported |
| occupancy 悬崖 | mi350：`v_alloc=8·ceil(v/8)`，`waves≤min(8, floor(512/v_alloc))`/SIMD —— v=64→8、v=65→7（算术上界，非规范公式） | mi350 | mi350-arch-registers-occupancy | source-reported (inferred) |
| occupancy 悬崖 | mi400：`floor(64/ceil(v/16))` waves/SIMD，但被 C2 槽位上限 10 或 16 截断；5 waves/SIMD 目标需 ≤192 VGPR | mi400 | mi400-occupancy-resources | source-reported (inferred) |

## 2. 同步/异步机制表

| 机制 | 语义 | 成本/约束 | arch | page-id |
|---|---|---|---|---|
| `S_BARRIER`（workgroup） | 等整个 group（含尚未创建的 wave）；**不自动清 memory counter**；不是跨 WG/host fence | 保护未完成访存须在 barrier 前正确 `S_WAITCNT` | mi350 | mi350-isa-waitcnt-hazards |
| `S_BARRIER_SIGNAL`→`WAIT` | 到达后放行 | ≈11 wait states（signal→其它指令 0） | mi400 | mi400-instruction-latency |
| cluster barrier | Bar# −3，同步 cluster 内所有 WG | ≈30（WGP0）–81（WGP8）cyc，非线性；非 cluster 时 barrier 指令变 NOP | mi400 | mi400-occupancy-resources, mi400-instruction-latency |
| `S_WAITCNT` vmcnt/lgkmcnt | 等待计数 **≤ 阈值**，可在长延迟请求后先做无关工作再等 | VM 6bit/LGKM 4bit；SMEM 与 FLAT 必须零目标（乱序）；FLAT 同时占两个计数 | mi350 | mi350-isa-waitcnt-hazards |
| MFMA 依赖间隔 | 普通 VALU 写 VGPR→MFMA 读 2；同 C 精确累加可 0，A/B 依赖 3；CMPX→MFMA 4；WAR 亦存在 | 矩阵表有合并单元格/缺口，不能输出万能 NOP 数 | mi350 | mi350-isa-waitcnt-hazards |
| TDM 完成 | `S_WAIT_TENSORCNT` 等 TENSORcnt；**XACK≠数据已进 LDS** | 同 wave TDM 互相有序；跨 wave、与其它访存类型无序 | mi400 | mi400-tdm-sync |
| TDM 发射限制 | 3/wave、6/SIMD 到 XACK；63/wave 到完成；超限不能 issue | **不能出现在 clause 中**；`EXEC` 被忽略（EXEC==0 也执行） | mi400 | mi400-tdm-sync, mi400-tdm-programming |
| D# `atomic_barrier_enable` | 完成后向 LDS 地址发 `DS_ATOMIC_ASYNC_BARRIER_ARRIVE`（64-bit 对齐，低 3 位零） | 保持同 wave 描述符之间顺序 | mi400 | mi400-tdm-programming |
| async global↔LDS | ASYNCcnt；对 global 有序，**对 LDS 可乱序（一对 load 之间也乱序）**；done 顺序有保证、落盘顺序没有 | 重叠 LDS 目标无定义；LDS 越界写直接丢弃 | mi400 | mi400-async-multicast-paths, mi400-memory-ordering-barriers |
| async 峰值 | 16 threads/cycle/SIMD-pair，且受总线宽度限制 | 相当于 32-lane 全速的一半 | mi400 | mi400-async-multicast-paths |
| cluster multicast（last-arriver 式） | M0[15:0] 指向广播 WG；同数据须同 M0，否则不合并；超时后未请求者另发请求；只通知发起 wave，其它 wave 靠 barrier/atomic | GL1 最多合并 **5** 个请求 → 最多 5× 放大；multicast **强制 miss WGP$** | mi400 | mi400-async-multicast-paths |
| 跨 wave 顺序 | 不同 wave 之间无任何隐式顺序 | 每种访存只在同类型内按发射序，类型之间完全乱序 | mi400 | mi400-memory-ordering-barriers |
| store 完成域 | `S_WAIT_STORECNT 0` 只在 SCOPE 指定层级可见：0=WGP、1=SE、2=DEV、3=SYS | scope 0 的 WB/INV 是 NOP 但仍付 counter 往返；spill/fill 可用窄 scope 提前 ack | mi400 | mi400-memory-ordering-barriers, mi400-cache-scope-temporal-hints |
| 缓存修饰（CDNA4） | load/store：SC[1:0]=0 wave / 1 group / 2 device / 3 system + NT | atomic 的 SC 语义不同（SC0=是否返回旧值，SC1=device/system，NT=allocate 策略） | mi350 | mi350-isa-memory-ordering |
| 缓存修饰（MI300） | TCP read 在 Device/System scope 强制 miss；GL2 在 Device+SPX/DPX、System scope bypass；**atomic 所有 scope bypass** | forced-miss 命中 dirty line 先 writeback 再 invalidate | mi300 | mi300-cache-policy |
| WMMA 软件 hazard（MI450） | XDL→XDL：F16/BF16 5、FP8 16x16x64 2、16x16x128 4、IU8 9 个 V_NOP；XDL→VALU：4/1/3/8；关 coexec 降为 1 | 要求的是**距离**，独立 VALU 指令可免费填充；漏了是正确性错误 | mi400 | mi400-wmma-hazards |
| WMMA hazard（MI430） | 同一张表按 16-Pass/32-Pass 组织，多为**硬件 stall**（等价 9/17 V_NOP），无 coexec-disabled 缓解列 | 与 MI450 不是同一模型，不能共用“软件补 NOP”假设 | mi400 | mi400-wmma-hazards |
| `s_sleep` forever | 前必须 `s_wait_xcnt 0` | 否则可能永不唤醒（**A0 与 B0 都有**） | mi400 | mi450-isa-a0-errata |
| SMEM | 即使访问同一地址也乱序 | 只能用 `S_WAIT_KMcnt ≤ 0`；scalar cache 与向量 cache 不 coherent | mi400 | mi400-memory-ordering-barriers |

## 3. 跨代差异（会让决策反转的）

| 维度 | mi300 | mi350 | mi400 | 对融合的影响 |
|---|---|---|---|---|
| LDS 组织 | 64KB/CU、512B 粒度、32 banks | 160KB/CU、1280B 粒度、64 banks、单 WG 可请求全部 160KB | 每 WGP 384KB 池、LDS ≤320KB、2KB 粒度、6×64KB 段、64 banks | 同一个“三段各双缓冲”设计在 mi300 先破；mi400 必须把 producer/consumer 放到不同 64KB 段才能拿 512 B/clk |
| 累加器 | AccVGPR（与 Arch VGPR 合计 512/wave） | AccVGPR ≤256 + Arch ≤256，合计 512/wave，粒度 8 | 无独立 AccVGPR；VGPR 1024/SIMD、16-VGPR 块、≤1024/wave，>256 走 VGPR-MSB | 双累加器融合在 mi300/mi350 撞 512/wave；在 mi400 撞 16-块粒度与 2 waves/SIMD 悬崖，且 >256 VGPR 与 TDM/buffer 寻址冲突 |
| wave 大小 | wave64 | wave64 | wave32 only | 同一 tile 的 lane 映射、尾块处理、warp-specialization 粒度都要重写 |
| TDM | 无 | 无（只有 global→LDS 直接搬运指令；完成/跨 wave 可见性语义 wiki **未给**，且该页明确拒绝移植 MI400 TDM 模型） | 有：1–5D 描述符、EXEC 忽略、TENSORcnt 完成计数 | “异步 stage 边界”只在 mi400 成立；mi350 的 global→LDS 必须显式同步、不能承诺跨 wave 可见 |
| cluster / CTA pair | wiki 未提供 | wiki 未提供 | cluster ≤16 WG、同 SE、每 WG 独占 WGP；multicast ≤5× 放大 | 多 WG 广播共享 A/B 的融合只能在 mi400 做；mi300/mi350 只能靠 L2 重用 |
| barrier 资源 | 32/CU + 64 named/CU | **16/CU** | 16 named/WG + 64 pool/WGP；单-wave WG 不占 | 依赖 >16 个 barrier 的 mi300 编排移植到 mi350 直接不可用；mi400 的 WG 数受 `floor(64/NumNamedBars)` 限制 |
| 矩阵峰值 | FP16 2048、F8 4096、TF32 有、F6F4 无 | FP16 4096、F8 8192、F6F4 16384，但**仅新双-K opcode**；TF32 删除 | WMMA repeat 8/4/8/4/16/16；FP4 实测 30.7 PFLOPS | 以“2×”为前提的融合预算在 mi350 沿用旧 shape 会掉回一半；mi300 的 TF32 融合在 mi350 无对应 kernel |
| FP8 数值 | — | F8F6F4 条件周期（任一操作数 F8 → 32 cyc） | B0 FP8 WMMA 中间累加 mantissa 17→13 bit；A0 的 FP8/FP4 只有半速且无 F4 opcode | 跨 stepping 的“数值等价”与“FP4 融合 GEMM”前提都会反转 |
| SGPR | 进占用账（表列 112/SIMD、8 粒度） | 两表冲突，不能精确建模 | 固定 106+16，**不是** occupancy 杠杆 | “省 SGPR 换 occupancy”在 mi400 无效，在 mi300 成立 |
| L1/WGP$ | 32KB vL1/CU | 32KB vL1/CU | 384KB 池内 WGP$ ≥64KB（某分区点可为 256KB） | 复用 tile 的容量假设要按分区后的 WGP$ 实际大小重算 |
| L2/HBM | 4MB/XCD、名目 5120 GB/s | 4MB/XCD、名目 8192 GB/s、实测读 7.0 | GL2 256B line、1MB/ch、96ch/4XCD；HBM4 实测读 19.4 | 按名目值划分 stage 在 mi350/mi400 都会高估；跨代不是同一 roofline |
| 分区/时钟 | SPX/DPX/CPX 改变可见 XCD、L2 通道与 GL2 bypass | SPX = 8 XCD 单逻辑设备，GRBM 须 /8；无 per-XCD 独立时钟域明文 | — | 同一融合设计在不同 partition mode 下带宽/占用结论可能反转 |
| occupancy 粒度 | 512/VGPR，粒度 16 | 512/VGPR，粒度 8，≤8 槽/SIMD | 64×16-VGPR 块，槽位 10 或 16 未决 | 用错粒度会差整整一个 wave |

## 4. 对融合边界的直接约束

每条 = 硬事实 → 它禁止/允许的边界。**默认认为“合进一个 kernel/一个 stage”是免费的，以下逐条推翻。**

1. **LDS 容量（mi350 160KB/CU，1280B 粒度）** → 两个 stage 的交接 buffer 要按 1280B 向上取整后再相加；若 A 输出 64KB + B 输入双缓冲 2×48KB = 160KB，已无空间，第三段必须拆出去或改 global 中转。**禁止**“三段串接且每段双缓冲”的边界设计。
2. **LDS 容量（mi300 64KB/CU）** → 同一个双缓冲设计在 mi300 上更早破裂（例：27KB/WG 时只能 2 WG/CU，见页面算例）。跨代复用同一 tile 尺寸时，mi300 段必须单独重算。
3. **LDS 池的 64KB 段结构（mi400：LDS 0–320KB、WGP$ ≥64KB、6 段）** → 分配 320KB LDS 后 WGP$ 只剩 64KB；**依赖 WGP$ 命中的 stage 与吃满 LDS 的 stage 不能共存**。且 producer ring 与 consumer tile 必须落在**不同 64KB 段**（地址 `ADDR[18:16]`），否则两 LDS pipe 无法并行，期望的 512 B/clk 读只剩 256（−50%）。
4. **bank 映射（mi400 `Bank=ADDR[7:2]`，256B 重复）** → LDS pitch 取 256B 整数倍（如 64×4B 行）会让全 lane 同 bank，代价 32 cycles/wave-instruction（正常 1）。**禁止**让融合 stage 的 LDS tile 行跨度为 256B 倍数；用 TDM `pad_interval/pad_amount`（两者须同为零或同非零；direct-copy 要求 pad 间隔 ≥128B）或手工 swizzle。
5. **TDM 在飞上限（3/wave、6/SIMD 到 XACK；63 到完成）** → 一个融合 stage 想“发 N>3 个 TDM 再统一等”硬件根本 issue 不出；**多缓冲深度 ≤3/wave**。实测 ring=2、depth=3 时有 7–8% 字错——**ring 深度必须 ≥ 在飞深度**，否则边界不安全（静默数据错误，不 hang）。
6. **TDM 的 XACK 语义** → `S_WAIT_TENSORCNT` 等到的是“完成/数据可读”，XACK 只表示描述符槽释放；**禁止**用 XACK 级信息（不可见）做融合边界的就绪判据。
7. **TDM 跨 wave 无序** → 跨 wave 的 producer/consumer 边界必须 barrier 或 atomic（如 D# 的 atomic_barrier_enable）；producer 侧等到 TENSORcnt 不足以让 consumer 可见。
8. **async 拷贝的 LDS 写可乱序（一对 load 之间也乱序）** → **禁止**让两个 async load 写重叠/相同的 LDS 交接区域；要么地址不相交，要么先 `S_WAIT_ASYNCCNT` 再复用。
9. **async 峰值 16 threads/cycle/SIMD-pair（半速）** → 用 async 替代“global→VGPR→LDS”可省 VGPR，但该 stage 带宽上限减半；只有当它被 TDM 或计算掩盖时才允许做这个融合边界。
10. **TDM ≈250 B/clk/WGP 上限 vs LDS 读 512 B/clk** → producer/consumer 同 WGP 融合时，消费能力是产出能力的 2×；**禁止**“逐 tile 同步”的紧耦合边界（会 producer-bound + 每 tile 付 barrier ≈11 cyc），必须多缓冲预取或让 consumer 也按 250 B/clk 配平。
11. **TDM 与 `ds_store` 共享同段写预算（≈256 B/clk，实测 writers 255.9→219.6→187.6）** → 若融合边界让 consumer 写回 LDS 的同时 producer 在 TDM 写入同一段，写带宽腰斩；**必须分段或串行化**。TDM 只慢“同一 SIMD-parity pipe”的 worker，不慢另一 pipe。
12. **barrier 成本（WG ≈11 cyc；cluster 30–81 cyc）** → 每 tile 一次 barrier 的融合循环要把 ≈11 cyc 计入 roofline；**cluster barrier 不进内层循环**。若单 tile 计算 <≈50 cyc，应合并 tile 或改用 async/TDM 计数而不用 barrier。
13. **barrier 资源（mi350 16/CU vs mi300 32/CU；mi400 16/WG + 64 pool/WGP）** → 依赖 >16 个同时活跃 barrier 的融合编排在 mi350 不存在；mi400 每 WGP 并存的 WG 数受 `floor(64/NumNamedBars)` 限制。
14. **单-wave WG 豁免（mi400）** → 把融合 stage 实现成 1-wave(32 work-item) WG 既不占 32-WG 上限、也不分配 barrier，是“免费”的拆分方式；**优先选它作为边界包装**，而 2-wave WG 会同时吃两项资源。
15. **VGPR 粒度悬崖（mi400 16-VGPR 块、64 块/SIMD；mi350 8 粒度、512/SIMD、≤8 槽）** → 边界两侧各留一套缓冲会越界一整块并少一个 wave。例：mi400 两个 256-VGPR 累加器 = 16+16=32 块 → 2 waves/SIMD；再加一段操作数就可能到 1 wave。mi350：v=65 时 `v_alloc=72` → 512/72=7 waves（v=64 时 8）。**融合前必须把寄存器按粒度取整再算 wave 数。**
16. **累加器位置（mi350 AccVGPR ≤256 且与 Arch 合计 ≤512/wave；mi400 累加器就是 VGPR）** → mi350 上“两个独立矩阵累加器”共用 512/wave 预算，不是免费的第二寄存器堆；mi400 上累加器要占 16-VGPR 块，且 >256 VGPR 的内核使用 TDM/buffer 寻址受限（`VADDR3-4`/`RSRC` 只允许 V0–255）→ **“大累加器 + 同 wave TDM 生产者”的融合受地址寄存器只能放低 256 的额外约束，可能不可行**。
17. **MI350 矩阵 2× 只对新双-K opcode；F8F6F4 条件周期** → 以 4096/8192/16384 FLOP/cyc/CU 做的融合预算，只在对应 opcode 与 dtype 组合成立；fp8×fp4 混合会落到 32 cyc（半速）。**按峰值表切 stage 前先锁 opcode。**
18. **MI450 WMMA 软件 hazard（XDL→VALU 需 4/1/3/8 个 slot，关 coexec 降为 1）** → 把 epilogue VALU 紧贴每个 WMMA 的边界在 MI450 上要付 4 个 issue slot（F16/BF16）；**允许**的边界是“攒够 tile 再做 epilogue”（边界放在 K-loop 之后），或显式关闭 co-execution 换可预测性。MI430 同一代码是硬件 stall（等价 9/17），**同一融合代码不能假设同一套 NOP**。
19. **TDM 不能进 clause；`EXEC` 被忽略** → **禁止**用 EXEC mask 关掉尾块 TDM（EXEC==0 也会搬）；尾块必须用 `tile_dim0==0` 跳过（仍会发 atomic barrier arrive）或换描述符。把 TDM 塞进 clause 的融合循环不合法。
20. **TDM `workgroup_mask≠0` 在 cluster 外 = hang/数据损坏（MI450/MI430 未实现降级；ISA `CLUSTER_LOAD_*` 才安全降级）** → 复用同一个 D# 同时服务 cluster 内/外的融合是**融合禁区**；必须按 `IB_STS2.clusterID>=1` 分支并写 mask=0。
21. **cluster multicast ≤5× 合并且强制 miss WGP$** → “N 个 WG 广播共享一个 tile”的融合收益封顶 5×；**禁止**同时假设 WGP$ 命中。cluster ≤16 WG 且每 WG 独占一个 WGP（同 SE），一个 cluster 内的 stage 数受此约束。
22. **LDS 越界写丢弃（async 与普通 store 的部分越界）** → 融合 stage 用计算地址写 LDS 时没有 fault/异常提示，**必须自己做 bounds**，否则静默丢数据。
23. **store commit ≈300 cyc + SCOPE 决定 ack 层级** → 把中间结果写 global 再读回 = 付 ≈300 cyc 与 scope 往返；**能留 LDS 就不要落 global**。spill/fill 用 scope ≤ WGP（源码明示可提前 ack）；scope 0 的 WB/INV 无效果但仍计一次往返。
24. **LDS 写带宽只有 64/85/102 B/clk（mi350，读 256）** → 以“写后读”交接的融合边界（transpose、staging、layout 变换）受写带宽限制，**不能按读带宽设计**；此类边界要么改成读侧变换，要么单独成 stage。
25. **LDS F32 atomic 1 单元/CU（repeat 96）** → 用 LDS atomic 做融合归约会串行化；跨 lane 归约超过一个 atomic 单元吞吐时应换树形归约或拆 stage。
26. **SMEM 同址也乱序、FLAT 同时占两个计数** → 用 scalar load 传递 stage 参数的边界必须 `S_WAIT_KMcnt<=0`；用 FLAT 跨 LDS/global aperture 的边界必须两个计数都等，只等一个是 bug。
27. **MI450 A0 errata** → A0 上 FP8/FP4 只有半速、**无 F4 opcode**、scaled WMMA 的 clause 必须 ≥3 条指令且不得以 `ld_scale+wmma` 结尾（否则数据损坏）；另有 `s_sleep` forever 需 `s_wait_xcnt 0`、A0 `DS_*_ADDTID` 只能寻址 64KiB。**禁止**把“FP4 融合 GEMM”当成可交付前提，除非确认 stepping 与反汇编。
28. **分区模式（mi350 SPX/DPX/QPX/CPX）** → 可见 XCD 数、CU 数、L2 通道数随分区变化；“全设备 8 XCD、256 CU”的占用/带宽结论只在 SPX 成立，CPX 下必须按 1 XCD 重算。

## 5. 检索记录

命令统一为：`cd <wiki根>; python scripts/query.py "<q>" --arch <a> --json --limit 5-6`，命中后用 `python scripts/get_page.py <id> --json` 取全文（未使用 `--follow-sources`；页面正文已内嵌来源链接）。

| # | query | arch | 主要命中 page-id |
|---|---|---|---|
| 1 | LDS capacity bank conflict allocation granularity | mi350 | mi350-arch-lds, mi350-isa-lds-permutation, mi350-bottleneck-pipeline-stalls |
| 2 | MFMA tile shape throughput accumulator AGPR | mi350 | mi350-arch-compute-mfma, mi350-pmc-compute-mfma, mi350-bottleneck-compute-bound |
| 3 | XCD clock domain timer | mi350 | mi350-arch-topology, mi350-reference-rates, mi350-bottleneck-triage |
| 4 | s_waitcnt vmcnt lgkmcnt barrier semaphore ordering | mi350 | mi350-isa-waitcnt-hazards, mi350-isa-memory-ordering, mi350-method-wait-vs-contention |
| 5 | hazard hang unsafe combination | mi350 | mi350-method-isa-codegen-checklist, mi350-isa-waitcnt-hazards |
| 6 | TDM tensor data mover transfer granularity async | mi400 | mi400-tdm-sync, mi400-tdm-programming, mi400-async-multicast-paths |
| 7 | MFMA WMMA tile shapes fp4 fp8 accumulator tensor memory | mi400 | mi400-wmma-hazards, mi400-valu-coexec, mi450-isa-a0-errata |
| 8 | L1 L2 HBM bandwidth latency | mi400 | mi400-reference-rates, mi450-bottleneck-memory-bound, mi400-pmc-records |
| 9 | cluster CTA pair multicast | mi400 | mi400-async-multicast-paths, mi400-occupancy-resources, mi450-bottleneck-multicast-cluster |
| 10 | clock domain XCD s_memrealtime timer | mi350 | mi350-reference-rates, mi350-arch-topology |
| 11 | cluster workgroup cluster CTA pair | mi350 | mi350-reference-rates, mi350-arch-lds, mi350-isa-wave64-state（无 mi350 cluster 页） |
| 12 | TDM tensor data mover | mi350 | mi350-arch-compute-mfma, mi350-pmc-memory-latency-tlb（无 mi350 TDM 页） |
| 13 | hang deadlock unsafe fuse forbidden | mi400 | mi400-valu-coexec, mi400-instruction-throughput, spg-performance-index |
| 14 | LDS bank conflict cost cycles | mi400 | mi450-bottleneck-lds-conflict, mi400-gpr-banking, mi400-pmc-records |
| 15 | XCD clock domain partition mode | mi300 | mi300-cpc-spi, mi300-soc-topology, mi300-cache-policy |

取全文（`get_page.py --json`）的页面：mi350-arch-topology、mi350-arch-registers-occupancy、mi350-arch-lds、mi350-isa-register-resources、mi350-arch-compute-mfma、mi350-isa-mfma-layouts、mi350-isa-waitcnt-hazards、mi350-isa-memory-ordering、mi350-arch-vector-l1、mi350-arch-l2-paths、mi350-arch-cp-spi、mi350-reference-rates、mi350-bottleneck-triage、mi300-occupancy-resources、mi300-soc-topology、mi300-cache-policy、mi400-soc-topology、mi400-occupancy-resources、mi400-tdm-programming、mi400-tdm-sync、mi400-lds-gl0、mi400-async-multicast-paths、mi400-wmma-hazards、mi400-valu-coexec、mi400-memory-ordering-barriers、mi400-cache-scope-temporal-hints、mi400-instruction-latency、mi400-reference-rates、mi450-isa-a0-errata。

明确未查到、按 `unknown` 处理（已检索上述来源，未在 wiki 明文找到）：mi400 的 per-XCD 独立时钟域表述；mi300/mi350 的 TDM 存在性（mi350 页只给 global→LDS 直接搬运、且拒绝移植 MI400 TDM 语义）；mi300/mi350 的 cluster/CTA-pair 支持（mi350 分区无 cluster 页）；mi400 的 AGPR 池（属机制变更而非缺页）。

