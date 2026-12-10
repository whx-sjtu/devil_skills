> 本文件是同目录 `SKILL.md`（英文，agent 加载的版本）的中文翻译，内容一致。

# 与私有 ATOM 分支对齐的 Compass 仿真

## Compass 是什么，为什么必须对齐

Compass 替换的是 ATOM 的前向计算，以及实例之间的 KV 传输。调度器、KV block manager、前缀缓存、API server 和 router
都**照原样运行真实代码**，只是跑在仿真时钟上。每一步前向计算的耗时，由 **law**（耗时规律）给出。law 是在 GPU 上
用带 Compass 埋点的真实服务录下的 step 记录拟合出来的。仿真本身不用 GPU。

所以一次仿真复现的是三件事：

| 内容 | 来源 | 必须和真跑的什么一致 |
|---|---|---|
| **行为**：谁在什么时候被调度、KV 和前缀缓存命中、路由、抢占 | 仿真运行的那份 ATOM Python 代码和 router 程序 | 私有分支的控制路径 |
| **耗时**：每一步前向和每段 host 时间要多久 | law，在 GPU 上标定录下的记录拟合而来 | 私有分支的 kernel、模型实现、镜像和硬件 |
| **P→D 的 KV 传输** | Compass 的仿真 connector，按网络链路文件（`--network`）计价 | 真实链路和 Mooncake 路径 |

要研究的是**没有 Compass 的私有 ATOM 分支**；Compass 只存在于 `https://github.com/jgong5/ATOM` 的
`feature/atomcompass_new` 分支。所以单用哪一份代码都对不齐：

- 用 jgong5 的代码，仿真的是 jgong5 的调度，耗时也按 jgong5 的 kernel 算；
- 私有代码本身不能录制，也不能仿真。

**原则：先建一份对齐代码，即私有分支的 ATOM 合并上 Compass；之后所有标定录制、所有拟合、所有仿真和所有真跑都只用这一份代码。**

这样真跑、标定、仿真用的是同一份代码、同一个 `atom_digest`：代码对齐不再是一张要逐项核对的差异清单，对比工具也能
直接读取真跑的服务端文件。Compass 的设计目标是不改变 ATOM 本身的行为，所以默认认为对齐代码的性能就代表私有分支，
不做真跑对照。Compass 在 `atom/compass` 以外改过的文件，第 2 步会逐个列出；其中真实路径上的改动，在报告里
列为局限。第 3 步的真跑对照要 6–9 个 GPU 小时，是可选项，只在使用者明确要求时做。

Compass 会帮你强制其中一部分。law 以下面几项为键：

- ATOM 源码摘要（`atom_digest`）；
- 镜像的软件栈；
- 引擎参数；
- Compass 作为键的那些环境变量：`atom/benchmarks/results/metadata.py` 里的 `PERFORMANCE_KEYS`，以及
  `atom/compass/run/step_grid.py` 里的 `READ_OFF_DEFAULT`。

键不一致的运行会被**拒绝**，并点名是哪一项。绝不要通过改键来绕过拒绝。被拒说明 law 描述的不是你正在跑的代码或配置。
**其余环境变量都不是键：** 它们不一致时 Compass 不会拒绝，所以必须手工逐项对齐（第 1 步）。

## 第 0 步：先读文档

以下文档都在 `origin/feature/atomcompass_new` 上：

| 文档 | 用途 |
|---|---|
| `scripts/compass/USER_QUICKSTART.md` | 不用 GPU、直接用仓库里现成的 law 预测一个配置；`deploy.sh run` / `client.sh` 的用法，常见问题表 |
| `scripts/compass/QUICKSTART.md` | 开发者流程：环境、快照代码（"One tree"）、内存与平台读数、标定录制、拟合、仿真、评分 |
| `scripts/compass/DSV41_MI355.md` | DeepSeek-V4.1-Flash 的完整示例。重点看："Environment"（从代码编译 atomesh）、"Cell B"（**带 DP attention 的 1P1D：录制、拟合、仿真、对比**）、"CPU smoke without a GPU" |
| `scripts/compass/calibrate.sh`（文件头注释） | 一条命令完成标定，包括 1P1D 用法；适用于 prefill 没有 DP rank 的情况 |
| `scripts/compass/deploy.sh`、`client.sh`、`snapshot.sh`（文件头注释） | 部署、客户端、快照的参数 |
| `scripts/compass/ADVICE.md` | 在多个配置里搜索；第 3 节"Calibrate what is missing"（补标定缺的部分） |
| `scripts/compass/README.md` | "The CPU gate container"（CPU 测试）、"The inter-node link — `rdma_link.py`"（跨节点链路）、`step_linear_fit`、`validate.cost`、`validate.runs` |
| `atom/compass/design/README.md` | 设计文档索引；重点看 `07_calibration_toolchain.md`、`08_validation_protocol.md`、`09_fitting_and_law_selection.md`、`13_configuration_surface.md` |

用任何参数前，先重读对应脚本的文件头。这些脚本改得很勤，文件头是保持最新的。

## 第 1 步：写对齐记录

在动用任何 GPU 或做任何仿真之前，先在数据目录下写 `ALIGNMENT.md`。下面每一项占一行：真跑用的值、仿真用的值，
以及 `same`（一致），或 `different: <原因>，<预计影响>`。

1. **代码。**
   - 私有分支的 commit、jgong5 的 commit、对齐代码的 commit（第 2 步）。
   - 第 2 步的文件分类结果，以及第 3 步的对照结果（没做就写“未做”）。
   - 真跑用的是哪份代码。
2. **Router 程序。** 每次运行所用 router 的 `atomesh --version-verbose`：私有分支的运行用私有分支的，其余一律用从对齐
   代码编译的（第 2 步）。
