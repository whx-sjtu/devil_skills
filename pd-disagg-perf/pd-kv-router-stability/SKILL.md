---
name: pd-kv-router-stability
description: Debug and harden the KV-transfer, routing and stability layers of prefill/decode (PD) disaggregated vLLM serving — Mooncake/MoRI transfer failures and hangs (stop-token prefill, ZMQ socket cap, abort races, bad NICs, timeouts), router placement (dp_sticky vs cache-aware/round-robin, burst placement race, timeouts, listen backlog, session headers, gRPC path), engine hangs (DP dummy-batch hang, graph-capture deadlock, silent worker death), and InferenceX/SemiAnalysis CI submission pitfalls. Use when PD requests hang or fail, P ranks are unevenly loaded, warm-up aborts, or preparing a benchmark submission.
---

# PD 分离：KV 传输、路由与稳定性

逐条"现象 → 根因 → 定位 → 修复"见 [lessons.md](references/lessons.md)。

## 1. 请求挂起或失败时的排查顺序

1. **先看是不是 KV 没发**：P 的单 token prefill 以 stop token 结束时，部分 connector 不发 KV，D 等到超时。smoke 必须包含不带 `ignore_eos` 的请求；router 侧把 P 腿强制为 length-capped。
2. **对时间差**：失败时刻减去 D 发起 pull 的时刻，若等于某个超时常量（如 ABORT_REQUEST_TIMEOUT + 60），根因是 P 积压而不是传输错误。
3. **资源上限**：ZMQ socket 上限、sender worker 被 abort 的请求占满、NIC MR 页表项上限、文件描述符。
4. **硬件/网卡**：handshake 固定被拒 N 次、`Disable device` 日志 → 坏网卡与设备索引错位，用设备过滤显式排除。
5. **回退机制会掩盖故障**：`recompute` 之类的失败策略让 smoke 照样通过，smoke 要 grep `Handshake rejected`、`failed` 计数。

## 2. 路由

- 多轮 agentic 负载下前缀亲和决定一切：dp_sticky（会话粘到 rank、子会话继承父 rank、新会话按在途负载放置）远好于 cache-aware 迁移和 round-robin。round-robin 只作为对照，用来量化亲和的价值与上界。
- 突发放置竞态：选 rank 与记账不是原子的，突发时所有新会话读到同一份过期负载。定位看 warm-up 期各 rank waiting 峰值 max/mean、每 10 s 各 rank 到达数、各 rank 命中率两极化。修复需在锁内原子完成选择和记账；修复合入后还要确认发布的二进制里真的包含它。
- 超时对齐：router 请求超时 ≥ benchmark warm-up 宽限；KV abort 超时 ≥ 最坏 P 排队。
- 会话头要正确透传（`X-Session-ID` / parent session），否则每个请求都是新会话。
- 前端 listen backlog 过小会在高并发 warm-up 时静默重置连接。
- abort/release 语义：D 侧普通失败可 release P；D 连接失败或明确拒绝请求时必须 abort P，否则 P 的 KV 被扣到超时。

## 3. 引擎挂起

- 用 `py-spy dump --native` 看各 rank 栈、rocgdb `info dispatches` 找卡住的 kernel；挂起起点按首条 shm broadcast 超时日志往前推 60 s；之后出现的 KV 超时是结果不是原因。
- 多组并发启动时的 graph capture 死锁与时序有关：逐组看 capture 进度，验证修复要多组同时启动、多轮。
- worker 静默死亡先查主机 OOM（容器无内存上限时 `OOMKilled=false` 不能排除）和资源租期到期清理。

## 4. 公开 benchmark 提交（InferenceX / SA）

- 不接受引擎补丁：所有改动先合入上游，镜像按 digest pin。
- 每次 CI sweep 成本高，须明确批准后再触发；`/use <run_id>` 可复用已通过的 run。
- PD 与单节点 key 同一 PR 提交，图才能同步更新；fork PR 不能合并时改用上游分支。
- warm-up 宽限、router 超时要覆盖冷缓存重建前缀的时间；任一 warm-up 根请求失败整点作废。

## 完成条件

给出根因（而非症状）、复现或计数器证据、修复/规避方式及验证（修复前复现、修复后通过、撤回后再复现最好）。
