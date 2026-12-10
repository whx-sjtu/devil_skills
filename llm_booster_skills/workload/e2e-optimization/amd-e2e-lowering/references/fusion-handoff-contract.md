# 边界契约与资源交接（AMDGPU_RustDSL 的语义，已抽象为 DSL 无关）

> **来源**：`AMDGPU_RustDSL`（`Main@2e68d3ef`）的 `docs/fusion-layout-handoff.md`、`fusion-stage-library-design.md` §2/§7、
> `region-ir.md`、`opgraph.md`、`last-arriver-memory-model.md`（LAM）、`gpu-semantic-protocol.md`（GSP）与
> `crates/amdgpu-stage/src/{stage,contract_stage,pipeline}.rs`、`crates/amdgpu-graph/src/opgraph/mod.rs`。
> 每条都带 `file:line` 或文档章节，可复核。
>
> **怎么用**：§2 是**给边界定价**的分类表（C0–C4），§3 是**交接资源清单**（LDS/寄存器/barrier/可见性），
> §4 是**可判定的合法性检查项**，§6 是**通用 schema**——直接抄它写你自己的 lowering plan，§7 是**必须先知道的坑**。
>
> ⚠ 两个必须原样带走的语义：**(i) 边界不发指令、不是调度屏障**——"跨界不合法"只能靠"声明 + 校验"，不能靠在边界上插同步；
> **(ii) 代价类是 per-fragment 的**，一条边上有 4 个 fragment 可能 3 个 C0 + 1 个 C2。

---
# AMDGPU_RustDSL：kernel 融合边界 + 资源交接（resource handoff）的形式化模型与实现语义

数据源：`AMDGPU_RustDSL`（见 [PROVENANCE.md](../PROVENANCE.md) S2），分支 `Main`，commit `2e68d3ef`。只读，未改代码、未跑 GPU。
方法：读 `docs/fusion-layout-handoff.md`（下称 **FLH**）、`docs/fusion-stage-library-design.md`（下称 **FSL**）、
`docs/region-ir.md`、`docs/compose.md`、`docs/l1-graph.md`、`docs/lowering-defaults.md`、`docs/last-arriver-memory-model.md`
（下称 **LAM**）、`docs/gpu-semantic-protocol.md`（下称 **GSP**）、`docs/opgraph.md`、`docs/slotfill.md`、`docs/weaver-regs.md`，
再逐处核对代码行号。凡 doc 与代码不一致，以代码为准并注明。

**最重要的结论先说**：仓库里有**两套并存的边界契约模型**，名字相近但粒度不同，不能混用：

| 模型 | 类型 | 位置 | 何时检查 | 覆盖面 |
|---|---|---|---|---|
| build-time 边界 | `StageBoundary` + `check_boundary` | `crates/amdgpu-stage/src/contract_stage.rs:50` / `:71` | kernel builder 里 `assert` | 仅融合 MLP 的 P 交接（`mlp/mod.rs:161`） |
| IR 边界 | `StageContract` 挂在 `Node::Stage` / `Stmt::StageBegin` | `crates/amdgpu-dsl/src/lib.rs:1324` / `:1401` / `:1686` | `gpu_verify::verify_stages`（GV-STAGE） | MLP / GEMM v4 / FMHA v3 / RMSNorm 全部 stage 化 kernel |

`StageBoundary` 更"重"（有 `pinned`、`vm`/`lgkm` 绝对值、LDS region 名）；`StageContract` 更"IR"（有 `outstanding` 容忍区间、
`scalars_in/out` 的 owner、`resources` 估计、`ANY_PHASE`）。**IR 层没有 `pinned` 字段**（`lib.rs:1324-1336` 全字段已核对），
pin 走另一条路（`pin_vgpr_at` / `pin_agpr_at`，见 §3）。

---

## 1. 边界对象模型

### 1.1 `StageBoundary`（build-time，`contract_stage.rs`）

`StageBoundary` 的字段（`contract_stage.rs:49-61`）：

| 字段 | 类型 | 语义 |
|---|---|---|
| `live: Vec<LiveFrag>` | `LiveFrag { name, threads, values, table: Vec<i64>, elem_bits, storage }`（`:26-33`） | 交接的 fragment。`table[t + threads*v]` = lane `t`、value `v` 持有的**张量元素号**（已经过 K 置换） |
| `pinned: Vec<(String, u32, u32)>` | (名字, 首寄存器, 个数) | 必须原样活过边界的寄存器区间（典型：下一 stage 不得覆盖的 AGPR 累加器） |
| `lds_freed` / `lds_reused: Vec<String>` | LDS region 名 | 生产者释放的 / 消费者复用的 LDS 区域 |
| `vm` / `lgkm: u8` | 无符号计数 | 生产者：边界处**最坏**在途数；消费者：**容忍**上界（单向：`prod.vm <= cons.vm`） |
| `barrier_phase: u32` | 相位 | 已经过多少个 barrier；跨 wave 的两侧必须相等 |
| `roles: Vec<String>` | 字符串 | 两侧的 wave 角色，必须**完全相等** |

`Storage` 只有三种（`:17-22`）：`Vgpr` / `Agpr` / `Lds(String)`（相比之下 IR 层 `StageVal.storage` 还允许 `global`，`lib.rs:1284`）。
`LiveFrag::from_tv` 从 `amdgpu_layout::Layout` 的 TV 布局生成表；`from_pairs` 从"每 lane 一个元素向量"生成（`:36-46`）。

`check_boundary(prod, cons) -> Result<BoundaryReport, String>`（`:71-108`）逐项证明：

1. `cons.live` 的每个 fragment 在 `prod.live` 里**按 `name`** 找到（`:74`）；
2. `(threads, values)` 相等（`:75-77`）；`elem_bits` 相等（`:78-80`）；`storage` 兼容：相等或 `Vgpr`↔`Agpr`（`:83-85`）；
3. 对每个 fragment 跑 `plan_convert_tables(have.table, want.table, threads, values, regs_per)`，
   其中 `regs_per = 32 / want.elem_bits.min(32)`（`:81-82`）——即 `elem_bits` 是**表项粒度**的位宽
   （MLP 里是 8 = 一个 fp8 元素；RMSNorm 里是 128 = 一个 16 B fragment，`norm/mod.rs:26-27`）；
4. `cons.lds_reused ⊆ prod.lds_freed`（`:88-92`）；`cons.pinned ⊆ prod.pinned`（`:93-97`）；
5. `prod.vm <= cons.vm && prod.lgkm <= cons.lgkm`（`:98-100`）；
6. `barrier_phase` 相等（`:101-103`）；`roles` 相等（`:104-106`）。

返回的 `BoundaryReport { frags: Vec<(String, Movement, usize)> }`（`:64-68`）就是**边界代价**：
每个交接 fragment 的转换类别 + 指令数。**边界本身不发任何指令、不是调度屏障**（`contract_stage.rs:6`、FLH §3.1 "A boundary emits
no instruction and is not a scheduling barrier"）。

