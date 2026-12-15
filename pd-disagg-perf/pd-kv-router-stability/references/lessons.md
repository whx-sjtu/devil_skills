# DSv4.1-Flash vLLM PD（MI355X）经验教训：KV 传输、路由与调度、稳定性、基准与 CI 提交

## 一、KV 传输

**1. stop-token 结束的 prefill 不发 KV，D 端一直挂起**
- **现象**：smoke 中一条不带 `ignore_eos` 的 needle 请求（thinking off）挂到客户端 900 s 超时。GSM8K 这类评测也会触发。D 端最终报 `Timeout waiting for P side ready`，时间正好是 480 s 或 3600 s（取决于 `VLLM_MOONCAKE_ABORT_REQUEST_TIMEOUT`）。
- **根因**：Mooncake 的 `request_finished` 只在 `FINISHED_LENGTH_CAPPED` 时登记发送。P 的唯一 token 恰好是 EOS 或 stop token 时，结束状态是 `FINISHED_STOPPED`，请求被放进 `_reqs_not_processed`。随后 D 发来 pull，P 为它建的占位 `SendBlockMeta.ready` 永远不会被置位。DSv4.1 bounded replay 下这种情况约占 14%；DSpark 一个 prefill step 可能出不止一个 token，同样会触发。
- **定位**：
  - P 有 `packed coalesce` 日志行，但 D 没有对应的 `Received RDMA ready ACK`（正常情况下 ACK 在 coalesce 后 130-210 ms 出现）。
  - P 统计显示 `Finished: 2 reqs`，`successful transfers: 1`，且 0 failed。
  - P 开 DEBUG 后，`request_finished` 会打印 `request_status`。
- **修复**：
  - 路由侧（ATOM#4240，已合入）：P 腿强制 `max_tokens=1`、`min_tokens=1`、`ignore_eos=true`，并删掉 `stop` 和 `stop_token_ids`。
  - 引擎侧：vllm#63998，`FINISHED_STOPPED` 也发 KV。
  - vllm-router 0.1.16 只设 `max_tokens=1`，至今仍有这个问题；ATOMesh 上同一请求能通过。
  - smoke 必须包含不带 `ignore_eos` 的请求，否则测不出这个问题。

**2. 批量 abort 正在被 D 拉取的 P 请求，sender 任务永久停住**
- **现象**：gRPC 出现 GOAWAY 后，路由器 abort 了 377 个 P 请求。之后所有重试都不完成：P 的 `KV Transfer metrics` 日志停止输出，D 上 8 个引擎都显示 `KV fetch: 74 in progress`，P 的 KV 占用从 36% 涨到 42%。
- **根因**：`record_send_reqs` 对被 abort 的 transfer 执行了 pop，但没有 set `ready`。每个 rank 只有 `num_workers×2=20` 个 sender 任务，全部被这类请求占住后，后续所有 pull 都排在队列里不动。
- **修复**：
  - 路由侧（ATOM#4285）：D 失败或客户端断开时默认 **release P 而不是 abort P**（但 D 连接失败、D 明确拒绝请求如 gRPC `InvalidArgument` 时必须 abort P，否则 P 的 KV 要等到超时才释放）；P 的回复立即读取；每个 worker 开 4 条连接，换用 smg-grpc-client 1.17 的 channel profile。
  - vLLM 侧：abort-wakeup 补丁（被唤醒的 pull 通过 `err_reqs` 回给 D），已在 CPU 上复现并验证。
  - HTTP 流式路径同样有隐患：P 在 D 返回响应头后就被 detach，客户端断开时 P 不会被 abort（#4285 review 中提出）。

**3. Mooncake ZMQ socket 上限（vllm#72215，已合入）**
- **现象**：C2048 warm-up 突发期间约 1.4K 次 pull 失败（EMFILE），P 端 KV 被钉住直到 run 结束。D 的 `num_failed_recvs` 为 1217-1561，有修复的镜像为 0。
- **根因**：每个 D pull 占 3 个 ZMQ socket，libzmq 默认每个 context 1023 个，所以每个 worker 最多约 341 个并发 pull。
- **修复**：按 open-files 限制提高 socket 上限。C2048 的 x 从 95.4 回到 103.3，y 为 519.2K 对 517.4K。

