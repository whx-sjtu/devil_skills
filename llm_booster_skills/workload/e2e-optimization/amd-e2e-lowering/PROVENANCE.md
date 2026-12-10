# amd-e2e-lowering — 来源、证据边界与未验证项

> **INTERNAL-ONLY.** 本 skill 合成自内部知识库与内部仓的文档，**不得发布、分发或安装到公开位置**。
> 本文件记录：每个结论来自哪里、哪些经过机器校验、哪些**没有**经过验证、缺什么可以补上。

## 1. 合成来源

| # | 来源 | 版本/范围 | 在本 skill 中承担 |
|---|---|---|---|
| S1 | `MI_Kernel_Agent/skills/kernel-wiki`（内部 wiki，按 arch 分区：mi300 19 页 / mi350 41 页 / mi400 66 页 / common 6 页） | 检索时状态；每条带 page-id 与 confidence | 硬件硬限制、速率、同步机制、跨代差异、内存序/scope → `references/amd-hw-gates.md`、`comm-fusion-amd.md` §7.1 |
| S2 | `AMDGPU_RustDSL` **`Main@2e68d3ef`**（`https://github.com/demonsan/AMDGPU_RustDSL`）的 `docs/*` 与 `crates/amdgpu-{stage,graph,dsl}` | 该 commit | 边界对象模型、C0–C4 代价类、资源交接清单、可判定检查项、通用 schema → `references/fusion-handoff-contract.md` |
| S3 | `MI_Kernel_Agent/knowledge/aiter-kernel-zoo`（pinned aiter `475cf0f607`） | 清单快照 | 按类别的融合配方与"该融/该拆"规则（**结构证据，无实测**）→ `references/fusion-recipes-amd.md` |
| S4 | **`plugin_poc` `main@ed58917`**（2026-11-14）三条通算融合实现：`ops/dsv41_mono/kernels/mono/**`、`ops/mega_moe/**`、`csrc/gemm_fusion/sp_qkv/**` | 该 commit | 通信边界：四元组模型、tagged pair、push-to-all、同步协议、可融/必拆、资源契约、失败模式 → `references/comm-fusion-amd.md` |
| S5 | Together Compiler 两篇公开博客 + 本地 paper（`article-together-compiler-*/Together-Compiler.pdf`，2026-11-04） | 公开 | 方法层：六层决策链、五判据、机制定价表、ROI 阶梯 → `references/e2e-lowering-method.md` |

## 2. 证据等级（引用时必须带上）

| 等级 | 含义 | 出现在 |
|---|---|---|
| `source-reported` | 厂商/规范文档陈述 | `amd-hw-gates.md` §1/§2 多数行 |
| `experimental (M)` / `(SR)` | wiki 页自带的实测行（仍以该页 confidence 为准） | `amd-hw-gates.md` 的 LDS 实测带宽、HBM 实测、延迟、WMMA repeat；`comm-fusion-amd.md` §7.1 的 device-local 锚点 |
| `inferred` | wiki 标注为推断，或提取方标注的推断 | occupancy 悬崖公式、XCD 计数规则；SM fusion ABI 演进的"动机" |
| **结构证据 S1/S2** | **无任何实测**；S1 = ≥2 独立 backend 同构实现，S2 = 单实现存在 | `fusion-recipes-amd.md` 全部 28 条 |
| **源码事实** | 从代码/注释直接读出（带 `file:line`），不代表性能 | `comm-fusion-amd.md` 全部 |
| 外部证据 | 他方公开报告的数字，**未在本仓硬件复现** | `e2e-lowering-method.md` 的 launch/sync 成本、39–58% 高估、252× 等 |

**`experimental (M)` / `(SR)` 的适用范围是该 wiki 页采集时的机器与工具链**，不是本仓任何节点的承诺。

## 3. 经过机器校验的部分

- `amd-hw-gates.md`：45 个 `page-id` 全部经 `scripts/get_page.py` 校验存在；数值未经二次复算，只核对取自该页。
- `fusion-recipes-amd.md`：80 处 `categories/*.md:行号` 引用逐条机器校验，行号确实包含被引用 kernel 路径；28 个 ID 唯一。
- `fusion-handoff-contract.md`：所有 `file:line` 指向 `Main@2e68d3ef`；字段名与检查项编号来自源码/文档原文，未改写语义。
- `comm-fusion-amd.md`：`file:line` 指向 `plugin_poc@ed58917`，由三个独立提取任务分别核对；**Lead 未逐条复核**（见 §4.1）。
- `comm-fusion-amd.md` §7.1：XGMI 等项的 `unknown` 结论带检索范围（4 份本地 PDF 722 页 + MI400 三源），符合"负向声明带 scope"。
- `scripts/boundary_budget.py`：`--self-test` 覆盖 **20** 个算术用例（LDS 容量/段冲突、寄存器粒度→wave、barrier 上界、
  环深 vs 在飞、C4/scope 规则、TDM 跨代拒绝、未知 gfx 拒绝，以及 7 个通信用例：跨 rank scope、barrier 越界、drain、
  poll 批量、in-flight、space），本机 `python scripts/boundary_budget.py --self-test` → **20/20 passed**。