### 1.2 `StageContract`（IR，`amdgpu-dsl`）

```
StageContract {                       // lib.rs:1324-1336
  live_in:  Vec<StageVal>,            // :1279-1289  name, values: Vec<ValueId>, table: Vec<i64>,
  live_out: Vec<StageVal>,            //             elem_bits, storage, layout: String
  lds_freed: Vec<String>, lds_reused: Vec<String>,
  barrier_phase: u32,                 // 或 ANY_PHASE = u32::MAX (:1342)
  roles: Vec<String>,
  scalars_in:  Vec<StageScalar>,      // :1294-1298  name, values, owner: "lane"|"row"|"wave"|"block"
  scalars_out: Vec<StageScalar>,
  outstanding: StageOutstanding,      // :1303-1308  vm_in/vm_out/lgkm_in/lgkm_out: Option<u32>
  resources:   StageResources,        // :1312-1318  vgprs/agprs/lds_bytes/barriers: Option<u32>
}
```

差别要点：

- `StageVal.storage: String`，取值 `vgpr` | `agpr` | `lds:<tile>` | `global`（`lib.rs:1284`）——**字符串**比较，不是类型；
  `lds:` 后面的 tile 名必须完全一致（GV-STAGE 用 `!=` 比，`gpu_verify.rs:4462`）。
- `StageVal.layout`（`:1286-1288`）是 TV 布局的**文本**（如 `((32,2),(4,4,2)):((64,4),(1,8,32))`）；空 = 未记录；
  **两侧都记录时必须相等**（`gpu_verify.rs:4460-4461`）。这是 FSL §2.1 要求补的 `live_in[*].layout` 字段的落地。
- `outstanding` 是**区间语义**（入口容忍 / 出口承诺），把 `StageBoundary` 的 `vm`/`lgkm` 绝对值换成"消费者容忍 >= 生产者最坏"
  的单向比较（`gpu_verify.rs:4434-4436`、`:4489-4492`）。
- `resources.barriers` **精确检查**（stage 内 barrier 数 == 声明值，`:4484-4488`）；`vgprs/agprs/lds_bytes` 只是估计
  （`:1310-1311` 注释："`barriers` is checked exactly, the register numbers against `amdc regplan`"）。
- `ANY_PHASE`（`:1338-1343`）用于**流水循环 / 版本化分支内**的 stage：线性 barrier 计数不是稳定属性，跳过相位检查，
  跨 wave 顺序改由 LDS tile 协议证明。出厂 pipelined kernel 全用它（`gemm/body.rs:350-351,471`、
  `attention/attn3.rs:195,605,647,742`）。

写入 API：`stage_begin/stage_end/stage_live_out/stage_scalar_out/stage(closure)`（`lib.rs:2332-2362`）；
`Node::Stage { name, contract, body }`（`:1686`、`region-ir.md:16`）。stage 在 tile region 内打开会被 **build 期拒绝**（FLH §3.4
"A stage opened inside a tile region is rejected at build time; tile regions may nest inside a stage"，`tests/stage_ir.rs`）。
lowering **透明穿过** stage body（FLH §3.4 "the markers emit nothing, so a stage is transparent to lowering and scheduling"）。
注意区分：`Node::Stage` 不是调度区域；调度/寄存器规划的区域是 **weave region**（`Stmt::RegionMark`，`region-ir.md:26-27`）。

### 1.3 stage 实例层（`StageInst`，`amdgpu-stage`）

`Prim` = M/A/E/R/O/Q/S/P（`stage.rs:15-32`，X 跨设备不在库内）。`StageInst`（`stage.rs:38-55`）：
`key`（注册表键）、`prim`、`name`、`params`、`contract`、`units: Units`、`handover`（发射后再求值的 live-out/scalar-out 闭包）、
`region: bool`（false = 只发 units 不开 `Node::Stage`，用于同一 kernel 的"不融合形态"）、`prebind`（在 region **之前**、
调用者作用域里绑定共享值，例如 `SlotIdx` 缓存的 per-slot LDS 偏移，避免把它变成 stage 之间的 hand-over）。

`emit`（声明序）/ `emit_with(weave)`（kernel 给顺序）——`stage.rs:78-106`；
`compose(phase, insts)` 把多个 stage 的 units 织进**一个** weave phase（不能有 handover，`stage.rs:112-121`）；
`merge(name, contract, insts)` 把多个 stage 合成**一个** `Node::Stage`（`stage.rs:125-137`）——FMHA 的 `m_phase` 就是
`merge("m_phase", c, [pv, qk, dma.t2])`（`attention/attn3.rs:666-699`）。

### 1.4 `orient`：MMA 方向搜索

`amdgpu_tile::orient`（`crates/amdgpu-tile/src/orient.rs`）。自由度（`:1-11`）：生产者 atom + 是否转置（`S` vs `S^T`）、
消费者 atom + P 的角色（A → `O = P V`；B → `O^T = V^T P^T`）、消费者 K 在一个 K 块内的置换 σ（由另一个操作数的读布局吸收，免费）。

`Orientation`（`:25-40`）：`producer, s_transposed, consumer, p_operand, sigma: Option<Vec<i64>>, conv_cost, stats_cost, macs, pmacs`；
`cost() = conv_cost + stats_cost`（`:42-46`）。搜索 `search_attention(atoms)`（`:121-152`）枚举全部候选，
按 `cost` 升序、`macs`/`pmacs` 降序（大 atom 优先，`:151`）。

- `conv_cost = 0` 当且仅当 `find_sigma(src, dst, kk)` 找到 σ，使**每个 lane 的 (query, σ(k)) 多重集等于它在 S 里的
  (query, key) 多重集**（`:88-112`，按 (lane, query) 入射签名匹配）；否则按 σ=identity 算 `plan_convert_tables(...).cost`
  （`:134-142`）。
- `stats_cost = 0` 当且仅当 O 的每个元素的 query 都在本 lane 的 S 里（`:143-145`、`:114-118`）。

结论（FLH §2 表、`crates/amdgpu-tile/tests/orient.rs`）：scaled fp8 32x32x64 的最优组合是
**S^T（A=K,B=Q）+ 消费者同 atom + P 作 B 操作数**，`conv_cost=0, stats_cost=0`；这就是出货 FMHA 的 S→P 与融合 MLP 的 H 交接。
`amdgpu_kernels::fmha::attention_orientation()` 跑搜索并 assert 与 builder 一致（FLH §2）。
**已知限制**：V 侧的 σ（`ds_read_b64_tr_b8` 的寄存器映射）没有建构成 layout，只由 FMHA 端到端正确性覆盖（FLH §2 "Limitation"）。

### 1.5 `convert_layout`：边界的实际 lowering

计划（`crates/amdgpu-layout/src/convert.rs`）：

