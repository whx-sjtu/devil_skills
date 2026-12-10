# SGLang + ATOM TBO 开发与排障手册

本文由 `README-sgl-atom-TBO-total.md` 的实现演进、问题复盘和验收结论提炼，
用于：

- 修复 SGLang external model package 运行 ATOM TBO 时的报错、hang、精度或性能问题；
- 将当前 DeepSeek V3/V3.2 的 TBO 适配扩展到其他 ATOM 模型；
- 审查涉及 `atom/plugin/sglang/`、ATOM TBO、MORI、padding、metadata、
  CUDA Graph 的代码更新。

## 0. 绝对边界：只改 ATOM

允许修改的范围仅为当前 ATOM 仓库。

可以读取 SGLang 源码确认 API、数据结构和调用顺序，但禁止：

- 修改 SGLang checkout 中的任何 Python/C++/HIP 文件；
- 向 SGLang 仓库写补丁或复制一份修改后的 SGLang 源文件；
- 通过修改 SGLang scheduler/executor 来绕过 ATOM adapter 问题；
- 让部署依赖一个未提交到 ATOM 的手工 SGLang 补丁。

兼容性必须在 ATOM 内实现。优先顺序：

1. ATOM adapter 转换或验证；
2. ATOM plugin runtime context；
3. ATOM model adapter spec；
4. ATOM-owned、版本保护的 runtime compatibility patch；
5. 无法安全适配时明确 fallback 到普通 forward。

`sglang_tbo_compat_patches.py` 中的 monkey patch 代码属于 ATOM，但必须满足：

- 安装入口在 `atom/plugin/sglang/prepare.py`；
- 修改最小、可重复安装、带版本/能力检测；
- 不覆盖 SGLang 已正确实现的逻辑；
- SGLang 升级后重新验证，过时 patch 应删除。

## 1. 事实优先级

原始 total 文档包含从 v0.5.12 bring-up 到 v0.5.15 的历史记录，部分早期结论
已被后续实验推翻。判断时按以下优先级：

1. 当前 ATOM 源码与当前已安装 SGLang 源码（只读）；
2. 本手册 §2–§14 的架构契约、排障流程和验证矩阵；
3. 外部 `README-sgl-atom-TBO-total.md` 的 §26–§30，仅在追溯历史实验或性能
   对照时使用；
4. total 文档 §1–§25 仅用于理解问题演进和复现旧故障，不得作为当前实现依据。

不要恢复已经删除的 bring-up 开关、KV trim 或旧版 SGLang 源码 patch，除非当前
源码和可重复实验重新证明它们必要。

## 2. 一句话架构

```text
TBO = SGLang 生成两个 child ForwardBatch
    + ATOM 验证并执行两个完整 child forward
    + MORI 在 compute/comm stream 间异步重叠
```

职责必须保持单一：

### SGLang 拥有

- `--enable-two-batch-overlap` 用户开关；
- prefill/decode eligibility；
- DP rank 间调度同步；
- split point 和 `tbo_split_seq_index`；
- `tbo_children`、`tbo_parent_token_range`、`tbo_padded_len`；
- child attention backend；
- SGLang CUDA Graph runner/capture 生命周期。

### ATOM 拥有

- 检查 SGLang children 是否可被完整模型 child forward 安全执行；
- 将 child 映射为 `UBatchSlice`，但不重新决定 split；
- full TP/model-parallel group 上的 adapter gate；
- parent/child ATOM ForwardContext；
- child-local SGLang metadata 视图；
- 双 persistent worker、TBOContext、GPU/CPU event；
- MORI ubatch instance 0/1 和 async prepare/finalize；
- real-token output trim 和顺序合并；
- 所有兼容 patch 和新模型适配。

### 明确禁止

- plugin 路径调用原生 `maybe_create_ubatch_slices()` 重新切分；
- 同时运行 SGLang op-level TBO executor 与 ATOM ubatch executor；
- ATOM 再做一套 scheduler eligibility collective；
- 在某个 rank 本地决定执行两个 child，而其他 rank 执行 parent；
- 修改 SGLang 来迎合 ATOM 的 metadata 或 padding 假设。

## 3. 当前调用链

