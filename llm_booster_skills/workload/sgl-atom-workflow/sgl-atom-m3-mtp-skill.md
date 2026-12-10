---
name: migrate-sglang-atom-mtp
description: 将 ATOM speculative/EAGLE/MTP 模型迁移到不同版本的 SGLang plugin，并系统诊断插件注册、MXFP8 loader、逻辑/物理 KV 层映射、eager、并发、TP、continuous batching、FP8 KV/index cache 和 CUDA Graph 下的错误。模型在 native ATOM 正常，但在 SGLang + ATOM 中出现插件未加载、GPU capability gate、接受率下降、KV metadata 不对齐、graph/eager 分叉或 graph capture 崩溃时使用。
---

# SGLang + ATOM MTP 迁移与接受率调优 Skill

## 1. 目标

将一个已经在 native ATOM 中支持 MTP/EAGLE 的模型迁移到 SGLang + ATOM plugin，并保证：

1. target/draft 模型计算路径正确；
2. target prefill、draft propose、target verify、draft extend 语义对齐；
3. eager 单并发和多并发接受率接近 native ATOM；
4. continuous batching 下 per-request 状态不会错行；
5. TP rank 的最终 verify 状态一致；
6. CUDA Graph replay 与 eager 使用同一份动态 MTP 状态；
7. 兼容代码只放在 ATOM，不直接修改 SGLang。
8. SGLang 只看到物理 KV pool 层范围，ATOM bridge 单独维护逻辑模型层号。
9. 不在 `@support_torch_compile` 模型类中加入 SGLang runtime 状态。

## 2. 强制原则

### 2.1 只修改 ATOM

优先使用：

- ATOM external model wrapper；
- metadata bridge；
- ATOM plugin runtime；
- ATOM 注册阶段 monkey patch。

禁止直接修改：

```text
sglang/python/sglang/...
```

如果必须扩展 SGLang class：

1. 在 ATOM `register.py` 保存原方法；
2. 定义 wrapper；
3. 替换 class method；
4. 添加幂等 marker；
5. 不改变非目标模型行为。

### 2.2 一次只改变一个语义变量

不要同时修改：

- target max_seq_len；
- draft max_seq_len；
- position offset；
- context_lens；
- slot_mapping；
- reject lifecycle。

每个实验必须保留：

- 修改前日志；
- 修改后日志；
- 单并发结果；
- 多并发结果。

### 2.3 先找最早分叉，再看最终接受率

最终接受率低只是结果。必须定位第一个语义不同的阶段：

```text
target prefill
  -> target aux hidden
  -> first draft
  -> draft step 2/3
  -> target verify
  -> reject state
  -> next draft extend/decode
```

### 2.4 模型代码与插件状态分离

`@support_torch_compile` 装饰的模型文件必须保持框架无关。以下信息放在 SGLang plugin config hook、wrapper 或 attention bridge：

```text
target layer count
draft logical layer offset
SGLang physical start_layer/end_layer
external loader flags
SGLang version capability detection
```

模型结构约束也在构造前验证。例如当前 ATOM SGLang EAGLE3 只支持一个 draft layer，应在 `prepare_draft_model_config` 中校验，而不是给模型类增加运行时状态。

## 3. 迁移前信息收集

记录以下配置：

```text
target checkpoint
draft checkpoint
speculative algorithm
num speculative steps
num verify tokens
topk
TP/DP/PP
KV dtype
page/block size
context length
attention backend
CUDA Graph on/off
torch compile on/off
radix/prefix cache on/off
SGLang old/new version
graph runner capture/replay API
FutureMap API
ForwardMode draft-extend API
KV pool/index cache concrete dtype
plugin entry point discovery
installed package metadata path
external loader/quant patch marker
logical draft layer id
physical draft pool range
```

确认 native ATOM：

- target 模型类；
- draft 模型类；
- target attention 实现；
- draft attention 实现；
- draft KV cache shape；
- auxiliary hidden layer ids；
- rejection sampler；
- graph 支持方式。