- `plan_convert(src_tv, dst_tv, per_reg) -> ConvPlan`（`:57-62`）；底层 `plan_convert_tables`（`:65-115`）。
  `M = dst⁻¹ ∘ src`：对每个目的槽 `(t',v')` 找出源槽 `(t,v)`，存 `src_of[t'*values + v']`（`:74-80`）。
- `Movement`（`:20-27`）：`Identity / Register / RegisterBytes / Quad / Half / CrossLane`，分类判据在 `:90-102`
  （`Identity`: 槽不变；`Register`: 同 lane、整寄存器搬、`reg_map` 存在；`RegisterBytes`: 同 lane、子寄存器字节位变；
  `Quad`: `t>>2` 不变；`Half`: `t` 或 `t^32`；其余 `CrossLane`）。
- `gf2: Option<Vec<u32>>`（`:125-145`）：threads/values 都是 2 的幂时，若槽位映射对 index bit 是 GF(2) 线性则给出矩阵
  （列 = 源 bit i 的目的槽 bits）——这是 `Half`/`CrossLane` 的 LDS 往返能否用"XOR 线性地址"的前提。
- **代价模型**（`:104-113`，指令/波）：`Identity|Register = 0`；`RegisterBytes = Σ_r ⌈sources(r)/2⌉`（即 `v_perm_b32` 数）；
  `Quad|Half = Σ_r (2·s_r − 1 + [per_reg>1])`（每个 (目的寄存器, 源寄存器) 一次跨 lane 移动 + `v_cndmask` 合并）；
  `CrossLane = 2·nreg + 1`（每源寄存器一写、每目的寄存器一读、加一次地址）。

lowering（`crates/amdgpu-tile/src/handoff.rs:115-180`）：

- `Identity` → 原样返回（`:119`）；`Register` → 按 `reg_map` 重命名（`:120`），零指令；
- `Quad`（且 `quad_moves` 有解，`:27-63`）→ 每 (目的寄存器, 源寄存器) 一条 `v_mov_b32_dpp quad_perm` +
  `v_cndmask` 按 `lane % 4` 合并（`:121-149`）；build 期用 `simulate_quad` 在 element id 上模拟并与 plan 比对（`:66-80`、`:123`）；
- `Half` / `CrossLane` / **Quad 但 `quad_moves` 无解** → 全部落到 `_ =>` 的 **wave 私有 LDS 往返**（`:150-178`）：
  每 lane 写 `4(64v + t)`，再按 `lds_addr_form`（`:84-110`，要求地址对 6 个 lane bit 都 XOR 线性，否则返回 `None`）读回；
  需要 `scratch: Option<(&PrivRef, i32)>`（wave 私有 LDS + 代际），`wait_lds(0)` 收尾（`:161`）。故 FLH §1 表里 `Half` 是
  "today the LDS round trip（`v_permlane32_swap` not exposed）"，与代码一致。

---

## 2. boundary 代价类全表

设计文档 **FSL §2.3**（`fusion-stage-library-design.md:103-116`）的分类，逐条列全：

| 分类名 | 判定条件（原文） | 处理动作（指令） | 来源 |
|---|---|---|---|
| **C0 `Identity / Register`** | 每个 lane 已持有所需元素（允许消费者 K 置换 σ，由**另一个操作数**的读布局吸收） | 无，寄存器改名 | FSL §2.3 表行 1；`convert.rs:90-95` |
| **C1 `Quad`** | 只在 lane 的 4 元组内重排 | DPP `quad_perm` + `v_cndmask` | FSL §2.3 表行 2；`handoff.rs:121-149` |
| **C2 `CrossLane`** | GF(2) 线性的跨 lane 置换 | wave 私有 LDS 往返（或 `permlane`） | FSL §2.3 表行 3；`handoff.rs:150-178` |
| **C3 `LDS tile`** | 需要块内其他 wave 的数据（行/列归约、转置给另一组 wave） | LDS 写 + **barrier** + 读 | FSL §2.3 表行 4 |
| **C4 `HBM`** | 不融合 | store + 另一个 kernel load | FSL §2.3 表行 5；`opgraph/mod.rs:714-720` |

实现层把 C0–C2 进一步细化到 `Movement`（`crates/amdgpu-graph/src/opgraph/mod.rs:312-327`）：

| 实现分类 | 判据（`Movement`） | 动作 | 来源 |
|---|---|---|---|
| C0 | `Identity` / `Register` / `RegisterBytes` | 改名；`RegisterBytes` 用 `v_perm_b32`（代价 ⌈sources/2⌉/寄存器） | `mod.rs:321-322` |
| C1 | `Quad` | 每 (目的寄存器, 源寄存器) 一次 `quad_perm` + cndmask | `mod.rs:323` |
| C2 | `Half` / `CrossLane` | LDS 往返；成本 `2·nreg+1` | `mod.rs:324`、`convert.rs:107-113` |

C3/C4 的**判定**不是布局代数，而是作用域/切分（`opgraph/mod.rs`）：

- `Scope`（`:103-112`）：`Wave` / `Block` / `Grid` / `None`。**LDS 分享给其他 wave 的边至少是 C3**（`:343-345` 注释
  "an edge whose storage is an LDS region read by other waves is at least C3"）；出厂图里所有 `store: "lds:..."` 的边都标 `C3`
  （`mlp_fp8.graph.json` 的 `w1_lds`/`w2_lds`、`gemm_v4.graph.json` 的 `tiles`、`vs128.graph.json` 的 `kv`）。
- **C4 = 被 cut 的边**：`evaluate_cut` 里跨 kernel 的边一律记 `Class::C4`（`:714-720`）；`scope == None` 的边**必须被切**
  （`:729-731` "tensor '…' may not stay on chip but is not cut"）；`scope == Grid` 同理（`opgraph.md` §1）。

**代价估计的落点**（三处，粒度不同）：

1. 单 fragment 指令数：`BoundaryReport.frags[i].2` = `plan_convert_tables(...).cost`（`contract_stage.rs:82-86`）；
2. 图上每条边的类：`Graph::class` / `class_of_layouts`（`opgraph/mod.rs:345-357`、`:312-327`）——两端元素表都有时**由布局代数算**，
   声明值与之不符即报错（`:350-352`）；
3. 每 kernel 资源上界：`evaluate_cut` 取各 stage `resources` 的**逐项 max**、`barriers` **求和**（`:690-696`），
   与 `Budget { vgprs: 256, agprs: 256, lds_bytes: 160 KiB }`（`:618-628`）比较（`:742-747`）。

---

## 3. 资源交接清单