3. **模型。** 模型及其版本（revision）。Compass 读的是 `config.json` 和 tokenizer。
4. **每个实例的引擎参数**，prefill 和 decode 的每个实例都要列：
   - `-tp`、DP attention、EP；
   - `--kv-cache-dtype`、`--max-num-seqs`、`--gpu-memory-utilization`；
   - CUDA graph 捕获尺寸、前缀缓存、`--max-model-len`；
   - 投机解码；
   - 其余所有参数。
5. **每个实例的全部环境变量。** 标明哪些是键（见上文）、哪些要手工对齐，以及哪些只作用于某一侧。
6. **Router。** 真跑 router 的参数：prefill 和 decode 的路由策略、cache-aware 阈值、`--dp-aware`、rank 映射。仿真的
   router 用同样的参数，只有两处不同（第 5 步）：
   - 去掉 `deploy.sh run` 拒绝的参数；
   - 加上 `--disable-health-check --disable-circuit-breaker --disable-retries`。

   **编码 ingress。** 注明真跑部署在 router 前面有没有编码 ingress。有的话，仿真里也要有，并用它自己的录制数据拟合。
   参考 DSV41_MI355.md 的"The encoding ingress in front of the router"、`compass fit ingress` 和
   `compass fit host --ingress`，以及完整案例的 `fit_x8.sh`。
7. **KV 路径。**
   - 同节点还是跨节点。跨节点要用 `deploy.sh --kv-over-network --network <link>`。在自己用 `rdma_link.py` 测出链路
     参数之前，链路文件用 `atom/compass/networks/nic-400g.json`（假设值）；测法见 README 的"The inter-node link"。
   - 如果用了 KV offload / Mooncake Store，它的配置和容量（参考完整案例的 `fit_x8.sh`）。
8. **硬件。**
   - 设备型号（`atom/compass/devices/`）。
   - PTL 状态：`cat /sys/bus/pci/devices/*/ptl/ptl_enable`。
   - 节点、网卡，以及真跑用的 docker 镜像。
9. **负载。**
   - traces 文件及其 sha256。
   - 并发、时长、warmup 或 railwarm（预热）。
   - aiperf 参数（`AIPERF_EXTRA_ARGS`、各 `AIPERF_*` 变量）、客户端 harness 版本、随机种子。
10. **客户端。** 所有运行，不管真跑还是仿真，都用对齐代码里的 `scripts/compass/client.sh`、相同的参数来压，导出的结果
    才能对比。
    - 压真实服务时，`client.sh` 通过 `compass_harness/session_ids.py` 运行 aiperf，它会固定 session id，从而固定请求
      落到哪个 DP rank。手写的 aiperf 命令做不到这一点，所以不要用。
    - `client.sh` 要读 `OUT/server.json`。`compass record`、`compass run` 和 `deploy.sh` 会写这个文件。如果服务不是
      这样起的（比如用私有分支自己的启动脚本），就在 router 的 `/health` 能响应之后手写一个：
      `{"url": "http://<router 主机>:<端口>", "pid": <router 进程号>}`。
      - `client.sh` 只读其中的 `url`、`pid` 和 `run_file`，并检查 `$url/health`。
      - 不要加 `--stop`；这样起的服务用它自己的脚本停。
      - 正式用之前，先拿一次短运行试通。
    - 压真实服务时，`HARNESS_PYTHON` 要用**没有**装 compass-harness 的 venv，否则 `client.sh` 会拒绝。压仿真服务时，
      要用**装了** compass-harness 的 venv（见 QUICKSTART 的"Variables"，即 `venv-sim`）。
      - 两个 venv 都需要 agentx-harness 的 aiperf。完整案例是自己把 aiperf 0.12.0（来自 agentx-harness 56a0cf70）
        装进 `venv-sim` 和 `venv-client` 的。
      - 有些镜像的 `/opt/venv` 里没有 aiperf（README 的"The CPU gate container"提到 gate 镜像就是这样）。这时
        QUICKSTART 的 `venv-sim` 做法没有基础可用，要自己装 aiperf。
    - **一个 OUT 只能跑一次客户端。** 同一个 OUT 里跑第二次，`client.sh` 会拒绝（"`out: $OUT/client exists`"）。
      如果正式评测前还要跑 warmup 或 railwarm：
      - 把 `$OUT/server.json` 复制到一个单独的目录；
      - 在那里跑 warmup，不加 `--stop`；
      - 再在 `$OUT` 上跑正式评测。

      完整案例的 `sim_x8.sh` 就是这么做的，真跑也一样。

无法做到 `same` 的项也要留在表里，并写明预计影响。最终报告要引用这张表。

## 第 2 步：建对齐代码

```bash
git clone https://github.com/jgong5/ATOM aligned && cd aligned
git remote add private <私有分支的 URL> && git remote add rocm https://github.com/ROCm/ATOM
git fetch origin feature/atomcompass_new && git fetch private <分支> && git fetch rocm main
git checkout -b aligned/<名字> origin/feature/atomcompass_new
git merge private/<分支>
```

如果 `git merge` 报 "unrelated histories" 而拒绝合并，说明私有分支导入时没带上游历史。不要用
`--allow-unrelated-histories` 硬合，那样每个文件都会冲突。应该：

1. 找到私有分支起步时基于的那个 ROCm/ATOM commit。
2. 在那个 commit 上把私有分支的改动重建成一个 commit（从那个 commit 到私有分支做 `git diff`，再 apply）。
3. 合并这个 commit。

冲突的处理原则：