## 4. 建立四组基线

至少运行：

| 编号 | 环境 | 并发 | Graph |
|---|---|---:|---|
| A | SGLang + ATOM | 1 | off |
| B | SGLang + ATOM | 目标并发 | off |
| C | native ATOM | 目标并发 | off |
| D | SGLang + ATOM | 目标并发 | on |

所有基线必须使用：

- 相同 prompt；
- 相同 max_tokens；
- temperature=0；
- top_p=1；
- top_k=1；
- 相同 sampling seed；
- 相同 stop/EOS；
- 相同 checkpoint；
- 相同 TP 和 KV dtype。

记录：

```text
Average toks/fwd
Accepted Draft / Total Draft
Acceptance rate
accepted-token distribution
request count
completion token count
output text/hash
decode graph coverage
throughput
```

不要直接比较不同 workload 的累计接受率。

## 5. 推荐并发测试方法

使用 barrier 同时释放请求，避免请求逐个进入：

```bash
CONCURRENCY=1  RUN_TAG=c1  bash concurrent_mtp_requests.sh
CONCURRENCY=16 RUN_TAG=c16 bash concurrent_mtp_requests.sh
```

每个请求保存：

```text
payload
response
HTTP status
latency
finish_reason
token usage
```

先用完全相同 prompt 强制形成多请求 decode batch，再使用真实数据集验证泛化。

## 6. 统一 MTP-ALIGN 日志协议

native ATOM 和 SGLang + ATOM 使用相同 stage 名和字段。

### 6.1 Stage

```text
target_prefill_metadata
target_aux_to_draft
draft_prefill
draft_prefill_result
draft_extend
draft_extend_input
draft_extend_patched_tokens
draft_extend_result
draft_decode
draft_decode_step
draft_decode_metadata
draft_step_out
draft_result
target_verify_metadata
target_verify_result
future_state_store
future_state_resolve
```

### 6.2 Metadata 字段

```text
call
step
bs
query_lens
raw_positions
effective_positions / position_offset
context_lens
slot_mapping
block_table head
max_q
max_k
num_reject
```

### 6.3 Token/hidden 字段

```text
input_ids
target_next_ids
draft candidates
target argmax
accepted drafts
output tokens
hidden norm
hidden sum/checksum
```

### 6.4 Lifecycle 校验字段

```text
frontier_slot_ok
rotated_suffix_ok
state rows before/after filter
future indices
```

日志必须限流，并在 graph capture 中禁止 GPU-to-CPU 同步。

## 7. 接受率诊断核心方法

### 7.1 计算逐位置前缀接受率

对于 K 个 draft tokens：

```text
P1 = draft_1 == target_1
P2 = P1 and draft_2 == target_2
P3 = P2 and draft_3 == target_3
...
```

同时计算条件接受率：

```text
P(draft_2 accepted | draft_1 accepted) = P2 / P1
P(draft_3 accepted | draft_2 accepted) = P3 / P2
```

### 7.2 用逐位置结果定位阶段

#### 第一 token 已下降

优先检查：

- target prefill logits；
- target auxiliary hidden states；
- draft prefill input；
- prompt tokenization；
- first draft token mapping；
- target/draft checkpoint。

#### 第一 token 正常，第二/第三 token 下降

优先检查：

- draft decode position offset；
- draft context_lens；
- draft slot_mapping；
- draft KV page/block table；
- draft max_seqlen_k；
- draft cache/scale layout；
- merge 后 batch metadata。

这是多并发接受率问题最常见的模式。

#### 第一轮正常，reject 后下降

优先检查：

- accept_lens 到 num_reject 的转换；
- rejected suffix token 布局；
- draft extend 输入；
- compact/frontier 语义；
- FutureMap/filter/merge；
- 下一轮 KV 写槽位。

#### Eager 正常，Graph 下降

优先检查：

- 动态 state 是否进入固定地址 graph buffer；
- capture 时 Python 分支是否被固化；
- replay 是否 copy 最新 state；
- padding 行是否清零；
- graph metadata tensor 地址是否稳定；
- capture 内是否存在 `.item()`/`.cpu()`。

