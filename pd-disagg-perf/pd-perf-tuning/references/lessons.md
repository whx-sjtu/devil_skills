# DSv4.1-Flash vLLM PD（MI355X）调优经验：哪些有效、哪些无效

口径说明：x 是 P90 interactivity（tok/s/user），y 是 total tok/s/GPU，GPU 数含 P 卡。"3600s"是正式数字。"900s"只是筛选，在 C1280 下比 3600s 大约低 20%（378K 对 469.5K），因为 900s 窗口里有开头的 ramp 和第 5 分钟的 resume burst。所以不同时长的结果不能互相比较。

---

## 一、拓扑与并行布局

1. **D 用独立一整台 DEP8，不在 D 上做 TP**
   - 原因：D 每步的固定开销主要是流式读取本 rank 的 fp4 专家权重，约 68 GB/rank@EP4，34 GB@EP8。MLA 只有一个 KV head，TP 会重复读 KV 和 indexer。
   - 效果：拟合 D 步时 ≈ 11.24 + 0.250·B ms（B 为每 rank 的请求数，R² 0.99）。单节点 4P4D 在 C512 只有 x 61 / 270K（这个点无效）；改成 P DEP4 + D DEP8 共 12 卡后，C512 到 233.4 / 271.7K（3600s）。
   - 适用：EP 能摊薄专家权重的大 MoE。KV 很小（约 2 KB/token，每请求约 37 MB），所以跨节点传 P→D 基本没有成本，调 NIC/Mooncake 不是有效旋钮。

2. **P 拆成 N 个 DEP2，每个 DP rank 起一个 vLLM server（`--data-parallel-external-lb`），router 把每个 rank 当作独立的 prefill**
   - 效果：C768 12 卡，2×DEP2 比 1×DEP4 的 y 高 +17.4%（393.9K 对 335.5K，3600s，同时叠加了 fused MegaMoE 和 offload）。在 4×DEP2 的 C1280 上，fused 路线比 2×DEP4 的 x 高（900s，139.4 对 127.8）。
   - 坑：
     - 每个 DP 组要用独立的 `--data-parallel-rpc-port`。
     - Mooncake engine id 的后缀是组内 rank 号（`_dp<k mod G>`），不同组会出现相同后缀，靠 uuid 区分。
     - 默认 Engram `cpu_offload` 每个组在 /dev/shm 里存一份约 190 GB（4 组约 760 GB），要预算主机内存。
     - EP2 时每卡专家权重约 150 GiB，`mem-util 0.85` 下剩给 KV 的只有约 75 GiB/rank。
     - DP master port 由各组自己随机挑选，有低概率撞端口。

3. **按并发选卡数，原则是 P 刚好不饱和**

   | 并发 | 布局 | 卡数 | x / y（3600s） |
   |---|---|---:|---|
   | C512 | 2×DEP2 + DEP8 | 12 | 235.5 / 273.5K |
   | C768 | 2×DEP2 + DEP8 | 12 | 204.1 / 372.4K |
   | C1024 | 3×DEP2 + DEP8 | 14 | 172.4 / 434.1K |
   | C1280 | 3×DEP2 + DEP8 | 14 | 150.2 / 478.8K |
   | C2048 | 2×DEP4 + DEP8，D max-seqs 128 | 16 | 103.3 / 517.4K |

   - **14 卡比 16 卡更好**：C1024 y +9.4%（434.1K 对 396.9K）；C1280 x +5.3%、y +4.0%。原因是 4×DEP2 的 P 用不满，会把 C768 到 C1024 之间的曲线压平。代价是 C1280 的 TTFT p90 升到 11.6 s。
   - **SA CI 复现**：C512 到 C1280 的四个点与本地结果相差 ±1.5% 以内。

4. **在 P 计算瓶颈下，P 的布局影响不大**
   - C2048 kernel-preview 栈：4×DEP2 为 92.8 / 635.7K，2×DEP4 为 92.6 / 640.0K（3600s）。
   - 在提交栈上，4×DEP2 与 2×DEP4 的 y 只差约 3%，C2048 的 TTFT 有 82% 是 P 排队。
   - 结论：一旦 P 本身成了瓶颈，只能靠更快的 P kernel 或更多 P 卡来提 y。

