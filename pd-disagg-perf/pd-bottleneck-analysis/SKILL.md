---
name: pd-bottleneck-analysis
description: Analyze prefill/decode (PD) disaggregated LLM serving performance — validate benchmark numbers (metric definitions, 900s vs 3600s, validity gates, same-node A/B), decompose TTFT and end-to-end latency, locate P-side and D-side bottlenecks from counters/profiles, compare against a reference stack (ATOM, B300 Dynamo), and bisect regressions across images/nightlies/kernels. Use when a PD benchmark result looks off, when deciding what to optimize next, or when explaining a gap.
---

# PD 分离性能瓶颈分析

目标：把"这个点为什么是这个数"拆到可以下手优化的单一原因，并且每一步都有证据。逐条经验和数字见 [lessons.md](references/lessons.md)。

## 1. 先确认数字可信

- **口径**：按评测方代码核对 x/y 定义（例如 y 的 ISL 含前缀命中 token、分母是首末请求时间差；x = 1/P90 ITL）。自己从原始 per-request 导出复算，不用工具自带的汇总值。跨团队数字先用恒等式（如 input×N_P + output×N_D = y×N_GPU）校验口径。
- **时长**：短筛（900 s）只看方向；绝对水平只认正式时长（3600 s）。按"ramp / 突发 / 稳态"切时间窗分别算。
- **计数器窗口**：所有命中率、传输计数都只算 profiling 窗口，warm-up 不算。
- **有效性门**：错误率、KV 传输失败、router 重试、D 是否做了本地 prefill、JIT 是否在窗口内编译。自动化写进每个点的结果文件。
- **A/B**：同一对节点、背靠背；先排除坏节点（D step 拟合截距、平均 ITL 异常偏高）。单对正式 run 噪声约 ±1-2%，低于此的差异不下结论。

## 2. 拆 TTFT 与端到端

- 用 vLLM 各阶段直方图的均值相加做 TTFT 账本：router → P render/前端排队 → P queue → P prefill → P→D handoff + 传输 → D 首步。
- 前端排队的三个信号：router 侧在途数远大于引擎 running+waiting；TTFT 不随 ISL 变化；CPU 微基准算出的单 rank 服务上限与实测 λ 吻合。
- 闭环负载（AgentX）下用 Little 定律：λ = C/(idle gap + TTFT + decode)。某个阶段变快但 λ 不动，说明瓶颈在别处。
- 每修掉一个瓶颈就重做账本，瓶颈会迁移。

## 3. 定位 P 侧

- 分开测"饱和能力"（只看 waiting>0 的秒）和"实际负载"，判断 P 是算力瓶颈还是排队/不均衡。
- DP lockstep：区分空闲容量和真实吞吐损失。
- 用每步 hook 拟合 step 代价模型（固定项 + max/sum token + 上下文），再做回放模拟器，先在 CPU 上筛掉路由/迁移方案。
- 集合通信用"多次调用的最小耗时 = 纯传输"拆出等待时间。
- 每个杠杆写明日志里应出现的 kernel/路由名作为验收：杠杆没效果时先确认它真的跑了。

## 4. 定位 D 侧

- 从计数器反推 step = ITL × AL、batch B，按分钟分箱拟合 step = F + k·B。
- 比较实现时一定在相同 batch 下比，并按 padding 后的 DP-max graph 行数分桶。
- 核对 CUDA graph 覆盖：任何一个 rank 超出 capture 上限，所有 rank 都退化为 eager。
- profile 纪律：确认各 engine 有活再抓；跨 rank 用各 rank 的最小 kernel 时间；和不开 profiler 的 step 对照。
- 换算收益：Δx ≈ Δstep/step，Δy 只有其一部分（decode 占用户周期的比例）。

## 5. 和参考实现找差距、做回归二分

- 列配置差异表，从启动日志核对实际生效的参数，并标注每项影响 x、y 还是 TTFT。
- 差距拆成乘法因子（芯片数 × 请求率 × 每请求 token…）；从公开 x/y 反推对手的 D step，写明 AL 等未知量带来的不确定性。
- 回归：先静态（源码 sha、依赖版本、CPU 只编译导出 ISA 比 VGPR/spill），再动态（单 kernel 微基准 → bind-mount 单文件做 E2E A/B）；回归数字先扣掉负载变化。

## 完成条件

结论里写明：数字的口径和有效性、瓶颈所在阶段及占比、支持它的计数器/profile 证据、排除了哪些其他解释、预期收益如何换算到 x/y。常见误判见 lessons.md 第七节。
