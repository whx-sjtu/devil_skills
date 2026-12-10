---
name: sglang-atom-pcp-migration-debugging
description: Migrates PCP to additional SGLang+ATOM models and diagnoses PCP CI/runtime failures. Use for ATOM SGLang plugin PCP ports, rebases, accuracy/performance/collective failures, torch.compile/CUDA Graph failures, trace comparisons, version compatibility, and PCP CI coverage.
---

# SGLang + ATOM PCP 迁移与故障修复 Skill

## 1. 绝对约束
> **修改的位置仅限于atom库内，不能对sglang库进行修改。**

允许：
- 读取 SGLang 源码、日志、ForwardBatch 和启动参数。
- 在 ATOM plugin 内适配 SGLang 已有接口。
- 在 ATOM 仓库内修改代码、测试和 CI。

禁止：
- 修改 SGLang `python/`、`test/`、`scripts/`、workflow。
- patch SGLang model、hook、group。
- 用 SGLang 特判掩盖 ATOM 问题。

若只能修改 SGLang 才能解决：停止实现，记录行为和阻塞点，明确报告。

## 2. 触发场景
- 新模型迁移 PCP。
- PCP group 错误或 collective hang。
- token 未切分、local Q 与 metadata 不一致。
- KV/cache slot 或 CUDA Graph 错误。
- PCP 精度、性能、MoE merge 回退。
- rebase 后 PCP CI 失败。
- 新增 PCP accuracy/benchmark。

## 3. 开始前
确认真实代码源：

```bash
git status --short --branch
git log -3 --oneline --decorate
python -c "import atom; print(atom.__file__)"
```

收集：
- ATOM worktree、branch、main 基线、已有改动。
- 启动脚本 `PYTHONPATH` 和日志对应进程。
- architecture/model_type。
- SGLang world/tp/dp/attention TP/CP。
- ATOM expected TP/PCP/DP。
- sparse prefill、index_topk、KV dtype、page size。
- MoE weight fold、CUDA Graph、TBO、spec、PP。

准备对照：纯 TP、PCP、固定 prompt、短/长 prefill、decode。

禁止从旧实验目录整文件覆盖最新 main。

## 4. 模型路径分类
优先级：

```text
模型自己的 native/dedicated attention
> 最接近的现有专用 bridge（GLM-5.2 或 DeepSeek-V4）
> legacy MLA wrapper
> 继承 DeepseekV2ForCausalLM
```

### Native ATOM bridge
例：GLM-5.2

```text
construction context
-> SGLangATOMGLM52MLAAttention
-> MLAAttention.forward_impl
-> glm52_dsa_bridge.py
```

需要专用 backend、adapter、metadata bridge、cache binding、decode graph、PCP reindex。

### Legacy MLA wrapper
例：DeepSeek-V3.2、Kimi

```text
setup_deepseek_for_sglang
-> SGLangDeepseekMLAAttention
-> AttentionForSGLang/RadixAttention
-> sparse_mla_indexer_sglang_plugin_mode
```

重点：local Q/full K、fused gate、query ranges、req id、top-k local rows。

### Dedicated bridge
例：DeepSeek-V4

```text
ATOMDeepseekV4BackendForSgl -> deepseek_v4_bridge.py
```

只复用不变量，不复制模型专属 metadata。

## 5. PCP 不变量
- Q/hidden/positions：local query rows。
- K/V：local 产生，attention 前恢复 full sequence/cache view。
- per-query metadata：与 local Q 一一对应。
- per-sequence/cache metadata：full/global。
- output：gather、round-robin rerange、trim padding。
- decode：默认不切 token。

```text
token t 属于 rank r，当 t % pcp_size == r
world = TP × PCP × DP
aiter_rank_id = pcp_rank × runtime_tp_size + tp_rank
```