```text
SGLang Scheduler / DP-attention preparation
  -> 同步 global mode、token counts、TBO eligibility
  -> TboForwardBatchPreparer 生成 parent.tbo_children
  -> SGLang ModelRunner
  -> _AtomCausalLMBaseForSglang.forward()
  -> SGLangPluginRuntime 建立 parent ATOM context
  -> _try_forward_with_atom_tbo()
  -> prepare_sglang_tbo_forward_inputs()
       -> adapt_sglang_tbo_ubatch_slices()
       -> _sync_atom_tbo_adapter_gate()
       -> normalize_child_forward_batches()
  -> SGLangPluginUBatchWrapper.forward_with_sglang_children()
       -> prepare_sglang_ubatch() x 2
       -> make_tbo_contexts()
       -> 两个 persistent worker
       -> 每个 worker 绑定三类 child context
       -> 完整 model(input_ids, positions)
       -> trim 到 real tokens
  -> 按 child index 拼接
  -> logits processor / sampler
```

普通 fallback 是设计的一部分。`tbo_children=None`、空 child、decode batch size 1、
idle rank 或 cross-rank gate 失败时，应让全部 rank 执行 parent forward。

## 4. 三类 context 必须同时正确

每个 worker 进入模型前必须绑定：

1. **ATOM ForwardContext**
   - positions、batch size、graph_bs、DPMetadata；
   - `is_prefill`、`dp_uniform_decode`；
   - KV cache、main stream、graph runtime mode；
   - `ubatch_token_offset`。

2. **SGLangForwardBatchMetadata**
   - 当前 child ForwardBatch；
   - child-local token/request metadata；
   - `save_kv_cache`。

3. **SGLang child attention backend**
   - 从当前 `TboAttnBackend.children[idx]` 获取；
   - 通过 ATOM-owned ContextVar compatibility patch 绑定；
   - 禁止两个 worker 共享并覆盖进程级 backend 状态。

典型症状：

- 只绑 ATOM context：attention 仍读取 parent SGLang batch；
- 只绑 SGLang metadata：ATOM MoE/KV 仍使用 parent shape；
- child backend 绑定竞态：两个 worker 偶发使用对方 backend，表现为精度漂移或 HIP fault。

## 5. Token 与 padding 契约

同一个 child 至少存在四种长度：

1. `real tokens`
   - `UBatchSlice.token_slice` 的长度；
   - child-local metadata 和 output trim 的依据。

2. `raw parent range`
   - `child.tbo_parent_token_range`；
   - 可能包含 parent 尾部 padding。

3. `physical execution length`
   - `child.tbo_padded_len == len(child.input_ids) == len(child.positions)`；
   - 包含 DP MAX_LEN、attention TP/CP 对齐或 graph bucket padding。

4. `cross-rank graph_bs`
   - prefill 时取当前 child execution length 与该 child 跨 rank 最大 real-token
     数的最大值；
   - 用于 MORI buffer shape 对齐。

永远保持：

```text
padding 可以参与物理执行和 collective shape
padding 不能变成真实 token
padding 不能进入最终真实 output
padding 不能让 child metadata 保留错误的 parent 坐标
```

### Adapter 规则

- 使用 `num_token_non_padded_cpu` 作为 parent 真实 token 数的权威来源；
- `_compute_child_real_token_range()` 只裁逻辑范围，不裁 SGLang child tensor；
- 直接使用 SGLang 已 pad 的 child `input_ids` 和 `positions`；
- 不要 trim 后再 `_pad_first_dim` 重建输入；
- child output 必须按 real-token 数裁剪后再拼接；
- normalize 在 CUDA Graph capture 中运行，禁止对 GPU scalar `.item()`。

### Child-local metadata

Request-boundary split 的第二个 child 常保留 parent-global `extend_start_loc`，
必须减去 child token 起点。Single-request two-chunk 的 request slice 会重叠，
不能套用 request-boundary 的偏移规则。

保留 parent token range 仅用于输出顺序；给完整 child model forward 看到的
token count、global token count 和 offset 必须描述 child 自身。

## 6. Cross-rank gate

SGLang 已同步 scheduler eligibility，但 ATOM adapter 还必须验证：