#### 单并发正常，多并发下降

优先检查：

- 每请求 state 是否错行；
- merge/filter 后 tensor 顺序；
- batch padding；
- FutureMap 跨 stream race；
- block table row；
- graph bucket padding；
- rank 间状态。

## 8. Metadata 不变量

每个请求独立校验。

### 8.1 Position

明确区分：

```text
raw scheduler position
model RoPE effective position
KV logical position
physical slot
```

EAGLE 模型可能使用：

```text
effective_position = raw_position + 1
```

不要假设 RoPE position 与物理 KV offset 必须数值相同。

### 8.2 Context 与 slot

如果采用 compact 语义：

```text
context_lens = accepted sequence length
slot = compact context_lens - 1
```

如果 native ATOM 采用 speculative frontier：

```text
position_lens = effective position-derived length
context_lens = position_lens + num_reject
frontier logical slot = context_lens - 1
physical slot = block_table(frontier logical slot)
```

禁止混用：

```text
frontier context + compact slot
```

### 8.3 Frontier slot 公式

```python
logical_slot = context_lens - 1
block_index = logical_slot // page_size
block_id = block_tables[row, block_index]
physical_slot = block_id * page_size + logical_slot % page_size
```

必须支持跨 page boundary，不能简单对物理 slot 加 num_reject。

### 8.4 max_seqlen_k

从 native 日志确定语义：

```text
context=51, native max_k=51
```

不要凭直觉添加 `+1`。

Graph capture 时无法使用 GPU `.item()`，需要静态 capture 上界；eager 与 graph 可以使用不同的 Python max 上界，但有效 `context_lens` 必须一致。

### 8.5 固定宽度 speculative QO layout

不要假设：

```text
extend_seq_lens == 实际 query tensor width
```

部分新版本的 `DRAFT_EXTEND_V2` 使用固定 padded tree width：

```text
query.shape[0] = batch_size * spec_info.num_tokens_per_req
```

但 `extend_seq_lens` 可能表示 accepted/valid token 数。必须校验：

```text
tokens_per_req = spec_info.num_tokens_per_req
query_rows == batch_size * tokens_per_req
cu_seqlens_q = [0, tokens_per_req, 2 * tokens_per_req, ...]
max_seqlen_q = tokens_per_req
```

若日志出现：

```text
query_rows / batch_size = 4
max_seqlen_q = 1
```

这是明确的 grouped-query layout 错误，会导致 paged attention 非法访问或错误输出。不要通过把 `DRAFT_EXTEND_V2` 改成 prefill 来掩盖。

## 9. Draft-extend token 布局

先确认两个框架候选布局。

常见 SGLang verify 布局：

```text
[target_next, draft_1, draft_2, draft_3]
```

常见 native draft-extend 布局：

```text
[draft_1, draft_2, draft_3, target_next]
```

构造左旋候选：

```python
rotated = torch.roll(candidates, shifts=-1, dims=1)
```

处理规则：

1. 保留 target 已接受或修正的前缀；
2. rejected suffix 从 rotated candidates 填回；
3. 必须填最后一列 target_next；
4. 不允许 rejected suffix 大量残留 token 0。

校验：

```text
rotated_suffix_ok=True
```

若日志中大多数 rejected 行最后一列为 0，而 native 非 0，优先修复该问题。

## 10. Reject state 生命周期

定义唯一 state：

```text
num_reject = number_of_draft_tokens - accepted_drafts
```

注意框架的 `accept_lens` 是否包含 bonus token。

### 10.1 Fresh prefill

新请求必须显式设置：

```text
num_reject = 0
```

否则 merge 到已有 decode batch 时可能继承旧状态。

### 10.2 Filter

请求结束或 batch 过滤时：

```text
new_state = old_state[index]
```

### 10.3 Merge

```text
merged_state = concat(left_state, right_state)
```

### 10.4 FutureMap/overlap