## 6. ATOM 代码地图
```text
atom/plugin/config.py
  mapping、ATOM_SGLANG_PCP_SIZE、Config

atom/plugin/register.py
  model/backend 注册、init_aiter_dist

atom/plugin/sglang/runtime/model_arch.py
  prepare/construction/install/cache hooks

atom/plugin/sglang/runtime/forward_context.py
  专用 metadata、generic fallback

atom/models/deepseek_v2.py
  _pcp_active、split/gather、MoE

atom/distributed/pcp_utils.py
  split/pad/reindex/collective

atom/plugin/sglang/glm52_dsa_bridge.py
  native bridge 参考

atom/plugin/sglang/deepseek_v4_bridge.py
  dedicated bridge 参考

atom/plugin/sglang/models/deepseek_mla*.py
atom/plugin/sglang/attention_backend/sparse_mla_indexer.py
  legacy MLA 参考

atom/utils/envs.py
  ATOM-only flags
```

## 7. 最快迁移流程
### 1）打通 mapping
日志必须有：

```text
sglang_tp_size/rank
sglang_attn_tp rank/size
sglang_attn_cp rank/size
atom_tp_size/atom_pcp_size/atom_dp_size
aiter_rank_id
get_pcp_world_size/rank
```

SGLang 强制纯 CP 时，不修改 SGLang；使用 ATOM：

```bash
export ATOM_SGLANG_PCP_SIZE=2
```

### 2）注册模型
只改：

```text
atom/plugin/register.py
atom/plugin/sglang/runtime/model_arch.py
```

确认没有回退到 SGLang native model。

### 3）选择 model split/gather 位置
模型有自己的 attention 或 ForCausalLM 时：

```text
优先模仿 GLM-5.2 native bridge 或 DeepSeek-V4 dedicated bridge；
在模型自己的 forward/bridge 中接入 split、full-KV 和 final gather；
只复用 pcp_utils 与 PCP 不变量，不强制改变继承关系。
```

只有模型本身就是 DeepseekV2 派生结构，并且 forward、attention、metadata 语义兼容时，才考虑继承或复用 `DeepseekV2ForCausalLM`。该方案优先级最低。

所有路径统一 gate：

```text
pcp_size>1、prefill、非 dummy、非 decode、长 sparse batch
```

不能在 runtime 和 model 各切一次，也不能为了复用 split/gather 而破坏模型自己的 attention 架构。

### 4）构造 full metadata
先从 ForwardBatch 构造 global metadata，再统一 reindex。

### 5）切 query-side metadata
dense：

```python
local = pcp_pad_dense(full, n_pad)[owned_q]
```

ragged：

```python
padded = pcp_pad_indptr(indptr, n_pad)
local_indptr, local_indices = pcp_reindex_ragged(
    padded, indices, owned_q
)
```

dummy query 必须对应 zero-length KV。

### 6）绑定 cache
区分 full `slot_mapping`、`slot_mapping_owned`、full block tables、local output。

main 更新 cache ABI 时，同步 plugin 的：

```text
dtype、shape、parallel buffer、module attr
compressor mode、graph address、reset、relocation
```

### 7）重建 work metadata
query 数变化后重建：

```text
cu_seqlens_q、kv_indptr、work metadata/indptr、reduce maps
```

### 8）最后处理 MoE
先验证 attention/metadata 精度，再启用 MoE merge。

## 8. MoE 正确性
Weight 未按 PCP fold：

```text
每 rank 对 local token 做完整 MoE；通常无 PCP MoE collective。
```

Weight 按 TP×PCP fold，安全方案：

```text
local rows
-> pcp_allgather_rankmajor
-> 每 rank 得到相同 full token rows
-> routed partial
-> pcp_reduce_scatter
```

`pcp_all_reduce` 仅在所有 rank 同一 row 表示同一 global token 时使用。

安全：decode，各 rank 持有相同 batch。

危险：

```text
round-robin prefill:
rank0 row0=token0
rank1 row0=token1
```

Shared weight 未 fold 时，在 local rows 计算，不与 routed partial 一起 reduce。

