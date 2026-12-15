---
name: pd-perf-tuning
description: Tune prefill/decode (PD) disaggregated serving of large MoE models (vLLM, DeepSeek-V4-class, MI355X) — choose P/D topology and GPU count per concurrency (N×DEP2 / 2×DEP4 prefill with external LB, DEP8 decode), P-side knobs (renderer workers, MegaMoE fused route, batched tokens, CPU KV offload, A4W4, expert placement), D-side knobs (max-num-seqs, CUDA graph sizes, EPLB static/dynamic placement, kernel tiers), kernel/image stack alignment, and known negative results. Use when planning a PD config or picking the next optimization.
---

# PD 分离调优

逐条做法、效果数字和坑见 [lessons.md](references/lessons.md)。数字都带并发点和时长口径。

## 1. 先定布局和卡数

- D：一整台 DEP8（EP 摊薄专家权重；MLA 类单 KV head 模型不用 TP）。
- P：拆成 N 个小 DP 组（DEP2/DEP4），每个 DP rank 一个 server（external LB），由 router 当独立 prefill 调度。注意每组独立 rpc 端口、主机内存（Engram/offload 按组各存一份）、每卡剩余 KV。
- 按并发选卡数，原则是 P 刚好不饱和：本项目 C512/C768 12 卡、C1024/C1280 14 卡、C2048 16 卡。多给 P 卡反而会把曲线压平。
- P 已是计算瓶颈时，P 布局之间差别很小，只能靠更快的 P kernel 或更多 P 卡。

## 2. P 侧顺序

1. 先查前端：render 时长、router 在途数 vs 引擎 running。长 prompt 多轮负载下，renderer 线程（P 8 / D 4）和前缀 token 缓存往往是第一瓶颈。
2. 再上 MoE kernel：fused MegaMoE（注意 max-num-batched-tokens 要落在 fused bucket 上）、A4W4、专家放置。
3. CPU KV offload：eager + LRU，和 KV connector 用 MultiConnector 组合，按集群内存上限定大小。
4. 只按 profiling 窗口评估前缀命中率。

## 3. D 侧顺序

1. 基础：MoE 后端、通信后端（MoRI）、专家静态放置（EPLB initial_placement）。
2. max-num-seqs 与并发匹配；按 batch 档位 dense capture CUDA graph，避免 DP-max 触发 eager 或进入更慢的 kernel tier。
3. kernel 编译器/库升级后，按行数分档比较 ISA（spill、AGPR）。
4. dummy-batch sync 之类的稳定性开关依镜像而定，换镜像重新 A/B。

## 4. 镜像与 kernel 栈

- 先确认收益来自哪个 kernel，再决定是否升级整个 aiter/FlyDSL 栈；只 vendor 需要的包。
- JIT/AOT cache 预热到 P、D 都不再在窗口内编译。
- 要提交到公开 benchmark（InferenceX/SA）时，所有引擎改动必须先合入上游 nightly。

## 5. 动手前先查"已证伪"清单

lessons.md 第六节列出了已测过无收益或负收益的方向（共享 Store 未跑通的原因、staged MegaMoE、TP 化 P、D 跨节点 DEP16、D 会话亲和、无共享层的 rebalance 等）。新方案先说明它和这些有何不同。

## 完成条件

每个改动有同节点 A/B（短筛方向 + 正式时长确认），写明适用并发区间、显存/内存代价，以及日志中可验证它确实生效的标志。
