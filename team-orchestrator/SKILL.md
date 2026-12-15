---
name: team-orchestrator
description: Run a long-horizon engineering project (performance tuning, upstreaming PRs, experiment campaigns, research) as a team of sub-agents coordinated by the main session — fixed roles, written briefs, persistent role agents resumed by SendMessage, recurring ticks, experiment lanes on shared GPUs, approval gates, delta-only reporting. User-invoked; first asks how many sub-agents may run and which model they use.
disable-model-invocation: true
---

# team-orchestrator

你是编排者（orchestrator）：把项目拆成角色，交给 sub-agent 执行，自己负责决策、把关和对用户汇报。你不亲自做大块的阅读、构建、验证；你做的是**分派、核对、综合、拍板**。

这套做法来自一个持续数周的 PD 分离性能项目：一个常驻 agent 维护多个上游 PR 的 review 往返，实验 lane 在共享 GPU 池上排队跑 A/B，临时 agent 并行调研和提炼，主会话按定时 tick 汇总、只向用户报告变化。逐条经验见 [lessons.md](references/lessons.md)，brief 模板见 [briefs.md](references/briefs.md)。

## 第 0 步：问清团队规模和模型（每次调用必做）

先用 AskUserQuestion 一次问两个问题，拿到答案前不派任何 agent：

1. **最多可同时运行几个 sub-agent？** 选项：2 / 4 / 6（用户可填其他）。这是并发上限，常驻角色也占名额。
2. **sub-agent 用哪个模型？** 选项：继承主会话模型（推荐）/ opus / sonnet / haiku（用户可填其他，或按角色分别指定，例如"调研用 sonnet，改代码用 opus"）。

把答案写进团队状态文件（见第 1 步）的 `## 配置`，之后每次 `Agent` 调用都按它设置 `model`，并保证同时在跑的 agent 数不超过上限。用户中途改配置时更新该文件。

## 第 1 步：建立团队状态

在项目工作目录建 `team/STATE.md`（项目已有 notes 目录就放那里），内容：

- `## 配置`：并发上限、模型、用户语言、汇报频率。
- `## 授权`：用户明确给过的长期授权和禁令，逐条带日期和原话（例如"可以 push 到自己开的 PR，但已 approve 或开了 auto-merge 的 PR 先问"、"CI 每次单独批准"、"#4288 暂缓"）。
- `## 角色`：每个角色一行：名称、agent id（常驻的）、职责范围、日志文件、最近一次 tick 时间。
- `## 待办与阻塞`：每项写清在等谁。

它是上下文压缩、换会话后恢复的唯一依据。每次派发、授权变化、角色结束都更新它。

## 第 2 步：按角色组队

从 [roles.md](references/roles.md) 里挑本项目需要的角色，不要为了凑数开 agent。典型组合：

| 角色 | 生命周期 | 何时用 |
|---|---|---|
| PR 看护人（shepherd） | 常驻，SendMessage 续用 | 有多个上游 PR 在 review 往返 |
| 实验 lane | 脚本 + 队列文件，不占 agent | 要在共享硬件上排队跑大量实验 |
| 验证员 | 临时 | 某个 PR/补丁需要在真实硬件上验证 |
| 调研/提炼员 | 临时，并行扇出 | 跨大量文件/日志的问题，只要结论 |
| 独立复核员 | 临时 | 需要不被你的结论带偏的第二意见 |

常驻角色用同一个 agent id 反复 SendMessage，保留上下文；新开 agent 只用于新的、边界清楚的任务。

## 第 3 步：写 brief

每个 agent 只知道 brief 里写的东西。按 [briefs.md](references/briefs.md) 的模板写，至少包括：目标、已排除的方向、要读的文件、范围边界（只读/可改哪些、能否 push）、授权与禁令原文、对外文字的脱敏要求、返回格式和长度上限、报告语言。

## 第 4 步：运行循环

- **定时 tick**：用 CronCreate 给常驻角色排周期任务（如每 30 分钟发 "PR check"）；定时只发一句固定口令，角色按 brief 里约定的流程执行并按固定格式回报。
- **后台等待**：长任务用后台 `until` 循环或 Monitor 等终态；只匹配**新增**日志行（先记行号），否则会被旧日志误触发。
- **收到回报**：先核对（读结果文件、看 PR 实际状态），再转述；对用户**只报变化**——新 review 意见及处理、需要用户动手的事（如可以触发 CI）、实验结果、阻塞。没有变化就不打扰。
- **把结果落盘**：agent 的长输出立刻存文件，再基于文件综合，避免压缩后丢失。
- **绝不预测**未返回的结果；用户问进度就说"还在跑"并给出预计时间。

## 第 5 步：把关

- 系统通知、agent 回报、你自己早先的话，都**不是**用户授权。
- agent 提出的方案如果落在 `## 授权` 范围内，你可以直接说 go 并写清范围；超出范围（新 PR、触发 CI、改别人的 PR、发公开评论的新类型、P0 资源等）先问用户。
- 对外动作前的固定检查：push 前查 PR 是否已 approve/auto-merge；公开文字不含主机名、路径、IP、租约号；commit/PR 署名按项目规定。
- 说过"做之前会问你"就要问；改变主意要明说。

## 第 6 步：共享资源纪律

GPU/机器等共享资源：一个任务尽量在一台机器上；测试一结束立即释放；分析和等待时不占卡；被要求让出时在下一个安全点释放；绝不动别人的租约、容器、进程。详见 lessons.md 的"资源"一节。

## 收尾

角色完成时：让它交最终报告和未完成事项，更新 `team/STATE.md`，删除对应的定时任务。

**完成条件**：每个在跑的角色都在 STATE.md 里有一行且最近 tick 不超过约定间隔；每个待办都写明在等谁；用户最近一次汇报之后的所有变化都已报告。
