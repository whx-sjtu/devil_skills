# 可复用经验：PD 分离服务的性能瓶颈分析方法（来自 DSv4.1-Flash vLLM PD + ATOMesh，MI355X，AgentX）

## 一、指标口径与结果有效性

**1. 先按评测方的代码核对 x/y 的定义，不要凭印象。**
- 为什么：
  - y = Σ(ISL+OSL) ÷ (最晚结束 − 最早开始) ÷ GPU 总数。其中 ISL 包含前缀缓存命中的 token。
  - x = 1/P90(full-response ITL)，不是 P10(1/ITL)。
  - aiperf 自带的 total_token_throughput 会低估约 8%，因为它的分母算进了 grace/drain 时段。
  - ATOM 单机附录用的是 output_tok/s÷8 口径，和上面不是一回事。
  - InferenceX 上 B300 的 inputTputPerGpu 按 P GPU 计，outputTputPerGpu 按 D GPU 计。
- 怎么做：
  - 自己写一个只依赖标准库的 sa_metrics，从 profile_export.jsonl 复算，只保留 phase==profiling 且无 error 的记录。
  - 用恒等式校验口径：input×N_P + output×N_D = y×N_GPU。例如 B300 C1280：1.336M×6 + 7.08K×8 = 576.6K×14。

**2. 900 s 只看方向，判绝对水平只认 3600 s，并按时间窗口切片。**
- 为什么：
  - C1280 的 900 s 结果比 3600 s 低约 20%（378K vs 469.5K）。
  - 0-5 min 是 ramp 阶段，只有 192K/chip。
  - t=300 s 有一次同步突发（idle-gap cap 300 s），C768 时 1 s 内涌入 445 个请求、87M prompt token，使 TTFT 从 4.1 s 升到 35.9 s。
  - 900 s 的 y 增益里，+3% 全部来自更快消化这次突发。稳态各配置都在约 450K。
- 怎么做：
  - 把 timeslice 按"突发前 / 突发中 / 稳态（min 8-15 或 10-60）"分开计算。
  - 同时报 whole 和 steady 两个值，例如 x 143 vs 148。
  - 每个提交点跑两次 3600 s，取较低的那次。

**3. 计数器窗口必须对齐 profiling 阶段。**
- 为什么：metrics 的 pre/post 快照把 warmup 也算进去了。warmup 是 1,579 个冷的中段首请求，每个约 108K 未命中 token，占全部未命中的约 65%。结果 P 命中率读成 0.889，而窗口内真实值是 0.952。
- 怎么做：用 aiperf 的 per-phase export 计算命中率，即 Δprefix_cache_hits/Δqueries。直方图只用均值（sum/count）；顶桶只到 10 s 的分位数估计不可信。

**4. 每个点先过有效性门。**
- 判无效的条件：错误率 > 10%、Mooncake failed_recvs > 0、router 重试、D 本地 prefill（应约等于 1 token/req）、span < 80%。
- warm_caches（窗口内有 JIT 编译行或新增 cache 文件）单独失败时，算"有效但偏冷"。窗口内的 JIT 会让整个 DP 组卡住数秒。
- 有效性判断要自动化，写进每个点的 validity.json。

**5. A/B 要同一对节点、背靠背跑，并先确认节点健康。**
- 为什么：
  - 曾有一个节点做 D 时，step 拟合截距是 15.7-16.8 ms，健康节点是 9-11.5 ms，整体慢约 45%。它被误判成"aiter 新版 D 回归"。
  - 换镜像、只换节点的控制组复现了慢；交换 P/D 角色后确认是节点问题。
  - 单对 3600 s 的噪声约 ±1-2%。例如 dummy-sync 的 A/B 是 y −0.6%、x +1.1%，属于噪声。
- 怎么做：
  - 快速健康检查：D step 拟合截距 ≥ 14 ms，或前 6000 条记录的平均 ITL ≥ 6.2 ms（健康约 4.2 ms），就怀疑节点。
  - 坏节点从 D 角色中排除。

**6. 闭环负载下，用 Little 定律解释"优化了却没涨"。**
- 为什么：AgentX 是闭环，λ = C/(G + TTFT + decode)。新镜像让 D 每请求快了 4 s，TTFT 却涨了 3.4 s，λ 停在 17.6-18.3 req/s 不动，说明上游已经饱和。
- 怎么做：
  - 拟合 idle gap：G = 平均 in-flight / C，约 14.5-16 s。
  - 预测 TTFT 随 C 的增长，例如 ≈ C/18.3 − 18.7，用它提出可证伪的预测。
  - y 受客户端节奏限制：有效并发只有 395/1280。

## 二、TTFT / 端到端分解

