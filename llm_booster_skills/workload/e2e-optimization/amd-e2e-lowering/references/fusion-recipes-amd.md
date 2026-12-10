# AMD 融合配方表（来自 aiter-kernel-zoo 的**结构证据**）

> **来源**：`MI_Kernel_Agent/knowledge/aiter-kernel-zoo/`（内部清单，pinned aiter `475cf0f607`）。
> ⚠ **该库不含任何实测数字**——`README.md:3` 明写 "no GPU test was run for this inventory"，全文检索无 µs/GB/s/TFLOPs/倍数。
> 因此证据只有结构级三档：`S1` = ≥2 个独立 backend 各自实现同一切分（最强）；`S2` = 单实现存在；`S3` = 仅命名暗示。
> **PR 链是 provenance，不是性能证据**（`index.md:143`）。本表**不得**作为"融了会更快"的依据。
>
> **怎么用**：§1 按类别找候选边界 → §2 用类别规则判断"该融/该拆" → §3.4 的空白清单用来避免把"无证据"写成"有据"，
> §3.5 是"在 AMD 上不要这么融"的反向清单。落地前需按 [`amd-hw-gates.md`](amd-hw-gates.md) 复核资源可行性。

---
# AMD 融合配方表（从 aiter-kernel-zoo 提取，只读）

来源唯一：`MI_Kernel_Agent/knowledge/aiter-kernel-zoo/`（pinned aiter `475cf0f607`）。
用途：给「AMD e2e → 算子 lowering」skill 提供**融合边界、交接资源、适用条件**的可复用配方。
本文所有 `xxx.md:NNN` 指针均指 `knowledge/aiter-kernel-zoo/categories/` 下的文件；`#NNNN` 是该路径在清单中的 origin PR（来自 `sources.csv`），仅作 provenance，**不是性能证据**。

## 0. 证据口径（先读，决定你能引用到多强）

- **本库没有任何实测数字。** `README.md:3` 明写 "no GPU test was run for this inventory"；`operators.md:5` 同。全文检索 `µs|GB/s|TFLOP|speedup|倍` **零个真实数字**（§5：190 条匹配全是路径/PR 子串噪音）。因此每条配方的「证据」列**一律标 `无实测`**，不写任何编造数字。
- **PR 不等于性能。** `index.md:143`："PRs are historical links, not performance evidence."；`README.md:16`：PR 链是 provenance，不证明行为或通过。
- **架构标签不等于支持。** `index.md:121`：分类页 "for discovery, not proof of runtime dispatch"；`arch-review.md:3`：235 条 unresolved 里的 gfx token 只是 text hint，可能是反向 guard/注释。
- **本库自认只是输入，不是结论。** `README.md:24`：文件清单是 admitted zoo 的输入；`PRIMITIVE_TEMPLATE.md:5` 把未验证项状态钉为 `candidate`，并承认 `compiled-no-op` 是可能结果。

据此本文用三档**结构证据**（均不含实测）：

| 档 | 含义 | 为什么可作弱证据 |
|---|---|---|
| `S1` | 同一融合被 **≥2 个 backend** 各自独立实现（如 HIP/C++ 与 FlyDSL 各有一套） | 两个独立实现选择同一切分，说明该切分是可复用的 lowering 骨架 |
| `S2` | 单一 backend 的融合实现**源码路径存在**（path-explicit 或 unresolved） | 融合确有其物，但只在一种实现里 |
| `S3` | 仅文件名/命名暗示融合，组件边界未在清单体现 | 只能当"待验证线索" |

- `†` = 该列结论由**文件名/组件结构推断**，清单文本未直述，Lead 落地前须读源文件确认。
- `path-explicit` / `unresolved` 是清单的架构证据列；**unresolved ≠ 不支持**（`arch-review.md:3`）。
- 平台别名（本报告标注，非清单内容）：`gfx942`≈MI300 系、`gfx950`≈MI350 系、`gfx1250`≈MI450 系。

## 1. 配方总表