**4. D 日志里的 "transfer failed: Resource temporarily unavailable" 不是 Mooncake TE 的错误**
- **根因**：这是 pyzmq 的 `zmq.Again`。D pull socket 的 `RCVTIMEO = ABORT_REQUEST_TIMEOUT + 60`，默认是 540 s。突发时 P 排队超过这个时间，D 就放弃了。
- **定位**：126 次失败全部发生在路由器 `finished processing` 之后 540.00-540.14 s；同一时段 P 每个 rank 的 Waiting 约 126；P 端 0 次失败、0 次 expiry。
- **修复**：P、D 两侧都设 `VLLM_MOONCAKE_ABORT_REQUEST_TIMEOUT=3600`。
- **额外风险**：D 已经释放的 block 之后可能被 P 的 RDMA WRITE 写入，存在静默 KV 损坏的可能。

**5. 坏网卡加 Mooncake 索引错位**
- **现象**：对某个 D rank 的 handshake 必定先被拒两次，第三次才成功。拒绝信息是 `Local RDMA endpoint unavailable`，以及 `transfer_worker_count_=0`。
- **根因**：
  - 节点上一块网卡在主机层面就无法注册 MR（`ibv_rc_pingpong -d <nic>` 输出 `Couldn't register MR`），但链路仍显示 UP。
  - Mooncake 禁用这块网卡后，`devices[]` 仍发布 8 项，`priority_matrix` 却删掉了它。对端按 7 张网卡重新编号，于是后续索引整体错一位。
  - 上游 #5185 只是跳过 rkey 为 0 的设备，掩盖了问题，没有修正映射。
- **定位**：日志中 `Disable device`、`Failed to create completion queue: No such device`；对照 GPU 与网卡的 PCIe 亲和关系；拒绝次数与重试算法的推算完全一致。
- **修复**：P、D 两侧都设 `MC_TE_FILTERS=<健康网卡列表>`，确认日志出现 `Skipping device` 和 `Found 7 HCAs`。性能测试排除有问题的节点。

**6. Mooncake pending-slice 反复写元数据导致发送超时（Mooncake#5840/#5879）**
- **根因**：posting 线程每一轮都给全部 Q 个排队 slice 写 endpoint/token，实际只能提交其中 K 个。现场读到 234,683 个 pending slice。
- **修复**：把赋值移到实际构造 WR 的循环里，开销从随 Q 增长变为随 K 增长。验证方式是同节点正反对照：未修复时复现超时，打补丁后 900 s 通过，撤回补丁又超时。上游报告带宽提升 20-26%。

**7. 共享 Mooncake Store 的坑**
- **ionic 网卡的限制是 MR 页表项（约 2^20 个/NIC），不是字节数**：
  - 512 MiB 的 malloc local buffer 按 4 KiB 页计，占 131,072 项，而且每个 rank 都在全部 8 张网卡上注册。所以 4×DEP2 无论 Store 多大都必然 `ibv_reg_mr` EINVAL。
  - 修复：local buffer 改为 16 MiB；launcher 按每 NIC 950k 项设上限。
- **QP 数不一致**：Store 的 owner 照抄 ATOM 配方设了 `MC_NUM_QP_PER_EP=1`，P 用的是默认值 2。结果出现 93.6k 次 handshake 被拒，y 从 310.6K 掉到 50.5K。
  - smoke 当时仍然通过，因为 `kv_load_failure_policy=recompute` 吞掉了错误。smoke 必须 grep `Handshake rejected|_failed_keys`。
- **主机内存预检不能看 MemAvailable**：它把 page cache 算进去了。应该看 `/proc/buddyinfo` 中 order≥9 的空闲块。THP 缺页回收时，每 GiB 的挂载时间从 75 ms 涨到 8 s。

