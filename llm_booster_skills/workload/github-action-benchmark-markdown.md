---
name: github-action-benchmark-markdown
description: Extract reproducible benchmark running instructions from GitHub Actions into markdown. Use when the user asks to convert a GitHub Action run, workflow, CI benchmark, or action logs into a shareable markdown recipe with docker, server launch, environment variables, benchmark loops, and validation against action config.
---

# GitHub Action Benchmark Markdown

## 中文说明

这个 skill 用来把 GitHub Action 里面实际执行的 benchmark 流程，提取成一份可以分享给别人复现的 markdown running instruction。

当前这个 skill 主要针对 `vllm-atom` / ATOM OOT benchmark 场景有效；其他 GitHub Action benchmark 可以参考该流程，但需要重新核对对应 workflow、config JSON 和 helper script 的实际逻辑。

适用场景：
- 用户给出一个或多个 GitHub Action run 链接，希望提取其中的 docker、模型下载、服务启动、benchmark 命令。
- 用户希望把 CI 里的 benchmark 流程整理成可读、可直接运行的 markdown。
- 用户需要核对 markdown 里的 model link、环境变量、`vllm serve` 参数、benchmark 参数是否和 action 完全一致。

使用方式：
- 当用户说“根据这个 GitHub Action 提取 running instruction / benchmark markdown / 复现命令”时，先读取并遵循本 skill。
- 输入通常包括 GitHub Action run URL、目标 markdown 路径、参考模板路径，以及用户额外指定的 docker image、TP/并发范围或模型范围。
- 处理时必须先通过 action run API 获取对应 `head_sha`，再基于该 commit 拉取 workflow、benchmark config JSON 和 helper script，不能只凭 action 页面或记忆推断。

输出要求：
- 生成或更新 markdown 文件，包含完整 docker 启动、模型信息、环境变量、`vllm serve`、benchmark 循环和结果保存逻辑。
- 如果 action 的真正启动命令藏在 helper script 里，例如 `atom_oot_test.sh`，必须把 helper script 里的公共参数一并提取出来。
- 最后需要做一致性校验，确认 model link、env vars、服务参数、TP 组合、ISL/OSL/concurrency sweep 和 action 配置一致。

## Goal

Create a shareable markdown recipe that reproduces a benchmark from one or more GitHub Action runs. The recipe must reflect the action's actual docker image, model IDs, environment variables, server launch command, benchmark command, TP/ISL/OSL/concurrency matrix, and output naming.

This skill is currently optimized for `vllm-atom` / ATOM OOT benchmark workflows. For other GitHub Action benchmark systems, use the same method but re-derive workflow-specific helper scripts and launcher defaults.

## Workflow

1. Identify the action run metadata.
   - Fetch the action run API JSON from `https://api.github.com/repos/<owner>/<repo>/actions/runs/<run_id>`.
   - Record `head_sha`, `head_branch`, workflow `path`, run attempt, and conclusion.
   - If multiple runs are referenced, map each run ID to its own `head_sha`; do not assume all runs use the same commit.

2. Fetch source files at the exact commit.
   - Fetch the workflow YAML at `https://raw.githubusercontent.com/<owner>/<repo>/<head_sha>/<workflow_path>`.
   - Fetch any benchmark matrix/config files referenced by the workflow, such as `.github/benchmark/oot_benchmark_models.json`.
   - Fetch helper scripts used by the workflow, especially scripts that hide the real launch command, such as `.github/scripts/atom_oot_test.sh`.

3. Extract docker setup.
   - Determine whether the action used an explicit `oot_image` input, a resolved prebuilt image, or a rebuilt branch image.
   - If the user supplies a preferred image override, use it but clearly preserve model-specific image differences.
   - Include `docker pull` commands and a full `docker run` command with devices, IPC, privileges, workspace mount, `HF_TOKEN`, and any env file variables.

4. Extract model matrix.
   - From config JSON, capture `display`, `source_path`, `path`, `prefix`, `extra_args`, `bench_args`, `runner`, and `env_vars`.
   - Preserve TP-specific entries as separate cases if their `extra_args`, `prefix`, or `env_vars` differ.
   - Use Hugging Face links derived from model IDs, for example `https://huggingface.co/Qwen/Qwen3-Next-80B-A3B-Instruct-FP8`.