| ID | 类别 | 融合内容 | 边界位置（谁不落 HBM） | 交接资源 | 适用条件 | 证据 | 来源（categories 路径:行 · 上游 kernel · PR） |
|---|---|---|---|---|---|---|---|
| R01 | gemm | GEMM + 反量化/blockscale + 输出转 A16W16 | FP32 累加器留 VGPR；反量化后直接写输出 | MFMA 累加器 → epilogue；blockscale 表† | A8W8 blockscale 输入、A16W16 输出 | 无实测；S2 | `gemm.md:217` · `fused_gemm_a8w8_blockscale_a16w16.py` · #1638 |
| R02 | gemm | GEMM + mul + add（残差/缩放型后处理） | GEMM 结果不落 HBM，先与既有张量乘加再写 | 累加器 → epilogue；第二操作数 global→VGPR† | 需要 residual/beta 的后 GEMM 场景；4bit 权重同构（`afp4wfp4_mul_add`） | 无实测；S2 | `gemm.md:218` · `fused_gemm_a8w8_blockscale_mul_add.py` · #1638；`gemm.md:221` · `fused_gemm_afp4wfp4_mul_add.py` |
| R03 | gemm | GEMM + split + concat（N 维分段写/拼接） | 省掉独立 split/concat kernel 及其 HBM 往返 | 累加器 → 分段写地址计算（VGPR） | N 维可分段（QKV / gate-up 类布局） | 无实测；S2 | `gemm.md:219` · `fused_gemm_a8w8_blockscale_split_cat.py` · #1553；`gemm.md:222` · `fused_gemm_afp4wfp4_split_cat.py` · #1638 |
| R04 | gemm | **prologue 融合**：RMSNorm + 量化 + GEMM 同 kernel | norm 输出、量化后 A 都不落 HBM（同 CTA 内消费） | norm 输出留寄存器/LDS → 量化 → GEMM A 取自 LDS†；跨 CTA 复用则仍需 HBM | 同一 CTA 能覆盖 A tile；量化粒度与 GEMM A 布局匹配 | 无实测；S2（.cu + 公共 dispatch 双文件同 PR） | `gemm.md:166` · `csrc/kernels/fused_norm_quant_gemm.cu` · #4978；`gemm.md:185` · `aiter/ops/fused_norm_quant_gemm.py` |
| R05 | gemm | split-K 主 kernel + **独立 reduce kernel** | 部分和**必须**落 HBM workspace（跨 CTA 无共享 LDS）→ 这是"必须拆"的边界 | global partial buffer + 第二 kernel；reduce 内 LDS/atomic† | split-K 被启用时（阈值清单未给†）；三架构都有独立 reduce 实现 | 无实测；S1（Opus HPP gfx942/950/1250 + FlyDSL Python） | `gemm.md:23` · `splitk_reduce_gfx942.cuh` · #4204；`gemm.md:63` · `splitk_reduce_gfx950.cuh` · #2945；`gemm.md:96` · `splitk_reduce_gfx1250.cuh` · #3517；`gemm.md:77` · `gemm_a8w8_splitk_reduce_gfx1250.py` · #4849 |
| R06 | gemm | split-K 的另一条路：**atomic 直接累加**，不拆 reduce | 部分和不落独立 workspace，直接 atomic 进 C 张量 | global 输出 + atomic 单元；无 CTA 间 LDS | C 可预清零、输出 dtype 可 atomic、竞争可接受 | 无实测；S2 + 存在性对照（同目录 atomic 与非 atomic 并存） | `gemm.md:226` · `gemm_a16w16_atomic.py` · #1638；对照 `gemm.md:225` · `gemm_a16w16.py` |
| R07 | gemm | persistent CTA（grid 常驻，跨 tile 复用调度） | 不是算子边界而是**调度边界**；K 循环不落 HBM，weight 是否常驻 LDS 清单未体现† | 常驻 CTA 槽位 / 自增任务计数器；LDS 双缓冲† | 大 M/N 且 tile 数 ≫ CU 数†；小形状需回退 | 无实测；S1（Triton / Gluon / Opus 三实现） | `gemm.md:200` · `gemm_a16w16_persistent.py` · #4860；`gemm.md:82` · Gluon gfx1250 同名 · #4860；`gemm.md:56` · `opus_gemm_pipeline_a16w16_persistent_gfx950.cuh` · #2945 |
| R08 | gemm | **weight-stationary + TDM + cluster launch + split-K + fused epilogue 全叠** | split-K 部分和的合并被 `fuse` 进同 kernel → 唯一"把 R05 的 reduce 边界消掉"的证据 | TDM 搬运引擎 + cluster 共享 + LDS + WMMA 累加器（gfx1250 用 WMMA/wave32，`README.md:22`） | **仅 gfx1250**；gfx942/gfx950 无对应文件 | 无实测；S2（path-explicit gfx1250） | `gemm.md:93` · `opus_gemm_pipeline_a16w16_clusterlaunch_tdm_splitk_fuse_gfx1250.cuh` · #4246；`gemm.md:94` · 同名 `_ws_` · #3517；`gemm.md:92` · `cluster_tdm_splitk_ws` |
| R09 | gemm | grouped / MoE GEMM（多专家段单 kernel 调度） | 组间边界在 kernel 内用 group offset 切换；各组 A/B/C 仍在 HBM | group offset / 路由表（global read）+ 每 CTA tile 分配 | 专家多、每专家 token 少（decode）；dense 大 GEMM 无需 | 无实测；S1（FlyDSL + Triton + Gluon 各有） | `gemm.md:157` · `grouped_gemm_mxfp4.py` · #4730；`gemm.md:223` · `gmm.py` · #1072；`moe.md:254` · `moe_op_gemm_a8w4.py` · #1638 |
| R10 | gemm | feed-forward 双 GEMM + gated 激活（SwiGLU 类） | 第一段 GEMM 输出（gate/up）留寄存器/LDS 做门控，第二段直接消费† | 累加器 → 激活 → 第二 GEMM 的 A（寄存器/LDS）†；LDS 容量是硬约束† | 中间维能整块留 CTA 内；否则必须拆回两 kernel | 无实测；S2 + 存在性对照（fused_gated / fused_ungated / 普通三分） | `gemm.md:214` · `ff_a16w16_fused_gated.py` · #1638；`gemm.md:215` · `ff_a16w16_fused_ungated.py`；对照 `gemm.md:244` · `ff_a16w16.py` |
| R11 | attention | **FMHA 组件化融合**：op_gemm → op_softmax → op_lds → op_epilog（+ op_combine / pipeline） | QK^T 分数、softmax 输出都不落 HBM；只有 O 落 HBM；跨 CTA split 才经 combine 落 HBM | **LDS 是一等交接介质**（显式 `op_lds`）+ MFMA 累加器（gfx950 wave64）+ pipeline 同步 | 同一 CTA 能覆盖 KV 块；否则 combine 拆出 | 无实测；**S1 最强项**：HIP/C++ 与 FlyDSL 两套独立实现用同一套 op_* 切分 | `attention.md:131` · `mha_native/fused/op_gemm.hpp` · #3581（同族 `:129` op_combine、`:130` op_epilog、`:132` op_lds、`:133` op_softmax、`:134` pipeline）；`attention.md:37` · FlyDSL `fmha_gfx950/op_gemm.py` · #5326（同族 `:35`–`:40`） |
| R12 | attention | FMHA **split-KV + 独立 combine kernel**（d64 bf16，mask 0/1 两变体） | 部分 (m, l, acc) 必须落 HBM（跨 CTA） | global partial buffer + combine kernel；combine 内 LDS† | 长 KV / decode 小 batch（并行度不足）；mask 决定是否 split | 无实测；S2 | `attention.md:126` · `fmha_fwd_d64_bf16_combine.cu` · #3581；`attention.md:127`–`:128` · `_msk0_split.cu` / `_msk1_split.cu`；`attention.md:135` · `mha_fwd_native_splitkv.cu` |
| R13 | attention | paged decode **三阶段**：plan（划分）/ kernel / reduce（合并）；MLA 同构 | 每 CTA 部分 (m,l,acc) 落 HBM 由 reduce 合并；plan 只产出调度元数据表 | 调度元数据表（HBM 小表）+ partial buffer + reduce kernel | KV 长度 / pagesize 决定分块；pagesize 1 与 64 是两套实现 | 无实测；S1（FlyDSL 显式 plan/kernel/reduce 三文件；HIP 侧 `mla/reduce.cu` + `mla/metadata/*` 同构拆分） | `attention.md:108` · `pa_decode_plan.py` · #4332（`:107` kernel、`:109` reduce）；`attention.md:159` · `csrc/kernels/mla/reduce.cu`；`attention.md:71`–`:72` · `mla_pagesize1/64_fp8_fp8.py` · #4862 |
| R14 | attention | MLA decode：**RoPE 融进 prologue** + 量化 KV（fp8/mxfp8）解码 | RoPE 后 Q 不落 HBM；KV 从 cache 读出后寄存器内反量化，不写回 | 量化 KV cache（HBM 只读）+ MFMA 累加器；tile 名 `16mx8` / `32nx1` 直证 tile 形状 | d=64/128 MLA、fp8/mxfp8 KV、decode | 无实测；S1（Triton + Opus 双实现） | `attention.md:224` · `mla_decode_rope.py` · #1638；`attention.md:189` / `:191` · `mla_decode_fp8/mxfp8_16mx8_32nx1.hpp` · #5651 |
| R15 | attention | MQA logits / indexer 链：norm+RoPE+SWA 写融合 → logits kernel → 稀疏块 topk kernel | logits 必须落 HBM（被 topk 消费）；块索引落 HBM 被 sparse attn 消费 → **两处必须拆** | logits 张量 + 块索引表 + mxfp4 量化 Q/K | 稀疏注意力（DSv4 类）+ mxfp4；dense 无此路径 | 无实测；S1（Opus / Gluon / Triton 三后端同布局） | `attention.md:195` · `pa_mqa_logits_mxfp4_kernels.cu` · #5761；`attention.md:44` · Gluon 同名 · #5834；`attention.md:165` · `pa_sparse_block_topk.cu` · #4787；`fusion-activation.md:32` · `fused_reduce_qk_norm_rope_swa_write.py` · #3057 |
| R16 | attention | attention 输出 + residual add 同 kernel | O 累加器 → residual add → 只写最终结果 | 累加器（VGPR）+ 残差张量 global read | residual 与 O 同 shape/stride | 无实测；S2 | `attention.md:254` · `fusions/attn_res.py` · #4572 |
| R17 | moe | **stage1/stage2 与 dispatch/combine 默认拆开**；唯一融的是 stage2 内 route output reduce | dispatch（token→专家重排）与 expert GEMM 之间必须落 HBM；专家结果 × 路由权重的求和可融进 stage2 | 排序索引 / route map（HBM）+ 分散缓冲；stage2 内累加缓冲 | a8w4 decode 路径与 a16w16 gemmstyle 路径并存 → 精度/形状条件化 | 无实测；S1（Opus + FlyDSL + Triton） | `moe.md:108` · `opus_moe_stage2_route_output_reduce_gfx950.cuh` · #3856；`moe.md:236` · `moe_stage1_a8w4.py` · #4464；`moe.md:237` · `moe_stage2_a8w4.py`；`moe.md:96` · `stage2_gemmstyle_gfx950.cuh`；独立辅助 kernel：`moe.md:170` sorting、`:167` route_maps、`:169` scatter_copy_token、`:181` moe_scatter_reduce.cuh |
| R18 | moe | mega_moe（gfx1250）：**dispatch 搬运交给 TDM** + combine 独立 | dispatch 的 token 搬运不占 VGPR/LD 通路，但仍跨 kernel/CTA → 落 HBM；combine 独立 kernel | TDM 描述符/队列 + HBM 缓冲；`stage2_aligned_pair` 说明按 pair 对齐形状特化† | **仅 gfx1250** 有 `dispatch_tdm.py`；gfx950/gfx942 无 | 无实测；S2（path-explicit gfx1250） | `moe.md:119` · `mega_moe_gfx1250/dispatch_tdm.py` · #5447；`moe.md:116` · `combine.py` · #4785；对照 `moe.md:146` · `mega_moe/dispatch.py` · #4439 |
| R19 | moe | **通信融合 MoE**：megakernel + symmetric window + atomic 累加 + collectives | 跨 rank 聚合不落 HBM 中间张量，用 window 直写 + atomic | **window/all-reduce buffer（symmetric memory）+ atomic + collectives** | 多 rank（EP/TP）、gfx950、a8w4；`config.py` 说明策略可调 | 无实测；S2（path-explicit gfx950，六组件同 PR） | `moe.md:92` · `comm_fused_moe/gfx950/a8w4/megakernel.py` · #4985（同族 `:89` atomic、`:90` collectives、`:93` producer、`:94` window、`:91` config）；`moe.md:145` · `comm_fused_moe_host.py` |
| R20 | normalization | RMSNorm + residual add（± pad 到对齐宽） | add 结果（x+residual）不落 HBM；只写 norm 输出 | 行内 reduce（LDS/寄存器内 warp reduce） | hidden 能被一个 CTA 行块覆盖；pad 变体用于对齐要求 | 无实测；S1（Triton + Gluon/gfx1250） | `normalization.md:35` · `fused_rmsnorm_add.py` · #3444；`normalization.md:34` · `fused_add_rmsnorm_pad.py` · #1638；`normalization.md:9`–`:10` · Gluon gfx1250 同名 · #4146/#3444 |
| R21 | normalization | RMSNorm + (gated) + fp8 per-token/group 量化 + scale 写 | norm 的 fp32/bf16 输出不落 HBM；只写量化值 + scale 小张量 | 行内 reduce + scale（寄存器 → HBM 小张量）；gated 变体另需 gate 张量 | 下游 fp8 GEMM；per-token 与 group 是两个公共 API | 无实测；S1（HIP/C++ kernel + Opus + Python-dispatch 三族） | `normalization.md:19` · `rmsnorm_quant_kernels.cu` · #1907；`normalization.md:25` · `rmsnorm_opus_quant.cu` · #4059；`normalization.md:27`–`:28` · `gated_rmsnorm_fp8_group_quant.py` / `_per_token_quant.py` · #2499/#3844 |
| R22 | rope-position | **QK RMSNorm → RoPE → KV cache 写（并量化）同一 kernel**；mrope 变体 | norm 与 RoPE 输出都不落 HBM；**KV cache 写是唯一 HBM 写**，且是量化的，无 fp16 中间 cache | KV cache（HBM，量化布局）+ cos/sin 表（global）+ 行内 reduce；`fused_qkv_split` 说明还要在 kernel 内切 QKV† | 需要 KV cache 的 decode/prefill；mxfp4 cache 变体与 mxfp4 量化绑定 | 无实测；S1（HIP/C++ + Triton 双后端，各自覆盖 mrope / mxfp4 变体） | `fusion-activation.md:21` · `csrc/kernels/fused_qk_norm_rope_cache_quant.cu` · #1650（`:20` mrope 版 · #1551）；`rope-position.md:29`–`:31` · Triton `fused_qk_norm_rope_cached` / `fused_qkv_split_qk_norm_rope_cache` / `fused_qkv_split_qk_rope` · #4659/#2902/#1638；`fusion-activation.md:35` · `k_norm_rope_mxfp4_cache.py` · #5834 |
| R23 | sampling-topk | gating 激活（softmax/sigmoid/sqrtsoftplus）+ top-k 选择同 kernel；路由从 topk 直接算 | 激活后概率不落 HBM（只在行内比较） | 行内排序/LDS + workspace（radix/persistent 变体需要†）；输出索引+权重落 HBM | k 小→small_k；k 大→radix；行数多→persistent；单行→argmax | 无实测；S1（HIP/C++ gating + FlyDSL 六种 topk 策略并列） | `sampling-topk.md:32` · `topk_softmax.cu` · #4460（`:31` sigmoid、`:33` sqrtsoftplus、`:38` group）；`fusion-activation.md:33` · `fused_routing_from_topk.py` · #3096；`sampling-topk.md:24`–`:26` · `topk_per_row_decode_persistent` / `radix_stream` / `small_k` · #5363 |
| R24 | communication | reduce-scatter + RMSNorm + 量化 + all-gather 四段融合；all-reduce + post 融合 | RS 的部分聚合结果留融合 kernel 内，不落 HBM 中间张量，norm+quant 后直接 AG | **RS/AR buffer（IPC/symmetric window）+ 量化 scale + 跨 rank 同步** | 多 rank、norm 后要量化的 TP/EP；int4 是独立压缩轴 | 无实测；S2 + 命名直证四段同文件 | `communication.md:25` · `comms/fused/reduce_scatter_rmsnorm_quant_all_gather.py` · #1464；`fusion-activation.md:17` · `fused_ar_mhc_post.cu` · #3791；`communication.md:9` · `custom_all_reduce_gfx1250.cu` · #4153；`communication.md:16` · `quick_allreduce_int4.py` · #4970 |
| R25 | quantization | 量化/反量化 + 转置/打包/gather 合并（fp8、mxfp4、mxfp8） | 高精度中间张量不落 HBM；写出即目标量化布局 | 块 scale 张量 + LDS 做 transpose† | mxfp4/mxfp8 块量化；FMHA 需 packed 布局；scale 需 fast_transpose | 无实测；S1（Gluon gfx1250 + Triton） | `quantization.md:21`–`:23` · `fused_fp8_quant` / `fused_mxfp4_quant` / `fused_mxfp8_quant` · #1638/#3292；`quantization.md:20` · `fast_transpose.py` · #4978；`quantization.md:31` · `mxfp6_fmha_pack.py` · #4627；`quantization.md:16` · `dsv4_dequant_gather_k.cu` · #5680 |
| R26 | cache-layout | KV cache 写 + layout 重排（+ 可选 rope/quant 合并）；ragged→paged 转换 | cache 是 HBM 持久张量 → 边界只能"融进写"，不能消除；layout 转换要么融进写要么独立 kernel | paged KV cache（HBM）+ block table（HBM 元数据） | paged/ragged 布局、pagesize；decode 单 token 更新 vs prefill 批量写 | 无实测；S2 | `cache-layout.md:14` · `_triton_kernels/kv_cache.py` · #2492；`cache-layout.md:11` · `cache_kernels.cu`；`fusion-activation.md:29` · `fused_kv_cache.py` · #1638；`cache-layout.md:10` · `mhc_res_layout.py` · #5412；`cache-layout.md:13` · `trans_ragged_layout.py` · #357 |
| R27 | fusion-activation | elementwise 链：clamp+act+mul / sigmoid+mul / mul+add / QK concat | 各步中间值不落 HBM；qk_concat 把两段输出写进一个张量，省 concat kernel | 纯 elementwise → VGPR，**无 LDS 需求**（这本身是规则：elementwise 链只值一个 kernel） | 全 elementwise 且形状可 broadcast | 无实测；S1（Triton + HIP/C++ + Gluon） | `fusion-activation.md:28` · `fused_clamp_act_mul.py` · #3057；`:34` · `fused_sigmoid_mul.py` · #5188；`:30` · `fused_mul_add.py` · #1638；`:31` · `fused_qk_concat.py`；`:36` · `mhc.py` · #2646 |
| R28 | convolution | implicit GEMM（不物化 im2col）vs im2col（物化）；winograd；decode 单 token conv | im2col 物化 = 明确"该拆"（展开矩阵落 HBM）；implicit 边界留在寄存器/LDS | LDS tile（隐式展开在 LDS 内）+ 独立布局转换 kernel | gfx950 有 implicit 特化；1x1 退化为 GEMM；decode 单 token 用 update kernel | 无实测；S2（implicit 为 path-explicit gfx950） | `convolution.md:10` · `conv3d_implicit_gfx950.py` · #5370；`:18` · `conv3d_im2col.py`；`:24` · `conv_3x3_winograd_f4x3.py` · #2886；`:21` · `causal_conv1d_update_single_token.py` · #3048；`:26` · `nchw_to_cblocked.py` · #4869 |