## 9. 错误签名速查
### PCP size 为 1
查 `Config.prefill_context_parallel_size`、`init_dist_env`、rank flatten、world product。

### 有 CP 日志但 token 未减少
查实际 ATOM import、`_pcp_active`、`max_seqlen_k > index_topk`、模型 forward。

### `indptr length must be N+1`
Q 已 local，per-query metadata 仍 full。

### 缺少 cache 属性
例：`AttributeError: unified_kv_rope`

含义：main ABI 已更新，plugin allocator/binder 未同步。

### `Unsupported online quant format`
查启动格式、parser 白名单、实际 ATOM。GLM PCP CI 默认 `per_block_fp8`；不要无需求重新引入 `mxfp8`。

### env 属性缺失
例：`ATOM_LOADER_NUM_THREADS`。通常是 rebase 用旧 `envs.py` 覆盖 main。

### Collective hang
查每 rank mapping、gate 一致性、tensor shape/dtype、dummy/短 prefill 分叉。

### 仅 MoE merge=1 精度错
查 row→global token、weight fold、shared 重复 reduce、prefill/decode collective。

### Connection refused
先查 server、端口、traceback、exit code。137 是 SIGKILL，常见为 host/cgroup OOM。

### 常见非致命 warning
```text
amdsmi 缺失后的 QuickAllReduce 降级
未命中 tuned GEMM
stale entry-point 但 external package 已加载
rope/tokenizer warning 后继续运行
```

## 10. 精度与性能顺序
精度顺序：

```text
1. TP 短 prompt
2. PCP 短 dense prefill
3. PCP 单请求长 sparse prefill
4. PCP 多请求 prefill
5. decode
6. MoE merge=0
7. MoE merge=1
8. CUDA Graph
9. TBO/spec/PP
```

比较：首 token/prefill logits、attention、routed/shared MoE、decode token、cache slot。

性能：先保证精度；分类 attention/indexer/GEMM/MoE/collective/CPU metadata；检查 collective 类型、shape、bytes、group、调用栈，不只看 NCCL kernel 名。

## 11. Rebase 安全流程
```text
1. status/diff/log
2. 备份 branch 或 stash
3. fetch origin main
4. rebase 或从新 main 建 branch
5. 按语义解决冲突
6. 审计相对 main 的删除行
7. 恢复改动
8. py_compile/tests/diff check
```

高风险：`envs.py`、`plugin/config.py`、`deepseek_v2.py`、model bridge。

原则：保留 main 新字段、dtype、workspace sizing；只叠加 PCP；禁止旧文件覆盖 main。

## 12. ATOM PCP CI
参考 ATOM PR #1393。

```text
Accuracy:
  .github/benchmark/sglang_models_accuracy.json
  .github/workflows/atom-sglang-accuracy-validation.yaml

Benchmark:
  .github/benchmark/sglang_benchmark_models.json
  .github/workflows/atom-sglang-benchmark.yaml
```

同步添加：catalog、runtime/env template、manual option、workflow model/alias、nightly group、input/output/concurrency。

GLM-5.2 PCP 默认：

```text
--tp-size 4
--enable-nsa-prefill-context-parallel
--attn-cp-size 2
--nsa-prefill-cp-mode round-robin-split
--max-prefill-tokens 30720
--chunked-prefill-size 30720
per_block_fp8
ATOM_SGLANG_PCP_SIZE=2
ATOM_PCP_MOE_MERGE=1
```

## 13. 最小验证
```bash
python -m py_compile <changed-python-files>
git diff --check
python -m pytest -q tests/test_quant_config.py
python -m pytest -q tests/plugin/test_sglang_register.py
python -m json.tool <config.json>
python -c "import yaml; yaml.safe_load(open('<workflow>'))"
```

旧 mock 因 main 新 import 失败时：确认与功能无关，不修改生产代码迎合过时 mock，单独记录。