5. Extract the real server launch command.
   - Do not rely only on config JSON `extra_args`; inspect the workflow/helper script that invokes `vllm serve`.
   - Include common parameters added by the launcher script, not just model-specific `extra_args`.
   - For ATOM OOT benchmark runs, `atom_oot_test.sh launch full` adds:
     - `SAFETENSORS_FAST_GPU=1`
     - `VLLM_RPC_TIMEOUT=1800000`
     - `VLLM_CACHE_ROOT=/root/.cache/vllm`
     - `TORCHINDUCTOR_CACHE_DIR=/root/.cache/inductor`
     - `--async-scheduling`
     - `--load-format fastsafetensors`
     - `--compilation-config '{"cudagraph_mode": "FULL_AND_PIECEWISE"}'`
     - `--trust-remote-code`
     - `--kv-cache-dtype fp8`
     - `--gpu-memory-utilization 0.9`
     - `--no-enable-prefix-caching`
   - Also include env file variables from the workflow, such as:
     - `AITER_LOG_LEVEL=ERROR`
     - `AITER_TRITON_LOG_LEVEL=CRITICAL`
     - `AITER_LOG_MORE=0`
   - If a model or TP overrides defaults, preserve the override. Example: `DeepSeek-V3.2 TP4` can pass `--kv-cache-dtype auto`; `GPT-OSS TP8` can set `OOT_GPU_MEMORY_UTILIZATION=0.5`, which becomes `--gpu-memory-utilization 0.5`.

6. Extract benchmark command.
   - Locate the benchmark client setup, repository clone, and command invocation.
   - For InferenceMAX-style runs using `bench_serving`, mention that `benchmark_serving.py` comes from `https://github.com/kimbochen/bench_serving.git`.
   - Preserve benchmark arguments:
     - `--model`
     - `--backend`
     - `--base-url`
     - `--dataset-name`
     - `--random-input-len`
     - `--random-output-len`
     - `--random-range-ratio`
     - `--num-prompts`
     - `--max-concurrency`
     - `--num-warmups`
     - `--request-rate`
     - `--ignore-eos`
     - `--save-result`
     - percentile/result directory flags

7. Build the markdown.
   - Prefer one self-contained chapter per model.
   - Each chapter should include model ID/link, docker image, complete script, TP loop, ISL/OSL loop, concurrency loop, server launch, readiness check, benchmark command, result copy, and cleanup.
   - Keep scripts readable with multi-line commands; avoid dense one-line shell when the user intends to share the recipe.
   - If the user asks for a minimal script, inline only the necessary helper-script behavior instead of depending on the original repository checkout.

8. Validate before finalizing.
   - Re-read the markdown.
   - Search for duplicated appended sections.
   - Search all `CONCS=(` definitions if the user requested a concurrency ceiling.
   - Search all `TPS=(` definitions and compare against the action config entries being reproduced.
   - Search all `vllm serve` commands and verify they include both common launcher parameters and model-specific `extra_args`.
   - Verify model links, env vars, TP-specific overrides, and output naming against the exact `head_sha` configs.

## Output Checklist

- [ ] Action run IDs and commit SHAs are cited.
- [ ] Docker image logic is explicit.
- [ ] Model links match `source_path`/`path`.
- [ ] Model-specific env vars from config JSON are included.
- [ ] Workflow env file variables are included.
- [ ] Launcher-script common env vars are included.
- [ ] `vllm serve` includes common launcher parameters and per-model `extra_args`.
- [ ] TP-specific overrides are preserved.
- [ ] Benchmark matrix matches the requested action/user scope.
- [ ] Concurrency sweep matches the user request.
- [ ] `benchmark_serving.py` source is documented.
- [ ] The markdown has no duplicate stale sections.

## Common Pitfalls

- Do not assume config JSON `extra_args` is the full `vllm serve` command.
- Do not mix model configs from different commits without noting which run/commit each came from.
- Do not drop env vars passed through workflow env files.
- Do not treat a user-requested image override as evidence that the action used that image.
- Do not preserve stale editor content if the target markdown is being externally rewritten; ask the user to discard unsaved changes, then rewrite cleanly.