## 1.1 这张表怎么用（给 lowering 的三步）

1. 先在 §1 找到与 e2e 图里相邻算子匹配的配方（按"融合内容"列），确认它的**边界面**是否落在你要省的往返上。
2. 再用 §1.2 判断**要生成几个 kernel**——这是 lowering 的直接产物，别从语义出发自己拆。
3. 最后用 §3.6 看该配方能承受到多强的断言：S1 可以写进 skill 当骨架，S2 只能写"某实现存在此融合"，S3 只能写"待验证"。

## 1.2 配方 → lowering 形态（生成几个 kernel、交接什么）

| ID | 目标 kernel 形态 | kernel 数 | 交接物类型 | 关键约束（决定融不融得下去） |
|---|---|---|---|---|
| R01 | 单 kernel + epilogue | 1 | 累加器 | 后处理必须逐元素 |
| R02 | 单 kernel + epilogue | 1 | 累加器 + VGPR | 第二操作数布局/stride 对齐 |
| R03 | 单 kernel + 分段写 | 1 | 累加器 | N 维可按段划分 |
| R04 | 单 kernel + prologue | 1 | 寄存器/LDS | norm 行块与 GEMM A tile 同 CTA† |
| R05 | 主 kernel + reduce kernel | 2 | HBM partial buffer | 需 workspace + 明确的累加语义 |
| R06 | 单 kernel + atomic | 1 | global 输出 + atomic | C 可预清零、dtype 可 atomic |
| R07 | 单 kernel 常驻 | 1 | 任务计数器 | 大形状；小形状回退 |
| R08 | 单 kernel 全叠 | 1 | TDM + cluster + LDS | 仅 gfx1250 |
| R09 | 单 kernel 分组 | 1 | group offset 表 | 专家多、每专家 token 少 |
| R10 | 单 kernel 双 GEMM | 1 | LDS/寄存器 | 中间维 ≤ LDS 容量† |
| R11 | 单 kernel 多 stage | 1 | LDS + 累加器 + barrier | 一次 KV 块覆盖 |
| R12 | 主 kernel + combine | 2 | HBM partial (m,l,acc) | 长 KV / decode 小 batch |
| R13 | plan + kernel + reduce | 3 | 元数据表 + partial | pagesize / KV 长 |
| R14 | 单 kernel + RoPE prologue | 1 | 量化 KV cache（只读） | MLA d=64/128、fp8 KV |
| R15 | norm/rope 写 → logits → topk | 3 | logits 张量 + 块索引 | 稀疏 + mxfp4 |
| R16 | 单 kernel | 1 | 累加器 | residual 与 O 同 shape |
| R17 | 多 kernel + 1 处内联 reduce | ≥3 | 排序索引 / route map | 先选 a8w4 还是 a16w16 |
| R18 | dispatch(megakernel 方向) + stage | 1–2 | TDM 队列 + HBM | 仅 gfx1250 |
| R19 | 单 megakernel | 1 | symmetric window + atomic | 多 rank、gfx950 |
| R20 | 单 kernel | 1 | 行内 reduce | hidden ≤ 一个 CTA 行块 |
| R21 | 单 kernel | 1 | 行内 reduce + scale 小张量 | 下游是 fp8 GEMM |
| R22 | 单 kernel | 1 | KV cache + cos/sin 表 | 必须有 KV cache |
| R23 | 单 kernel（策略族） | 1 / 策略 | 行内排序 + workspace† | k 大小与行数决定策略 |
| R24 | 单 kernel 四段 | 1 | RS/AR buffer + scale | 多 rank、需 norm 后量化 |
| R25 | 单 kernel | 1 | 块 scale + LDS† | mx 块格式、目标布局 |
| R26 | 单或双 kernel | 1–2 | paged cache + block table | ragged/paged 布局 |
| R27 | 单 kernel | 1 | 纯 VGPR（无 LDS） | 全 elementwise |
| R28 | 单或双 kernel | 1–2 | LDS tile + layout 转换 | kernel 大小 / 1x1 退化 |