**8. canonical FP8 KV**
- **现象**：`fp8_e4m3` KV 配合任何 connector 都会被拒绝启动；D 还会丢掉 akr sparse_mla 路径。
- **根因**：connector 必须声明 `only_restores_canonical_kv`；MultiConnector 要求每个子 connector 都声明。
- **修复**：vllm#71196（Mooncake）、#71862 和 #68511（SimpleCPUOffload）。GSM8K 96.82%，不开时为 96.44%。

**9. MoRI**
- 必须设 `MORI_RDMA_TC=104`，`NCCL_IB_TC` 不能代替。缺了它会在 warm-up 首发出现 CQE retry-exceeded。
- 跨节点 pool 每个节点一项，并且使用相同的 base 端口。
- MoRI-IO 目前不支持 DSv4.1 的压缩注意力 KV group。

## 二、路由与调度

**1. 会话亲和优先于负载均衡（round_robin 对照的目的）**
- **数据**：

  | P 侧策略 | P 命中 | y | TTFT |
  |---|---|---|---|
  | dp_sticky | 96.5% | 基准 | 基准 |
  | cache_aware / agentic（会迁移会话） | 约 70% | 降 3-4 倍 | 数百秒 |
  | round_robin（C1280） | 32% | 28.4K（-92%） | 205 s |

  round_robin 下每个请求实际计算的 prompt token 是 dp_sticky 的 19 倍，尽管它的请求数 max/mean 只有 1.001。
- **为什么做这个对照**：
  - 证明在 AgentX 上前缀局部性起决定作用；
  - 量化上界：dp_sticky 实测 96.5%，aiperf 理论上界 97.1%，缓存侧能补回的不到 1 个点；
  - 剩下可做的只有 rank 间排队不均。
- **监控**：用 `mesh_route_branch_total` 看 relocate 计数。

**2. dp_sticky 的两项改进**
- 子会话继承父会话的 rank（#4088）：y +1.5%。
- 新会话按负载放置（#4089）：y +7.3%，TTFT p90 降 42%；各 rank P 排队从 0.95-23.2 s 收敛到 3.5-4.4 s。放置键是"在途 prompt token + 512×在途 P 腿数"，然后比会话数，最后比下标。
- 局限：只有新会话能被调度，只占请求的 4-12%。P 排队占 TTFT 的 55-82%；13-26% 的采样点上，一边有 rank 排队，另一边有 rank 空着。要进一步改善需要共享 KV 层，让会话可以迁移。

**3. 突发放置竞态（ATOM#4284）**
- **现象**：
  - gRPC run 中，warm-up 时约 1340 个新会话，P0/P2 分到 502/462 个，其余 rank 32-51 个；P0/P2 命中 0.33（其余 0.91），平均排队 237/159 s，y 224.6K。
  - SA CI 的 C2048：一个 rank 排队 1098，其余低于 150，warm-up 中止，C2048 从提交中去掉。
- **根因**：`plan_pair` 先选 P，再选 D，负载要等调用方拿到结果后才计入。D 侧 dp_sticky 在 `assign_lock` 上 await，整批突发请求读到的是同一份过期负载。单测可复现：8/0/0/0，修复后 2/2/2/2。
- **定位**：
  - 按 rank 统计每 10 s 的 P 到达数；
  - 看 warm-up 期各 rank waiting 峰值的 max/mean；
  - 看各 rank 命中率是否两极分化；
  - 决策日志默认关闭（`--route-log-sample-rate` 默认 0），启动 banner 显示 `Policy: cache_aware` 是误导，实际用的是 dp_sticky。
- **修复**：#4284 加 guard 后，y 回到 362.0K；C2048 峰值 waiting 为 348-441。
- **教训**：修复已合入不等于发布的 wheel 里有。SA 一直 pin 在 12-08 的 wheel 上，Cargo.lock 也不入库。需要推动 nightly wheel 和 lock 入库。