**7. 用"同计数的直方图均值相加"做分阶段 TTFT 账本。**
- 方法：每个请求在各直方图里各有一条记录，所以各阶段均值可以直接相加。
  - TTFT = router 开销 + P render + P queue + P prefill + 残差 + (P→D handoff + 传输) + D 首步。
  - 推导项：(e) = D render + D queue − P TTFT。
- 证据：C768 时 render 占 11.9/17.1 s（70%），C512 占 84%；router 只有 0.01 s，Mooncake 传输 6 ms。
- 注意：vLLM 的 TTFT 从 render 开始计时，包含排队等 renderer 线程的时间。所以"P TTFT − queue − prefill"就是前端等待，应作为每个高并发点的常驻诊断项。

**8. 三个信号定位"前端排队"。**
- router 侧每个 P rank 的 in-flight 是 47，而引擎侧 running+waiting 只有 2-5，说明约 43 个请求堵在 API server 里。
- TTFT 按 ISL 五分位几乎不变（8.4-10 s），是排队特征，不是计算特征。
- 用 CPU 微基准算服务时间上限：tokenizer 0.95 µs/token，每请求约 0.2 s，每 rank 上限约 5 req/s，再用 M/G/1 校验。
- 修复结果：renderer 线程 1→8 后，render 从 1.8 s 降到 0.3 s。
- 根因是每轮都对约 134K token 全量重新分词，而其中 95-97% 是上一轮内容，应做前缀 token 缓存（vllm#71502）。

**9. 一个瓶颈修掉后重新做账本。**
- C1280 后期的构成变成：P queue 32% + P prefill 33% + render 20% + handoff/D 首步 13%。瓶颈会迁移，每次修完都要重算。

## 三、P 侧瓶颈定位

**10. "饱和能力"和"实际负载"要分开测。**
- 饱和能力 = 只统计 waiting>0 的那些秒里的 computed tok/s。warmup 突发就是现成的饱和样本：38-39K/rank。
- busy ≈ 实际 / 饱和，再看 running==0 的时间占比（4-26%）。
- 结论：P 平均只有 40-55% 忙，不是算力饱和；只在突发余波和热点 rank 时饱和。

**11. DP lockstep 浪费要区分"空闲容量"和"吞吐损失"。**
- 用 1 s 窗口算 Σ(max−mean)/Σmax 会被完成时间噪声主导：用无耦合 rank 对做对照，也读出 15%。
- 可信的指标是 idle capacity：同组某 rank 有积压时，其他 peer 离饱和速率差多少。
  - 饱和时只有 0.1-0.8%；部分负载（C1280）时为 3-7%。
  - 由于 MoE 仍在 peer 上计算，真实 GPU 损失约为它的 0.5-0.7 倍。
- 32% 的 lockstep token 浪费主要体现在 TTFT 上，不是吞吐损失。

**12. 写一个每步 hook，再拟合每步代价模型。**
- 包装 scheduler 和 engine step，用 (wave, step_counter) 精确对齐同组各 rank。
- 拟合 period = F + a·max_ktok + b·sum_ktok + c·max_ctx。实测：42.6 + 9.0·max + 2.0·sum + 38·ctx_Mtok（ms）。
- 这个模型也是后续回放模拟器的核心。

**13. 集合通信的"纯传输"和"等 peer"可以直接拆开。**
- 同一集合通信多次调用里的最小耗时 = 纯传输时间；超出最小值的部分 = 等待 peer。
- 证据：335 MB / 5.66 ms = 59 GB/s/方向，正好是单条 xGMI 链路的约 77%。
  - 每步 229 ms（83%）是传输，45 ms 是等待。
  - 所以把不均衡全部修掉最多省 6%，要省就得减少或隐藏字节。

**14. 先用模拟器回放，再花 GPU 时间。**
- 前缀命中：用数据集的 hash_ids 在无限容量缓存下按路由策略回放。窗口内模拟 0.9533，实测 0.9520，一举排除了驱逐、块对齐、SWA 等原因（≤0.13 pt）。同时发现 subagent 首轮没有跟随父会话的 rank，占 P 工作量约 14%。
- lockstep 策略：用每步代价模型加实测请求做开环回放。先校准：路由分支计数与实测相差不到 1%，scale 0.83。回放结论：
  - 任意请求迁移会让 P 工作量 +50%，P time 从 0.83 s 升到 4.8-6.1 s，有害；
  - 只迁移短 prompt 可得 −16%；
  - 共享缓存层可得 −42%。