5. **DEP2 lockstep 浪费看起来很大，其实主要是部分负载时的空闲**
   - 每对 rank 有 32% 的 token 浪费，49 到 52% 的 prefill 步里有一个 rank 在跑 dummy。但 P 饱和时浪费只有 1 到 3%。
   - 真正的代价是 P 延迟：C1280 的 1.58 s TTFT 中，P 排队加 prefill 约占 1.0 s。
   - DEP2 的 dummy 步避免不了，因为空闲 rank 持有一半专家，必须参加每次 MoE collective。
   - 回放结论：
     - 不开共享层时，把积压的 sticky 请求挪到同组另一个 rank 是有害的：P 工作量 +50%，P 时间从 0.83 s 涨到 4.8 到 6.1 s。
     - 只挪 ≤24K 的短 prompt：P 时间 -16%，排队 p99 从 6.1 s 降到 4.2 s。
     - 有共享层（Mooncake Store）再做 rebalance：P 时间 -42%（这是回放上界，GPU 上未验证）。
   - **P 用 TP2 不推荐**：会丢掉 fused MegaMoE（EP-only 路线），每个实例的 KV 减半。早期测过 TP4：≥8.9K tok/s/GPU，对比 DEP4 的 ≥20K。

---

## 二、P 侧

1. **P 前端渲染线程是最早出现的隐形瓶颈**
   - 问题：P 每个 rank 只有 1 个 API server，`renderer_num_workers` 默认为 1，每轮都要重新分词约 13 万 token（约 0.95 µs/token）。每个 rank 上限约 4.5 到 5 req/s，λ 卡在 18 req/s 左右，和 D 怎么调无关。
   - 表现：router 侧每个 P rank 有 47 个在途请求，但 P 引擎里只有 2 到 5 个。
   - 修复：P 设 `--renderer-num-workers 8`，D 设 4，再配合负载感知路由。C512 从 x 242.8 / 211.7K 提升到 233.4 / 271.7K（3600s，+28% y）。
   - **通用经验**：长 prompt 的 PD 一定要先测 render 时长和 router 在途数，再去调引擎。

2. **渲染器前缀 token 缓存（vllm#71502）**
   - 把多轮对话的前缀分词结果缓存起来（v2 每个 session 一条）。离线测 P render 从 253 ms 降到 23 ms，与原镜像的 token id 在 1100 个真实请求上完全一致。预计 TTFT -0.29 s（-18%），y 约 +1%。
   - C768 900s 实测 +1.0%，在噪声范围内。
   - D 的 render 不在 TTFT 路径上，因为 router 同时给 P 和 D 发请求，只优化 D 端没有收益。

3. **P MegaMoE fused large-input 路线**（dispatch、GEMM1、GEMM2、combine 合成一个 persistent kernel，aiter #7788/#8623）
   - P 吞吐：16K+16K 的 DEP2 满步 317 ms，即 51.7K tok/s/GPU；对比 AgRs aiter MoE 的 32K 步 724 到 747 ms（43.8 到 45.2K）。
   - 每卡 +15 到 18%，固定开销从 88 到 116 ms 降到 37 到 39 ms，每请求 prefill 时间从 1.3 s 降到 0.65 s。
   - ATOM 报的 761→463 ms（-39%）是相对标准 EP dispatch 的，基线不同，不能直接拿来比。
   - y 的收益只来自更快消化第 5 分钟的到达突发（那一段 +10%），稳态 y 被 AgentX 节奏锁在约 450K/chip。
   - C1280 14 卡 "kernels closed" 预览（fused + A4W4 + P 专家放置）：147.6 / 527.7K，对比提交点 y +10.2%，TTFT p90 从 11.6 s 降到 4.5 s（3600s）。
   - 坑：
     - fused 路线只覆盖 mtpr 8192 和 16384，因此 **MNBT 必须是 16384**，32K 会退回 staged 路线，没有收益。
     - bucket 取最近值，≥12288 都映射到 16384，再 pin 一个 "b16k" 等于白跑一次。
     - small-input 路线（≤512 行）在旧 aiter/FlyDSL 下，CUDA graph 抓到 16-token bucket 时会出现协议死锁（4 组里 1 到 3 组卡在 46/53），关掉后正常。
     - vLLM #67584 新 head 配 FlyDSL 0.5.5，6 次多组并发启动都没有挂。

4. **P A4W4（MegaMoE 的 FP4 激活）加 EP2 专家重排**
   - P 每 token 耗时 -6%。GSM8K 96.44 到 96.66%（A8W4 为 96.66%），投机解码接受率不变。
   - 需要 `VLLM_MEGAMOE_QUANT` 开关（待上游）。