如果 SGLang overlap scheduler 使用 FutureMap：

1. 为插件 state 分配独立 FutureMap GPU buffer；
2. store 时按 future interval 写入；
3. resolve 时在 forward stream gather；
4. scheduler stream 不提前读取尚未完成的 GPU state；
5. deferred filter/merge 只变换 future indices。

## 11. TP rank 一致性

区分：

- local draft candidates；
- local target argmax；
- 真正驱动 scheduler 的 verify output。

必须同步：

```text
predict
accept_lens
accept_index
```

在 HIP greedy 路径中，如果框架没有广播，应由 ATOM plugin monkey patch 在 verify 后从 rank 0 广播。

验证时比较广播后的输出，而不是只比较本地 debug argmax。

## 12. Target verify 迁移

若 SGLang 的 `TARGET_VERIFY.is_prefill()` 为 true，但 ATOM native attention 需要 paged decode：

```python
is_prefill = forward_mode.is_prefill() and not forward_mode.is_target_verify()
```

为 target verify 构造：

```text
query_lens = verify width
context_lens = prefix + verify width
slot_mapping = current out_cache_loc
block_tables = include current verify pages
max_q = verify width
sparse decode metadata
```

target verify 专用分支必须早于普通 prefill 分支。

## 13. Auxiliary hidden state 对齐

EAGLE3 类模型需要检查：

```text
aux hidden layer ids
aux tensor order
packed token layout
per-request last token index
padding trim
dtype
norm/sum
```

仅比较 norm 不足以证明向量完全相同，但可以快速发现：

- 取错层；
- 取错 token；
- batch row 错位；
- padding 未裁剪。

## 14. CUDA Graph 迁移

### 14.1 固定地址原则

Graph replay 不会重新执行 Python metadata 分支。所有每轮变化的输入必须：

1. capture 前分配固定地址 GPU buffer；
2. capture 时让模型读取该 buffer；
3. replay 前 `copy_` 最新值；
4. padding 行清零；
5. graph 内只做 tensor 运算。

### 14.2 Plugin-only graph patch

不能修改 SGLang 时：

1. monkey patch graph runner 的 capture 方法；
2. capture 前创建 ATOM-owned buffer；
3. capture 创建 spec input 时动态绑定 buffer slice；
4. monkey patch replay；
5. replay 前复制 live plugin state；
6. 调用原 replay；
7. 使用 class marker 防止重复 patch。

适用于：

```text
num_reject_tokens
per-request speculative state
额外 metadata input
```

### 14.3 Capture 安全

禁止在 capture 内：

```text
tensor.item()
tensor.cpu()
tensor.tolist()
动态 Python loop 读取 GPU scalar
数据依赖的 Python shape 分支
```

替换为：

```text
torch.arange
torch.cumsum
gather
scatter
where
固定 shape buffer
静态 max bound
```

### 14.4 Debug 与 capture

调试 wrapper 不应被捕获：

```python
if is_current_stream_capturing():
    return original_forward(...)
```

否则：

- hidden norm 等日志算子会进入图；
- 不同 batch size 可能因 debug counter 使用不同 forward 实现；
- 性能数据失真。

正式 graph benchmark：

```bash
MTP_VERIFY_DEBUG=0
```

### 14.5 跨 SGLang 版本使用 capability detection

不要优先依赖版本字符串。检测实际 API：

```python
if hasattr(GraphRunner, "capture_one_shape"):
    # 新接口：capture_one_shape / execute
else:
    # 旧接口：capture_one_batch_size / replay
```

常见迁移点：

| 旧接口/属性 | 新接口/属性 |
|---|---|
| `capture_one_batch_size()` | `capture_one_shape()` |
| `replay()` | `execute()` |
| `FutureMap._lazy_init_buf` | `FutureMap.stash` |
| `store_to_map_for_new_batch` | `_resolve_spec_extras` / `RelayPayload` |
| `EagleVerifyInput.sample()` | `eagle_utils.eagle_sample()` |
| `graph_runner` | `decode_cuda_graph_runner` |
| `is_draft_extend()` | `is_draft_extend_v2()` |