- **ATOM 引擎、模型和 kernel 代码**（`atom/` 下除 `atom/compass/` 以外）：取私有分支的行为。真跑跑的就是它。
- **Compass 代码**：取 jgong5 的。包括：
  - `atom/compass/**`、`atom/utils/compass_loop.py`；
  - `atom/utils/clock.py` 和 `atom/utils/zmq_shim.py` 里的 `COMPASS_ONLY` 部分；
  - `compass_harness/`、`scripts/compass/`、`tests/compass/`；
  - `atom/mesh` 里 Compass 相关的部分（`compass_router.rs`、`compass_clock.rs`）。
- **Compass 嵌在 ATOM 里的钩子**：保留，并改成适配私有代码。包括时钟替换、step 记录钩子、仿真传输。

**然后逐个检查所有改动过的文件，不只是有冲突的。** 没有冲突、自动合并进来的文件，也可能带进不属于私有分支的改动。
jgong5 的分支除了 Compass 本身，还带着上游 ATOM（它的基线可能比私有分支新，也可能旧），以及它自己在真实路径上的
改动。下面两个 diff 告诉你该看哪些文件：

```bash
# Compass 分支在 atom/compass 以外改了 ATOM 的哪些文件（2026-11-26 约 96 个）
git diff --stat $(git merge-base origin/feature/atomcompass_new rocm/main) origin/feature/atomcompass_new -- atom ':!atom/compass'
# 对齐代码相对私有分支改了 ATOM 的哪些文件
git diff --stat private/<分支> HEAD -- atom ':!atom/compass'
```

第二个 diff 里的每个文件都归入下面一类，并把分类结果写进 `ALIGNMENT.md`：

| 类别 | 例子 | 怎么处理 |
|---|---|---|
| Compass 钩子 | `atom/utils/time_shim.py`、`zmq_shim.py`、`forward_context.py`、step 记录钩子 | 保留 |
| Compass 在真实路径上的改动 | router 策略、`determinism.rs`、`worker_manager.rs`、调度器或 engine core 的修改 | 保留并列出来；报告里列为局限，使用者要求做第 3 步时，由它测是否改变真跑性能 |
| jgong5 分支上与 Compass 无关的工作 | 它合进来的 `dsv41/dev`、`atom/model_ops/prewarm.py`、Mooncake HCA 修复（#3833）、Qwen3 流水线改动 | 改回私有分支的版本，除非 Compass 依赖这个改动 |
| 上游差异 | 只因两边基线不同而不一样的模型算子或引擎代码 | 改回私有分支的版本 |

在不带 GPU 的容器里验证合并结果：

- 跑 `tests/compass`，至少跑 clock、runner、handoff、deploy 相关测试（见 README 的"The CPU gate container"）；
- 再按 DSV41_MI355.md 的"CPU smoke without a GPU"做一次 CPU smoke。那一节是文字说明，不是现成脚本。

`scripts/compass/smoke_cell.sh` 需要一张 GPU，以及一个单卡放得下的模型。

**打快照。** 先提交合并结果，并保持检出这个 commit。`snapshot.sh` 打包的是它所在代码的 `HEAD`；
`COMPASS_INTEGRATION_REF` 只指定快照里改动标记所用的基线（见 QUICKSTART 的"One tree"）。

```bash
mkdir -p <数据目录>/tree
COMPASS_INTEGRATION_REF=origin/feature/atomcompass_new scripts/compass/snapshot.sh <数据目录>/tree
mkdir -p <数据目录>/tree/<sha> && tar -x -C <数据目录>/tree/<sha> -f <数据目录>/tree/compass-<sha>.tar
```

从这里开始，`$T=<数据目录>/tree/<sha>/ATOM` 是唯一使用的代码。

- **所有 `$T` 里的脚本都从 `/` 运行**（先 `cd /`），和 QUICKSTART 的"Variables"一样。每个脚本都会检查自己是从哪份
  代码里运行的；在另一份 checkout（比如对齐代码的 clone）里运行，会以 "Two different checkouts" 退出。
- 在 root 权限的容器里用 git worktree 会通不过 git 的属主检查；用快照就没有这个问题。
- **标定之后不要再改 `$T` 里的 ATOM Python 代码。** 一改 `atom_digest` 就变，之后所有 law 都会被拒。要修就是：
  新 commit、新快照、重新编译 atomesh、重新标定。

**在快照对应 commit 的 git checkout 里编译 router，不要在 `$T` 里编。**
- `deploy.sh run` 会检查 router 程序（`atom/compass/run/__init__.py::router_binary`）：`--version-verbose` 显示的
  不是 `Git Status: clean` 的，或者 commit 与代码不一致的，都会被拒。
- 快照里没有 `.git`，在 `$T` 里编出来的 router 会显示 `Git Commit: unknown`、`Git Status: unknown`，于是每个 xPyD
  仿真都会被拒。完整案例就踩过这个坑，后来改成从 clone（`build/ATOM-git-<sha>`）编译。
- `deploy.sh record` 和 `calibrate.sh` 不做这个检查，而是悄悄退回镜像自带的 `atomesh`，那不是对齐后的 router。

在对齐代码 clone 的合并 commit 上编译，或者在该 commit 的一个干净 clone 里编译，并用镜像的 lockfile，做法同
DSV41_MI355.md 的"Environment"。`Cargo.lock` 是被忽略的文件，所以 checkout 仍然是干净的。

```bash
cp /app/ATOM/atom/mesh/Cargo.lock <clone>/atom/mesh/
(cd <clone>/atom/mesh && CARGO_TARGET_DIR=$DATA/mesh-target cargo build --release --bin atomesh)
export ATOMESH=$DATA/mesh-target/release/atomesh
$ATOMESH --version-verbose     # Git Commit 应与 $T/.compass-commit 开头一致，Git Status 应为 clean
```