**15. 杠杆没效果时，先确认它到底跑了没有。**
- 案例一：P MegaMoE 试验"无增益"。查 JIT 名字发现走的是 `*_compact_*` 分阶段路由，因为镜像里的 aiter 不支持 Flash EP4 的融合路由，所以这个试验根本没测到 ATOM 的杠杆。正确移植后：P step 每 16K 从 368 ms 降到 317 ms，P 吞吐 +15-18%。
- 案例二：日志里的 "no tuned FlyDSL config" 表示走了启发式 fallback。
- 案例三：amd_kernels 的路由都被限制在 ≤1024 行，对 16-32K 的 prefill 步不可能生效。
- 怎么做：每个杠杆都写明"日志中应出现 / 不应出现的路由名或 kernel 名"作为验收条件。

**16. 上游上限会遮蔽下游杠杆。**
- 在前端 cap 下做的 P 引擎 A/B（S-pmega：237.7K vs 238.5K）不可能显示 λ 增益。先修当前的约束瓶颈，再重测被遮蔽的杠杆。

**17. 先用粗算模型给杠杆排序，再抓一次 trace。**
- 用字节和 FLOP 估算每步构成：dense ≈105 ms、MoE ≈100 ms、AgRs 通信 ≈200-300 ms、indexer ≈60-100 ms。由此判断 MoE 加通信占 40-50%，所以 MoE 杠杆排第一。
- 额外发现：EP 组越大，单 GPU 越慢：DEP2 41.5K > DEP4 38.8K > DEP8 31.9K。

## 四、D 侧瓶颈定位

**18. step 和 batch 都从客户端或服务端计数器反推。**
- step = ITL × AL（AL 用 1 + accepted/drafts 实测，例如 3.50）。
- B = out_tok/s × ITL / N_D；也可以用每秒 running ÷ drafts/s。
- 按分钟分箱拟合 step = 11.24 + 0.250·B（R² 0.99）。同事带不均衡项的拟合为：10.82 + 0.244·meanB + 0.153·(maxB − meanB)。

**19. 一定要在相同 batch 下比较。**
- 为什么："ATOM 的 D 快 2×"里，约一半来自工作点不同：我们 b=48/rank，ATOM b=13。在相同 batch 下差距只有约 1.45×。
- 跟 B300 比：固定成本相同（约 11 ms），斜率我们陡 39%（0.250 vs 0.180）。

**20. 按 padding 后的 DP-max graph 行数分桶比较 step。**
- 证据：镜像间的差距只在 >448 行时出现（+1.7 / +2.2 ms），正好是 fused_ep8 从 bm64 切换到 bm128 tier 的边界。
- 在 CPU 上只编译不运行、导出 ISA 比较：bm128 spill 从 24 个 VGPR 增加到 88 个。修复后 C2048 的 x 从 97.8 升到 125.5（+28%）。

**21. 检查 CUDA graph 的覆盖。**
- 图模式在 DP 各 rank 间取 min，所以只要有一个 rank 超过 128 请求，8 个 rank 都退化为 eager。
- 例如 max-seqs 160 配上限 128 的 capture 表就有这个断崖；padding 65-79 会补到 80。
- 去启动日志核对 decode capture 的请求档位。dense caps 实测 x +4.8%。

**22. 抓 profile 的几条纪律。**
- 抓之前确认所有 engine 的 num_requests_running > 0。曾有一次 D trace 抓到的全是空闲 dummy 循环（running 0，deferred 19-31）。
- 跨 rank 用"每个 kernel 在各 rank 上的最小值"计时（skew-free）。rank-0 上集合通信 kernel 的耗时包含等待：305.7 vs 218.6 µs/call。
- profiler 会放大 host straggler：开 profile 时 21.4 ms，不开 18.1 ms。要和不开 profile 的 step 对照。
- `ROCPROFILER_REGISTER_ENABLED=0` 会让 kineto 抓不到 GPU kernel。
- 在两个不同 B 下各抓一次，做"分类别斜率"。结果：MoE 占斜率的 35%。
- 换算到收益：Δx ≈ Δstep/step；Δy ≈ 0.24·Δx（decode 占用户周期约 24%）。所以每省 1 ms，x 约 +4.4%，y 约 +1.1%。

**23. 用 roofline 思路否决方案。**
- fused_ep8 在 288 行时接近权重读取带宽上限，每多一个 expert slot 约 +3 µs/call。
- 所以 S56/S63 方案会带来 +0.9 / +1.7 ms/step，而均衡带来的最大收益 ≤0.45 ms。不做。

## 五、与参考实现（ATOM / B300）对比找差距

**24. 逐项列配置差异表，并标注每项影响 x、y 还是 TTFT。**
- 有效配置要从启动日志核对（non-default args、capture sizes、routes、KV 大小），不能只看脚本。
- 实例："last --extra-p wins"、docker 中后出现的 `-e` 覆盖前面的；serving_transient_gib 在有 KV connector 时是 no-op。