每个 monkey patch 必须：

1. 保存当前实际存在的方法；
2. 保持新旧签名；
3. 添加幂等 class marker；
4. 对非目标模型无行为变化；
5. 分别做旧版和新版静态检查。

### 14.6 FP8 主 KV cache 不等于 FP8 index cache

`--kv-cache-dtype fp8_e4m3` 可能只控制主 K/V cache。新 SGLang 版本的 native sparse pool 可能仍按 model dtype 分配 BF16 index cache。

复用 native index cache 前检查实际 tensor dtype：

```text
requested FP8 + native FP8  -> 复用
requested FP8 + native uint8 -> 复用
requested FP8 + native BF16 -> 不复用，分配 ATOM FP8 index cache
```

不要根据 pool class 名称推断 dtype。

### 14.7 外层 ForwardBatch 缺少 pool

新 multi-step draft backend 可能只给内部 ForwardBatch 设置：

```text
token_to_kv_pool
req_to_token_pool
```

如果传给 ATOM model 的外层 batch 缺失 pool，应依次从以下位置恢复：

1. active attention backend；
2. `full_attn_backend`；
3. multi-step `attn_backends`；
4. backend 保存的 ATOM pool 引用。

恢复后回填 outer ForwardBatch，确保 eager、warmup、capture 使用同一 pool。

### 14.8 HIP illegal access 分段定位

HIP 错误通常异步上报，最终 Python 栈可能落在无关 GEMM allocation。先判断异常发生在 graph warmup 还是真正 stream capture。

若 backend 在 capture 前有普通 warmup，可临时添加同步点：

```text
before_qkv
after_qkv
after_attention
after_o_proj
```

要求：

- 仅由环境变量开启；
- `is_current_stream_capturing()` 时跳过；
- 每个同步点先打印 stage 再 synchronize；
- 调试结束后完整删除。

如果 `bs=1` 仍失败，排除纯大 batch workspace 问题，转查 metadata/layout。

至少打印并比较连续两次 warmup：

```text
query shape
positions
cu_seqlens_q
max_seqlen_q/k
context_lens
slot_mapping
block_tables shape/stride/min/max
K/V cache shape/stride/dtype
K/V scale
```

第一次成功、第二次失败不一定意味着 cache 被污染；先确认两次 metadata 是否都与真实 query width 一致。

### 14.9 用实验排除假设，失败补丁必须回滚

本案例验证并排除了三种修复：

1. 把 `DRAFT_EXTEND_V2` 强制改成 prefill：绕过原 kernel，但接受率从约 70% 降至约 38%，说明 attention 语义已改变；
2. 强制 grouped decode 走 unified attention：仍然 illegal access，说明不是单一 kernel 实现问题；
3. 把 capture dummy slot 从全 1 改为每请求唯一 slot：第二次 warmup 仍在同一位置失败，说明不是并发重复写槽。

这类补丁只用于单变量验证。假设被排除后必须删除，不能把无效 workaround 留在正式路径。

### 14.10 插件 entry point 必须早于模型加载

在 `pyproject.toml` 注册：

```toml
[project.entry-points."sglang.srt.plugins"]
atom_sglang = "atom.plugin.sglang.register:register_plugin"
```

启动时：

```bash
export SGLANG_PLUGINS=atom_sglang
export SGLANG_EXTERNAL_MODEL_PACKAGE=atom.plugin.sglang.models
export SGLANG_EXTERNAL_MM_PROCESSOR_PACKAGE=atom.plugin.sglang.models
```

修改 entry point 后必须重新生成 editable-install metadata：

```bash
python -m pip install -e /path/to/ATOM \
  --no-deps \
  --no-build-isolation
```

不要只验证：

```python
import atom
```

`PYTHONPATH` 可以让源码导入成功，但不会创建 setuptools entry point。必须检查：