## 2. 按类别的边界规则（从配方归纳，不外加推论）

### gemm
1. **epilogue 融合的默认边界是"FP32 累加器不落地"**：能塞进 epilogue 的是逐元素后处理（反量化/类型转换 R01、mul+add R02、split/concat R03）；写出去的永远是最终 dtype。（R01–R03）
2. **凡需跨 CTA 归约，边界必须回到 HBM**：split-K 的部分和只有两种落法——独立 reduce kernel（R05）或 atomic 直写（R06）。gfx1250 才存在把三者合并的 `fuse` 变体（R08），不要把 gfx950 的 split-K 规划成"零 workspace"。
3. **prologue 融合（R04）比 epilogue 融合更稀缺也更值钱**：它省的是"norm 输出写+HBM 读"整趟，但要求 norm 的行块与 GEMM 的 A tile 在同一 CTA 内对齐†——这是 lowering 的形状约束，不是算子语义约束。
4. **grouped GEMM（R09）融的是 launch 与调度，不是数据通路**：组间不落 HBM，但每组 A/B/C 仍各自 HBM；不要把 MoE GEMM 描述成"专家数据不出 HBM"。

### attention
1. **注意力链的天然融合单元是"一次 KV 块遍历"**：QK^T→softmax→PV 三段在 CTA 内闭环（R11），LDS 与累加器是唯一交接物；超出一次遍历就必须引入 partial buffer（R12、R13）。
2. **FMHA 已给出可直接复用的组件切分**：`op_gemm / op_softmax / op_lds / op_epilog / op_combine / pipeline` 两套后端同构（R11）→ lowering 时**按这套 op_* 边界映射**，不要自创切分。
3. **split-KV 的 plan / kernel / reduce 是三个 kernel 而不是一个**（R13）；plan 产物是调度元数据表，属于"必须落 HBM"的元数据，不能省。
4. **prologue 侧只有两件事被证明确实被融**：RoPE 进 attention（R14）与 attention+residual（R16）。**output projection 融进 attention 在本库无任何证据**（全库无 attention+proj 融合命名）——lowering 时按"拆"处理。