**4. 路由器请求超时要和 warm-up 窗口对齐**
- `request-timeout-secs` 为 1800，而 AgentX warm-up 宽限是 3600 s。排在过载 rank 后面的请求先撞上路由器超时，导致 warm-up 中止。
- 建议把路由器超时提到 3600 s 兜底。

**5. Decode 放置**
- per-rank D 用 LeastSessions，与 token 无关，x 比 internal LB 低约 8%。HTTP 路径保持 internal LB 即可。
- vllm-router 用 consistent_hash 放置 D 时，各 rank 解码 token 数的 max/min 为 1.27。

**6. 与 vllm-router 的 A/B 及接入要点**
- C1280、3600 s、同一组节点：ATOMesh y +3.6%，TTFT p90 3.19 s 对 5.45 s。路由器自身开销 2-3 ms。
- vLLM 只从 `X-data-parallel-rank` 头读取 DP rank，body 里的字段被忽略。internal-LB 的 P 若 DP>1 且不 pin rank，会配上 rank 0 的 engine id。
- 稳妥做法：P 每个 rank 一个 external-LB server，各有自己的 bootstrap 端口（srt-slurm#678）。

**7. 会话头**
- dp_sticky 依赖 `X-Session-ID` 和 `X-Dynamo-Parent-Session-ID`。aiperf 需要同时设置 `AIPERF_HTTP_X_SESSION_ID_FROM_CORRELATION_ID=true` 和 `AIPERF_HTTP_X_DYNAMO_SESSION_ID_FROM_CORRELATION_ID=true`，否则每个请求都被当成新会话。

**8. listen backlog 128 导致连接重置**
- **现象**：单节点 DEP8 c1024 两次在 warm-up 失败，引擎和路由器日志都没有任何错误。
- **根因**：vllm-router 0.1.14 的 listen backlog 固定为 128。
- **规避**：`LD_PRELOAD` backlog shim，设 `LISTEN_BACKLOG_MIN=4096`；或用 vllm-project/router#712 的 `--listen-backlog`；或去掉该点。

**9. gRPC 路径**
- **D 单前端瓶颈**：`vllm serve --grpc` 只有一个前端进程，`--api-server-count` 被静默忽略，D 准入延迟 p50 为 7-11 s。
  - 定位：按 request id 匹配 P、D 两侧的 `Generate request` 日志，计算时间差。
  - 修复：D 改为每 GPU 一个 rank server，延迟降到 p50 0 s。
- **GOAWAY**：smg-grpc-client 1.0.0 的小帧预算，加上 P 回复存着不读，触发 `ENHANCE_YOUR_CALM`。
- **结果**：16 卡与 HTTP 持平（362.0K 对 351.8K），14 卡落后 7%。gRPC 仍是研究线。

## 三、稳定性与挂起排查

**1. D DEP4 挂起**
- **现象**：DP0 停在 `CUDAGraph.replay`，DP1-3 停在 `cpu_all_reduce_`；一次 `execute_dummy_batch` RPC 1200 s 没有返回。
- **根因**：触发条件是长时间的全 dummy 段：没有可调度 token，但波次因为 `WAITING_FOR_REMOTE_KVS` 的请求而保持打开。故障在 GPU 侧，主机侧等待只是结果；不是 DP 两侧对是否有任务的判断不一致。上面第一部分第 1 条的 stop-token 请求就是一次实际诱因。
- **定位**：
  - 挂起探测：grep `No available shared memory broadcast block`，挂起实际开始于首条该日志前 60 s。
  - KV 超时都发生在挂起之后 136-147 s，不要把超时当成原因。
  - 现场用 `py-spy dump --native` 看栈，用 rocgdb 的 `info dispatches` 找到卡住的 kernel。
- **规避**：D 用 MoRI all2all；`VLLM_RANDOMIZE_DP_DUMMY_INPUTS=0`；dummy-step sync 作为可选项（vllm#71878 draft），最终提交不需要它。