- 当前 rank 恰好有两个 child；
- 两个 child 都有非零 real tokens；
- token ranges 连续、无 gap、无 overlap、未越过 parent input；
- 所有参与 child model forward collective 的 rank 都能执行两个 child。

Adapter gate 必须覆盖完整 TP/model-parallel group，而不是只覆盖 EP subgroup。
原因是 child forward 不仅包含 MoE EP collective，还包含 non-MoE TP collective。

Gate all-gather：

```text
[local_ready, ub0_real_tokens, ub1_real_tokens]
```

任一 rank `local_ready=0`：全部 fallback。

全部 ready：

```text
ub_max_tokens_across_dp[i] = max(rank_i_child_real_tokens)
```

不要把该 gate 改成 EP-only，也不要为了提高覆盖率允许某些 rank 单独进入 TBO。

## 7. Prefill、decode 与 `dp_uniform_decode`

`dp_uniform_decode=True` 的语义是：所有 DP rank 当前都在纯 decode，可使用
uniform/static decode 假设。它不是“本 rank 不是 prefill”。

SGLang 的 `forward_batch.is_extend_in_batch` 是 DP 同步后的全局状态。当前 plugin
仅在 ATOM TBO + DP attention 开启时用它修正 `dp_uniform_decode`：

```text
TBO disabled 或 DP attention disabled -> 保持 legacy True
TBO enabled 且任一 rank 有 extend    -> False
TBO enabled 且所有 rank 纯 decode     -> True
```

该修正来自 skewed TBO prefill 故障：child 继承默认 `True` 后误入
uniform-decode MORI 路径，可能错误裁剪 variable-length buffer，最终以异步 HIP
错误暴露。

修改该字段时必须同时检查：

- parent 到 child context 的传播；
- MORI dispatch buffer trim；
- 非 MORI DP all_gather/reduce_scatter 路径；
- mixed/tail/idle rank；
- TBO-disabled baseline 是否保持不变。

## 8. TBO 执行和 MORI overlap

`SGLangPluginUBatchWrapper` 使用两个 persistent worker。每个 child 有独立
TBOContext，但共享 compute stream，并使用独立 comm stream。

关键同步：

```text
compute -> record compute_done -> CPU yield -> comm waits
comm    -> record comm_done    -> CPU yield -> compute waits
```

MORI 需要：

- 一个普通同步 handle；
- ubatch 0、1 各自的 TBO handle/instance；
- `tbo_active()` 为真时才启用 async prepare/finalize；
- dispatch/combine hook 注册到正确 partner ubatch；
- instance id 与 ubatch id 始终对应。

两条 stream 并不等于 overlap。必须在 trace 中确认一个 ubatch 的 MORI 时间区间与
另一个 ubatch 的计算时间区间真实重叠。

## 9. 报错定位决策树

### 9.1 完全没有触发 TBO

按顺序检查：

1. SGLang 是否启用 `--enable-two-batch-overlap`；
2. `--enable-two-batch-overlap` 是否通过 `atom/plugin/config.py` 映射为
   ATOM `enable_tbo=True`；
   - `SGLANG_ATOM_TBO_MODE=all`（默认）：`enable_tbo_decode=True`；
   - `SGLANG_ATOM_TBO_MODE=prefill`：`enable_tbo_decode=False`；
   - plugin TBO 入口 `_try_forward_with_atom_tbo()` 只 gate `enable_tbo`，
     decode 是否产生 `tbo_children` 仍由 SGLang scheduler 决定；不能假设
     `prefill` 模式会自动关闭 SGLang decode split。
3. 当前架构是否创建了 `SGLangPluginUBatchWrapper`；
4. `uses_context_only_forward` 分支是否被执行；
5. parent 是否有两个 `tbo_children`；
6. 两个 child 是否都有 real tokens；
7. adapter gate 是否因某个 idle/tail rank 全局 fallback；
8. decode 时本地是否能形成两个非空 child：real token ranges 必须连续、
   无 gap/overlap，且两个 child 的 real token 数均大于 0；batch size 至少为
   2 只是常见必要条件，不是充分条件；
9. prefill threshold 为 0 时，是否误以为 two-chunk 仍会触发。

`--tbo-token-distribution-threshold=0` 只关闭 single-request two-chunk，
不会关闭 request-boundary TBO。

### 9.2 Collective hang