### moe
1. **dispatch / combine 是默认的拆点**：排序、route map、scatter-copy 都以独立 kernel 存在（R17）；把它们融进 GEMM 需要 megakernel 级证据（R19）或 TDM 级搬运（R18），普通 lowering 不要尝试。
2. **可以融的只有"GEMM 结果 × 路由权重"的加权求和**（stage2 内 `route_output_reduce`，R17）——这是 MoE 里唯一被源码明确内联的边界。
3. **精度路径分叉比融合更本质**：a8w4 decode 与 a16w16 gemmstyle 是两条 pipeline（R17），lowering 必须先选精度再谈融合。

### normalization
1. **norm 的融合对象只有"前一个残差 add"（R20）和"后一个量化"（R21）**；两侧都可以不落地，但 reduce 必须在单行块内完成。
2. **量化粒度（per-token vs group）是 API 级分叉**，不是融合开关（R21）；不要把它当 epilogue 细节。
3. **QK 双 norm（主 attention 与 indexer）可融进一个 kernel**（`fused_qknorm_idxrqknorm`，见 `fusion-activation.md:22`）——同一 hidden 的两次 norm 共享读入，是 norm 类唯一"跨算子共享输入"的融合范式。

### rope-position
1. **RoPE 的正确融合边界是"KV cache 写"而不是"attention 主体"**（R22）：norm→rope→写 cache 三者同 kernel，attention 另起 kernel 读 cache。
2. **量化与 RoPE 的顺序可交换着融**：`mrope` 与 `mxfp4 cache` 两个变体说明位置编码变体和量化可分别与 cache 写组合（R22）——lowering 时把（rope 变体 × 量化格式）当二维选项，不要写死一条路径。
3. **Q 侧与 KV 侧的融合强度不同**：Q 的 RoPE 可以继续与量化（`q_rope_mxfp4_quant.py`，`rope-position.md:32`）或 attention prologue 融合（R14）；K/V 侧必须与 cache 写绑定（R22）。lowering 时两侧不能共用一个 kernel 策略。

