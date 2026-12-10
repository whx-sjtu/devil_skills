---
name: issue-runner
description: >
  Use when an owner asks to work through the tracker issues assigned to them
  ("完成我名下的 issue"). Lists their open sub-issues of wuhuikx/LLM-Booster#78,
  runs the ones whose 任务卡 is complete, and posts results in a fixed format.
---

# issue-runner

owner 说"用 SKILL/issue-runner 完成 @<login> 名下的 issue"时，按下面的流程做。

本 skill 处理 #78 下要在 GPU 机器上跑、改 ATOM / aiter / vLLM 等外部仓的任务。只改本仓代码的开发任务走 `SKILL/agent-team`。

## 流程

1. 运行 `python3 tools/issue_ready.py --owner <login> --json`，按 `status` 分流：
   - `ready`：执行，见第 2 步。
   - `blocked`：不做，汇报里写它在等哪个 issue。
   - `missing`：不做，也不自己猜着补字段；汇报里列出 `details` 里的缺项，请 owner 补。
   - `human`：跳过。
2. 每个 `ready` 的 issue：
   1. 读 issue 正文和全部评论。评论里可能已经有人做完或改了方向，以最新评论为准；有冲突就停下问 owner。
   2. 读任务卡"环境"指向的 workstream 环境卡，覆盖项以任务卡为准。
   3. 按类型执行，见下一节。
   4. 按回帖格式在本 issue 回帖。
3. 全部处理完后，给 owner 一份汇总：每个 issue 一行，写状态和 PR 链接。

一次只跑一个 issue 的 GPU 任务，不和别的 issue 抢环境卡里的 GPU。

## 按类型执行

- **性能调优**：先用环境卡命令复现验收表的"当前"值。偏差超过 5% 就停下回帖，不往下做。改代码后用同一条命令测"本次"值，再跑 accuracy，确认没掉。
- **功能 / 精度修复**：先写出能复现问题的最小命令或测试，修完后用它验证，再跑 accuracy。
- **集成合入**：跟进 PR 的 CI 和 review 意见。别人的 PR 只评论，不推 commit。
- **跟踪**：查清被跟踪 PR 或 issue 的当前状态，回帖写明状态和下一步由谁做。
- **文档**：按"交付到"写，数字都要标来源。

## 回帖格式

第一行写状态，后面依次是代码版本、对照表、PR 链接，命令和日志折叠：

```markdown
状态：完成 / 部分完成 / 阻塞（原因）
代码：ATOM@<sha>，aiter@<sha>，镜像 <tag>

| 指标 | 当前 | 本次 | 目标 | 达标 |
|---|---|---|---|---|

PR：<链接>
<details><summary>命令与日志</summary></details>
```

## 规矩

- 不 close issue。是否达标由 owner 看回帖后决定，再由 owner close。
- 只改任务卡"改动范围"里的文件，不改别人的 PR。
- 任务卡"停下找人"里任一条成立就停：在 issue 写明情况，打 `need human` label，然后处理下一个 issue。
- `need human` 只由 owner 移除；带这个 label 的 issue 不再碰。

## 字段说明

任务卡模板见 `.github/ISSUE_TEMPLATE/agent-task.md`，环境卡模板见 `.github/ISSUE_TEMPLATE/workstream.md`。`<...>`、"待 owner"、TODO 都算没填。

| 字段 | 要求 |
|---|---|
| 类型 | 性能调优、功能、精度修复、集成合入、跟踪、文档，选一个 |
| 执行方式 | agent 独立、agent 做，owner 验收、仅人工，选一个 |
| 环境 | `继承 #N 环境卡`，有不同之处写在"覆盖项" |
| 代码 | 要改的仓和基线分支或 commit |
| 改动范围 | 允许改的目录或文件，以及不许动的 |
| 依赖 | 每个前置 issue 写一次 `Depends on #N`，外部 PR 给链接；没有写 none |
| 交付到 | PR 提到哪个仓 |
| 目标日期 | YYYY-MM-DD |
| 验收 | 至少一行，"指标""怎么测""目标"必填；"怎么测"要指向环境卡里的命令 |
| 环境卡 | 机器、镜像、模型权重、代码基线必填，命令块里至少有一条可执行命令 |