```python
import importlib.metadata as metadata

[
    (entry.name, entry.value)
    for entry in metadata.entry_points(group="sglang.srt.plugins")
]
```

应包含：

```text
atom_sglang
atom.plugin.sglang.register:register_plugin
```

若系统存在多个 `atom.egg-info`/`atom-*.dist-info`，先确认实际 interpreter 和 metadata 来源；必要时删除目标 checkout 的 stale `atom.egg-info`，再使用 `--force-reinstall --no-deps --no-build-isolation` 刷新。

### 14.11 External model 的 MXFP8 loader ownership

不要因为 SGLang server-args 支持 `mxfp8` 就认为 native loader 可以加载 ATOM checkpoint。若报：

```text
The quantization method mxfp8 is not supported for the current GPU.
Minimum capability: 100. Current capability: 95.
```

说明：

- 前面的 ROCm quantization 参数检查可能已通过；
- 真正的 native quant config 仍要求 SM100；
- gfx95 上的部分 MXFP8/MoE kernel 不等于 dense loader 完整可用；
- external ATOM model 应由 ATOM 创建量化 config、参数和 linear。

推荐在 plugin bootstrap 中：

1. 仅对 ATOM external model 生效；
2. wrapper 声明 `sglang_skip_quant_config = True`；
3. patch `loader._get_quantization_config`，对该模型返回 `None`；
4. ATOM 自己读取 checkpoint quant config；
5. 保持非 ATOM 模型走 SGLang 原路径；
6. 添加幂等 marker；
7. 对不同 SGLang build 的前置 `_verify_quantization` gate 使用精确异常匹配。

ATOM 专属 `online_quant_config` 在 ATOM 消费后，应从传给 SGLang native `LoadConfig` 的 copy 中删除。

### 14.12 EAGLE3 逻辑层与物理 KV pool 层

必须分别记录：

```text
logical layer id = target_num_hidden_layers
physical draft pool range = [0, num_draft_layers)
```

例如 target 有 60 层、draft 有 1 层：

```text
ATOM attention logical layer = 60
SGLang draft KV pool range = [0, 1)
bridge mapping = logical 60 -> physical slot 0
```

不要把 wrapper 的 `start_layer/end_layer` 设置为 `[60, 61)`。SGLang backend 可能固定读取：

```python
token_to_kv_pool.get_value_buffer(0)
```

若 pool 的 `start_layer=60`，内部索引会变成 `0 - 60`，最终 `IndexError`。

正确职责：

- model config hook 保存 target layer count；
- attention construction context 创建逻辑层号；
- generic wrapper 只透传底层模型真实存在的层范围；
- SGLang 使用物理 `[0, 1)` 分配 pool；
- cache bridge 在绑定 K/V view 时做逻辑到物理映射；
- 单 draft layer 限制在构造前校验。

### 14.13 可选 patch 必须有环境变量 gate

TP verify 同步：

```bash
export ATOM_SGLANG_EAGLE3_TP_VERIFY_BROADCAST=1
```

启用后从 TP rank 0 广播：

```text
predict
accept_lens
accept_index
```

累计 MTP 统计：

```bash
export ATOM_SGLANG_MTP_LOG=1
```

启用：

```text
_patch_sglang_mtp_total_accept_rate_logging()
```

并输出 lifetime：

```text
Average toks/fwd
Accepted/Total Draft tokens
Acceptance rate
```

两个 patch 在环境变量未等于 `1` 时直接返回。不要让核心正确性依赖日志开关；TP broadcast 是否默认开启应根据运行配置明确设置。

## 15. CUDA Graph 验证

启动日志检查：

```text
Capture cuda graph begin/end
Capture draft cuda graph begin/end
Capture draft extend cuda graph begin/end
```

运行日志检查：

```text
Decode batch ... cuda graph: True
```

统计：

```text
graph decode batches / all decode batches
```

同一 workload 对比：

```text
eager acceptance
graph acceptance
eager output
graph output
throughput
latency
```

如果 graph 运行成功但接受率不同，优先检查 state staging，而不是先怀疑模型 kernel。

