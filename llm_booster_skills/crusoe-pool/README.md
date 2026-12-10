# crusoe-pool（cgp）使用说明

这是团队在 Crusoe 集群（`crsuse2-m2m-v3-NNN`，MI355X，每台 8 张 GPU）上共享 GPU 的工具。
它让大家知道哪台机器在用、哪台空闲，也让每个人在用卡时有记录，用完能还回去。

> 完整的规则和命令说明在 `SKILL.md`，这份 README 是给第一次接触的人看的入门说明。

---

## 它解决什么问题

- **谁在用哪台机器、哪几张卡**：一张共享的账本，每次占用和释放都有记录。
- **哪台机器可以上去开发**：持有人运行 `cgp publish` 上报自己作业的 GPU 利用率；任何人运行 `cgp idle` 就能看到连续 30 分钟没有 GPU 任务的机器。
- **机器不会丢**：hold 作业由保活服务（`cgp keep`）续订，快到期时自动排下一个作业。

它**不会**替你释放机器，也**不会**取消别人的作业。

---

## 先搞清楚几个概念

| 概念 | 意思 |
|---|---|
| **hold（持有）** | 团队占住节点的 Slurm 作业，持有人是作业的所有者。节点归持有人，不会因为空闲而被收走。 |
| **lease（租约）** | 你在账本上占用 GPU 的记录，有租约的 GPU 才能跑测试。用完要 `cgp release`。 |
| **probe（探测）** | GPU 利用率和显存的采样数据，写在 `probe/` 目录里，3 分钟以上没更新就算过期。 |
| **open for dev（可开发）** | 连续 30 分钟，每张卡利用率为 0 且显存不超过 2GB，而且没有租约。 |
| **unknown（未知）** | 没有新鲜采样的节点。未知不等于空闲，不会被当成可以用。 |

---

## 登录方式（crusoe-v3）

所有登录和池子命令都通过同一个 ssh 别名 `crusoe-v3`。它写在你自己的 `~/.ssh/config` 里:

```
Host crusoe-v3
    HostName 10.245.147.96
    User <你的 Crusoe 用户名>
    IdentityFile ~/.ssh/<你自己的私钥>
    ServerAliveInterval 30
    ServerAliveCountMax 3
    TCPKeepAlive yes
```

- 团队的密钥都放在本 skill 的 `ssh_key/` 目录里（`id_<名字>`）。你可以用其中任意一个：把 `IdentityFile` 指向对应密钥、`User` 填那个人的 Crusoe 用户名，就能以他的身份登录。
- 检查是否免密可用:`ssh -o BatchMode=yes crusoe-v3 hostname`,应该输出 `crsuse2-slog-005`。
- `crsuse2-slog-005` 是登录节点。计算节点不能用 ssh 直接登录,只能通过 Slurm 进入你自己的作业。
- 在自己电脑上运行池子命令:`ssh crusoe-v3 /shared_nfs/crusoe-pool/bin/cgp <命令>`。

## 看板（查看共享池现状）

在自己电脑上运行:

```
ssh crusoe-v3 python3 /shared_nfs/crusoe-pool/bin/grid.py
```

每台团队节点一行,每张卡一个字母:字母是租约持有人(Y yuhzhu、G ygan、Z zhiyan……),`.` 空闲,`#` 有人在用但没有租约,`?` 无遥测(不知道是否在用)。
末尾列出空闲卡、在用节点、未知节点和排队情况。

## 第一次使用（每台电脑做一次）

1. 确认你自己的 ssh 能免密登录集群，例如 `ssh crusoe-v3 hostname` 能直接返回。
2. 双击 `install.cmd`（Windows），或在 Linux/macOS 上运行 `bash install.sh`。
3. 脚本会在集群上执行安装，并启动两个服务：
   - `cgp-keep`：保活，续订 hold。
   - `cgp-publish`：每 60 秒采样一次你自己作业的 GPU。
4. 看到两个服务都是 `active running` 就完成了。

只想检查状态：`install.cmd check` 或 `bash install.sh check`。

> 脚本可以使用本 skill `ssh_key/` 目录里的任意一个密钥登录。

---

## 日常怎么用

在本机通过 ssh 调用集群上的 `cgp`：

```bash
ssh crusoe-v3 /shared_nfs/crusoe-pool/bin/cgp status        # 看全部节点：谁持有、GPU 用了多少、是否空闲
ssh crusoe-v3 /shared_nfs/crusoe-pool/bin/cgp idle          # 哪些机器连续 30 分钟没有 GPU 任务
ssh crusoe-v3 /shared_nfs/crusoe-pool/bin/cgp mine          # 你自己的租约和排队情况
```

### 用 GPU 做测试

```bash
cgp acquire -g 8 -p "dsv4 tp8 c64 bench"     # 占一整台（8 张卡）
cgp acquire -g 2 --node 011 -p "tp2 test"    # 占 011 上的 2 张卡
# 拿到租约后，在对应节点上跑测试
cgp release <租约号> --note "c64: 1830 tok/s, ok"   # 测试结束立刻释放
```

- `-g` 是需要的卡数，默认 8。
- 排队时加 `--wait --timeout 3h`，会在后台等。
- 有人在排队、你又超过自己份额时，你的租约会被标为 `YIELD`，应当尽快释放。