**2. EP2 graph capture 概率性死锁**
- **现象**：多个 DEP2 组同时启动，PIECEWISE capture 卡在 46/53，即 16-token bucket，也是 MegaMoE small-input kernel 的首次启动。4 个组中只有 1 个通过，与时序有关。
- **规避**：小于 513 token 的 step 走 staged 路径。
- **验证**：vllm#67584 加 FlyDSL 0.5.5 后，3 轮共 6 次实例启动全部干净。
- **定位**：逐组看 capture 进度计数。

**3. worker 静默死亡**
- **现象**：只有 `Worker proc died unexpectedly`，没有 traceback 和 HIP 错误。
- **可能原因**：主机 OOM killer，或团队占用到期后的清理进程。容器没有内存上限时，`OOMKilled=false` 不能排除 OOM。
- **教训**：
  - 3600 s 的点约需 1 h 45 min，开跑前确认占用剩余时间大于 90-100 min。
  - SA 每个 rank 的内存上限是 375.9 GiB，每 rank 300 GB 的 host KV 因此 OOM；改为 150 GB/rank，前缀命中没有损失。

**4. 共享文件系统（NFS）的坑**
- 资源排队/调度脚本读 NFS 上的状态文件时可能遇到 ESTALE 并崩溃、丢掉排队位置：对状态读取做有限重试。
- 在 NFS 上替换正在运行的脚本，会让它 ESTALE 退出：先拷到节点本地再运行。
- 配额满会导致终态文件缺失，还丢过 7% 的客户端记录：缓存和输出放节点本地。

**5. 其他**
- 监听端口和 handshake 端口都放在 32768 以下，避开 ephemeral 端口区间。
- 冷启动从 NFS 加载约 476 GB 权重需要约 50 min，先预热 page cache。

## 四、基准与 CI 提交

1. **SA CI 不接受引擎补丁**：带 setup-script 补丁的 run 被标记为 `patchwork` 并被 bot 取消。所有 vLLM 改动都必须合入 main nightly，按 digest pin 镜像。#71195、#71196、#71862、#72215、#72383 都是先合入再提交的。
2. **SA CI 运行成本高，每次都要负责人明确批准**：不擅自 dispatch 或打 sweep 标签。`/use <run_id>` 只能在最终 sweep 全绿且 evals 全部通过之后才发；发了之后，主标签不再自动触发新 sweep。
3. **warm-up 中止**：
   - C2048 预热重建约 130K token 的前缀需要约 1320 s，接近默认 1800 s，所以 `AGENTIC_WARMUP_GRACE_PERIOD` 设为 3600。
   - 路由器超时也要同步调整。
   - 任何一个 root warm-up 请求失败就会触发 ProfileAborted，整个点作废。
4. **提交形态**：
   - fork PR（#5383）无法合并，改用上游分支 PR #5603。
   - 按 SA review 要求，单节点和 PD 两组 key 在同一个 PR 里一起提交，两张图同步更新。
   - changelog 冲突留给维护者处理；perf-changelog 只能追加。
5. **判定口径**：
   - 性能只看 3600 s 的 profiling 窗口。900 s 预测不了 3600 s（C1280：378K 对 469.5K）。
   - 整轮计数器包含 warm-up，P 命中显示约 89%，窗口内实际是 95-96%。
6. **有效性门槛**：
   - 必须满足：0 请求错误、0 次 Mooncake 失败、0 次路由器重试、D 没有本地 prefill、所有评测通过。
   - 我们自己的 `warm_caches` 门禁会因 P 在测量窗口内 JIT 编译 Triton indexer 而失败；这种点算有效但非冷启动干净。可以预先 seed cache 或在启动时 warm-up。
   - 复现记录：SA sweep 的 C512-C1280 与本地曲线相差在 ±1.5% 以内，两次 sweep 之间相差在 1% 以内。
7. **路由器交付**：
   - 用 `py3-none` 的 wheel，不链接 libpython，避免 py3.12 与 py3.14 不兼容。
   - pin 版本前先确认该 wheel 包含所需的修复（#4284 的教训）。