5. **P 专家静态放置（EP2，只做置换、不加副本）**
   - 数据：专家计数实测 balancedness 0.872；样本外拟合后 0.987；从 D 的 S49 推导出的先验为 0.951。
   - 预测 P 步时约 -3%（1.7 到 4.1%）。
   - EP2 时只做置换就够了，副本几乎没有额外收益。DEP4 的 b 约 0.60，收益会翻倍。
   - **坑**：ROCm 的 DSv4 `DeepseekV4MoE` 没把 eplb 参数传给 FusedMoE。这种情况下 `--enable-eplb` 不会记录负载，异步 rebalance 在全零窗口上的 argsort 也不是恒等映射，会把专家挪走而路由不变，导致 P 输出静默出错。

6. **P CPU KV offload**（MultiConnector[Mooncake, SimpleCPUOffload]，开 canonical_kv，vllm#71862）
   - eager 存储 + LRU 比 lazy 好：C768 300 GB eager+LRU 比 150 GB lazy 的 y 高 +3.4%（900s）。
   - 去掉 offload 大约损失 2 到 4% y。
   - **坑**：
     - SA 集群单 rank 内存上限为 375.9 GiB，300 GB/rank 在 C512/C768 下会 OOM。降到 150 GB/rank 后 prefix hit 没有损失，最终全部用 150 GB。
     - `--kv-offloading-size` 会替换掉 Mooncake connector，必须用 MultiConnector。
     - 默认的 offload connector 不声明 canonical，会让 aiter sparse MLA 和 fp8 KV 被禁用。

7. **P prefix hit 的测量窗口陷阱**
   - "88.9% 命中、每请求要算 16.5K token"是测量假象：pre 快照取在 warmup 之前，warmup 那些冷启动请求不计入 y。
   - 窗口内真实命中率 95.2 到 95.9%，每请求未命中约 6.2K token。与 ATOM 差的约 1 个点，大部分来自子 agent 会话没有继承父会话的 rank。
   - **经验**：命中率必须只按 profiling 窗口统计。

8. **ATOM 侧的 P 经验（参考 recipe，C256）**
   - `long-prefill-token-threshold 8192`：TTFT p90 从 3.2 s 降到 1.5 s。
   - 关掉 prefill delayer：配合 16K，TTFT 从 3.74 s 降到 2.84 s。
   - early handoff：P 完成到首 token 的时间从 0.309 s 降到 0.136 s，但**只适用于单个 P 实例，C1024 以上要关**。
   - idle-when-blocked：P 排队从 0.22 s 降到 0.083 s。
   - 无效项：P chunk 8K、threshold 12K、短请求旁路。

---

## 三、D 侧

1. **D 用 `aiter_mega_moe` + amd_kernels 全路径 + MoRI + Engram `embedding_across_dp`**：这是 D 的基础配置。

2. **静态专家放置 S49**（每 rank 49 个 slot，含 8 个热点副本；通过 EPLB `initial_placement` 在启动时加载，`rebalance:false`，vllm#72383）
   - C2048：x 89.9→96.3，y 399.5K→421.1K。C1280：146.8→152.6（900s）。
   - 用它替代了镜像私有的 expert_perm，使 nightly 曲线与旧镜像相差 ±1.5% 以内。

3. **动态 EPLB（lpt_2d，vllm#74254/#74259）**：镜像已构建，CPU 测试通过，没有在 GPU 上验证，不能算作收益。ROCm 上若用 torch_nccl 通信，必须 `use_async=false`。

4. **每个 batch size 一张 CUDA graph（dense caps）+ max-num-seqs 72**
   - 减少 padding：C1280 x +4.8%（900s）。
   - ATOM 的同类改动：batch 17 和 19 时每步快约 2.5 ms，显存不变。
   - B300 的 recipe 也是按并发点设 cap（18/40/72/132/168）并做 dense capture。

5. **max-num-seqs 要和并发匹配**
   - C2048：128 得到 103.3 / 517.4K；192 只有 53.1 / 509.5K（3600s），x 减半。
   - C2048 不要用 dense caps，因为它会进入 >448 行的 graph。