之后每一步都导出 `ATOMESH`：标定、对齐代码上的每次真跑、每次仿真。

如果确实合并不了，退而求其次：把私有分支里影响行为的改动移植到 `feature/atomcompass_new` 的一个分支上，其余差异
列为已知误差来源，并在报告里明确写出来。

## 第 3 步（可选）：确认对齐代码的性能和私有分支一致（真跑对照）

**除非使用者明确要求，否则跳过这一步。** 不做时，对齐代码就代表私有分支（见上面的原则），真跑按第 6 步情况 1
做，报告里写明没有做真跑对照。

做的话，这一步只回答一个问题：第 2 步保留下来的 Compass 真实路径改动和钩子，会不会改变真跑性能？这一步要用 GPU：跑之前申请卡，
跑完立即释放。

1. **除了代码，其它全部固定。** 节点和 GPU、镜像、权重、引擎参数、环境变量、路由参数、负载、预热方式和 `client.sh`
   参数都一样（第 1 步）。
2. **A = 私有分支，B = 对齐代码 `$T`。**
   - 两边都用私有分支平时的启动脚本起服务，只换代码目录和 router 程序：A 用私有分支的 atomesh，B 用第 2 步编译的
     `ATOMESH`。
   - 每次切换代码，都清掉容器里 ATOM 的编译缓存（`rm -rf /root/.cache/atom/*`，见 QUICKSTART）。
   - 在容器里用 `python -c "import atom; print(atom.__file__)"` 确认加载的是想要的那份代码：镜像自带一份在 `/app/ATOM`。
   - 每次都用 `client.sh` 加手写的 `server.json` 压测（第 1 步第 10 项）。
3. **顺序和次数。**
   - 在同一节点上按 A、B、A、B、A、B 交替跑，每次都重新起服务。交替是为了抵消节点预热之类的时间漂移。
   - 每边跑三次：只跑两次的话，波动范围估得太粗，没法下结论。
   - 用 1P1D 部署，单实例参数和 xPyD 完全一致。它会经过调度器、model runner、engine core、KV 传输和路由器，而且标定
     本来就要用这个节点。它覆盖不到多实例之间的路由；如果第 2 步保留了 router 策略方面的改动，要把这一点列为局限。
   - 每次先按真跑的方式预热，再在单实例并发下测窗口。窗口里发生过 JIT 编译的那次作废，重跑。
4. **用自己写的脚本比较，不要用 `one_real.py`。** `one_real.py` 要读每次运行的引擎记录（`steps/dp0.engine.json`，
   见 `atom/compass/validate/curves.py`）。用私有分支启动脚本起的服务不会写这个文件，所以在这些运行上会失败。
   - 读每次运行 `client.sh` 导出的 aiperf 结果：汇总看 `profile_export_aiperf.json`，逐请求看 `profile_export.jsonl`。
   - 取每 GPU 输出吞吐、TTFT p50/p99、TPOT p50/p90、E2E p50、完成请求数和报错。
   - **判断标准，跑之前写进 `ALIGNMENT.md`：** 每项指标给一个容差，判断 |mean(B) − mean(A)| ÷ mean(A)。例如吞吐、
     各 p50 和 TPOT p90 取 ±3%；p99 由少数几次突发决定，容差要放宽。
   - 每项指标都在容差内，就算 B 和 A 一致。
   - 某项超出容差、但仍落在全部六次运行的最小–最大范围内，算作结论不明：加跑一组 A/B 再判断。不要把 B 的每次运行
     逐一和 A 的波动范围比：运行次数少时，即使两份代码完全一样，这种比法也多半通不过。
5. **C = 对齐代码用 `deploy.sh record` 起服务**，参数和客户端都相同，跑两次。真跑要改用 `deploy.sh record` 之前，
   必须先做这一步。
   - C − B 就是录制和 `deploy.sh` 启动方式带来的开销。
   - law 是在录制状态下的服务上拟合的，所以它预测的是 C 这样的服务。另外，`calibrate.sh` 的录制还会挂上
     blocking-call 工具（`ROCP_TOOL_LIBRARIES`），C 没有。
   - 如果 C 完全按第 4 步路径 1 的录制方式跑（单实例并发、`--kv-over-network`、相同客户端），它同时就可以当作那次标定
     录制，省一次 GPU 运行。

| 结果 | 做法 |
|---|---|
| B ≈ A，C ≈ B | 以后所有真跑都在对齐代码上，用 `deploy.sh record` 跑。结果可以代表私有分支。 |
| B ≈ A，没跑 C | 真跑在对齐代码上用平时的启动脚本跑（第 6 步情况 2），或者先补跑 C。 |
| B ≈ A，C 明显慢于 B | 录制会拖慢服务，所以在录制数据上拟合的 law 预测的是比 B 更慢的服务。把 C − B 作为已知偏差写进 `ALIGNMENT.md` 和报告。用于对比的真跑按 B 的方式跑：对齐代码加平时的启动脚本。 |
| B 与 A 有差别 | 先查清原因再往下做。查第 2 步分类里保留下来的文件，优先看 Compass 在真实路径上的改动。真实路径以私有分支的行为为准：改好对齐代码，重新打快照，再对照一次。 |

成本：每次运行包括起服务、预热和测量窗口。DeepSeek-V4.1 的 1P1D 带 railwarm 起服务就可能要一个小时，所以每次按
1–1.5 小时估：3+3 共 6–9 小时，加上 C 更多。如果使用者要求对照结论保持有效，私有分支每次更新、
重新合并后都要重做。