| 资源 | 生命周期 / 别名规则 | 约束（谁检查） | 来源 |
|---|---|---|---|
| **LDS 缓冲** | 声明：`lds_tile(name, base, size)`（1 slot）、`lds_ring(name, base, slot_size, slots)`（N slot 环）、`lds_private(name, base, size_per_wave, waves)`（wave 私有）、`lds_owned(...)`（thread-owned 列）。**别名**：`lds_alias(a,b)` = 允许重叠、要求事件序像同一 tile 的版本；`lds_reuse(new, old)` = 重叠且**协议引擎检查复用** | 不 alias 则不得重叠（`lib.rs:2244`）；`tile_produce/consume(name, slot, version)` 标记 + 版本/槽代数由 `gpu_protocol` 检查（GSP §5）；stage 层：`lds_freed` / `lds_reused` 由 GV-STAGE 检查（`gpu_verify.rs:4474-4478`、`:4508-4512`） | `lib.rs:2246,2251,2266,2271,2276`；`gpu_verify.rs:4474` |
| **LDS 双缓冲/环深** | 环规格：`slots`、`bytes_per_slot`、`cadence`、`producer_phase`、`consumer_phase`、`owner`（`Cta`/`Wave`）（`plan.rs:51-76`）；`declare_ring` 写入 plan（`weave.rs:197-202`）。出厂 cadence：`TwoPhaseOffset`（`_vs128`，2-slot K/V）、`OneWindow`（`_t128`，3-slot）、`RegStaged`（GEMM v4，2-slot 寄存器暂存） | 槽算术 `slot = iter mod slots`；B5 ring 依赖 + `GV-PLAN-RING` 校验 plan 的槽声明与协议模拟一致（`two-weavers.md` §7 B5）；LDS 总量 <= 160 KiB（`opgraph/mod.rs:627`）+ 实际 `lds_bytes` 峰值 | `plan.rs:51-76`；`pipeline.rs:52-95`；`weave.rs:197` |
| **VGPR / SGPR / AGPR 预算** | **per-kernel 统一分配，不是 per-stage**：gfx950 统一 512 寄存器/波（arch VGPR ≤ 256 + AGPR），启动预算 = 一个 SIMD 上 `ceil(waves/4)` 个 wave 共享这 512、每个 wave 按 8 粒度占（`regalloc.rs:1384-1387`、`:503`、`:563`；`design.md:115`）。交接方式：pin（`pin_vgpr_at` / `pin_agpr*`）、`reg_cap(region, vgprs)` 区域上限、`reg_share`/`reg_separate`、`reg_ring`（`weaver-regs.md` §API） | `StageResources.vgprs/agprs` 只是**估计**（`lib.rs:1310-1311`）；真值看 `region_report` / `amdc regplan`（`regplan.rs:100`）；超出 = "out of VGPRs"，调度器先收紧再回退未调度代码 | `regalloc.rs:1384`；`regplan.rs:100`；`lib.rs:1312` |
| **phase 级资源预算**（可选层） | `plan::Budget { vgpr, agpr, sgpr, lds_bytes, inflight: Vec<(counter, u32)>, m0: M0Use }`（`plan.rs:112-120`）；`Phase { order: Authored/Free/Partial, budget }`（`:80-108`） | 只在 `OrderSpec::Free` 的 phase 上生效（B6a），出厂 kernel 全 `Authored`（`two-weavers.md` §7） | `plan.rs:112`；`two-weavers.md` §7 |
| **wave slot / occupancy** | **不可能在 stage 之间变**：wave 数由 launch 的 `threads/64` 定死，寄存器按 kernel 统一分配（`fmha-wave-org.md:13`："gfx950 allocates VGPR + AGPR **per kernel**: every wave of the block gets the same 240-register allocation"）；LDS 每 CTA 决定块/CU（`_vs128` 102400 B → 1 block/CU，`fmha-perf-patterns.md:104`；GEMM v4 `ab_stage` 140000 B） | 角色划分用 `Roles::split/each`（`lane.rs:76-95`）；`StageContract.roles` 两侧必须相等（`gpu_verify.rs:4466-4467`）；占用率是 per-kernel 决策，stage 层只能"声明角色"，不能"改占用"（FSL §2.2 把 wave 角色/占用明确划给 per-kernel） | `fmha-wave-org.md:13`；`lane.rs:76`；FSL §2.2 |
| **TDM 描述符 / in-flight slot** | **仅 gfx1250**：描述符由 `tensor_desc_2d(TensorTile{data_size, tensor_dim, stride0, tile, pad, wg_mask}, base, byte_off, lds_addr)` 生成（`lib.rs:1374-1387`、`:3849`），ops 是 `tensor_load_to_lds` / `tensor_store_from_lds`（`:3910-3926`）；完成在 **TENSORcnt**（`s_wait_tensorcnt`，最多 63，in-order），TDM drain 规则"前序 TDM 未被 `s_wait_tensorcnt <= 10` 覆盖则插 `s_wait_tensorcnt 10`"（`gfx1250-hazards.md:21`、`target-gfx1250.md:431,495-497`） | **不在 StageContract 里**：`outstanding` 只有 vm/lgkm（`lib.rs:1303-1308`），GV-STAGE 的 `mem_counts` **没有 tensor 分支**（`gpu_verify.rs:4545-4567`，未知 Stmt 落 `(0,0)`）→ TDM 在途数不被 stage 契约跟踪 | `lib.rs:1374,3849,3910`；`gpu_verify.rs:4545`；`gfx1250-hazards.md:21` |
| **barrier / arrive-wait / 信号协议** | 全 CTA：`b.barrier()`（`lib.rs:3964`）= `s_barrier`，只保证**到达**，不保证任何写完成、不保证可见（GSP §1 表；LAM §8 "`s_barrier` does NOT drain VM_CNT"）。完成：每 wave 自己的 `wait_vm(n)` / `wait_lds(n)`（`lib.rs:3930,3762`）。子集/命名 barrier：`barrier_init/join/leave/signal/signal_count/wait`（`:3790-3832`）。计数的生产者-消费者等待：`SyncRule::Counted { producer, consumer, counter, slack }`（`plan.rs:206-213`，slack = 环槽数）。跨 CTA：last-arriver（见下行） | `barrier_phase` = stage 之前（program order）的 barrier 数，GV-STAGE 精确比对（`gpu_verify.rs:4451-4453`），流水循环用 `ANY_PHASE`；ring 的 O3（读先于覆盖）由协议模拟器静态 discharge（GSP §3 O3） | `lib.rs:3790,3930,3964`；`plan.rs:206`；GSP §1/§3 |
| **顺序与可见性**（跨边界/跨 CTA） | LAM 的**四轴模型**（GSP §1）：Arrival（`s_barrier`，相位+1）/ Completion（每 wave 的 `wait_vm`/`wait_lds`；部分 lgkm 计数**不算**完成）/ Visibility（LDS=barrier；全局 = `sc1` 写穿 或 `fence_release`→到达→`fence_acquire`/`sc1` 读）/ Generation（槽/代是循环计数器的仿射/周期函数）。四条义务 O1 COMPLETE-BEFORE-PUBLISH / O2 PUBLISH-BEFORE-READ / O3 READ-BEFORE-OVERWRITE / O4 GENERATION-CONSISTENCY（GSP §3 表，错误码 `GV-PROTO-*`） | 跨 CTA 必需序列（LAM §"The required sequence"）：写者 `sc1` store → `fence_release()`（`s_waitcnt vmcnt(0)`; `buffer_wbl2 sc1`; `s_waitcnt`）→ `atomic_add_u32` ticket；最后到达者 `fence_acquire()`（`s_waitcnt`; `buffer_inv sc1`）→ `*_coherent` 读。`_lite` 变体（只 waits）只在**全部**共享访问都是 `*_wt`/`*_coherent` 时才够；架构保证要全序列。MI355X 一个 L2/XCD，**普通 store/load 跨 XCD 不保证一致**（LAM §"required sequence"） | LAM 全文；GSP §1/§3/§7；`lib.rs:2308`（`buf_last_arriver`） |
| **寄存器/标量交接（IR 层显式）** | `StageScalar { name, values, owner: lane/row/wave/block }`：行统计量、scale、索引计数按归属声明（`lib.rs:1291-1298`）；`HandOff { value, from, to, via: Reg{file,pin,dwords,align} | Lds{offset,bytes} | Global, layout }`（`plan.rs:186-202`）——plan 层的"值跨 phase"交接，含布局 | `scalars_in` 必须由更早 stage 的 `scalars_out` 交付，值+owner 都要相同；**在 stage 之外绑定的值（kernel glue）无需生产者**（`gpu_verify.rs:4437-4449`） | `lib.rs:1294`；`plan.rs:186,195`；`gpu_verify.rs:4437` |