## 16. 推荐排障顺序

严格按顺序执行：

1. 验证 `atom_sglang` entry point 可发现；
2. 验证 external loader/quant patch 已安装；
3. 验证 physical draft pool 范围和 logical layer 映射；
4. 验证不开 MTP 的 target 输出；
5. 验证 MTP 单并发 eager；
6. 验证 MTP 多并发 eager；
7. 对比 native 多并发；
8. 计算逐位置前缀接受率；
9. 找最早分叉 stage；
10. 检查 position/context/slot/max_k；
11. 检查 draft-extend token rotation；
12. 检查 reject state filter/merge/FutureMap；
13. 检查 TP broadcast；
14. eager 完全稳定后开启 CUDA Graph；
15. 检查 graph buffer staging；
16. graph capture illegal access 时先做 warmup 分段同步；
17. 校验 query rows、`cu_seqlens_q`、`max_seqlen_q` 三者一致；
18. 最后再考虑 torch compile 和性能优化。

## 17. 禁止的排障方式

不要：

- 只看最终平均接受率；
- 只比较 tensor shape；
- 同时修改多个 metadata 字段；
- 把所有差异归因于 torch compile；
- 因为单并发正常就排除 KV/state 问题；
- 只在 rank 0 打印而不检查广播状态；
- 用不同 prompt/workload 比较接受率；
- 为了接入插件直接修改 SGLang；
- 在 graph capture 中保留重型 debug 算子。
- 为了绕过 grouped decode 崩溃而把 `DRAFT_EXTEND_V2` 强制改成 prefill；
- 未确认日志中的 `cuda graph: True` 就声称 graph 接受率异常；
- 只降低 graph max batch，不检查 `max_seqlen_q` 与真实 Q width；
- 根据异步 HIP 栈最后一帧直接修改 GEMM。
- 因为 `import atom` 成功就认定 setuptools entry point 已安装；
- 因为 SGLang server args 接受 `mxfp8` 就删除 ATOM quant loader bypass；
- 把逻辑 draft layer id 暴露为 SGLang physical pool `start_layer`；
- 在 `@support_torch_compile` 模型类中保存 SGLang runtime 状态；
- 用 `ruff format` 代替仓库实际执行的 Black gate。

## 18. 验证通过标准

建议满足：

- 单并发接受率与 native/eager 基线接近；
- 多并发接受率下降不超过合理随机/路径波动；
- 逐位置接受率趋势与 native 接近；
- `frontier_slot_ok=True`；
- `rotated_suffix_ok=True`；
- FutureMap state row 数与 batch 对齐；
- 广播后的 TP verify output 完全一致；
- graph decode coverage 符合 capture batch 范围；
- graph/eager 输出语义一致；
- 无 hang、illegal access、capture sync error；
- 所有兼容补丁只存在于 ATOM。
- `atom_sglang` entry point 可以通过 `importlib.metadata` 发现；
- ATOM external model 不进入不兼容的 SGLang native MXFP8 quant config；
- physical draft pool 为 `[0, num_draft_layers)`；
- logical draft layer只在 plugin bridge 中映射；
- 可选统计和 TP patch 的环境变量行为符合预期。

## 19. 每次修改后的报告模板

```markdown
## 修改
- 文件：
- 函数：
- 单一变量：

## 原因
- native 语义：
- SGLang + ATOM 当前语义：
- 最早分叉日志：

## 预期作用
- position：
- context：
- slot：
- token layout：
- state lifecycle：

## 验证
- c1 eager：
- cN eager：
- native cN：
- graph cN：
- position acceptance：
- invariant：

## 结论
- 保留 / 回滚：
- 下一步：
```

## 20. MiniMax-M3 案例提炼

该案例中，16 并发接受率从约 53.78% 恢复到约 70.22%，不是依赖单一 kernel 修改，而是依次修复：