## 第 4 步：标定。PD 分离用 1P1D 就能得到 step 和 host 的 law

law 是按**实例配置**区分的：prefill 一侧一个，decode 一侧一个。一个 xPyD 部署，只要所有 prefill 实例配置相同、
所有 decode 实例配置相同，就只需要用完全相同的单实例参数和环境变量做一次 **1P1D** 标定，得到 **step 和 host 的 law**。

跨节点的 KV 链路不在这些 law 里：按第 1 步第 7 项测量，或者用 `nic-400g`。

依据：DeepSeek-V4.1 8P16D，即 4 个 prefill 实例（`-tp 2` DPA2 EP2）加 4 个 decode 实例（`-tp 4` DPA4），C1228。
1P1D 的 law 来自一次 c=307（= 1228 / 4）的 `deploy.sh record --kv-over-network` 1P1D 真跑，拟合方法同
DSV41_MI355.md 的"Cell B"（完整案例里的 `rec_1p1d.sh` + `fit_x8.sh`）。和 4P4D 真跑相比：

| 指标 | 1P1D 标定的 law | 在 4P4D 真跑上拟合的 law |
|---|---|---|
| TTFT p50 | −6.6% | −10.2% |
| TPOT p50 | −9.6% | −6.1% |
| E2E p50 | −5.6% | −4.6% |
| 每 GPU 吞吐 | +2.8% | +2.4% |
| D 接收 KV 等待 p90 | −72.0% | −72.4% |

- **这份依据有局限。** 它只基于一次真跑，没有真跑之间的波动范围。用 1P1D law 时 TPOT p90 偏差 −5.7%，落在那次真跑
  自身的 95% 区间（−2.8% 到 +2.2%）之外。
- **KV 等待的偏差不是标定的问题。** 直接在 4P4D 真跑上拟合的 law 也一样偏低 72%，所以问题出在仿真器的 KV 传输模型上，
  换成 xPyD 标定也解决不了。在报告里把它列为已知的模型偏差（第 6 步）。

**单实例并发。** 每个 prefill 实例承受的是 C ÷ prefill 实例数；每个 decode 实例承受的是 C ÷ decode 实例数。两者
不相等时，两个并发都要录，并分别检查两侧的档位。

前提条件：

- **GPU 必须按团队的 GPU 分配规则使用。** 在 pit2 上就是持有覆盖这些卡的 `gpool` lease，用完立即释放。
- **标定时节点上只能有标定在跑。** 节点忙的话，别的负载会被拟合进 law。
- **`ATOMESH`** 已导出，且是在 `$T` 对应 commit 的干净 git checkout 里编译的（第 2 步）。
- **平台读数。** 每个节点、每个镜像软件栈做一次，在两张以上空闲卡上：
  `compass measure device --gpu <a>,<b> --store $STORE --out $R/device`，然后
  `compass fit device <token> --store $STORE --out $R/readings`。其中 `compass` 即 `$T/scripts/compass/compass`。

然后按 prefill 实例的情况选一条路径。

**路径 1：prefill 实例有 DP rank**（DP attention，DeepSeek-V4.1 的 recipe 就是这种）。按 DSV41_MI355.md 的"Cell B"
做，把参数换成你自己的：

1. 每一侧在各自的卡上测内存读数：`compass measure memory ... -- <该侧参数> --kv-transfer-config ...`。
2. 一次 1P1D 真跑录制，从 `/` 运行：`ATOMESH=$ATOMESH deploy.sh $OUT record --kv-over-network --store ... --prefill --gpu ...
   -- <prefill 参数> --decode --gpu ... -- <decode 参数> --router -- <真跑 router 参数>`。然后用真跑的参数、在单实例
   并发下跑 `client.sh $OUT`，带 `--stop`。
3. 每一侧分别拟合。step 的 law：

   ```bash
   COMPASS_PREFILL_LABEL=record COMPASS_FIT_GRADED_ONLY=1 compass fit steps --backend step-linear \
     --form history --model $MODEL $OUT/<side> --client-run $OUT/<side> $OUT/artifacts/client_run.json ...
   ```

   host 的 law：

   ```bash
   COMPASS_FIT_GRADED_ONLY=1 compass fit host $OUT/<side> --client-run $OUT/<side> $OUT/artifacts/client_run.json ...
   ```

   prefill 一侧的 `fit host` 要加 `--stated-hop router_s=0.0015 --stated-hop kv_write_req_s=0.000106`（见下文）。

这种情况不能用 `calibrate.sh`。它的 `trace` 录制项运行的是 `compass record --trace`，而这个命令会拒绝有 DP rank 的
参数（`atom/compass/drive/record.py::refuse_trace`）；没有 trace 运行，prefill 的 law 就一直是 `unfitted`。

**路径 2：prefill 实例没有 DP rank。** 用 `calibrate.sh` 的 1P1D 用法，所有变量见它的文件头：

```bash
export MODEL=<带权重的模型目录> TRACES=<traces.jsonl> AIPERF_PYTHON=<装有 agentx-harness 的 aiperf 的 python>
export PREFILL_GPU=<卡号> DECODE_GPU=<卡号> STORE=<store 目录> ATOMESH=<第 2 步编译的>
export PREFILL_ARGS="<prefill 实例 --model 之后的 ATOM 参数，与真跑完全一致>"
export DECODE_ARGS="<decode 实例 --model 之后的 ATOM 参数，与真跑完全一致>"
export PREFILL_ENV="<NAME=VALUE ... 只作用于 prefill 侧>" DECODE_ENV="<NAME=VALUE ... 只作用于 decode 侧>"
export ROUTER_ARGS="<真跑 router 的参数，按 deploy.sh 在 --router -- 之后接受的格式>"
$T/scripts/compass/calibrate.sh <out> \
  "<单实例并发>" \
  "8 --trajectory-start-min-ratio 0 --trajectory-start-max-ratio 0" \
  "trace 16"
```