**25. 把差距拆成乘法因子。**
- 例一：y 比 = 1.228 = 芯片数 1.143 × 总吞吐 1.075。
- 例二：对 ATOM 的 1.348 = 芯片数 1.143 × 请求率 1.073 × 每请求 token 1.10（最后一项是 900 s 窗口伪影）。
- 结论：单芯片差距主要来自 P 的 GPU 数量配置。B300 每张 P GPU 承载 1.25-1.48M input tok/s，我们是 0.8-1.17M。

**26. 从公开 x/y 反推对手的 D step。**
- ITL_w = 0.92/x，B = out×ITL/8（超过 cap 时取 cap）。
- 注意 AL 未知：±0.3 的 AL 会让 step 变化 ±9%，要写进结论的不确定性。
- 再用硬件规格（HBM、FP4 算力、xGMI vs NVLink）设定可达目标。

**27. 跨 harness 的数字不能直接比。**
- 单机团队报"MoE +1.0 ms、mHC +1.2 ms"，实际原因是：25% 的 rank 不均衡让 DP-max 行数触发了 bm128 和另一种 seam kernel，而且 rank-0 的耗时包含等待。
- 同 kernel 每次调用对比：16.0 vs 16.2 µs，速度相同。
- 应在同一 harness 下交替跑（old/new/old/new），并且只比较 padding 后行数相同的步。

## 六、回归二分（镜像 / nightly / kernel 版本）

**28. 先做静态的功能映射，再做动态的 A/B。**
- 把 recipe 每一项映射到目标分支：存在 / 缺失 / 启动报错（extra="forbid" 会让未知 key 直接失败）。
- 列出依赖版本差异：torch、ROCm、aiter、FlyDSL、amd-kernels、MoRI。

**29. 用证明代替猜测。**
- 对所有 .py 计算一个 sha，证明源码逐字节一致。
- CPU 只编译不运行，比较 ISA 的 sha 和 VGPR/AGPR/spill，证明 kernel 是否相同。
- 用同样的方法提前发现 FlyDSL 0.5.5 在 bm64 tier 直接编译 abort，没有浪费 GPU 时间。

**30. 回归数字先扣掉负载变化。**
- 新镜像 P 更快，进入 decode 的请求多了 1.5%，按斜率解释了 +0.47% 的 ITL；剩余的 +0.5% 才是可能的回归，和单对 A/B 的噪声同量级。

**31. 用单 kernel 三方微基准收口，再用 bind-mount 做 A/B。**
- 8 rank 用 CUDA graph replay，同时测均匀和 zipf 路由，对比 old / new / new+单文件补丁 三种设置。
- 用 bind-mount 单个文件做 E2E A/B，免去重建镜像。
- 逐项排除其他偏差：节点、冷热、900 vs 3600、上下文长度，每项 ≤0.1-0.3 ms。

## 七、常见误判陷阱

- **窗口伪影**："P 命中率只有 88.9%"其实是 warmup 被算进去了。
- **坏节点**："新镜像 D 回归"其实是坏节点；"无增益"其实是杠杆没生效（见 15）。
- **把空闲容量当损失**：32% 的 lockstep 浪费不是吞吐损失（见 11）。
- **无效证据**：cache_aware 的 screen 一直没走出 warmup，什么也证明不了。
- **挂死不在 router**：表面是 router 挂死，实际是 P 的单 token prefill 采到了 stop token，KV 永远不发送（vLLM #63998，后来由 ATOM#4240 强制 length-capped 规避）。
  - 定位方法：P 侧有 "packed coalesce" 但没有 "RDMA ready ACK"，且计数器显示完成 2 个、传输 1 个。
- **EAGAIN 不是 Mooncake 错误**：它是 pyzmq 的接收超时，(480+60) s，126 个失败的时间点精确吻合。真正原因是 P 积压。
  - 方法：把失败时刻和"D 发出 pull"的时刻做差，看是否等于某个超时常量。
- **"优化"其实有害**：P 上开 `--enable-eplb` 时，负载统计窗口全为 0，argsort 不是恒等排列，expert 会被静默打乱，可能产生错误结果。
- **router 放置竞态**：突发中所有新会话读到同一份过期负载，一个 rank 排队 1098，其他 <150；再撞上 1800 s 请求超时，C2048 只好从 SA 提交中撤下。由 ATOM#4284 的原子负载记账修复。
- **观测失明**：`api_server_count > 1` 时 vLLM 的日志 stat logger 会被关掉，要改用 Prometheus。
- **基线也带着开销**：rocprofiler 的 queue intercept 对基线同样存在；做公平对比时，两边的环境要镜像一致。