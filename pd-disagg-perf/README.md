# PD 分离性能优化经验

来自 DeepSeek-V4.1-Flash 在 MI355X 上做 vLLM PD 分离（ATOMesh router、Mooncake/MoRI KV 传输、InferenceX AgentX 多轮 agentic 负载，约 130K token prompt）性能调优与 SA 提交的经验沉淀。结论带具体数字作证据，方法尽量写成对其他 MoE 模型 / PD 栈也适用的形式。

| Skill | 什么时候用 |
|---|---|
| [pd-bottleneck-analysis](pd-bottleneck-analysis/SKILL.md) | 拿到一组 PD 性能数字，要判断它是否可信、瓶颈在哪、和参考实现（ATOM / B300）差在哪、是不是版本回归 |
| [pd-perf-tuning](pd-perf-tuning/SKILL.md) | 选 P/D 布局与卡数、调 P 侧/D 侧旋钮、对齐 kernel 栈，以及哪些方向已被证明无效 |
| [pd-kv-router-stability](pd-kv-router-stability/SKILL.md) | KV 传输失败或挂起、router 放置不均、warm-up 中止、graph capture 死锁，以及向 InferenceX/SA 提交的坑 |

术语：x = P90 interactivity（tok/s/user），y = 每 GPU 总吞吐（tok/s/GPU，含 P 卡）；P = prefill，D = decode；DEPn = n 卡 DP attention + EP MoE；C<n> = 并发 n。

每个 skill 的 `SKILL.md` 是流程和要点，`references/lessons.md` 是逐条经验（现象 → 根因/证据 → 做法）。