- **decode 档位（rung）。** decode 档位 N 来自一次并发为 N、并且每条轨迹都从第一轮开始的录制
  （`--trajectory-start-min-ratio 0 --trajectory-start-max-ratio 0`）。检查报告缺哪些档位，就补哪些并发的录制。
- **prefill 的 law** 从 trace 运行（`trace <C>`）拟合。
- **不支持 `--kv-over-network`。** `calibrate.sh` 的 1P1D 用法传不了这个参数。如果真跑的 KV 要跨节点，改走路径 1 的
  `deploy.sh record --kv-over-network`。
- **标定用的 traces** 默认是 256–392 号。评分用别的 traces（0–255），保证评分是样本外的。
- **跑完之后，按下文给 prefill 的 host law 加上 stated hop 重新拟合。** `calibrate.sh` 不会传这个参数。

**stated hop：两条路径都要。** 在每个 xPyD 仿真里，router 都作为一个仿真进程运行：只要 prefill 或 decode 实例多于
一个，或者带了 `--dp-aware`，`deploy.sh run` 就会这样做。这个仿真进程需要 prefill 的 host law 写明 router 转发耗时，
否则运行会以 `0 < router_in_s < router_s` 被拒（`atom/compass/clock/channels.py`）。只有 `compass fit host --stated-hop`
会写这个值（`atom/compass/fit/host.py` 的 `STATED_HOPS`）。没有自己测过的话，用 DSV41_MI355.md 里的值：
`--stated-hop router_s=0.0015 --stated-hop kv_write_req_s=0.000106`。

**仿真前，逐侧检查**（不启动服务）：

```bash
$T/scripts/compass/compass run <laws 参数> --device <型号> --ptl <enabled|disabled> --store $STORE \
  [--network <link>] --check prefill -- <prefill 参数>     # 在 prefill 侧的环境变量下运行
$T/scripts/compass/compass run <laws 参数> --device <型号> --ptl <enabled|disabled> --store $STORE \
  [--network <link>] --check decode  -- <decode 参数>      # 在 decode 侧的环境变量下运行
```

`--check` 会读取它运行时的环境变量，所以先导出那一侧的变量。每一侧都会列出缺什么，以及补齐它的命令。除了负载根本
用不到的档位以外，列出的任何缺项都是阻塞项。用给出的命令补齐，不要放宽检查。

## 第 5 步：仿真 xPyD 部署

用**不带 GPU 设备**的容器，镜像要和标定 law 时测量软件栈所用的镜像一致（见 USER_QUICKSTART 的"Environment"）。
给它**独占的 CPU 核**：

- 仿真受 CPU 限制，关键路径是串行的；和别的任务共用核会慢 2–3 倍。
- 绝不要在仿真用的 CPU 上同时跑拟合或其他任务。
- 一次 8P16D C1228、900 秒窗口的仿真，在提速之前的代码上用 32 个核跑了 6.6 小时。打开下面命令里的提速开关后，整个
  仿真耗时为真跑的 1.7–1.9 倍。

部署时，每个实例写一组 `--prefill` / `--decode`，从 `/` 运行：
- 用 `set -f`，避免参数里的 CUDA graph 捕获列表被 shell 当作通配符展开；
- 大型 xPyD 部署需要 `WAIT_S=3600`（默认 600 秒不够这么多实例全部起来）和足够大的 `ulimit -n`，同 `sim_x8.sh`。

```bash
cd / && export WAIT_S=3600 && ulimit -n 1048576
set -f
prefills=(); for k in $(seq 0 $((NP-1))); do prefills+=(--prefill <该实例的 --env ...> -- $PREFILL_ARGS); done
decodes=();  for k in $(seq 0 $((ND-1))); do decodes+=(--decode -- $DECODE_ARGS); done
ATOMESH=$ATOMESH $T/scripts/compass/deploy.sh $OUT run [--kv-over-network --network <link>] \
  --step-linear <prefill step law> --step-linear <decode step law> \
  --host-laws <prefill host law> --host-laws <decode host law> \
  --device <型号> --ptl <enabled|disabled> --store $STORE [--mooncake-store <entry.json>] \
  --wide-local-grants --ids-by-ref --stream-bypass --select-serve --rare-full-gc \
  "${prefills[@]}" "${decodes[@]}" \
  --router -- <真跑 router 参数，去掉被拒的> --disable-health-check --disable-circuit-breaker --disable-retries \
  > $OUT.log 2>&1 &
DPID=$!; set +f
until [ -s $OUT/server.json ]; do kill -0 $DPID 2>/dev/null || { tail $OUT.log; exit 1; }; sleep 10; done
# 真跑有 warmup 或 railwarm 的话，在单独的目录里跑（第 1 步第 10 项）
mkdir -p $OUT.warm && cp $OUT/server.json $OUT.warm/
HARNESS_PYTHON=<venv-sim 的 python> AIPERF_EXTRA_ARGS="<真跑 warmup 的 aiperf 参数>" \
  $T/scripts/compass/client.sh $OUT.warm <真跑 warmup 的参数>
# 正式评测
HARNESS_PYTHON=<venv-sim 的 python> AIPERF_EXTRA_ARGS="<真跑的 aiperf 参数>" \
  $T/scripts/compass/client.sh $OUT <与真跑相同的参数> --concurrency <C> --duration <D> --stop
```