优先怀疑：

- rank 间 TBO/fallback 决策不同；
- gate 使用了 EP subgroup 而不是完整 TP group；
- child 数量、调用次数或 ubatch 顺序不一致；
- 某 rank 的 child 被 padding trim 成空；
- `graph_bs` 或 DPMetadata 跨 rank 不一致；
- MORI handle instance 0/1 绑定错误；
- 两个 stream 共享了非 stream-safe workspace/semaphore。

先用 `[[debug-agent-locate-kernel]]` 的 rocgdb 流程定位实际卡住的 collective
kernel 和 PC，再修改代码。不要用 `torch.cuda.synchronize()` 作为提交修复。

### 9.3 HIP memory fault / illegal access

1. 找最早失败的 kernel，不要把最后报错的 MORI finalize 当根因；
2. 检查 `dp_uniform_decode` 是否错误；
3. 比较 real tokens、execution length、graph_bs、dispatch receive length；
4. 检查 child metadata 和 buffer bounds；
5. 检查双 worker 是否并发使用单例 workspace/autotune state；
6. 用 debug-agent 获取 fault kernel、reason 和 PC；
7. 用 eager/serial/zero-input 等实验只做根因隔离，不直接提交为最终修复。

### 9.4 精度下降但不 crash

优先检查：

- parent 尾部 padding 是否进入 child real range；
- child1 `extend_start_loc` 是否仍为 parent-global；
- child attention backend/metadata 是否绑定正确；
- padded KV write 是否只进入 SGLang 保留的 dummy slot；
- output 是否在 concat 前按 real tokens 裁剪；
- request-boundary 与 two-chunk 是否错误共享同一 normalize 规则；
- tokenizer、chat template、checkpoint、kernel 配置是否与 baseline 一致。

使用 `[[dump-bisect-debug]]` 对比非 TBO/TBO 中间张量；不要仅依据最终 GSM8K
分数猜测层级。

### 9.5 CUDA Graph capture/replay 失败

检查：

- synthetic capture batch 是否有权威 non-padded token count；
- capture 中是否出现 GPU scalar `.item()`；
- metadata tensor 是否按 capture bucket 正确切片；
- child backend 是否为 capture child；
- eager 成功而 graph 失败时，先定位 capture 或 replay 的最早差异；
- compatibility patch 是否仍适用于当前 SGLang 版本。

不要恢复已经删除的 replay patch，除非当前调用链证明 replay 确实缺失必要步骤。

### 9.6 TBO 反而更慢

先排除不公平对照：

- profiler stack/shape 记录会放大 persistent worker launch skew；
- 小 batch 切成 2+2 时固定调度成本可能超过通信隐藏收益；
- Native ATOM prefill gate 可能根本没有触发 TBO；
- SGLang persistent MLA 与 Native non-persistent MLA 不是同一 kernel；
- 尾流、idle rank 和 mixed 调度会降低 step 级 TBO coverage；
- trace 中部分 MORI 可能仍落在主流。

分别报告 prefill、decode、TTFT、ITL、total throughput 和 TBO coverage，不要用
单个聚合吞吐数字证明 TBO 有效。

## 10. 适配到其他模型

当前 `_AtomCausalLMBaseForSglang` 只为明确白名单架构创建 TBO wrapper。
新增模型时不要直接扩大白名单；依次完成以下审计。

### Step 1：确认 forward 形态

- 模型必须走 `uses_context_only_forward` 分支；
- child 完整 forward 至少能由 `model(input_ids, positions)` 驱动；
- 不依赖 parent-only `intermediate_tensors`、`inputs_embeds` 或 PP proxy；
- output 必须符合 `UBatchModelOutput`：tensor，或 hidden states + aux 列表；
- 模型 forward 所需的其他信息必须能从 thread-local ATOM/SGLang context 获得。

如果不满足，在 ATOM wrapper/runtime 增加显式适配或保持 fallback；不能修改
SGLang 调用签名。

### Step 2：确认 model adapter spec

在 `atom/plugin/sglang/runtime/model_arch.py` 审计：

- `uses_context_only_forward`；
- config preparation；
- construction context；
- attention/model adapter installation；
- KV/cache view binding；
- draft/target model差异。