### sampling-topk
1. **激活与 top-k 应融（R23），top-k 与后续 indexer/logits 应拆**（R15 中 logits→topk 跨 kernel）。
2. **top-k 不该有唯一实现**：六种策略（small_k / radix / persistent / one_block / argmax / decode）按 k 与行数分派（R23）——lowering 时应生成"策略族 + 选择条件"，而不是一个 kernel。
3. **gating 与 sampler 必须分成两类**：gating（topk_softmax/sigmoid/sqrtsoftplus + top-k）在行内闭环（R23），采样（top-p / 随机）由独立的 `sample_kernels.cu`（`sampling-topk.md:30`）承担——RNG 与全局排序不在 gating kernel 内；把 sampler 塞进 gating kernel 在本库无证据。

### communication
1. **通信融合的唯一正确形态是"在集合通信内部完成 norm/quant"**（R24）：RS 的部分聚合结果不落地，norm+quant 后直接 AG；单独再起 norm kernel 会多两趟 HBM。
2. **跨 rank 交接物是 buffer + 同步，不是张量**：window/IPC buffer + 量化 scale（R24、R19）；lowering 必须显式建模 buffer 复用与 barrier。
3. **量化通信是独立轴，不是 all-reduce 的内部细节**：`quick_allreduce_int4.py`（`communication.md:16`，int4）与 `custom_all_reduce_gfx1250.cu`（`communication.md:9`，dtype 通用）并列存在 → "是否量化通信"与"是否融合 norm"是两个可分别开关的维度。

### cache-layout / quantization / fusion-activation / convolution
1. **cache-layout**：cache 是持久 HBM 张量，融合只能"融进写"（R26），layout 转换（ragged→paged、nchw→cblocked）要么融进写、要么独立 kernel，二者在本库都存在。
2. **quantization**：量化的融合边界是"反量化/量化 + 布局变换（transpose/pack/gather）"（R25）；把 scale 计算留在同一 kernel、把 scale 写成独立小张量是通用形态。
3. **fusion-activation**：纯 elementwise 链只需一个 kernel、不需要 LDS（R27）——这是判断"值不值得融"的最简基线。
4. **convolution**：im2col 物化就是显式的"拆"（R28）；implicit GEMM 是"在 LDS 里展开"的融合形态；1x1 退化为 GEMM、decode 单 token 用专门小 kernel。

## 3. 被证明有效 vs 无效/失败

### 3.1 本库能证明的上限
本库**不含任何 µs / GB/s / TFLOPs / 相对倍数 / 平台实测 / PMC / A-A 基线**（§5 检索为证），所以严格意义上"被证明有效"与"被证明无效"在本库都**不存在**。唯一可站住的是**结构证据**：某融合确实被实现、且被几个独立后端重复实现。

### 3.2 结构证据最强、最可能"融了就是赢"的（仍无实测）
| 排序 | 配方 | 为什么结构上可信 |
|---|---|---|
| 1 | **R11** FMHA op_* 组件融合 | HIP/C++ 与 FlyDSL 两套独立实现采用**同一套 op_gemm/op_softmax/op_lds/op_epilog/op_combine/pipeline 切分** —— 两个独立实现收敛到同一骨架，是本库最强信号 |
| 2 | **R22** QK norm+RoPE+KV cache 写+量化 | HIP/C++ 与 Triton 双后端同义，且各自都扩展出 mrope / mxfp4 变体；"cache 写"作为唯一 HBM 写符合 KV 语义 |
| 3 | **R19** comm_fused_moe | 单个 PR（#4985）一次引入 megakernel + atomic + collectives + producer + window + config **六个协同组件**，不像随手实验 |
| 4 | **R05** split-K reduce | gfx942/gfx950/gfx1250 **三架构各自**有 `splitk_reduce_*`，跨架构重复说明是硬需求而非某代特例 |
| 5 | **R21/R25** norm+quant / quant+layout | ≥2 后端 + 多量化格式重复；量化是纯带宽受限，融合收益机理清楚 |
| 6 | **R20/R27** add+norm、elementwise 链 | 三后端重复且语义闭合，属于"几乎无争议"的小融合 |
| 7 | **R18/R08** gfx1250 的 TDM 融合 | 是唯一把 TDM 写进融合命名的证据；但**只对 gfx1250 成立** |

### 3.3 结构证据显示"不该无条件融"的（推断，非实测）
1. **split-K 的 reduce 不要默认融**：`splitk_epilogue.py`（unresolved，`other-kernel.md:56`）与 `splitk_fused_epilogue_gfx1250.py`（gfx1250，`other-kernel.md:11`）并存 —— 说明"fused epilogue"是**gfx1250 专属**的新形态，其他架构仍走独立 reduce。
2. **融合不替代基线，基线一律保留**：`gemm_a16w16.py`↔`gemm_a16w16_persistent.py`、`ff_a16w16.py`↔`ff_a16w16_fused_gated.py`、`gemm_a16w16.py`↔`gemm_a16w16_atomic.py`、paged decode 三件套↔`unified_attention*` 全部共存 → 分派依赖形状/精度，融合是**条件性**收益。
3. **TDM / cluster launch 融合不能跨架构移植**：`clusterlaunch_tdm_splitk_fuse`、`dispatch_tdm` 只出现在 gfx1250 文件（`gemm.md:93`、`moe.md:119`）。
4. **"Opus 已重写"不等于"已验证"**：`operators.md:5` 明说清单中的 Opus 代码"must not be blindly rewritten; no tests were run on GPU"。
5. **unresolved 的融合命名不能当实现**：`arch-review.md:3` 明确 gfx token 可能是反向 guard/注释；本表中 S2 里标 unresolved 的行（R01–R04、R06、R10、R16、R26 等）都属此类。