```text
draft max_k +1
frontier context 与 compact slot 混用
draft-extend 最后一列为 0
FutureMap reject state 错行风险
TP verify output 未统一广播
Graph replay 缺少 reject-state 固定 buffer
DRAFT_EXTEND_V2 固定 Q width 被动态 extend_seq_lens 错误缩成 1
plugin entry point metadata 未刷新
SGLang native MXFP8 loader 要求 capability 100
logical layer 60 被错误用作 physical pool start_layer
```

最有复用价值的结论：

1. 第一 draft 正常、后续 draft 下降，优先查 draft KV metadata；
2. 单并发正常、多并发异常，优先查 per-request state 生命周期；
3. reject 后恶化，优先查 frontier 和 suffix rotation；
4. eager 正常、graph 异常，优先查固定地址动态 state；
5. graph illegal access 要先核对 query width 与 `max_seqlen_q`；
6. 接受率调优必须从逐位置和最早分叉入手；
7. 绕过崩溃后接受率下降，说明 attention 语义被改变，应回滚并修 metadata；
8. 源码可导入不代表插件 entry point 可发现；
9. 逻辑模型层号不能替代独立 draft pool 的物理索引；
10. native kernel 存在不代表 native loader 的 capability gate 已支持目标 GPU。

## 21. 参考实现位置

MiniMax-M3 案例可参考：

```text
pyproject.toml
atom/plugin/sglang/register.py
atom/plugin/sglang/runtime/load_config_patch.py
atom/plugin/sglang/runtime/model_arch.py
atom/plugin/sglang/minimax_m3_bridge.py
atom/plugin/sglang/runtime/forward_context.py
atom/plugin/sglang/models/base_model_wrapper.py
atom/plugin/sglang/eagle3_llama_bridge.py
atom/plugin/sglang/attention_backend/full_attention/metadata.py
atom/plugin/sglang/attention_backend/full_attention/full_attention_backend.py
atom/plugin/sglang/attention_backend/minimax_m3_sparse.py
atom/plugin/register.py
atom/spec_decode/eagle.py
atom/model_ops/rejection_sampler.py
```

完整案例记录：

```text
README-sgl-atom-m3-mtp-total.md
```

## 22. CI catalog 与格式门禁

新增 SGLang + ATOM 模型 CI 时保持精度、性能和 workflow 中的名称、模型路径、TP、MTP 参数一致。

精度配置至少明确：

```text
target model
draft model
TP
speculative algorithm
steps/topk
few-shot
concurrency
max_gen_toks
accuracy threshold
runner label
```

性能配置至少明确：

```text
runtime template
input/output length
concurrency
online quant
page size
KV dtype
hardware tier
```

提交前校验：

```bash
python -m json.tool .github/benchmark/sglang_models_accuracy.json >/dev/null
python -m json.tool .github/benchmark/sglang_benchmark_models.json >/dev/null
python .github/scripts/validate_catalog.py
```

格式检查必须复现 CI 的真实工具和版本。若 CI 使用：

```text
Black 26.5.1
ruff check + reviewdog diff_context
```

则：

- 以 Black 的 assert 换行结果为准；
- 不用 `ruff format` 替代 Black；
- Ruff 的 diff context 会检查新增 hunk 附近旧行；
- optional-version compatibility 的 broad exception 需要具体原因和定向 `noqa`；
- 完成后运行 `git diff --check` 和 Python compile 检查。

## 23. 最小启动前检查

```text
[ ] SGLang 源码未修改
[ ] atom_sglang entry point 可发现
[ ] loader patch marker 存在
[ ] target MXFP8 不进入 native capability-100 quant config
[ ] draft physical pool 从 0 开始
[ ] logical layer offset 只由 bridge 消费
[ ] target/draft checkpoint 和 quant config 分离
[ ] ATOM compile cache 已清理
[ ] eager c1/cN 基线已记录
[ ] TP verify broadcast 按配置开启
[ ] MTP cumulative log 按配置开启
[ ] graph capture/replay API 已 capability-detect
[ ] 三类 CUDA Graph capture 均成功
[ ] graph/eager 接受率与输出一致
```