## 14. 完成标准
```text
[ ] 代码只修改 ATOM，SGLang 只读
[ ] mapping 正确，token local split
[ ] query metadata local，KV/cache metadata full
[ ] output rerange 正确
[ ] short/dummy/decode gate 一致
[ ] MoE row 语义已验证
[ ] cache 属性完整，CUDA Graph 可用
[ ] accuracy 达标，benchmark 无回退
[ ] JSON/YAML/static/tests 通过
```

## 15. 汇报模板
```text
模型:
ATOM branch/基线:
路径: native / legacy / dedicated
配置: world / TP / PCP / DP

修改:
  文件/函数:
  原因:
  作用:

验证:
  mapping/shape/accuracy/benchmark/tests:

未验证:
风险:
是否修改 SGLang: 否
是否提交/推送:
```

## 16. 最终原则
```text
先读 current main
先复用 native ATOM
先保证 local Q/full KV
先保证精度再优化通信
先证明 row 语义再 all-reduce
先保留 main 再叠加 PCP
ATOM 无法安全解决时明确报告阻塞
永远不修改 SGLang
```

## 17. V2/GLM compile 与 CUDA Graph
### MoE runtime gate 必须 opaque
不要让 dummy warmup 固化 `_pcp_moe_merge_active()`。结构 gate 固定调用
shape-preserving custom op，op 内实时读取 ForwardContext：
```text
dummy -> ordinary MoE
sparse prefill -> AG + MoE + RS
decode/未 split prefill -> MoE + AR
```
PCP merge 启用时必须注册 MoE 到 `static_forward_context`，不能只在
dual-stream/standalone-shared 分支注册。

### Compile 所有权
SGLang `--enable-torch-compile` 主要覆盖 CudaGraphRunner 的小 batch Decode，
不等于 native ATOM Prefill compile。`TORCHINDUCTOR_COMPILE_THREADS` 也不是开关。
若实验 ATOM-owned Prefill compile：
```text
SGLang：只管理 CUDA Graph
ATOM：level=2，use_cudagraph=False
真实 Prefill：compile
dummy/decode/SGLang capture：eager
```
不要同时无 gate 地启用 SGLang outer compile 和 ATOM inner compile。专用开关只能在
分支已实现对应逻辑时使用，例如 `ATOM_SGLANG_ENABLE_TORCH_COMPILE=1`。

### 常见错误
```text
CompiledKernel.__del__ -> hipModuleUnload -> HIP 900
  capture 中发生 kernel unload；参考 native ATOM pause-GC，注意引用计数析构不受
  gc.disable() 控制。

compile_sizes is None
  plugin 未完成 ATOM compilation config 初始化。

VllmBackend can only be called once
  同一 stateful backend 被不同 capture shape 再次调用；不要直接复用第一张 graph。

wrong number of dimensions
  graph/cache 来自不同输入 rank/shape；检查 capture gate，并在代码变化后清理旧缓存。
```

## 18. 性能 trace 判读
比较 trace 时必须保持相同 Prefill/Decode step 数和 shape，并同时看：
```text
GPU kernel 总工作量
单次 launch 时延
kernel window
GPU busy union / idle
CompiledFxGraph
record_param_comms
_allgather_base
```
若 MoE/Attention/NCCL 单次时延接近，但 SGLang ATOM 更慢，优先找 Host 空洞，不要先调
kernel。GLM PCP4 的健康 shape 证据：
```text
Attention M = T/4
MoE gate M = T
```
`CompiledFxGraph=0` 说明 Prefill 未进入 ATOM compile；Decode CUDA Graph replay
可能只显示 `hipGraphLaunch`，不能据此判断构图时是否 compile。

## 19. 版本配对
先核对 ATOM main 声明支持的 SGLang 版本。示例：
```text
ATOM main 面向 SGLang 0.5.15.post1
当前 SGLang 为 v0.5.12
```
出现 `No module named sglang.srt.layers.attention.dsa_backend` 属于接口版本不匹配，
不是 PCP/compile 错误。选择匹配版本，或只在 ATOM 内显式 backport compatibility；
不要通过修改 SGLang 解决。