### 3.4 明确空白（Lead 不要在 skill 里写成"有据"）
- **GEMM + bias + activation epilogue 融合：本库无直接命名证据。** 无 `fused_gemm_bias_{silu,gelu}` 类路径；最接近的只是独立 activation 链（R27）与 FF 内 gated 激活（R10）。若要写进 skill，必须标为"待验证假设"。
- **attention + output projection 融合：无证据**（见 §2 attention 规则 4）。
- **GQA 打包：无直接命名证据**；只有 QKV split/concat（R03、R22 的 `fused_qkv_split_*`）。
- **任何"实测更快/更慢"的结论、任何 MI300/MI350/MI450 数字：本库为零。**
- 因此 §3 的"无效/失败"清单里**没有一条实测失败**；本库唯一承认的失败形态是流程性的 `compiled-no-op`（`PRIMITIVE_TEMPLATE.md:5`）。

### 3.5 反向清单：AMD 上不要这么融（基于上文的保守结论）
1. **不要**把 split-K 的 reduce 融进 GEMM 主体并当作通用能力——除 gfx1250 的 `fuse` 变体外，三架构都保留独立 reduce kernel（R05、§3.3-1）。
2. **不要**在任何架构上规划 TDM / cluster-launch 融合——相关文件只存在于 gfx1250（R08、R18、§3.3-3）。
3. **不要**把 MoE 的 dispatch/combine 融进 expert GEMM——除 comm_fused_moe 的 megakernel 路径外，排序/route map/scatter 全是独立 kernel（R17、§2 moe 规则 1）。
4. **不要**在没有未融合基线的条件下假设融合更快——所有融合都有非融合孪生实现共存（§3.3-2），融合是条件性收益。
5. **不要**引用本库任何数字——本库没有数字（§0、§5）。

### 3.6 证据档位登记（按档聚合，便于 skill 里分级引用）

**S1 —— 14 条，可当 lowering 骨架引用（≥2 后端独立实现）**

| 类别 | S1 配方 |
|---|---|
| gemm | R05 split-K reduce、R07 persistent、R09 grouped |
| attention | R11 op_* 组件融合、R13 plan/kernel/reduce、R14 MLA decode+RoPE、R15 indexer 链 |
| moe | R17 stage1/stage2 拆分 + stage2 内联 reduce |
| normalization | R20 add+rmsnorm、R21 rmsnorm+quant |
| rope-position | R22 norm+rope+cache+quant |
| sampling-topk | R23 gating+topk |
| quantization | R25 quant+layout |
| fusion-activation | R27 elementwise 链 |

**S2 —— 14 条，只能写"某实现存在此融合"（单实现）**

| 类别 | S2 配方 | 其中 path-explicit 架构证据 |
|---|---|---|
| gemm | R01、R02、R03、R04、R06、R08、R10 | 仅 R08（gfx1250） |
| attention | R12、R16 | 无 |
| moe | R18、R19 | R18（gfx1250）、R19（gfx950） |
| communication | R24 | 无 |
| cache-layout | R26 | 无 |
| convolution | R28 | R28 的 implicit 变体（gfx950） |

**S3 —— 本表 0 条**：§1 引用的每条路径都真实出现在清单里（不是仅凭 PR 标题的推测）。但 S2 中 arch 标 `unresolved` 的条目（R01–R04、R06、R10、R12、R16、R24–R28）有**第二重折扣**：架构归属只是 text hint（`arch-review.md:3`），要升档必须先读源码 dispatch 与 build guard。

## 4. 与硬件机制的对应

| AMD 机制 | 支撑哪些配方 | 证据指针 |
|---|---|---|
| **MFMA**（gfx942/gfx950，wave64 矩阵核） | R01–R06、R11、R14、R17 | `other-kernel.md:52` · `mfma_epilogues.py`（MFMA 累加器→epilogue 的专用 helper）；`README.md:22`：gfx950 走 MFMA/wave64 |
| **WMMA**（gfx1250，wave32） | R08（以及 gfx1250 各 pipeline 内的矩阵核†） | `README.md:22`：gfx1250 走 WMMA/TDM/wave32 |
| **TDM**（Tensor Data Mover，gfx1250 专用搬运引擎） | R08、R18 | `gemm.md:93` · `opus_gemm_pipeline_a16w16_clusterlaunch_tdm_splitk_fuse_gfx1250.cuh`；`moe.md:119` · `mega_moe_gfx1250/dispatch_tdm.py`；`gemm.md:92` · `opus_gemm_pipeline_a16w16_cluster_tdm_splitk_ws_gfx1250.cuh` |
| **LDS**（作为显式一级交接介质，而非缓存） | R11（核心）、R12、R27（反例：elementwise 无需 LDS） | `attention.md:132` · `mha_native/fused/op_lds.hpp`；`attention.md:38` · FlyDSL `fmha_gfx950/op_lds.py` |
| **流水 / barrier 同步** | R11、R12、R19 | `attention.md:134` · `pipeline.hpp`；`attention.md:40` · `pipeline.py` |
| **Global accumulator + atomic（跨 CTA 归约）** | R06、R19 | `gemm.md:226` · `gemm_a16w16_atomic.py`；`moe.md:89` · `comm_fused_moe/gfx950/a8w4/atomic.py` |
| **HBM workspace + 第二 kernel reduce** | R05、R12、R13、R15 | `gemm.md:63` · `splitk_reduce_gfx950.cuh`；`attention.md:109` · `pa_decode_reduce.py`；`attention.md:126` · `fmha_fwd_d64_bf16_combine.cu` |
| **Cluster launch（gfx1250）** | R08 | `gemm.md:93`–`:94` · `clusterlaunch_*` 两文件 |
| **Symmetric memory window + collectives（跨 rank）** | R19、R24 | `moe.md:94` · `window.py`；`moe.md:90` · `collectives.py`；`communication.md:25` · `reduce_scatter_rmsnorm_quant_all_gather.py` |
| **IPC / 自定义 all-reduce 通路** | R24 | `communication.md:9` · `custom_all_reduce_gfx1250.cu`；`communication.md:16` · `quick_allreduce_int4.py` |
| **块量化格式（mxfp4 / mxfp8）** | R14、R15、R21、R22、R25 | `quantization.md:22`–`:23` · `fused_mxfp4_quant` / `fused_mxfp8_quant`；`attention.md:191` · `mla_decode_mxfp8_*` |