只在契约经测试后才把新架构加入 ATOM TBO wrapper 白名单。

### Step 3：确认 attention

- SGLang 当前 backend 必须提供两个 child backend；
- 两个 worker 必须通过 ContextVar 绑定不同 child backend；
- attention 读取 child-local batch，而不是 parent；
- KV slot mapping、save_kv_cache、prefix/extend metadata 对 padding 安全；
- 模型特有 metadata 在 eager 与 graph capture 下都能构造；
- 不在 `@support_torch_compile` 模型文件里加入调试代码。

### Step 4：确认 MoE/collective

- 模型是否真的走 MORI all-to-all；
- routed/shared expert 的 reduce 语义是否与完整 child forward 一致；
- prepare/finalize 是否经过统一 modular entry；
- TBO active 时能否使用两个独立 handle；
- kernel workspace、autotune cache、semaphore 是否允许跨 stream 并发；
- 模型是否存在新的 token/dispatch 上限。

非 MoE 模型可能没有可隐藏的 all-to-all；即使功能可运行，也不能假定 TBO 有收益。

### Step 5：确认模型特有状态

逐项搜索模型 forward 中依赖全 batch 坐标的状态：

- token-to-row mapping；
- positions / rotary offsets；
- state cache / compressor state；
- sparse attention index；
- auxiliary hidden states；
- logits gather；
- speculative decode metadata；
- whole-forward output buffer 写入。

在 child 内写 whole-forward buffer 时必须加 `ubatch_token_offset`。临时状态必须
thread-local、child-local 或 stream-keyed，不能让两个 worker 写同一片 scratch。

### Step 6：最小开放

先只在 ATOM 白名单中开放目标架构，并保持以下情况 fallback：

- embeddings；
- pipeline-parallel proxy；
- unsupported intermediate tensors；
- 空 child；
- graph capture 尚未适配的 mode；
- speculative path 尚未验证。

不要为了“覆盖更多 step”删除安全 gate。

## 11. 验证矩阵

每个修复或新模型适配至少覆盖：

### A. 非 TBO baseline

- 相同 DPEP/MORI 配置，关闭 TBO；
- server 启动和模型加载；
- prefill + decode；
- correctness 基线；
- 确认 TBO 专用改动没有改变非 TBO context/path。

### B. Request-boundary prefill

- threshold=0；
- 至少两个请求；
- 两个 child 非空；
- 检查 token ranges、execution lengths、child-local offsets；
- 先禁用 CUDA Graph 缩小变量。

### C. Single-request two-chunk

- threshold>0；
- 一个足够长且不均衡的 extend request；
- request slices 可重叠，token slices 必须连续且不重叠；
- 覆盖 parent tail padding。

### D. Skewed DPEP prefill

- DP ranks token 数明显不均；
- 包含 idle/tail rank；
- 验证 `dp_uniform_decode=False`；
- 无 HIP fault、hang 或错误 buffer trim。

### E. Decode

- 每个活跃 rank batch size >= 2；
- 足够并发覆盖全部 DP rank；
- eager 后再 CUDA Graph；
- 检查两个 child backend 和 MORI instance。

### F. Mixed/tail/fallback

- 一个 rank prefill、其他 rank decode/idle；
- 任一 child 空时所有 rank fallback；
- 请求尾流下不 hang；
- 记录 TBO coverage，不要求 100%。

### G. Correctness

- 相同 tokenizer、chat template、checkpoint 和 seed；
- deterministic prompts 先做逐 token 对比；
- 再跑 GSM8K 或目标模型适用的 accuracy 集；
- TBO on/off 结果与已知 baseline 对齐。

### H. Trace 与性能

- 功能 trace：确认两个 ubatch、独立 comm stream、MORI 与计算重叠；
- 性能 run：关闭 profiler stack/shape；
- prefill-focused 与 decode-focused 分开；
- 对齐 attention/MoE kernel 模式；
- 报告覆盖率和 fallback 原因。

## 12. 启动与 workload 注意事项

典型 SGLang plugin 环境：

```bash
export SGLANG_PLUGINS=atom_sglang
export SGLANG_EXTERNAL_MODEL_PACKAGE=atom.plugin.sglang.models
export AITER_LOG_LEVEL=WARNING
```