6. **amd-kernels fused_ep8 bm128 tier 回归（amd-kernels#43）**
   - 问题：移植到 FlyDSL 0.5.5 后，MFMA 累加器不再放在 AGPR，溢出 88 个 VGPR。差距只在 D graph 超过 448 行/rank（bm64→bm128 切换点）时出现，+1.5 到 2.2 ms/步。C1280 用 ≤432 行的 caps，所以没有暴露。
   - 修复：把累加器 pin 住，并把 bm64/bm128 边界移到 512 行。每次调用 -52 到 62 µs，C2048 同节点 A/B 的 x 96.6→127.2（+32%），y -1%。
   - **经验**：kernel 编译器升级后，要按行数分档对比两版的 ISA（spill 数、AGPR 数）。

7. **D dummy-batch sync**
   - 起源：旧 nightly 上 D DEP4 在长时间"全 dummy"阶段出现 GPU 侧挂起。全 dummy 是指请求都在等 KV、没有 rank 有活。
   - 在 8a13616 镜像上，C768 3600s 配对测试：开 374.8K，关 372.4K，一小时无挂起，所以从提交中去掉（#71878 保留为可选 draft）。
   - 另一个栈的筛选中去掉它损失了 7.8% y。结论：是否需要取决于镜像，换镜像要重新做 A/B。

8. **节点差异**：有节点跑 D DEP8 每步慢约 45%（固定开销高），做 P 没问题。曾被误判为"aiter 607 导致 D 回归"。**经验**：D 的 A/B 必须同节点，并确认节点健康。

9. **D 不是 C1280 的瓶颈**：KV 占用最多 18%，D 每 rank 稳态 batch 约 44。剩余 kernel 空间约 1.5 到 3.5 ms/步，主要在偏斜下的 MoE 和 draft/prep 胶水代码（与 ATOM 相差约 1 ms）。

---

## 四、路由与传输（直接影响 P 布局）

1. **负载感知 dp_sticky**（ATOM#4088/#4089）：新会话选在途 prefill 负载最小的 rank，后续轮次继承父会话的 rank。
   - 对比 vllm-router 一致性哈希：C1280 3600s y +3.6%，TTFT p90 -42%。900s 下 y +5.1%，TTFT p90 -46%。
   - 一致性哈希会让各 rank 请求数相差约 25%，D 的 max/min 达到 1.27。

2. **round_robin 会破坏前缀亲和**：P 命中率只有 32%，TTFT 205 s，D 几乎空闲。

3. **dp_sticky 在 warm-up 突发下会出现放置竞争**：C2048 时 1098 个请求排在一个 rank 上，其他 rank 少于 150，再叠加 router 的 1800 s 超时，SA 的 C2048 因此被撤掉。ATOM#4284（原子化 placement 计费）修复后，8 个 rank 保持均衡。

4. **Mooncake ZMQ socket 上限（vllm#72215）**：每次 D pull 占 3 个 socket，默认上限 1023，只够约 341 个并发。C2048 突发下 pull 失败，P 的 KV 被一直钉住。修复后 x 95.4→103.3。

5. **length-capped prefill（ATOM#4240）**：不加时，以 stop token 结束的 prefill 不会发 KV，PD 请求挂住。GSM8K 这类没有 ignore_eos 的请求一定会遇到。

6. **AgentX warm-up grace 设为 3600 s**：C2048 冷缓存重建前缀约需 1320 s，接近默认的 1800 s。

---

## 五、镜像与 kernel 栈

1. **只升级 aiter/FlyDSL 的收益很小**
   - 在官方镜像上不升级 aiter：C1280 y -1.9%，C768 y -4.9%（P 计算瓶颈时更敏感）。
   - 在同一套 fused 代码下，aiter 3a124681d 对比 vendored 版、FlyDSL 0.5.0 对比 0.5.3，P 速度都是 51.4 到 51.7K/GPU，没有差别。
   - aiter 607（含 #8985/#8975）在单节点测试中 P 满步 300→288 ms；PD 中 y +0.8%、x -2.3%（单次配对，属噪声）。D 主要 kernel 的 ISA 完全相同。
   - **经验**：先确认收益来自哪个 kernel，再决定要不要升整个栈。

2. **对齐参考实现时只移植关键 kernel 包，不覆盖整个 aiter**
   - 把新版 flydsl 树改名 vendor 成独立包，只给 MegaMoE 用，避免新的 Python wrapper 和旧的预编译 .so 混用。
   - FlyDSL 可以用 cp314 wheel 直接 mount 覆盖安装目录，不要用 PYTHONPATH，否则子进程可能静默退回旧版本。
   - 换 FlyDSL 版本后 JIT/AOT 缓存的 key 会变，首次启动会重新编译。