- **`deploy.sh run` 会拒绝的 router 参数**（`scripts/compass/_lib.sh::compass_sim_router_refusal`）：
  - `--request-timeout-secs` 和 `--prepare-*-timeout-ms`；
  - `--max-concurrent-requests` 和 `--rate-limit-tokens-per-second`；
  - router 自己参数里的 `--prefill` 和 `--decode`。

  只在仿真时去掉它们（完整案例的 `sim_x8.sh` 就是这么做的），并在 `ALIGNMENT.md` 里注明。
- **客户端必须一致。** `client.sh` 参数、aiperf 参数、随机种子和 warmup 都要与真跑相同。如果真跑先预热过部署
  （railwarm，或之前跑过一轮客户端），在同一个仿真部署上也要先重放那一轮，按上面的方法在单独的目录里跑。
- **law 参数。** 每次拟合输出的最后一行以 `published ` 开头，里面就是它发布的 store token，同 DSV41_MI355.md 里的
  `token()`。
- **Mooncake Store 条目**（`--mooncake-store`）和 KV 链路拟合：如果真跑用了 Store 就需要。完整案例是用它自己的工具做的，
  这些工具只在团队 NFS 上：
  - `$DATA/tools/store_entry_x8.py` 和 `writes_fit.py`，用的是开了 `OFFLOAD_PROFILE=1` 的录制数据；
  - `sim_x8.sh` 还按 xPyD 重新缩放了 Store 容量。

  读 `fit_x8.sh` 和 `sim_x8.sh`，准备好改这些工具。
- **提速开关。** 这些开关不写就是关的，所以上面的命令把五个都打开：`--wide-local-grants`、`--ids-by-ref`、
  `--stream-bypass`、`--select-serve` 和 `--rare-full-gc`。8P16D C1228 的同轮成对运行中，五个全开让 profiling 窗口
  从每仿真秒 5.84 墙钟秒降到 3.93 秒，客户端 CSV 逐字节一致（jgong5/ATOM#4246）。设计上客户端指标不变，但有已记录的
  例外：
  - `--stream-bypass` 要求 router 是一个仿真进程，所以不带 `--dp-aware` 的 1P1D 仿真要去掉它，否则运行文件在起服务前
    就会拒绝。它可能让到达时间偏移一两个 ulp。
  - `--rare-full-gc` 可能让一个被取消的流一直 decode 到结束（jgong5/ATOM#4243）。
  - `--ids-by-ref` 只在 PD 运行中有效。

  各开关的说明见 `compass run --help`、`deploy.sh` 的文件头和 `atom/compass/design/13_configuration_surface.md`
  （后者不含 `--ids-by-ref`）。互相比较的仿真运行，要用同一组开关。
- **失败时看哪里。** `deploy.sh` 写完报告后以 0 退出。失败时查看 `$OUT.log`、`$OUT/*/server.log` 和 authority 日志。
  出现 `ClockAbort` 或 `BackdatedEvent` 是仿真器的缺陷：要上报，不要靠重试绕过去。

## 第 6 步：和真跑对比

在对齐代码上做 xPyD 真跑：默认按情况 1；做了第 3 步的话，按它的结论选情况。router 用真跑的完整参数，`client.sh`
用和仿真相同的参数。

**情况 1：默认（没做第 3 步），或第 3 步得出 B ≈ A、C ≈ B。** 在对齐代码上用 `deploy.sh record` 跑：`ATOMESH=$ATOMESH deploy.sh $OUT record ...`，
实例和仿真完全一致。
- 多节点部署时，每个远端实例加 `--on "<ssh 到它的节点> docker exec <容器>"` 和 `--host <它的 IP>`。参考完整案例里的
  `rec_x8.sh` 和 `deploy.sh` 的文件头。
- 这样的真跑会写 step 记录和服务端文件，于是可以：
  - 直接用 `one_real.py` 对比；
  - 在它自己的 step 上跑 `python -m atom.compass.validate` 和 `validate.cost`；
  - 在它上面做 in-sample 拟合，把 law 的误差和模型本身的误差分开。

**情况 2：第 3 步得出 C 明显慢于 B，或做了第 3 步但没跑 C。** 在对齐代码上用平时的启动脚本跑，加手写的 `server.json`。如果测过 C − B 的
偏差，在每个误差旁边注明。

**情况 3：私有分支本身的真跑**，比如这项工作之前就有的数据。它没有 step 记录，`validate` 无法评估每一步耗时的准确度。

情况 1 的真跑用：

```bash
PYTHONPATH=$T python3 $T/scripts/compass/one_real.py <真跑目录> <仿真 OUT> [<仿真 OUT> ...]
```

- `one_real.py` 会列出每项指标（吞吐、TTFT p50/p99、TPOT p50/p90、E2E p50、请求数）及其误差、真跑尾部指标的
  95% 区间，以及按对话和轮次配对的逐请求比较。
- 它需要真跑的引擎记录（`steps/dp0.engine.json`）。情况 2 和 3 的真跑没有这些记录，要用第 3 步那样的脚本比较 aiperf
  导出（`profile_export_aiperf.json`、`profile_export.jsonl`），并在报告里说明。
- **同一配置跑两次以上真跑，可以得到真跑本身的波动范围。** 落在这个范围内的误差不算仿真器的误差。只有一次真跑的话，
  `python -m atom.compass.validate` 会拒绝评分。

报告要包括：

- 对齐表，包括第 2 步的文件分类和第 3 步的对照结果（没做就写明未做）；
- law：store token、标定用的录制、拟合覆盖范围、stated hop；
- 仿真的 `summary.json`，具体是 `coverage_report`、`seconds_by_method`、`treatments`、`refusals` 这几项；
- 指标对比表，含误差和真跑波动范围；
- 已知的模型偏差。例如在 8P16D C1228 那次研究里，P→D 的 KV 传输等待 p90 在仿真中偏低约 72%（1P1D law 和在真跑上
  拟合的 law 都一样），导致 decode TTFT p90 偏低约 38%。