**机制层面的两条硬约束（从配方归纳）**：
- **LDS 容量决定"能融多长"**：R10 的 FF 中间维、R11 的一次 KV 遍历都受同一约束——超出 LDS 就必须落 HBM 并引入第二 kernel（R12/R13）。这是 e2e lowering 里"融到哪一层"的第一性判据。
- **跨 CTA/跨 rank 的通信粒度决定交接物形态**：同 CTA → LDS（R11）；跨 CTA → HBM partial buffer 或 atomic（R05/R06）；跨 rank → window/IPC buffer + 同步（R19/R24）。

**机制失效 → 回退形态**（从"融合物与非融合孪生并存"读出的，不是实测失败）：

| 机制 | 失效时会怎样 | 清单里的回退物 |
|---|---|---|
| LDS 容量 | 一次遍历装不下 → 必须拆 kernel 并落 HBM partial | `splitk_reduce_*`、`pa_decode_reduce`、`fmha_fwd_d64_bf16_combine` |
| TDM 不可用（非 gfx1250） | 回到普通 LD/ST 软件搬运 | gfx950/gfx942 无任何 `*_tdm_*` 融合文件 |
| atomic 语义不满足 | 回到独立 reduce kernel | `gemm_a16w16.py` ↔ `gemm_a16w16_atomic.py` 并存（`gemm.md:225`/`:226`） |
| cluster / window 拓扑不满足 | 回到普通 launch 与非融合通信 | `collectives.py` 与独立 `reduce_scatter.py`（`communication.md:27`）、`all_gather.py` 并存 |
| 形状太小 | 回到非 persistent / 非 grouped 基线 | `gemm_a16w16.py`（`gemm.md:225`）、`ff_a16w16.py`（`gemm.md:244`）保留 |

## 5. 检索记录

### 5.1 读法与文件清单

大文件按要求**未整篇读**：先 grep 定位，再 read 局部。

| 文件 | 行数 / 大小 | 本任务的读法 |
|---|---|---|
| `README.md` | 49 行 / 7KB | 全文读（含关键免责声明行 3 / 16 / 22 / 24） |
| `index.md` | 145 行 / 13KB | 读 112–145（含"如何解读"与 PR 非性能证据的 143 行） |
| `operators.md` | 70 行 / 14KB | 全文读（36 条 curated 行 + 第 5 行的"未跑 GPU"声明） |
| `arch-review.md` | 396 行 / 69KB | 读 1–18 + 结论行 3（gfx token 只是 text hint） |
| `PRIMITIVE_TEMPLATE.md` | 18 行 | 全文读（第 5 行的状态枚举含 `compiled-no-op`） |
| `groups.md` | 509 行 / 92KB | **只验证结构**：`^## ` 只有 12 个分类标题，内容全表格 → 判定其非分析正文，未逐行读 |
| `categories/gemm.md` | 257 行 / 68KB | 局部读 205–226（fused gemm 段）+ 全文行号检索 |
| `categories/attention.md` | 319 行 / 83KB | 局部读 28–47（fmha_gfx950 op_* 段）+ 全文行号检索 |
| `categories/moe.md` | 284 行 / 76KB | 未整篇读；按路径检索取行号 |
| 其余 9 个 `categories/*.md` | 15–112 行 | 小文件，按路径检索取行号 + 读相关结构行 |
| `sources.csv` | 1,073 行 / 410KB | 用 `Import-Csv` 全量统计（1,072 条记录） |

### 5.2 grep 关键词与命中

| 关键词 / 正则 | 范围 | 命中 |
|---|---|---|
| `fuse\|fused\|fusion\|融合\|epilogue\|prologue` | `categories/` | 124 命中，**几乎全部是源码表格行**（无分析性散文） |
| 同上 | 全库 `*.md` | 209 命中，同上；仅 `README.md`/`index.md`/`operators.md` 有少量散文 |
| `µs\|us \|GB/s\|TB/s\|TFLOP\|speedup\|times\|倍` | 全库 `*.md` | 190"命中"全为路径/PR 噪音（如 `us`/`times` 子串），**零实测数字** |
| `^(## \|### )` | `groups.md` | 12 个分类标题，**组内容全为表格** → 该文件是目录/分组表，非分析正文 |
| `^## ` | 12 个 `categories/*.md` | 确立每类的架构分区行号（如 `gemm.md:5/28/65/99`、`attention.md:5/20/53/83`），用于判定 path-explicit vs unresolved |
| path 正则 `fused\|splitk\|persistent\|_ws_\|grouped\|epilogue\|norm\|quant\|mxfp\|blockscale\|cache\|topk\|indexer\|softmax\|silu\|swiglu\|gelu\|mul_add\|clamp\|concat\|pad\|layout\|atomic\|stage1\|stage2\|combine\|dispatch\|scatter\|gather\|allreduce\|all_reduce` | `sources.csv` 全部 1,072 行 | 484 条候选路径（moe 146 / gemm 100 / attention 68 / other 32 / fusion-act 29 / norm 25 / sampling 24 / quant 21 / rope 20 / comm 11 / cache 7 / conv 1） |

### 5.3 清单维度统计（`sources.csv`，1,072 行；表头在 `sources.csv:1`）
- 类别：attention 296 / moe 261 / gemm 234 / other-kernel 99 / fusion-activation 33 / normalization 31 / rope-position 30 / sampling-topk 26 / quantization 21 / convolution 20 / communication 14 / cache-layout 7。
- 架构证据：`unresolved` 806、`gfx950` 122、`gfx1250` 78、`gfx942` 66 —— **75% 的路径没有显式架构证据**，这是本库最大的可用性限制。
- backend：Triton 311 / HIP-C++ 188 / FlyDSL 175 / ASM-registry 112 / Opus 105 / Python-dispatch 62 / CK-CKTile 49 / Gluon 42 / ASM-interface 28。

### 5.4 指针复核方法

每条引用路径都用 `Select-String -SimpleMatch <path>` 在对应 `categories/<类别>.md` 求行号，并回读 `gemm.md:205-226`、`attention.md:28-47` 抽样确认行号对齐（例：`fused_gemm_a8w8_blockscale_a16w16.py` 确实在 `gemm.md:217`）。`sources.csv` 用于取每条路径的 backend/arch/origin PR。

### 5.5 未覆盖 / 下一步可查（本次任务边界外）
- 未打开 aiter 真实源码（本任务限定只读 zoo），所以 `†` 标记的 LDS/VGPR/barrier 细节全部待源码确认。
- zoo 指向的 `evidence/runs/stage1-mxfp8-tech-ab-20260929/`（`README.md:49`）不在本任务数据源内 —— 若需要实测 A/B，应由 Lead 授权后再取。