## 4. **没有**经过验证的部分（不许当成结论）

1. **没有在 GPU 上跑过任何东西**：本 skill 的合成过程全部只读；无实测、无编译、无 PMC、无 A/B。
2. **没有验证 `design-to-kernel.md` §6 的"测得为负"是否适用于你的工况**——它是本仓在特定 kernel/布局下的结论。
3. **没有验证 aiter-kernel-zoo 的任何融合"更快"**：该库自述未跑 GPU，PR 仅为 provenance。
4. **跨代推断被有意禁止**：`amd-hw-gates.md` 只并列 mi300/mi350/mi400；任何"因为 mi350 这样，所以 mi450 也这样"的推论都不在本 skill 的保证内。
5. **`boundary_budget.py` 不是证明**：它只做算术筛查；真正的裁判是寄存器分配器（`amdc regplan` / `region_report`）与语义验证器。
6. **契约 schema 的"可迁移"性**是基于 S2 的字段并集提出的设计建议，**尚未在第二个代码库上试过**。
7. **没有任何跨 rank 通信的实测性能**：`plugin_poc` 全树无 collective 的 µs/GB/s；唯一的跨 GPU 数字是
   gfx1250 上 uncached peer store 约 80–100 µs 可见（docstring 追述，**不是 MI355X**）。其余 µs 都是同卡 device-scope 相对增量。
8. **XGMI / UALink 的每链路带宽与延迟在 wiki 中不存在**（已检索 722 页 + MI400 三源）；本 skill 不给该项数值，
   也**不许**用 HBM 带宽或推断值替代。`boundary_budget.py` 只在调用方显式给 `link_bpc` 时才做通信定价。

### 4.1 提取方的自述限制（原样保留）

- `mono`：`symmetric_allreduce_nbytes` 的 ×2 epoch 公式在本树无调用点；上游哪条路径用它**未确认**。
- `mega_moe`：large_m 为何不在 producer 内量化**未确认**（读了 `:1-9,3619-3630`）；`_sym`/`_p2p_table` 的分配策略在 aiter。
- `sm_qkv`：ABI 演化动机未明说处标 `推断`；"ABI-7"标签定义未确认；树内无 large 路径设施。

## 5. 已知缺口（要闭合需要什么）

| 缺口 | 影响 | 闭合方式 |
|---|---|---|
| gfx1250 的 TDM/async 不在 `StageContract.outstanding` 模型内 | "异步 stage 边界"在该代上只能人工审查 | 建 TDM in-flight 的独立建模轴；用 `target-gfx1250.md` 的 63/XACK 语义扩展契约 |
| `StageContract.resources` 在出厂代码里无一处填写 | 资源上界目前只是规划值，未被校验 | 让 verifier 校验 `resources`；或用 `regplan` 输出反填 |
| `Quad` 可能降级、`Half` 无原语 | C1/C2 的实际代价可能高于声明 | 在门禁里加"编译后回读 asm 确认实际指令" |
| 配方库全部无实测 | 不能据此宣称收益 | 每条配方进 skill 前补同轮 A/B；未补的标"未验证" |
| 分区模式（SPX/DPX/QPX/CPX）对结论的影响只覆盖 mi350 | 其它代的分区依赖未建模 | 按代补测；默认要求声明分区模式 |
| **XGMI/UALink 带宽与延迟 unknown** | 通信无法绝对定价 | 在目标机实测 link rate（例如由 push-to-all 的 N 份写/读反解），再填 `link_bpc` |
| **无线/多节点路径未覆盖** | `plugin_poc` 是单节点 LSA（world=4） | 需要 GDA / 网络栈的独立建模，不能套用 IPC 语义 |
| **system-scope fence / atomic 成本 unknown** | 同步项只能给结构性判断 | 实测 scope 切换与 system atomic 的增量 |
| **无 in-network reduction 证据**（三代都无页） | 不能假设交换机内归约；跨 rank 广播只能 push-to-all | 若新硬件具备，补一张能力表 |

## 6. 准入口径

`MI_Kernel_Agent/AGENTS.md` 规定：对 agent 的知识、skill、workflow 或策略的改动要走 improvement loop
（动机证据 → proposal → 对冻结基线做评估 → admission），**讨论不等于准入**。
因此本 skill 是**一个可评审的 proposal**，不是已准入的 agent 组件：它放在工作区，未安装进 `~/.agents/skills/`，也未提交到任何仓。
准入前应至少完成：§4 中 1/5/6/7 的验证，以及至少一个真实工况的端到端 lowering 走查。