## 常见问题

| 现象 | 原因 | 解决办法 |
|---|---|---|
| `refused: ... fitted under another ['atom']` / `host laws: stale` | `$T` 的 ATOM 源码和标定时不同（改过代码，或换了代码） | 标定和仿真用同一个快照；ATOM 代码一改就重新标定 |
| `no ... entry was fitted under this engine config`，点名某个 `env.X` 或某个参数 | 仿真的参数或作为键的环境变量和标定时不同 | 原样照抄；只作用于一侧的变量放进 `PREFILL_ENV` / `DECODE_ENV`，以及 deploy.sh 每个实例的 `--env` / `--on` |
| 某个不是键的环境变量不一致，但没有任何报错 | 只有 `PERFORMANCE_KEYS` 和 `READ_OFF_DEFAULT` 是键 | 所有变量都手工对齐（第 1 步第 5 项） |
| `--trace ... ATOM's arguments run DP ranks` | `compass record --trace` 拒绝有 DP rank 的 prefill；`calibrate.sh` 的 `trace` 录制项会碰到 | 走第 4 步的路径 1 |
| `0 < router_in_s < router_s` | 仿真的 router 需要 prefill 的 host law 写明 `router_s` | 给 prefill 的 host law 加 `--stated-hop` 重新拟合（第 4 步） |
| `deploy.sh run` 报 router 程序 "built from an uncommitted tree" 或 "at no commit" | `ATOMESH` 是在快照里（没有 `.git`）、在有改动的 checkout 里、或在别的 commit 上编译的 | 在快照对应 commit 的干净 git checkout 里编译（第 2 步） |
| `$T` 里的脚本以 "Two different checkouts" 退出 | 是在另一份 checkout 里运行的 | 先 `cd /`（第 2 步） |
| `client.sh` 报 `out: $OUT/client exists` | 同一个 OUT 跑了第二次客户端 | warmup 客户端放到单独的目录，复制一份 `server.json` 过去跑（第 1 步第 10 项） |
| `one_real.py` 因缺少 `steps/dp0.engine.json` 而失败 | 服务不是 Compass 起的，没有写引擎记录 | 用自己的脚本比较 aiperf 导出（第 3 步） |
| `deploy.sh run` 拒绝 router 参数 | 超时和并发上限这类参数依赖墙钟 | 仿真时去掉（第 5 步） |
| `lacking memory readings` | 内存读数以某个参数为键（如 `--max-num-seqs`），而它不一致 | 在目标卡上为该配置测量读数（检查会打印对应命令） |
| 某个档位的 step 被 `refused`，`coverage_report: true` | 标定时从没录到那个 batch 档位 | 在那个并发下补一次轨迹起始比例为 0 的录制 |
| 录制的 `run.json` 列出了 `aiter_jit_builds` | 运行中途编译了 kernel；拟合会剔除受影响的 step，评分会拒绝这次运行 | 先做 sweep 或预热容器（QUICKSTART 第 0 步），并保持容器是热的 |
| `client.sh` 报 `no $OUT/server.json` | 服务不是 Compass 起的 | 手写 `server.json`（第 1 步第 10 项） |
| `client.sh` 报 `the server is real, and ... has compass-harness installed` | 真跑用的 `HARNESS_PYTHON` 装了仿真用的 harness | 真实服务另用一个没装 compass-harness 的 venv |
| aiperf 报 "coverage check" 失败 | 低并发时，时长最后 5% 内没有出现首 token | `client.sh` 会说明这一情况并保留导出；这次运行是完整的 |
| 仿真比预期慢好几倍 | CPU 和别的任务共用，或仿真用的核上还跑着别的任务 | 给仿真独占的核；不要在旁边跑拟合 |
| 对齐代码的真跑指标和私有分支不一致（第 3 步） | 保留的真实路径改动，或第 2 步漏掉的上游差异 | 查第 2 步的分类；保留私有分支的行为，重新打快照、重新标定 |
| 同一份代码的几次对照结果跳来跳去 | 编译缓存没清，或加载了错的 `atom` | 每次切换都清 `/root/.cache/atom`；检查 `atom.__file__` |

## 完整案例

团队 NFS 上 `/share_nfs/xingjche/x8p16d/` 有一份完整的 xPyD 研究：DeepSeek-V4.1 4P4D、C1228、900 秒窗口，
真跑对比"用 1P1D 标定的 law"和"在真跑上拟合的 law"两种仿真。它用的代码是 ROCm/ATOM 合并上 Compass，结构和对齐代码一样。

| 文件 | 内容 |
|---|---|
| `go_x8.sh`、`rec_x8.sh` | 在合并后的代码上用 `deploy.sh record` 做 3 节点 4P4D 真跑：申请 GPU、远端实例、Mooncake Store |
| `go_1p1d.sh`、`rec_1p1d.sh` | 1P1D 标定录制（`deploy.sh record --kv-over-network`，prefill 有 DP rank） |
| `fit_x8.sh` | 拟合（`COMPASS_PREFILL_LABEL=record`、stated hop）、KV 链路拟合、Mooncake Store 条目 |
| `sim_x8.sh` | 4P4D 仿真部署、railwarm 和正式评测的客户端，router 参数已去掉被拒的 |
| `results/` | 对比结果表（`one_real_r8_oos.txt`、`one_real_r8_both.txt`） |

具体参数列表可以参考这些脚本，但不要直接运行：里面的路径、节点和网卡都是那次研究专用的。