### 去一台空闲机器上开发

1. 先看 `cgp idle`，确认目标机器显示为“无租约，可以开发”。
2. 占一个租约：`cgp acquire --node NNN -g 8 -p "dev"`。
3. 在持有人的作业里进入节点：`srun --jobid=<作业号> --overlap --pty bash`。作业号在 `cgp status` 里能看到。
4. 用完释放租约。

> 要进入别人持有的作业，用对应持有人在 `ssh_key/` 里的密钥以他的身份登录，再挂上去。

---

## 状态怎么读

`cgp status` 的主要列：

- `NODE`：节点号，例如 `011`。
- `HOLD` / `HOLD ENDS`：持有人和作业到期时间。`+` 表示已经排好了下一个作业，`!` 表示没有排，节点到期就会离开池子。
- `GPUs`：卡号范围。
- `UTIL/VRAM`：最忙那张卡的利用率，和所有卡显存的合计。
- `STATUS`：
  - `free`：没有租约。注意：目前手工持有的节点也会显示 `free`，但它们没有遥测数据，**并不代表空闲**。
  - `busy, not leased`：有人在用，但没有登记租约。
  - `no GPU telemetry`：没有新鲜采样，状态未知。

---

## 空闲是怎么判断的

1. 持有人的 `cgp publish --watch` 每 60 秒采样一次自己作业的 GPU。
2. 某张卡只要**利用率大于 0**，或者**显存超过 2GB**，就算在用。
3. 只有连续采样都在空闲状态，空闲时间才累计。采样之间的间隔超过 15 分钟，计时会重新开始。
4. 满 30 分钟、且没有租约，就显示为“可以开发”。

这个规则有两个含义：
- 显存还占着几十上百 GB、但利用率为 0 的机器，**不算空闲**。这通常是作业在两步之间。
- 没有持有人采样的机器，永远是未知，不会出现在 `cgp idle` 里。

---

## 什么时候会发生什么

| 情况 | 结果 |
|---|---|
| 你的 hold 快到期 | `cgp keep` 自动排下一个作业，节点不丢。 |
| 你的 GPU 连续 30 分钟没有显存占用，且有租约 | 租约被自动回收（`idle-reclaim`）。hold 作业还在。仅对有遥测的节点生效。 |
| 没有遥测的手工 hold 节点 | 不会被回收，也不会被检查占用。 |
| 有人在排队，你借用的租约超过自己份额 | 租约标为 `YIELD`，请尽快释放。 |
| 你的测试还在跑 | 不会被杀掉。 |

---

## 常见问题

**`install.cmd` 报 ssh 失败**
先运行 `ssh crusoe-v3 hostname`。如果要求输密码，说明你的 ssh 配置或密钥不对，请先修好。

**`cgp idle` 说没有机器空闲**
通常是三个原因之一：机器上没有持有人的采样（看 `cgp status` 是否显示 `no GPU telemetry`）；显存还占着；或者刚开始采样，还没满 30 分钟。

**`cgp publish` 报 probe failed**
说明 `srun --jobid --overlap` 没挂上。检查作业是否还在运行，以及作业是不是你自己的。

**在自己电脑上的 Claude Code 没有提醒**
提醒钩子只装在集群上。想要提醒，请直接在集群上使用 Claude Code，或者在自己的环境里单独配置同样的钩子。

**想停掉自动服务**
`ssh crusoe-v3 /shared_nfs/crusoe-pool/bin/cgp service stop`

---

## 已知限制（还没解决）

- **手工持有的节点仍显示 `free`，但它不代表空闲。** 004、005、013、034、035 目前没有遥测数据，调度器也可能把它们分配出去。计划改为不可分配、显示为未知，这一步还没做完。
- **Teams 空闲提醒还没接通。** 目前不会自动发消息，需要大家自己用 `cgp idle` 查看。
- **Claude Code 提醒钩子只在集群上生效。** 钩子装在集群的 `~/.claude/settings.json` 里，只对在集群上运行的 Claude Code 有效。在自己电脑上运行的 Claude Code 不会有这些提醒，需要每个人自己配置。
- **空闲判断只看 GPU。** 不看 CPU 和网络，也不看有没有人在写代码。
- **只能采样自己的作业。** 别人的节点要靠持有人自己运行 `cgp publish`。

---

## 文件说明

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 给 agent 看的规则和命令，Cursor 会按需加载。 |
| `README.md` | 就是这份文档，给人看。 |
| `install.cmd` / `install.sh` | 每台电脑的一次性安装脚本。 |
| 集群 `/shared_nfs/crusoe-pool/bin/cgp` | 命令行工具本体。 |
| 集群 `/shared_nfs/crusoe-pool/probe/` | 各节点的 GPU 采样数据。 |
| 集群 `/shared_nfs/crusoe-pool/state.json` | 账本，只能通过 `cgp` 修改，不要手动编辑。 |
| 集群 `/shared_nfs/crusoe-pool/events.jsonl` | 事件记录，`cgp log` 可以查看。 |
| 集群 `/shared_nfs/crusoe-pool/hooks/claude_hook.py` | Claude 的提醒钩子。 |