---

## 4. 合法性与 verifier

### 4.1 GV-STAGE（`gpu_verify::verify_stages`，`gpu_verify.rs:4403-4542`）

| # | 检查项 | 拒绝条件 | 来源 |
|---|---|---|---|
| 1 | `live_in` 有生产者 | 更早 stage 的 `live_out` 里**没有同名**项 → `"… is not handed over by an earlier stage"` | `:4454-4456` |
| 2 | `live_in` 值一致 | `values` 不同 → `"values differ from stage {pn}'s hand-over"` | `:4458-4459` |
| 3 | TV 布局一致 | 两侧 `layout` 都非空且不同 → `"TV layout … differs"` | `:4460-4461` |
| 4 | 存储类一致 | `storage` 不同且不是 vgpr↔agpr → `"storage … vs …"` | `:4462-4463` |
| 5 | 元素表 / 位宽一致 | `table` 或 `elem_bits` 不同 → `"layout / width differs … (a conversion must be code inside a stage)"` | `:4464-4465` |
| 6 | roles 一致 | 与生产者的 `roles` 不同 → `"roles … vs …"` | `:4466-4467` |
| 7 | 交叉读必须声明 | stage 内读到**别的 stage 定义**的值、且不在 `live_in`/`scalars_in` → `"reads vN of another stage without declaring it live-in"`。**常量例外**（builder 池化 const，`:4517-4521`）；**stage 外绑定的值无需声明**（`:4440`） | `:4523-4537` |
| 8 | `live_out` 已定义 | 交出的值在本 stage 内未定义 → `"hands over vN which is not defined"`；scalar 同理 | `:4498-4502`、`:4493-4497` |
| 9 | LDS 复用 | `lds_reused` 的 tile 没被更早 stage `lds_freed` → 报错；写一个已 freed 的 tile 而本 stage 未声明 reuse → `"writes LDS tile … freed by an earlier stage without declaring the reuse"` | `:4474-4478`、`:4508-4512` |
| 10 | barrier 相位 | `barrier_phase != 前面的 barrier 数`（且非 `ANY_PHASE`）→ 报错 | `:4451-4453` |
| 11 | barrier 计数 | `resources.barriers` 与实际 stage 内 barrier 数不等 → 报错 | `:4484-4488` |
| 12 | 在途数 | 入口 `vm/lgkm > *_in`、出口 `> *_out` → 报错（线性视图 + 显式 wait 已计入，`mem_counts` 逐语句累加/削减，`:4417-4428`） | `:4434-4436`、`:4489-4492` |
| 13 | scalars | `scalars_in` 无生产者且不是 kernel glue → 报错；值与 owner 不同 → 报错 | `:4437-4449` |

通过数计入报告键 `stage-handoff`（`:4539-4541`）。出厂实例：融合 MLP `stage-handoff: 4`（4 个 k 块），
`_vs128`/`_kvsplit` 12、`_t128` 4（FSL §8 P1 表）；strict 0 错误（FLH §3.4）。

### 4.2 build-time（`check_boundary`）与结构约束

见 §1.1 的 6 组检查。另外的结构性拒绝：stage 里再开 tile region → **build 期 panic**（FLH §3.4、`tests/stage_ir.rs`）；
`compose` 里有 handover 的 stage → assert 失败（`stage.rs:116`）；`merge` 里有 handover/prebind → assert 失败（`:129`）。

### 4.3 协议侧（不是 stage 契约，但决定"能不能融合"）

`gpu_protocol`（GSP）：O1–O4 四条义务 + 角色路径枚举 + 相位代数 + 代际周期性 + 循环不动点（GSP §5）。错误码：
`GV-PROTO-NO-COMPLETION` / `NOT-VISIBLE` / `UNPUBLISHED` / `RACE` / `STALE-GEN` / `ARRIVAL-MISMATCH` / `UNROLL-LIMIT`（GSP §4）。
last-arriver 专项（`verify_last_arrivers`，GSP §7）：ticket 原子必须在最后一次 produce store 之后、读必须在 ticket 守卫的分支里、
`fence_acquire` 在首个读之前、produce 代号的表达式锥里必须含 `WorkgroupId`、最后到达者读**多于一个**切片（不检查切片总数 == `splits`）。

### 4.4 已知的失败模式 / hazard（"看起来能融合"被判不合法）

1. **布局/位宽不同 → 不合法，而且不能把转换放在边界上**：必须把转换写成**某个 stage 内部的代码**（错误原文
   "a conversion must be code inside a stage"，`gpu_verify.rs:4465`）。边界声明只是"声明+证明"，不发指令。
2. **漏声明交叉读**：在本 stage 读上一 stage 的值而没写 `live_in` → 报错（`:4531-4533`）。容易漏的场景是"预取插在两个
   stage 之间"——那些值在 stage 外绑定，反而**不需要**声明（`:4440`），但反过来说，一旦把它搬进 stage 里就变成了必须声明。
3. **`barrier_phase` 写死**：pipelined loop 里 barrier 数取决于变换（JIT 特化后的分支组合），必须用 `ANY_PHASE`，
   否则报 "… barriers precede it"（`:4451-4453`）。
4. **roles 不等**：即使布局/存储都对，两侧 `roles` 字符串向量不等就直接拒绝（`:4466-4467`）。角色的划分是 per-kernel 的，
   写契约时必须两边抄同一份。