3. **amd_kernels 在 P 上的 warm-up OOM**：按 M 从小到大 warm-up 时，caching allocator 碎片化到 261 GiB。改成从大到小（vllm#71210 + amd-kernels#28）后降到 2 GiB。但 P 的大步数绝大部分超出 amd_kernels 的门限（≤1024 行），对吞吐帮助很小。

4. **JIT 缓存预热**：每次运行都有 P JIT 或 Triton indexer 在测量窗口内编译（warm_caches 检查不过）。ATOM 的做法是反复 pre-warm，直到 P 和 D 都不再编译。新节点或新 FlyDSL 版本首跑要预留时间。

5. **提交路线要靠上游合并**：SA CI 不接受引擎补丁。最终用 vLLM main nightly 加已合并的 PR（#71195/#71196/#71862/#72215/#72383），全部 12 个点通过，GSM8K 97.2 到 97.5%。kernel 预览栈（#67584、A4W4、aiter/FlyDSL 升级）能把 C2048 做到 92.6 / 640.0K，与 ATOM PD 持平，但要等上游合并后才能用于提交。

---

## 六、失败或负收益的尝试

1. **共享 Mooncake Store**（ATOM 风格，1 TiB）：GPU 上一次也没有正式跑成。
   - 主机空闲内存不足：MemAvailable 把 page cache 也算进去了，THP 缺页走直接回收，mount 每段从 75 ms 退化到 8 s。改成每个 NIC 一个 owner 并行 mount 后，1 TiB 约 20 s 完成。
   - ionic NIC 的 MR 页表项上限约 2^20，限制的是条目数而不是字节数。4 KiB 页 malloc 的 512 MiB local buffer 要占 13.1 万条，而且每个 rank 要在 8 张 NIC 上各注册一次。把 local buffer 降到 16 MiB 后解决。
   - Store 与 P 的 QP 数不一致（`MC_NUM_QP_PER_EP=1` 对 2）导致握手全部被拒，y 从 310.6K 跌到 50.5K。这个故障被 `kv_load_failure_policy=recompute` 掩盖，smoke 测试照样通过。
   - ATOM 自己的结论也只是"Store 约 -2%，在噪声内"。

2. **非 fused 的 P MegaMoE（staged 路线）+ MoRI**、P `gpu-mem 0.92`、prefill CUDA graph：筛选下都没有收益。

3. **gRPC 路径**（router 侧分词）：16 卡下与 HTTP 持平（362.0K 对 351.8K），但在 14 卡提交布局下落后约 7%。单个 D gRPC 前端会延迟 decode 准入 7 到 11 s，需要每张 GPU 一个 gRPC server，并修复 placement 竞争。

4. **MoRI-IO 传输**：vLLM 的 connector 还不支持 DSv4.1 compressed-attention 的 KV group，暂缓。

5. **设计阶段否决的方向**：
   - D 用 DEP16 跨节点：跨节点 all2all 会吃掉节省的时间。
   - D 会话亲和：rank 偏斜让 x 降 4 到 7%。
   - D→P 输出 KV 回填：录制的 assistant 文本哈希对不上。
   - fp8 KV 换容量、NIC 调优、spec k=3/7：都只在 ±3% 量级。

6. **dp_sticky 带每 rank 独立 KV 层时做 rebalance（factor 4）**：P 工作量 +49%，P 排队 p99 达到 17.2 s，是负收益。

---

## 七、可复用的方法论

- 先看 TTFT 分解（render、P 排队、prefill、handoff）和 router 在途数，找出真正的瓶颈。不要在 D 上调 P 的问题。
- y 由客户端节奏决定（C1280 有效并发只有约 395/1280），服务端变快只能靠缩短每一轮来提 y。所以小于 2% 的差别要同节点、3600s 配对才可信。
- 回放模拟器（真实 hash_ids 加按 rank 的前缀缓存）能在不占 GPU 的情况下排除大量路由和 lockstep 方案，与实测命中率误差在 0.13 个点以内。
- 每个 override 都用 sha 校验，dry-run 输出逐字节对比，并给 smoke 测试加上"隐性失败"的日志检查（Handshake rejected、failed_keys 等），否则 recompute 之类的回退机制会把故障藏起来。