典型 DPEP TBO 参数：

```text
--tensor-parallel-size 4
--data-parallel-size 4
--expert-parallel-size 4
--enable-dp-attention
--enable-two-batch-overlap
--tbo-token-distribution-threshold 0.48
--moe-a2a-backend mori
--attention-backend aiter
--chunked-prefill-size -1
--kv-cache-dtype fp8_e4m3
```

可选环境变量：

```bash
# 默认 all；prefill 只改变 ATOM enable_tbo_decode，不关闭 SGLang TBO 总开关
export SGLANG_ATOM_TBO_MODE=all  # 或 prefill
```

参数必须按当前 SGLang版本核对，只读检查 SGLang定义，不在 SGLang仓库修参数。

Workload 约束：

- benchmark 和 server 使用同一 tokenizer；
- 并发必须覆盖所有 DP rank；
- decode 每个活跃 rank 至少两个请求才可能 split；
- 关注 MORI per-rank token 上限，历史值 16384 需按当前 backend 再确认；
- scheduler chunking 会改变原始 prompt shape；
- `/health` 成功不等于模型已加载，必须检查进程日志和 GPU VRAM。

启动前清理 ATOM compile cache；代码更新后不要复用旧 graph/compile artifact。

## 13. 修改位置决策

| 问题 | ATOM 中优先修改位置 |
|---|---|
| child range/padding/offset | `atom/plugin/sglang/tbo/adapter.py` |
| all-rank ready/shape 同步 | `atom/plugin/sglang/tbo/forward_inputs.py` |
| child context、worker、output merge | `atom/plugin/sglang/tbo/ubatch_wrapper.py` |
| SGLang API/backend 兼容 | `atom/plugin/sglang/tbo/sglang_tbo_compat_patches.py` |
| parent ATOM/SGLang context | `atom/plugin/sglang/runtime/forward_context.py`、`context.py` |
| 新模型能力声明/adapter | `atom/plugin/sglang/runtime/model_arch.py` |
| wrapper gate/fallback/白名单 | `atom/plugin/sglang/models/base_model_wrapper.py` |
| frontend 无关 TBO event/split core | `atom/utils/tbo/` |
| frontend 无关 MORI async | `atom/model_ops/fused_moe/`、`atom/model_ops/moe.py` |

如果根因看似在 SGLang scheduler：

1. 先确认 SGLang 当前行为是否符合其自身契约；
2. ATOM 只消费已有 children；
3. 可安全转换则在 adapter 转换；
4. 不可安全转换则 gate fallback；
5. 不通过修改 SGLang scheduler 强行生成 ATOM 想要的 split。

## 14. 代码审查检查表

- [ ] 修改只发生在 ATOM 仓库；
- [ ] 没有第二套 split/eligibility 来源；
- [ ] 没有 rank-local collective 分叉；
- [ ] full TP group gate 保持完整；
- [ ] logical token 与 physical padding 分离；
- [ ] child metadata 是 child-local；
- [ ] parent/child `dp_uniform_decode` 语义正确；
- [ ] 三类 child context 均正确绑定；
- [ ] 没有 capture 路径 GPU `.item()`；
- [ ] 没有共享非 stream-safe scratch/workspace；
- [ ] output 在 concat 前 trim；
- [ ] fallback 对所有 rank 一致；
- [ ] 非 TBO baseline 已验证；
- [ ] eager、graph、prefill、decode、mixed 均已考虑；
- [ ] 精度和性能结论有对应 workload/trace 证据；
- [ ] 修复后已在 ATOM 内搜索并处理同类模式。

## 15. 最终心智模型

遇到任何问题，依次回答：

1. **SGLang 是否真的创建了两个合法 child？**
2. **ATOM adapter 是否在所有 collective rank 上给出同一决定？**
3. **logical token、physical padding、graph_bs 是否被混淆？**
4. **每个 worker 是否绑定了正确的三类 child context？**
5. **MORI instance、stream、event、workspace 是否能安全并发？**
6. **错误来自首次异常，还是异步传播后的受害 kernel？**
7. **修复是否仅在 ATOM，并保持非 TBO baseline？**

只有这七个问题都能用源码和运行证据回答，才可以认为 TBO 修复或新模型适配完成。