5. **LDS region 名/复用**：`storage` 是**字符串**，`lds:ring` 与 `lds:K` 不同即视为不同存储（`:4462`）；复用必须
   "先 freed 后 reused"，且写 freed tile 必须声明 reuse（`:4474-4478`、`:4508-4512`）。
6. **在途数超容忍**：`outstanding` 是线性视图的计数（`:4417-4428`；注意 lgkm 可乱序，所以**部分 lgkm 计数不算完成**，
   GSP §1），把 stage 放在"还挂着 DMA 的位置"会被拒绝。
7. **`Movement::Quad` 但不是一个 DPP 图案**（`quad_moves` 返回 `None`）会静默降级到 LDS 往返；若该 map 还不是 GF(2) 线性的，
   `lds_addr_form` 返回 `None` → **build 期 panic**（`handoff.rs:152`；`contract_stage.rs` 侧则是 cost 变大，不是错误）。
8. **TDM/async 在途不被 stage 契约覆盖**（§3 表）：gfx1250 上把 TDM 当作普通 DMA 写进 `outstanding` 就漏检。
9. **barrier 不 drain VM_CNT**：把"写完 → barrier → 别 wave 读"当作可见性证明是错的，必须先各自 `wait_vm(0)`（LAM §8）；
   跨 XCD 同理不保证一致：MI355X 一个 L2/XCD，普通 store/load 跨 XCD 不保证一致（LAM），只有 `sc1` /
   `buffer_wbl2`/`buffer_inv` 序列才给架构保证。
10. **TDM/async 在途不被 stage 契约覆盖**（§3 表）：gfx1250 上如果把 TDM 当作普通 DMA 写进 `outstanding` 就漏检。

---

## 5. 三个 worked example

### (a) 融合 fp8 MLP：`mlp_fp8_ws_fused`（GEMM → elementwise → GEMM）

`Y = fp8(relu(0.125 · X W1)) W2`；X [M][256] fp8，W1/W2 [256][256] fp8，Y [M][256] bf16；scaled 32x32x64 fp8 atom、单位 scale；
1 CTA = 4 wave × 32 行（`mlp/mod.rs:1-11`、FLH §3.2）。

- **stage 序列**（`mlp/mod.rs:64-92`、`mlp_fp8.graph.json`）：`w1_image`(M, prologue) / `w2_image`(M, prologue) /
  `x_first`(M, prologue) / `gemm1_act`(A, loop) / `x_next`(M, loop) / `gemm2`(A, loop)。**IR 里只有两个 `Node::Stage`**：
  `gemm1_act`（`StageInst`, `mlp/mod.rs:544`）与 `gemm2`（`:586`）；`x_next` 的 X 预取在 stage 之外发射（`s_x_next`，`:291-296`）
  ——这正是 FLH §3.4 "the loop body is two stages, with the next block's X prefetch between them"。
- **边界契约**（P0..P3 四个 64 宽 k 块；`p_boundary(jb)`，`:64-75`）：生产者 = GEMM 1 累加器按累加序打包的 8 个 word
  （lane `l`、byte `j=4w+i` → tile `2jb + j/16`，value `r=j%16` → `n1 = 32t + 8(r/4) + 4h + r%4`）；消费者 = atom 的 B 操作数布局，
  k 槽 → `n1 = 64jb + σ(k)`，`σ(k) = 32⌊k/32⌋ + 8⌊(k%16)/4⌋ + 4⌊(k%32)/16⌋ + k%4`（`:31-33`）。两侧 `elem_bits = 8`、`storage = Vgpr`、
  `barrier_phase = 1`、`roles = ["all 4 waves: same program"]`、`vm = lgkm = 0`。IR 侧 `StageVal` 用同样的表（`p_stage_val`，`:88-92`），
  `gemm2` 的 contract `live_in` = P0..P3、`barrier_phase: 1`（`:301-306`），`gemm1_act` 的 handover 写 `live_out`（`:549-553`）。
- **交接结论**：`check_boundary` → `Movement::Identity|Register`、cost 0，build 期 assert（`s_prelude`，`:158-163`
  `assert!(rep.frags.iter().all(|f| f.1 <= Movement::Register && f.2 == 0))`）；σ 由**离线预置换的 W2 副本**吸收（FLH §3.2）。
  GV-STAGE 报 `stage-handoff: 4`。
- **哪些量走 LDS / 寄存器**：LDS 只放两张权重图（各 `69632 B` = 256×272，272 = 256 数据 + 16 pad，让 16 行 `ds_read_b128`
  落在 16 个不同 bank window，`mlp/mod.rs:77-81`、FLH §3.3）；X 行操作数是**直接 global→register 16 B load**（`rowfrags`，
  `:139-146`，`buffer_load_b128x2` 后无 `v_mov`、无立即 `vmcnt` 等待，FLH §3.5）；H 全程在寄存器。
- **哪一步需要 barrier**：只有权重图 DMA 完成后、进循环前的那一次（prologue，`barriers: 1`，`mlp_fp8.graph.json`）；
  循环内 **0 barrier**（单 wave group、每个 lane 自持一行 m，交接在波内）。
- **estimate**：边界 0 指令；stage 资源估计 `gemm1_act` 192 VGPR / `gemm2` 160 VGPR / 各带 69632 B LDS（`mlp_fp8.graph.json`）；
  图上 `h` 边 `class` 不显式声明而是由 `producer`/`consumer` 两张表**算**出来（C0）——`h_layouts()`（`mlp/graph.rs:19-28`）
  把 4 个块的表拼起来。融合 vs 不融合：H 不落 HBM、少一次 launch，实测 1.35×（M=65536，FLH §3.2 表）。

### (b) GEMM + epilogue（scale / bias / act / quant）

- **stage 序列**（`gemm_v4.graph.json`、`gemm/body.rs:552,465`）：`ab_stage`(M, loop, hook `stage`) → `tile`(A, loop, hook `m_phase`)
  → `epilogue`(E, epilogue, `map.store_bf16`)。**IR 里只有 `gemm.ab_stage` 与 `gemm.tile` 两个 `Node::Stage`**
  （design §8 P1；`body.rs:465,552`），epilogue 在 IR 里还不是 stage region —— 图（P3 规划层）比 IR 的 stage 覆盖更细。
- **边界契约**：`tiles` 边 `ab_stage`→`tile`，`scope=block`、`store=lds:ring`、`class=C3`（LDS 环 2 槽 + padded A 图 + preshuffled B，
  140000 B，1 barrier）；`acc` 边 `tile`→`epilogue`，`scope=wave`、`store=agpr`、`class=C0`。
  完整 epilogue 链的语言（FSL §4.2）：`E(×s_a×s_b) → E(+bias) → E(silu) → R(行 amax) → Q(fp8 per-token, f32 scale) →
  M(值 + scale)`。已落地的是 `mlp_fp8_ws_g1q_{relu,silu}`（FSL §8 P2），**整条链在 `gemm1_act` 这一个 stage 内部**
  （`mlp/mod.rs:469-511`）：bias 用 4 条 16 B load、`affine`→`act`、amax = lane 内 128 值 + 对侧半行 `permlane32_swap`
  （`:501-505`）、`fp8_scale`/`fp8_pack` 后按累加序打包，行 scale 单独 store。
- **哪些走 LDS / 寄存器**：A/B 操作数在 LDS 环（C3，跨 wave 共享）；累加器在 **AGPR**（`tile` 估计 256 AGPR、`epilogue` 256 AGPR）；
  epilogue 的 bias 走 global load（不经 LDS）；**行 amax 的归约是 C2**（lane 内 + `permlane32_swap` 半个波），
  跨 wave 才是 C3（FSL §4.2："行 amax 需要一行的所有 lane … lane 内 + permlane 是 C2；跨 wave 是 C3"）。
- **哪一步需要 barrier**：`ab_stage` 的 1 个 barrier（DMA 发布）；`tile`→`epilogue` 在波内、**0 barrier**。
- **estimate**：`ab_stage` 16 VGPR / 140000 B LDS / 1 barrier；`tile` 192 VGPR + 256 AGPR；`epilogue` 64 VGPR + 256 AGPR
  （`gemm_v4.graph.json`）；边界代价：C3 = "LDS 写 + barrier + 读"，C0 = 0（AGPR 改名，`reg_share`/pin 决定是否零拷贝）。

### (c) FMHA `_vs128`（用 stage 表达）

- **stage 序列**（`vs128.graph.json`、`attn3.rs`）：`kv.stage`(M, hook `stage`，`attn3.rs:190-202`) → `v_phase`(O, hook `v_phase`，
  `:579-615`) → `m_phase`(A, hook `m_phase`，`merge("m_phase", …)` = `pv` + `qk` (+ `dma.t2`)，`:666-699`) → `epilogue`
  (`map.store_bf16`，经 wave 私有 LDS 转置)。pipeline = `TwoPhaseOffset`：两组 wave 相位差 1（`pipeline.rs:190-196`）。
- **边界契约**（IR 里全部 `barrier_phase = ANY_PHASE`、`roles = ["group"]`）：
  - `kv.stage`：`scalars_in` = slot 的 LDS 偏移（`slot.offset_scalars()`，`tile/shared.rs:118-121`，owner `"wave"`），`handover`
    再交出一份（`:199`）；**故意不 prebind**——FSL §8 P1 记录"预绑定会改变 IR 顺序与汇编"。
  - `v_phase`：`handover` 交 `P` 的 word 向量（`p_val`，`attn3.rs:309-312`，`elem_bits=32`、`storage=vgpr`）+ `bias` 标量
    （`bias_scalar`，owner `"row"`，`:315-318`）。
  - `m_phase`：`live_in` = P（当 `p_staged`），`scalars_in` = bias（owner `row`）+ 当前/下一 tile 的 slot 偏移；`handover`
    交回 slot 偏移（`:647-706`）。
- **哪些走 LDS / 寄存器**：K / K-scale / V 走 **2-slot LDS 环**（`kv` 边 C3，98304 B，`store: lds:ring`，V 用转置读）；
  S 累加器在 **AGPR**（`s` 边 C0、`carried: true`，一轮提前产出）；P 在 **VGPR**（`p` 边 C0，K 置换由 V 的 tr 读吸收）；
  O 在 AGPR（`o` 边 **C2**：wave 私有 LDS 转置后 bf16 store，`out` 节点 LDS 32768 B）。
- **哪一步需要 barrier**：每 tile 的 `wait + barrier`（publish K/V 槽、释放上一槽）在 `Pipeline` 里，不在 stage 体内；
  stage 自身只声明 `barrier_phase`（这里是 `ANY_PHASE`）与 `roles`。
- **estimate**：`kv_stage` 24 VGPR / 98304 B LDS / 1 barrier；`softmax` 96 VGPR；`pv`、`qk` 各 64 VGPR + 128 AGPR；`out`
  64 VGPR + 128 AGPR + 32768 B LDS（`vs128.graph.json`）。边界代价：`kv` C3、`s` C0、`p` C0、`o` C2；
  strict verify：`_vs128` stage-handoff 12（FSL §8 P1）。

---

## 6. 可迁移的最小契约 schema（给 Lead 直接用的建议）

仓库里**已经把这件事抽成与 DSL 无关的可序列化形式**：`amdgpu_graph::opgraph`（`crates/amdgpu-graph/src/opgraph/mod.rs`，
JSON codec 在 `:447-594`，文档 `docs/opgraph.md`）。它不是 IR、不进编译器，只喂骨架生成器（`opgraph/mod.rs:1-7`）。
建议 Lead 的通用 skill **直接采用"opgraph 的 Edge/Node + StageContract 的检查项"的并集**，字段集如下（16 项，去掉任一都会
丢掉一类可判定的错误）：

```jsonc
// 一个 stage（图节点）
{ "id": "<unique>", "prim": "M|A|E|R|O|Q|S|P",
  "op": "<算子名/注册表键>", "params": {...},              // (1) 实例化参数：dtype/atom/scale/layout/act...
  "phase": "prologue|loop|epilogue", "hook": null,          // (2) 在 kernel 程序里的位置（流水 hook 名）
  "roles": ["<wave 角色>"],                                 // (3) 角色划分
  "barrier_phase": 0,                                       // (4) 入口相位（或 "ANY"）
  "resources": { "vgprs": 0, "agprs": 0, "lds_bytes": 0, "barriers": 0 },  // (5) 上界估计
  "orient": { "transposed": false, "a_allows_k_perm": true } }             // (6) orient 自由度（可选）
// 一条边 = 一个边界
{ "name": "<tensor>", "from": "<stage|null>", "to": ["<stage>"],
  "dtype": "fp8|bf16|f32|...", "elem_bits": 8,              // (7) 元素宽度
  "shape": [..],                                            // (8) 形状（可含符号）
  "producer_table": [..] | null,                            // (9) 生产者元素表 [t + threads*v]
  "consumer_table": [..] | null,                            // (10) 消费者元素表（两侧都有 → 代价类可算）
  "layout": "row-major|preshuffle|...",                     // (11) 逻辑布局（文档/查表用）
  "scope": "wave|block|grid|none",                           // (12) 允许留在片上的最大作用域
  "store": "vgpr|agpr|lds:<region>|global",                 // (13) 存储类（含 LDS region 名）
  "class": "C0..C4" | null,                                  // (14) 代价类（有表则算，声明需一致）
  "sync": { "kind": "none|barrier|counted|release_acquire",  // (15) 边界同步原语
            "counter": "vm|lgkm|tensor", "slack": 0 },
  "inflight": { "vm": 0, "lgkm": 0, "tensor": 0 },           // (16) 在途容忍（生产者最坏 / 消费者容忍）
  "lds": { "freed": ["<region>"], "reused": ["<region>"] },  // (17) LDS 释放/复用
  "scalars": [ { "name": "...", "owner": "lane|row|wave|block" } ],
  "carried": false }                                        // (18) 跨迭代（不参与依赖序）
```

最小**必要**字段集（我把 18 项压到 9 项，其余可从这 9 项派生或推迟）：

1. `prim` + `op`/`params`（这个 stage 做什么）；
2. `producer_table` / `consumer_table`（或等价的 TV 布局）——**没有它就只能靠人声明代价类**，而 C0 判定就是靠它
   （`class_of_layouts`，`opgraph/mod.rs:312`）；
3. `store`（vgpr/agpr/lds:region/global）+ `elem_bits`；
4. `scope`（wave/block/grid/none）——决定是否需要 barrier，也决定"能不能不切"（`evaluate_cut`，`:729`）；
5. `roles`（两侧必须相等）；
6. `sync.kind` + `counter`/`slack`（谁等谁、等哪个计数、允许多少在途）；
7. `barrier_phase`（或 `ANY`）；
8. `resources` 上界（vgpr/agpr/lds/barriers）——只用于规划取舍；
9. `lds.freed` / `lds.reused`（LDS 别名与复用的唯一显式载体）。

裁决顺序建议（与仓库一致）：**先按第 2 项算 `Movement` → `class`**（`opgraph/mod.rs:345-357`，声明与计算不符即报错）→
**用 orient 搜索把 S→P / 中间结果压到 C0**（`orient.rs:121`）→ **scope=none/grid 的边必须切**（C4）→
**按 kernel 汇总 `resources` 与 `Budget` 比**（`:690-696`、`:742`）→ 生成骨架、留编排位 → 用 GV-STAGE 等价的 13 项检查
（§4.1）过一遍。这套顺序在仓库里就是 FSL §3 的 agent 流程（`fusion-stage-library-design.md:144-154`），而 `CutReport::text`
是要输出的评审文本（`opgraph.md` §1）。

**两个必须原样带走的语义细节**（否则通用化会错）：(i) 边界**不发指令、不是调度屏障**，所以"跨界不合法"只能靠"声明 + 校验"，
不能靠"在边界上插同步"；(ii) 代价类是**每 fragment** 的，不是每个 stage 的——一个边界上 4 个 fragment 可能 3 个 C0 + 1 个 C2
（MLP 是 4 个全 C0）。

---

## 7. 已知限制 / 失败模式

1. **两套契约未统一**：`StageBoundary.pinned` 没有进 IR `StageContract`（`lib.rs:1324-1336` 无该字段）；`check_boundary`
   只在融合 MLP 被调用（`mlp/mod.rs:161`），其它 kernel 只有 GV-STAGE。要做通用 skill，建议以上表的并集为准，
   别假设"`pinned` 一定被检查"。
2. **stage 覆盖不完整**：`opgraph` 的节点数 > `Node::Stage` 数。GEMM v4 的 `epilogue`、MLP 的 `x_next` / 权重图、
   FMHA 的 `epilogue` 在图里是节点但 IR 里不是 stage region（§5）。所以"图上的 C0"不等于"GV-STAGE 证明了 C0"。
3. **`storage` / `layout` 是字符串**：`lds:<tile>` 名字必须逐字一致，没有类型系统保证别名正确（`gpu_verify.rs:4462`）；
   `layout` 一侧为空则**跳过**比较（`:4460`），即"只写一边"可以绕过布局检查——这是宽松点，不是安全点。
4. **LDS 字节级别名不可判**：协议模型"同 tile 内字节级部分重叠不区分"（GSP §9）；只有 2 个角色、所有循环迭代数相同、
   `assume` 必须归纳。跨 workgroup / 跨 kernel 别名不在范围（GSP §9）。
5. **在途计数是线性视图**：`outstanding` 由 `mem_counts` 线性累加/削减得到（`gpu_verify.rs:4417-4428`），
   分支/循环里偏保守；**TDM/async 完全没建模**（`mem_counts` 无对应分支，`:4545-4567`）。gfx1250 的 TDM in-flight
   要另建（`target-gfx1250.md:431,495`）。
6. **`Movement::Half` 没有原语**：`v_permlane32_swap` 未暴露，Half 落到 LDS 往返（`handoff.rs:150`、FLH §1 表）。
7. **`Quad` 可能降级**：`quad_moves` 无解 → LDS 往返；而 LDS 往返要求地址 GF(2) 线性，否则 build 期 panic
   （`handoff.rs:121,152`）。即"看起来 C1、实际 C2 甚至编不过"。
8. **orient 的 V 侧 σ 未证明**：搜索只证 P 侧零代价、以及 FMHA 的打包是一个合法 σ；转置 V 读实现同一 σ 仅由
   FMHA 端到端正确性覆盖（FLH §2 "Limitation"）。
9. **资源估计不是证明**：`StageResources` / `opgraph Resources` 都是上界估计，RA 与 GV 才是裁判（`lib.rs:1310`、`opgraph.md` §5）。
   占用率 / 寄存器预算 / 调度 token 全部 per-kernel，stage 契约**不能**改变它们（FSL §2.2、`fmha-wave-org.md:13`）；
   `plan::Budget`（含 `inflight`、`M0Use`）只在 `OrderSpec::Free` 的 phase 生效，出厂 kernel 全是 `Authored`（`two-weavers.md` §7）。
10. **数值 / 性能上"能融合"≠"该融合"**：融合 MLP 的 σ 重排了 MFMA 的 k 累加序，融合与不融合输出只有 99.75% 元素逐位相同
    （FLH §3.2）——这是"合法但不等价"，skill 里要单列为正确性门禁（同一 host 参考、容差内）；融合 KV-split combine
    （last-arriver）实测负收益（36.6 µs vs 26.8–27.0 µs 两 launch）留作 opt-in（LAM §"Final status"）。
12. **不确定项**（读了但未能定论）：(a) `StageContract.resources` 是否在任何 kernel 里被真实填写——出厂代码里我只看到
    `barrier_phase`/`roles`/`live_in`/`scalars_in` 被填（`mlp/mod.rs:301,542`、`norm/mod.rs:124,151,188,220`、
    `attn3.rs:195,605,647,742`、`gemm/body.rs:464,551`），**没有一处填 `resources`** → 它目前是给将来检查留的口子，
    不能假设被校验过；`resources` 只在 `opgraph` 的图里被填（`mlp/graph.rs:37-40`、`gemm_v4.graph.json`）。
    (b) `docs/gpu-semantics-verifier.md` 只做了目录级 grep（stage 无独立条目）；其 §13 汇总表说明 TDM 在 gfx1250 上是
    独立建模轴，但**未与 StageContract 打通**（与 §3 表一致）。

