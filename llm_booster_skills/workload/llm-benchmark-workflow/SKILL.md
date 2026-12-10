---
name: llm-benchmark-workflow
description: >-
  Run end-to-end LLM model performance benchmarks on AMD MI355 GPUs using ATOM/vLLM.
  Covers the full pipeline: launch podman container, build ATOM stack, start vllm serve,
  run accuracy validation (lm_eval), run benchmark_serving sweeps across ISL/OSL/concurrency
  combos, collect JSON results, and generate summary tables with both accuracy and performance
  data. Supports 5 models: DeepSeek-R1-0528 (FP8), DeepSeek-R1-0528-MXFP4,
  Kimi-K2-Thinking-MXFP4, gpt-oss-120b-w-mxfp4-a-fp8 (MXFP4), Qwen3.5-397B-A17B-FP8.
  Use when the user wants to benchmark
  a model, run performance tests, measure throughput/latency, validate accuracy, or
  generate benchmark reports.
---

# LLM Benchmark Workflow (ATOM + vLLM on AMD MI355)

## Overview

Full pipeline to benchmark LLM inference performance using ATOM as a vLLM OOT plugin on AMD MI355 GPUs (8x). Includes accuracy validation via `lm_eval` before performance benchmarks. Produces xlsx reports with per-model accuracy scores (lm_eval) and performance metrics (mean TTFT, TPOT, E2EL, output throughput, total token throughput) across ISL/OSL/concurrency combinations.

**Key design decisions:**
- Same model with different TP settings = separate benchmark entries (separate accuracy eval, separate result dirs)
- Serve log filenames include TP to avoid collisions: `{MODEL_NAME}_tp{TP}_serve.log`
- Accuracy eval deduplication key = `model_path@tp{TP}` (not just model_path)
- Warmup requests are sent before each benchmark sweep to prime CUDA graphs and caches
- Fresh-container policy: each `(model, ISL, OSL, concurrency)` benchmark runs in a brand-new container, and that container is removed immediately after the run

## Automation Policy

**This workflow is fully automated end-to-end.** Once the user triggers the benchmark, the agent MUST execute all steps without pausing for confirmation or approval. The only exception is **model weight downloads** — if weights are missing, inform the user and wait for instructions.

Specifically, the agent should:
- **NOT** ask "shall I proceed?" between steps — just proceed
- **NOT** ask which models to benchmark — benchmark all available models automatically
- **NOT** ask for permission to start/stop services — do it automatically
- **NOT** stop on accuracy warnings — log them and continue to performance benchmarks
- **Auto-detect** default vs custom docker mode based on whether the user specified an image
- **Auto-skip** models whose weights are not found (log a warning, continue with the next model)

## Target Models

| Model | Path (inside container) | Architecture | Quantization | kv-cache-dtype | TP | Result Prefix |
|-------|------------------------|--------------|--------------|----------------|-----|---------------|
| DeepSeek-R1-0528 (FP8) | `/models/DeepSeek-R1-0528` | DeepseekV3ForCausalLM | FP8 | fp8 | 8 | `ds_fp8_result` |
| DeepSeek-R1-0528-MXFP4 | `/models/DeepSeek-R1-0528-MXFP4` | DeepseekV3ForCausalLM | MXFP4 (quark) | fp8 | 8 | `ds_fp4_result` |
| Kimi-K2-Thinking-MXFP4 (TP=8) | `/models/Kimi-K2-Thinking-MXFP4` | DeepseekV3ForCausalLM | MXFP4 (quark) | fp8 | 8 | `kimi_k2_fp4_result` |
| Kimi-K2-Thinking-MXFP4 (TP=4) | `/models/Kimi-K2-Thinking-MXFP4` | DeepseekV3ForCausalLM | MXFP4 (quark) | fp8 | 4 | `kimi_k2_fp4_tp4_result` |
| gpt-oss-120b-w-mxfp4-a-fp8 | `/models/gpt-oss-120b` | GptOssForCausalLM | MXFP4 | fp8 | 1 | `gpt_oss_120b_tp1_result` |
| Qwen3.5-397B-A17B-FP8 | `/models/Qwen3.5-397B-A17B-FP8` | Qwen3MoeForCausalLM | FP8 | fp8 | 8 | `qwen3_5_fp8_result` |

> **Note:** The same model can appear multiple times with different TP settings. Each combination gets its own result directory, serve log, and accuracy evaluation.

All models are stored at `/shared/data/amd_int/models/` on host, mounted as `/models/` inside container.

## Prerequisites

- AMD MI355 GPU node (8x GPU, gfx950) with podman and ROCm drivers
- Model weights available (see **Model Weights Validation** below)
- Benchmark tools are **bundled with this skill** — no external files needed (see Step 1.5)

## Model Weights Validation

Default model weights path: `/shared/data/amd_int/models/` (host) → `/models/` (container).

**Before starting the workflow, the agent MUST check whether the required model weights exist on the host.** Run:

```bash
# Check which models are available
MODEL_DIR="/shared/data/amd_int/models"
for model in DeepSeek-R1-0528 DeepSeek-R1-0528-MXFP4 Kimi-K2-Thinking-MXFP4 gpt-oss-120b Qwen3.5-397B-A17B-FP8; do
    if [ -d "${MODEL_DIR}/${model}" ] && [ "$(ls -A ${MODEL_DIR}/${model}/*.safetensors 2>/dev/null)" ]; then
        echo "✓ ${model} — found at ${MODEL_DIR}/${model}"
    else
        echo "✗ ${model} — MISSING at ${MODEL_DIR}/${model}"
    fi
done
```

**If any model weights are missing**, the agent should:

1. **Inform the user** which models are missing from `/shared/data/amd_int/models/`.
2. **Ask the user** to provide an alternative model weights path, OR ask whether the agent should download the weights directly.
3. If the user provides a **custom path**, update the `-v` mount in Step 1 accordingly (e.g. `-v /custom/path:/models`), and adjust `MODEL_DIR` for validation.
4. If the user wants to **download the weights**, use the download commands below.

### Download Model Weights

Each model can be downloaded from HuggingFace. Requires `huggingface-cli` (install via `pip install huggingface_hub[cli]`) and sufficient disk space (~200-400 GB per model).

```bash
MODEL_DIR="/shared/data/amd_int/models"

# DeepSeek-R1-0528 (FP8) — ~300 GB
huggingface-cli download deepseek-ai/DeepSeek-R1-0528 --local-dir ${MODEL_DIR}/DeepSeek-R1-0528

# DeepSeek-R1-0528-MXFP4 (Quark quantized) — ~200 GB
# Note: MXFP4 quantized models may be hosted on internal/private repos.
# Ask the user for the exact HuggingFace repo or local source.

# Kimi-K2-Thinking-MXFP4 (Quark quantized) — ~200 GB
# Note: MXFP4 quantized models may be hosted on internal/private repos.
# Ask the user for the exact HuggingFace repo or local source.

# gpt-oss-120b-w-mxfp4-a-fp8 (MXFP4, Quark quantized) — ~61 GB
huggingface-cli download amd/gpt-oss-120b-w-mxfp4-a-fp8 --local-dir ${MODEL_DIR}/gpt-oss-120b

# Qwen3.5-397B-A17B-FP8 (FP8)
# Ask the user for the exact HuggingFace repo or local source if private/internal.
huggingface-cli download Qwen/Qwen3.5-397B-A17B-FP8 --local-dir ${MODEL_DIR}/Qwen3.5-397B-A17B-FP8
```

> **Important:** MXFP4 quantized variants may be hosted on internal/private repos. If the download source is unclear, always ask the user before proceeding. `gpt-oss-120b` is publicly available at [amd/gpt-oss-120b](https://huggingface.co/amd/gpt-oss-120b).

## Environment Setup (run first)

All scripts below use `$HOST_HOME` (host path) and `$WORK_DIR` (container path).
Run this **once per session** before any other step:

```bash
HOST_HOME=$(realpath "$HOME")
WORK_DIR="/home/$(whoami)"
```

The container mount maps `$HOST_HOME` → `$WORK_DIR` so paths are consistent inside and outside.

## Docker Image Modes

There are **two modes** for choosing the container image:

| Mode | Image | Build Step | When to Use |
|------|-------|------------|-------------|
| **Default** | `rocm/atom-dev:vllm-latest` | **Skip** Step 2 (ATOM/aiter pre-installed) | Normal benchmarking — fastest setup |
| **Custom Docker** | User-specified image | **Run** Step 2 (install latest aiter + ATOM from source) | Testing a specific vLLM/ROCm base image |

- **Default mode** uses the official pre-built image from [rocm/atom-dev Docker Hub](https://hub.docker.com/r/rocm/atom-dev/tags?name=vllm). It ships with aiter, ATOM, and vLLM already installed, so you go straight from Step 1 → Step 3.
- **Custom Docker mode** is activated when the user explicitly provides a docker image (e.g. `rocm/vllm-private:preview_xxx` or `rocm/pytorch-private:xxx`). In this mode, after launching the container you must run Step 2 to build and install the latest aiter and ATOM from the user's local source trees.

## Benchmark Tools (bundled)

The benchmark client scripts are **bundled with this skill** so the workflow is fully self-contained — no need to find or copy files from other machines.

| File | Purpose |
|------|---------|
| `benchmark_serving.py` | Main benchmark client — sends requests to vLLM and collects latency/throughput metrics |
| `backend_request_func.py` | Async HTTP request functions for various backends (vllm, tgi, openai, etc.) |
| `benchmark_utils.py` | Helper to convert results to PyTorch benchmark format |

These files live alongside this `SKILL.md` in the skill directory. **Step 1.5** deploys them into the container.

## Accuracy Evaluation Tasks

Default `lm_eval` tasks per model. The agent can adjust tasks based on user request.

| Model | TP | Default Tasks | Notes |
|-------|-----|--------------|-------|
| DeepSeek-R1-0528 | 8 | `gsm8k` | Math reasoning |
| DeepSeek-R1-0528-MXFP4 | 8 | `gsm8k` | Compare with FP8 baseline |
| Kimi-K2-Thinking-MXFP4 | 8 | `gsm8k` | Each TP gets separate eval |
| Kimi-K2-Thinking-MXFP4 | 4 | `gsm8k` | Each TP gets separate eval |
| gpt-oss-120b | 1 | `gsm8k` | MXFP4 quantized |
| Qwen3.5-397B-A17B-FP8 | 8 | `gsm8k` | Requires `ATOM_DISABLE_VLLM_PLUGIN_ATTENTION=1` |

> **Prerequisite:** `lm_eval` must be installed inside the container. If not present, run: `pip install lm-eval`

## Workflow Steps

Steps 1 and 1.5 run for every benchmark case in Step 3 (fresh container each run). Step 2 is skipped in default mode and runs per-case in custom mode. Steps 4-5 run once after all benchmark cases complete.

### Step 1: Launch Container (per benchmark case)

**Default mode** (recommended — no build needed):

```bash
# === launch_docker.sh (default mode) ===
IMAGE="docker.io/rocm/atom-dev:vllm-latest"
CONTAINER_NAME="vllm_benchmark_$(date +%Y%m%d)"

# Always pull latest image from remote
podman pull --storage-opt ignore_chown_errors=true "$IMAGE"

podman run -it \
    --name ${CONTAINER_NAME} \
    --device=/dev/kfd \
    --device=/dev/dri \
    --group-add video \
    --network host \
    --shm-size=16G \
    -v ${HOST_HOME}:${WORK_DIR} \
    -v /shared/data/amd_int/models:/models \
    "$IMAGE" \
    /bin/bash
```

**Custom Docker mode** (when user specifies an image):

```bash
# === launch_docker.sh (custom docker mode) ===
# Replace with the user-specified image
IMAGE="<user-specified-image>"
# e.g. IMAGE="docker.io/rocm/vllm-private:preview_0.17.0_rocm7.2.1RC5_build78_20260306"
# e.g. IMAGE="docker.io/rocm/vllm-dev:nightly_main_20260118"
# e.g. IMAGE="docker.io/rocm/pytorch-private:81_ubuntu24.04_py3.13_pytorch_release-2.9_rocprofiler"
CONTAINER_NAME="vllm_benchmark_$(date +%Y%m%d)"

# Always pull latest image from remote
podman pull --storage-opt ignore_chown_errors=true "$IMAGE"

podman run -it \
    --name ${CONTAINER_NAME} \
    --device=/dev/kfd \
    --device=/dev/dri \
    --group-add video \
    --network host \
    --shm-size=16G \
    -v ${HOST_HOME}:${WORK_DIR} \
    -v /shared/data/amd_int/models:/models \
    "$IMAGE" \
    /bin/bash
```

> **Important:** Use short-lived containers for each benchmark case and remove them after the case completes. Container persistence is intentionally disabled in this workflow mode.

After launch, find container ID: `podman ps`

### Step 1.5: Deploy Benchmark Tools (per benchmark case, after container launch)

Copy the bundled benchmark scripts into the container. The agent should read the 3 Python files from the skill directory and write them into `$WORK_DIR/bench_serving/` inside the container.

```bash
# === deploy_bench_tools.sh (run inside container) ===
BENCH_DIR=$WORK_DIR/bench_serving
mkdir -p $BENCH_DIR

# The agent writes these files from the skill directory:
#   benchmark_serving.py      → $BENCH_DIR/benchmark_serving.py
#   backend_request_func.py   → $BENCH_DIR/backend_request_func.py
#   benchmark_utils.py        → $BENCH_DIR/benchmark_utils.py
#
# Use: podman cp, or podman exec ... cat > ..., or write via the IDE.
# Example with podman cp (from host):
SKILL_DIR="<path-to-this-skill-directory>"  # e.g. ~/.cursor/skills/llm-benchmark-workflow
CONTAINER_ID=$(podman ps -q --filter name=benchmark)

podman cp ${SKILL_DIR}/benchmark_serving.py      ${CONTAINER_ID}:${BENCH_DIR}/benchmark_serving.py
podman cp ${SKILL_DIR}/backend_request_func.py   ${CONTAINER_ID}:${BENCH_DIR}/backend_request_func.py
podman cp ${SKILL_DIR}/benchmark_utils.py        ${CONTAINER_ID}:${BENCH_DIR}/benchmark_utils.py
```

> **Agent instructions:** The 3 Python files (`benchmark_serving.py`, `backend_request_func.py`, `benchmark_utils.py`) are located in the same directory as this SKILL.md file. Read them and deploy into the container. If `podman cp` is not available or the container uses a volume mount that includes the skill directory, you can also symlink or copy via `podman exec`.

**Verify deployment:**

```bash
podman exec <container_id> ls -la $WORK_DIR/bench_serving/
# Should show: benchmark_serving.py, backend_request_func.py, benchmark_utils.py
```

**Install lm_eval** (both default and custom mode):

```bash
# === install lm_eval (run inside container, per benchmark case) ===
pip install lm-eval
```

### Step 2: Build ATOM Stack (Custom Docker mode ONLY — skip for default mode)

This step is **only needed when using a custom docker image**. The default `rocm/atom-dev:vllm-latest` image already has aiter and ATOM pre-installed.

```bash
# === build.sh (run inside container, ONLY for custom docker mode) ===
export MAX_JOBS=$(nproc)
export PYTORCH_ROCM_ARCH="gfx950"
export CCACHE_DIR=$WORK_DIR/.ccache
export CCACHE_MAXSIZE=20G
if command -v ccache &>/dev/null; then
    export PATH="/usr/lib/ccache:$PATH"
    export CMAKE_CXX_COMPILER_LAUNCHER=ccache
    export CMAKE_C_COMPILER_LAUNCHER=ccache
fi

# 1) Reinstall aiter (latest from source) with prebuilt kernels
rm -rf $WORK_DIR/aiter/aiter/jit/build/
rm -f $WORK_DIR/aiter/aiter/jit/*.so
pip uninstall -y aiter
pip uninstall -y amd-aiter
cd $WORK_DIR/aiter
pip install -r requirements.txt
PREBUILD_KERNELS=1 GPU_ARCHS="gfx950" python3 setup.py develop

# 2) Install fastsafetensors
pip install git+https://github.com/foundation-model-stack/fastsafetensors.git

# 3) Install ATOM (latest from source)
cd $WORK_DIR/ATOM
pip install -e . 2>&1 | tee build.log

# 4) Install lm_eval for accuracy validation
pip install lm-eval
```

**`PREBUILD_KERNELS` levels:**

| Level | What gets prebuilt | Use case |
|-------|-------------------|----------|
| `0` | Nothing (JIT only) | Development / debugging |
| `1` | Core kernels (GEMM, MoE, MHA, tuned CSVs) | **Benchmarking (default, recommended)** |
| `2` | Inference kernels (excludes backward/tune) | Inference-only prebuild |
| `3` | MHA kernels only | Targeted MHA testing |

> **Build time:** `PREBUILD_KERNELS=1` takes ~30-60 minutes on MI355 depending on `MAX_JOBS`. The prebuilt `.so` files are cached in `$WORK_DIR/aiter/aiter/jit/build/` — subsequent runs reuse them unless cleared.

### Step 3: Automated Per-Model + Per-Concurrency Loop (new container each case)

This step runs **automatically for all available models** in sequence. For each `(model, ISL/OSL, concurrency)` case it:
1. Launches a new container
2. Deploys benchmark tools + installs runtime deps in that container
3. Starts vLLM serve in background
4. Polls health endpoint until ready (auto-retry, no manual intervention)
5. Runs accuracy validation (`lm_eval`) once per model+TP (first successful case only)
6. Runs warmup + one benchmark case
7. Stops vLLM and removes the container

The agent should execute this as a single host-side orchestration script that launches/removes containers per case. No manual model selection needed.

```bash
#!/bin/bash
# === run_all_benchmarks.sh (host orchestrator) ===
# Fully automated: iterates all models and launches one fresh container per benchmark case.

WORK_DIR=${WORK_DIR:-/home/$(whoami)}
BENCHMARK_ROOT=$WORK_DIR/benchmark_results_$(date +%Y%m%d)
EVAL_DIR=${BENCHMARK_ROOT}/accuracy_eval
PORT=8000
HEALTH_URL="http://localhost:${PORT}/health"
HEALTH_TIMEOUT=2400   # 40 minutes max wait for model loading
HEALTH_INTERVAL=30    # poll every 30 seconds

ISL_OSL_PAIRS="1024:1024 1024:8192 8192:1024"
CONCURRENCY_LIST="${CONCURRENCY:-4 8 16 32 64 128}"

mkdir -p ${EVAL_DIR}

# --- Model registry: model_path|log_subdir|result_prefix|tp|eval_tasks ---
# Same model with different TP = separate entries (separate eval, separate results)
MODELS=(
    "/models/DeepSeek-R1-0528|ds_fp8_result|ds_fp8_result|8|gsm8k"
    "/models/DeepSeek-R1-0528-MXFP4|ds_fp4_result|ds_fp4_result|8|gsm8k"
    "/models/Kimi-K2-Thinking-MXFP4|kimi_k2_fp4_result|kimi_k2_fp4_result|8|gsm8k"
    "/models/Kimi-K2-Thinking-MXFP4|kimi_k2_fp4_tp4_result|kimi_k2_fp4_tp4_result|4|gsm8k"
    "/models/gpt-oss-120b|gpt_oss_120b_tp1_result|gpt_oss_120b_tp1_result|1|gsm8k"
    "/models/Qwen3.5-397B-A17B-FP8|qwen3_5_fp8_result|qwen3_5_fp8_result|8|gsm8k"
)

# Track which model+TP combos have already been accuracy-evaluated
EVAL_DONE_MODELS=""

kill_gpu_services() {
    echo ">>> Killing all GPU services..."
    pkill -f "vllm serve" 2>/dev/null
    pkill -f "python -m atom" 2>/dev/null
    pkill -f "torchrun" 2>/dev/null
    sleep 5
    if command -v rocm-smi &>/dev/null; then
        rocm-smi --showpids 2>/dev/null || true
    fi
}

wait_for_health() {
    local elapsed=0
    echo ">>> Waiting for health check at ${HEALTH_URL} (timeout=${HEALTH_TIMEOUT}s)..."
    while [ $elapsed -lt $HEALTH_TIMEOUT ]; do
        local code=$(curl -s -o /dev/null -w '%{http_code}' "$HEALTH_URL" 2>/dev/null || echo "000")
        if [ "$code" = "200" ]; then
            echo ">>> Health check passed (${elapsed}s elapsed)"
            return 0
        fi
        sleep $HEALTH_INTERVAL
        elapsed=$((elapsed + HEALTH_INTERVAL))
        echo "    ... still waiting (${elapsed}s / ${HEALTH_TIMEOUT}s, last status=${code})"
    done
    echo ">>> ERROR: Health check timed out after ${HEALTH_TIMEOUT}s"
    return 1
}

TOTAL_MODELS=${#MODELS[@]}
COMPLETED=0
SKIPPED=0
FAILED=0

for MODEL_ENTRY in "${MODELS[@]}"; do
    IFS='|' read -r model_path log_subdir result_prefix tp eval_tasks <<< "$MODEL_ENTRY"
    MODEL_NAME=$(basename $model_path)
    log_dir=${BENCHMARK_ROOT}/${log_subdir}

    echo ""
    echo "################################################################"
    echo "# MODEL: ${MODEL_NAME} (TP=${tp})"
    echo "# $(date)"
    echo "################################################################"

    # --- Check model weights exist ---
    if [ ! -d "$model_path" ]; then
        echo ">>> SKIP: Model weights not found at ${model_path}"
        SKIPPED=$((SKIPPED + 1))
        continue
    fi

    # --- Phase 1: Kill existing services and start vLLM serve ---
    kill_gpu_services

    export SAFETENSORS_FAST_GPU=1
    export VLLM_ROCM_USE_AITER=1
    export VLLM_RPC_TIMEOUT=1800000
    export AITER_QUICK_REDUCE_QUANTIZATION=INT4
    export ATOM_ENABLE_QK_NORM_ROPE_CACHE_QUANT_FUSION=1
    unset ATOM_DISABLE_VLLM_PLUGIN_ATTENTION
    if [ "${MODEL_NAME}" = "Qwen3.5-397B-A17B-FP8" ]; then
        export ATOM_DISABLE_VLLM_PLUGIN_ATTENTION=1
        echo ">>> Model-specific env enabled: ATOM_DISABLE_VLLM_PLUGIN_ATTENTION=1"
    fi
    export VLLM_CACHE_ROOT=/root/.cache/vllm
    export TORCHINDUCTOR_CACHE_DIR=/root/.cache/inductor
    rm -rf /root/.cache/

    echo ">>> Starting vLLM serve for ${MODEL_NAME} (TP=${tp})..."
    # cd /tmp to avoid Python importing host-mounted 'aiter' directory as namespace package
    # (which shadows the properly installed aiter in the container)
    cd /tmp
    vllm serve $model_path \
        --host localhost \
        --port $PORT \
        --tensor-parallel-size $tp \
        --trust-remote-code \
        --gpu_memory_utilization 0.9 \
        --async-scheduling \
        --load-format fastsafetensors \
        --compilation-config '{"cudagraph_mode": "FULL_AND_PIECEWISE"}' \
        --kv-cache-dtype fp8 \
        --max-num-batched-tokens 16384 \
        --max-model-len 16384 \
        --no-enable-prefix-caching \
        > ${BENCHMARK_ROOT}/${MODEL_NAME}_tp${tp}_serve.log 2>&1 &
    SERVE_PID=$!
    echo ">>> vLLM serve PID: ${SERVE_PID}"

    # --- Phase 2: Wait for health ---
    if ! wait_for_health; then
        echo ">>> FAILED: ${MODEL_NAME} — server did not become healthy, skipping"
        kill $SERVE_PID 2>/dev/null; kill_gpu_services
        FAILED=$((FAILED + 1))
        continue
    fi

    # --- Phase 3: Accuracy validation (non-blocking — log warnings, don't stop) ---
    # Dedup key = model_path@tp (same model with different TP needs separate eval)
    EVAL_KEY="${model_path}@tp${tp}"
    if echo "$EVAL_DONE_MODELS" | grep -qF "|${EVAL_KEY}|"; then
        echo ">>> SKIP accuracy eval: ${MODEL_NAME} TP=${tp} already evaluated, reusing results"
    elif command -v lm_eval &>/dev/null; then
        echo ">>> Running accuracy validation (lm_eval) for ${MODEL_NAME} (TP=${tp})..."
        lm_eval --model local-completions \
            --model_args model=${model_path},base_url=http://localhost:${PORT}/v1/completions,num_concurrent=16,max_retries=3,tokenized_requests=False,trust_remote_code=True \
            --tasks ${eval_tasks} \
            --num_fewshot 3 \
            --output_path ${EVAL_DIR}/${MODEL_NAME}_tp${tp}_lm_eval.json \
            2>&1 | tee ${EVAL_DIR}/${MODEL_NAME}_tp${tp}_lm_eval.log || \
            echo ">>> WARNING: lm_eval failed for ${MODEL_NAME}, continuing to benchmark..."
        EVAL_DONE_MODELS="${EVAL_DONE_MODELS}|${EVAL_KEY}|"
    else
        echo ">>> WARNING: lm_eval not installed, skipping accuracy validation"
    fi

    # --- Phase 4: Warmup + Benchmark sweep ---
    mkdir -p ${log_dir}

    echo ">>> Warmup: sending 2 requests to prime CUDA graphs and caches..."
    python $WORK_DIR/bench_serving/benchmark_serving.py \
        --model=$model_path --backend=vllm --base-url=http://localhost:$PORT \
        --trust-remote-code \
        --dataset-name=random \
        --random-input-len=1024 --random-output-len=128 \
        --random-range-ratio 0.8 \
        --num-prompts=2 \
        --max-concurrency=2 \
        --request-rate=inf --ignore-eos \
        --percentile-metrics="ttft,tpot,itl,e2el" > /dev/null 2>&1 || true
    echo ">>> Warmup complete"

    echo ">>> Starting benchmark sweep for ${MODEL_NAME} (TP=${tp})..."

    for PAIR in $ISL_OSL_PAIRS; do
        ISL=${PAIR%%:*}
        OSL=${PAIR##*:}
        for CONCURRENCY in $CONCURRENCY_LIST; do
            NUM_PROMPTS=$((CONCURRENCY * 10))
            echo "========== [${MODEL_NAME}] ISL=${ISL} OSL=${OSL} C=${CONCURRENCY} =========="
            NUM_WARMUPS=$((CONCURRENCY * 2))
            python $WORK_DIR/bench_serving/benchmark_serving.py \
                --model=$model_path --backend=vllm --base-url=http://localhost:$PORT \
                --trust-remote-code \
                --dataset-name=random \
                --random-input-len=${ISL} --random-output-len=${OSL} \
                --random-range-ratio 0.8 \
                --num-prompts=${NUM_PROMPTS} \
                --num-warmups=${NUM_WARMUPS} \
                --max-concurrency=${CONCURRENCY} \
                --request-rate=inf --ignore-eos \
                --save-result --result-dir=${log_dir} \
                --result-filename=${result_prefix}_isl${ISL}_osl${OSL}_c${CONCURRENCY}.json \
                --percentile-metrics="ttft,tpot,itl,e2el" || \
                echo ">>> WARNING: benchmark failed for ISL=${ISL} OSL=${OSL} C=${CONCURRENCY}"
        done
    done

    # --- Phase 5: Stop vLLM serve ---
    echo ">>> Benchmark sweep finished for ${MODEL_NAME}, stopping vLLM serve..."
    kill $SERVE_PID 2>/dev/null
    kill_gpu_services
    COMPLETED=$((COMPLETED + 1))

    RESULT_COUNT=$(ls -1 ${log_dir}/*.json 2>/dev/null | wc -l)
    echo ">>> ${MODEL_NAME} done: ${RESULT_COUNT} result files in ${log_dir}"
done

echo ""
echo "################################################################"
echo "# ALL MODELS COMPLETE"
echo "# Completed: ${COMPLETED} / ${TOTAL_MODELS}"
echo "# Skipped (missing weights): ${SKIPPED}"
echo "# Failed (server error): ${FAILED}"
echo "# Results: ${BENCHMARK_ROOT}"
echo "# $(date)"
echo "################################################################"
```

**Default sweep per model:** 3 ISL/OSL pairs × 6 Concurrency = 18 tests (each test in a fresh container)

**Estimated total time:** higher than persistent-container mode due to per-case container startup + dependency install overhead.

**Monitor progress** (from host or another terminal):

```bash
podman exec <container_id> bash -c 'ls -1 $WORK_DIR/benchmark_results_$(date +%Y%m%d)/*/*.json 2>/dev/null | wc -l'
podman exec <container_id> bash -c 'ps aux | grep -E "vllm|benchmark_serving" | grep -v grep'
```

### Step 4: Generate Summary with Accuracy + Performance (auto, after all models complete)

The summary xlsx uses a **standardized table format** with one sheet per model configuration:

**Required columns (in order):**

| Column | Description |
|--------|-------------|
| TP | Tensor parallel size (merged for all rows of same model) |
| ISL/OSL | Input/Output sequence length label: `1K / 1K`, `1K / 8K`, `8K / 1K` (merged per group) |
| Concurrency | Max concurrent requests: 4, 8, 16, 32, 64, 128 |
| Num Prompts | Total prompts = Concurrency × 10 |
| mean TTFT (ms) | Mean time to first token |
| mean TPOT (ms) | Mean time per output token |
| mean E2EL (ms) | Mean end-to-end latency |
| Output TPUT (tok/s) | Output token throughput |
| Total TPUT (tok/s) | Total token throughput (input + output) from `total_token_throughput` field |
| Per-GPU TPUT (tok/s) | Single GPU throughput = round(Output TPUT / TP). Rounded to integer. |

**Formatting rules:**
- **TP column**: merged across all 18 rows (3 ISL/OSL × 6 concurrency)
- **ISL/OSL column**: merged across each group of 6 concurrency rows
- **Header row**: bold text, light blue fill (`#D9E2F3`), centered, with line breaks in multi-line headers
- **Data cells**: centered, thin borders
- **One sheet per model configuration** (same model with different TP = separate sheets)
- **Last sheet**: `Accuracy (GSM8K)` with columns: Model, TP, GSM8K Flexible-Extract, GSM8K Strict-Match

```python
import json, os, glob
from datetime import date
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

WORK_DIR = os.environ.get("WORK_DIR", os.path.expanduser("~"))
BENCHMARK_ROOT = os.path.join(WORK_DIR, f"benchmark_results_{date.today().strftime('%Y%m%d')}")
OUT = os.path.join(BENCHMARK_ROOT, f"benchmark_summary_{date.today().strftime('%Y%m%d')}.xlsx")
EVAL_DIR = os.path.join(BENCHMARK_ROOT, "accuracy_eval")

# --- Model registry: (sheet_name, result_subdir, tp) ---
MODELS = [
    ("DeepSeek-R1-0528-FP8",          "ds_fp8_result",            8),
    ("DeepSeek-R1-0528-MXFP4",        "ds_fp4_result",            8),
    ("Kimi-K2-Thinking-MXFP4-TP8",    "kimi_k2_fp4_result",       8),
    ("Kimi-K2-Thinking-MXFP4-TP4",    "kimi_k2_fp4_tp4_result",   4),
    ("gpt-oss-120b-TP1",              "gpt_oss_120b_tp1_result",  1),
    ("Qwen3.5-397B-A17B-FP8",         "qwen3_5_fp8_result",       8),
]

ISL_OSL = [("1K / 1K", 1024, 1024), ("1K / 8K", 1024, 8192), ("8K / 1K", 8192, 1024)]
CONCS = [4, 8, 16, 32, 64, 128]

# --- Styles ---
header_font = Font(bold=True, size=11)
header_fill = PatternFill(start_color="D9E2F3", end_color="D9E2F3", fill_type="solid")
data_font = Font(size=10)
thin_border = Border(
    left=Side(style="thin"), right=Side(style="thin"),
    top=Side(style="thin"), bottom=Side(style="thin"),
)
center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

HEADERS = [
    "TP", "ISL/OSL", "Concurrency", "Num Prompts",
    "mean\nTTFT\n(ms)", "mean\nTPOT\n(ms)", "mean\nE2EL\n(ms)",
    "Output\nTPUT\n(tok/s)", "Total\nTPUT\n(tok/s)", "Per-GPU\nTPUT\n(tok/s)",
]
COL_WIDTHS = [8, 10, 14, 10, 12, 12, 12, 12, 12, 12]

def load_result(subdir, isl, osl, c):
    prefix = subdir.replace("_result", "")
    fname = f"{prefix}_result_isl{isl}_osl{osl}_c{c}.json"
    fpath = os.path.join(BENCHMARK_ROOT, subdir, fname)
    if os.path.exists(fpath):
        with open(fpath) as f:
            return json.load(f)
    return None

wb = Workbook()
first_sheet = True

for model_name, subdir, tp in MODELS:
    if first_sheet:
        ws = wb.active
        ws.title = model_name[:31]
        first_sheet = False
    else:
        ws = wb.create_sheet(title=model_name[:31])

    for ci, w in enumerate(COL_WIDTHS):
        ws.column_dimensions[get_column_letter(ci + 1)].width = w

    # Header row
    for ci, h in enumerate(HEADERS, 1):
        cell = ws.cell(row=1, column=ci, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = center_align
        cell.border = thin_border

    row_idx = 2
    tp_start_row = row_idx

    for isl_label, isl, osl in ISL_OSL:
        isl_start_row = row_idx
        for c in CONCS:
            data = load_result(subdir, isl, osl, c)
            num_prompts = c * 10

            ws.cell(row=row_idx, column=1, value=tp)
            ws.cell(row=row_idx, column=2, value=isl_label)
            ws.cell(row=row_idx, column=3, value=c)
            ws.cell(row=row_idx, column=4, value=num_prompts)

            if data:
                ws.cell(row=row_idx, column=5, value=round(data.get("mean_ttft_ms", 0), 1))
                ws.cell(row=row_idx, column=6, value=round(data.get("mean_tpot_ms", 0), 1))
                ws.cell(row=row_idx, column=7, value=round(data.get("mean_e2el_ms", 0), 1))
                ws.cell(row=row_idx, column=8, value=round(data.get("output_throughput", 0), 1))
                total_tput = data.get("total_token_throughput", 0)
                if not total_tput:
                    ti = data.get("total_input_tokens", 0) or 0
                    to = data.get("total_output_tokens", 0) or 0
                    dur = data.get("duration", 1) or 1
                    total_tput = (ti + to) / dur
                ws.cell(row=row_idx, column=9, value=round(total_tput, 1))
                per_gpu = round(data.get("output_throughput", 0) / tp)
                ws.cell(row=row_idx, column=10, value=per_gpu)
            else:
                for col in range(5, 11):
                    ws.cell(row=row_idx, column=col, value="N/A")

            for col in range(1, 11):
                cell = ws.cell(row=row_idx, column=col)
                cell.font = data_font
                cell.alignment = center_align
                cell.border = thin_border

            row_idx += 1

        # Merge ISL/OSL cells for this group
        if row_idx - isl_start_row > 1:
            ws.merge_cells(start_row=isl_start_row, start_column=2,
                           end_row=row_idx - 1, end_column=2)

    # Merge TP cells for entire model block
    if row_idx - tp_start_row > 1:
        ws.merge_cells(start_row=tp_start_row, start_column=1,
                       end_row=row_idx - 1, end_column=1)

# --- Accuracy sheet ---
ws = wb.create_sheet(title="Accuracy (GSM8K)")
acc_headers = ["Model", "TP", "GSM8K Flexible-Extract", "GSM8K Strict-Match"]
for ci, h in enumerate(acc_headers, 1):
    cell = ws.cell(row=1, column=ci, value=h)
    cell.font = header_font
    cell.fill = header_fill
    cell.alignment = center_align
    cell.border = thin_border

# Load accuracy from lm_eval log files
for ri, (model_name, subdir, tp) in enumerate(MODELS, 2):
    ws.cell(row=ri, column=1, value=model_name).border = thin_border
    ws.cell(row=ri, column=2, value=tp).border = thin_border
    # Parse accuracy from lm_eval logs (grep for exact_match scores)
    # Agent should fill these values from the actual lm_eval results
    for ci in [3, 4]:
        ws.cell(row=ri, column=ci).number_format = "0.00%"
        ws.cell(row=ri, column=ci).border = thin_border

ws.column_dimensions["A"].width = 32
ws.column_dimensions["B"].width = 8
ws.column_dimensions["C"].width = 22
ws.column_dimensions["D"].width = 20

wb.save(OUT)
print(f"Saved: {OUT}")
```

Output: `benchmark_summary_YYYYMMDD.xlsx` with one sheet per model configuration plus an `Accuracy (GSM8K)` sheet. Each model sheet contains 18 data rows (3 ISL/OSL × 6 concurrency) with merged TP and ISL/OSL cells.

### Step 5: Performance Comparison (auto, optional)

Compare the current benchmark results against a previous run to detect performance regressions or improvements. The script auto-discovers the two most recent `benchmark_summary_*.xlsx` files, or you can specify paths manually.

**Metric interpretation:**
- **TTFT, TPOT, E2EL** (latency) — lower is better; positive delta% = regression
- **Output TPUT, Total TPUT** (throughput) — higher is better; negative delta% = regression

**Threshold:** Changes exceeding **±5%** are flagged. Adjust `THRESHOLD` in the script as needed.

```python
import os, glob, re
from datetime import date
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

WORK_DIR = os.environ.get("WORK_DIR", os.path.expanduser("~"))
THRESHOLD = 0.05  # 5% threshold for flagging changes

# --- Auto-discover the two most recent benchmark summaries ---
pattern = os.path.join(WORK_DIR, "benchmark_results_*", "benchmark_summary_*.xlsx")
all_summaries = sorted(glob.glob(pattern))
if len(all_summaries) < 2:
    print(f"ERROR: Need at least 2 benchmark summaries to compare. Found: {len(all_summaries)}")
    print("Available:", all_summaries)
    raise SystemExit(1)

baseline_path = all_summaries[-2]
current_path = all_summaries[-1]
print(f"Baseline: {baseline_path}")
print(f"Current:  {current_path}")

baseline_date = re.search(r"(\d{8})", os.path.basename(baseline_path)).group(1)
current_date = re.search(r"(\d{8})", os.path.basename(current_path)).group(1)

# --- Latency metrics (lower is better) vs throughput metrics (higher is better) ---
latency_cols = {"mean TTFT (ms)", "mean TPOT (ms)", "mean E2EL (ms)"}
throughput_cols = {"Output TPUT (tok/s)", "Total TPUT (tok/s)"}
metric_cols = latency_cols | throughput_cols

def load_summary(path):
    """Load all sheets into {sheet_name: {(isl_osl, concurrency): {metric: value}}}"""
    wb = load_workbook(path, read_only=True)
    data = {}
    for ws in wb.worksheets:
        header = [cell.value for cell in next(ws.iter_rows(min_row=1, max_row=1))]
        sheet_data = {}
        for row in ws.iter_rows(min_row=2, values_only=True):
            row_dict = dict(zip(header, row))
            key = (row_dict.get("ISL/OSL"), row_dict.get("Concurrency"))
            sheet_data[key] = row_dict
        data[ws.title] = sheet_data
    wb.close()
    return data

baseline = load_summary(baseline_path)
current = load_summary(current_path)

# --- Build comparison workbook ---
red_fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
red_font = Font(color="9C0006", bold=True)
green_fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
green_font = Font(color="006100", bold=True)

comp_wb = Workbook()
comp_wb.remove(comp_wb.active)

summary_lines = []  # for console output

all_models = sorted(set(list(baseline.keys()) + list(current.keys())))
for model in all_models:
    ws = comp_wb.create_sheet(title=model[:31])
    ws.append(["ISL/OSL", "Concurrency",
               f"TTFT base ({baseline_date})", f"TTFT curr ({current_date})", "TTFT Δ%",
               f"TPOT base ({baseline_date})", f"TPOT curr ({current_date})", "TPOT Δ%",
               f"E2EL base ({baseline_date})", f"E2EL curr ({current_date})", "E2EL Δ%",
               f"OutTPUT base ({baseline_date})", f"OutTPUT curr ({current_date})", "OutTPUT Δ%",
               f"TotalTPUT base ({baseline_date})", f"TotalTPUT curr ({current_date})", "TotalTPUT Δ%"])

    base_sheet = baseline.get(model, {})
    curr_sheet = current.get(model, {})
    all_keys = sorted(set(list(base_sheet.keys()) + list(curr_sheet.keys())))

    model_regressions = []
    model_improvements = []

    for key in all_keys:
        isl_osl, conc = key
        b = base_sheet.get(key, {})
        c = curr_sheet.get(key, {})
        row_data = [isl_osl, conc]

        for metric_name, short_name in [
            ("mean TTFT (ms)", "TTFT"), ("mean TPOT (ms)", "TPOT"), ("mean E2EL (ms)", "E2EL"),
            ("Output TPUT (tok/s)", "OutTPUT"), ("Total TPUT (tok/s)", "TotalTPUT"),
        ]:
            bv = b.get(metric_name)
            cv = c.get(metric_name)
            if isinstance(bv, str) or isinstance(cv, str) or bv is None or cv is None:
                row_data.extend([bv, cv, "N/A"])
                continue

            if bv == 0:
                delta_pct = 0.0
            else:
                delta_pct = (cv - bv) / abs(bv)

            row_data.extend([bv, cv, round(delta_pct * 100, 2)])

            is_latency = metric_name in latency_cols
            is_regression = (delta_pct > THRESHOLD) if is_latency else (delta_pct < -THRESHOLD)
            is_improvement = (delta_pct < -THRESHOLD) if is_latency else (delta_pct > THRESHOLD)

            if is_regression:
                model_regressions.append(
                    f"  ⚠ {short_name} @ {isl_osl} c={conc}: "
                    f"{bv} → {cv} ({delta_pct*100:+.1f}%)")
            elif is_improvement:
                model_improvements.append(
                    f"  ✓ {short_name} @ {isl_osl} c={conc}: "
                    f"{bv} → {cv} ({delta_pct*100:+.1f}%)")

        ws.append(row_data)

        # Apply conditional formatting to delta% columns (cols 5,8,11,14,17 → 0-indexed 4,7,10,13,16)
        row_idx = ws.max_row
        for col_offset, metric_name in [(4, "mean TTFT (ms)"), (7, "mean TPOT (ms)"),
                                         (10, "mean E2EL (ms)"), (13, "Output TPUT (tok/s)"),
                                         (16, "Total TPUT (tok/s)")]:
            cell = ws.cell(row=row_idx, column=col_offset + 1)
            if not isinstance(cell.value, (int, float)):
                continue
            pct = cell.value / 100.0
            is_latency = metric_name in latency_cols
            if (is_latency and pct > THRESHOLD) or (not is_latency and pct < -THRESHOLD):
                cell.fill = red_fill
                cell.font = red_font
            elif (is_latency and pct < -THRESHOLD) or (not is_latency and pct > THRESHOLD):
                cell.fill = green_fill
                cell.font = green_font

    summary_lines.append(f"\n{'='*60}")
    summary_lines.append(f"Model: {model}")
    summary_lines.append(f"{'='*60}")
    if model_regressions:
        summary_lines.append(f"REGRESSIONS ({len(model_regressions)}):")
        summary_lines.extend(model_regressions)
    if model_improvements:
        summary_lines.append(f"IMPROVEMENTS ({len(model_improvements)}):")
        summary_lines.extend(model_improvements)
    if not model_regressions and not model_improvements:
        summary_lines.append("No significant changes (within ±5% threshold)")

# --- Save comparison report ---
comp_dir = os.path.join(WORK_DIR, f"benchmark_results_{current_date}")
comp_path = os.path.join(comp_dir, f"benchmark_comparison_{baseline_date}_vs_{current_date}.xlsx")
comp_wb.save(comp_path)

# --- Console summary ---
print(f"\n{'#'*60}")
print(f"# Performance Comparison: {baseline_date} vs {current_date}")
print(f"# Threshold: ±{THRESHOLD*100:.0f}%")
print(f"{'#'*60}")
for line in summary_lines:
    print(line)
print(f"\nComparison report saved to: {comp_path}")
```

**Output:**
- `benchmark_comparison_YYYYMMDD_vs_YYYYMMDD.xlsx` — one sheet per model, with baseline/current values and delta% for each metric. Regression cells highlighted red, improvement cells highlighted green.
- Console summary listing all regressions and improvements exceeding the threshold.

**Manual override:** To compare two specific runs instead of auto-discovering, set `baseline_path` and `current_path` directly:

```python
baseline_path = os.path.join(WORK_DIR, "benchmark_results_20260315/benchmark_summary_20260315.xlsx")
current_path = os.path.join(WORK_DIR, "benchmark_results_20260318/benchmark_summary_20260318.xlsx")
```

## Full Automated Execution Order

The entire workflow runs unattended after the user triggers it. **No manual intervention required** (except model weight downloads).

**Default mode** (using `rocm/atom-dev:vllm-latest`, fresh-container per case):

```
0. Validate model weights       (auto — skip missing models with warning)
1. For each benchmark case: launch a fresh container (Step 1)
2. Deploy tools + install lm_eval in that container (Step 1.5)
3. SKIP Step 2 in default mode
4. Run one benchmark case in the container (Step 3)
   For each available model / ISL-OSL / concurrency:
     → Start vLLM serve → Poll health until 200
     → Accuracy eval once per model+TP (log only, don't stop)
     → Warmup + one benchmark case
     → Stop vLLM serve and remove the container
4. Generate summary xlsx         (Step 4 — auto, after all models)
5. Performance comparison        (Step 5 — auto, if previous run exists)
```

**Custom Docker mode** (user-specified image, fresh-container per case):

```
0. Validate model weights       (auto — skip missing models with warning)
1. For each benchmark case: launch a fresh container (Step 1)
1.5 Deploy benchmark tools       (Step 1.5 — auto-copy bundled scripts + install lm_eval)
2. Build ATOM stack              (Step 2 — per case in custom image mode)
3. Run one benchmark case        (Step 3 — single case per container)
   For each available model / ISL-OSL / concurrency:
     → Start vLLM serve → Poll health until 200
     → Accuracy eval once per model+TP (log only, don't stop)
     → Warmup + one benchmark case
     → Stop vLLM serve and remove the container
4. Generate summary xlsx         (Step 4 — auto, after all models)
5. Performance comparison        (Step 5 — auto, if previous run exists)
```

Estimated total time depends on per-case container startup/install overhead; expect longer runtime than persistent-container mode.

For profiling (GPU trace capture), see the `llm-profile-workflow` skill.

## Troubleshooting

| Problem | Cause | Fix |
|---------|-------|-----|
| `RuntimeError: tensor size mismatch` during model load | ATOM weight loader bug | Check `atom/model_ops/linear.py`; may need code fix |
| TTFT anomalously high on first test | CUDA graph compilation on cold start | Warmup step (Phase 4) should handle this; if still high, increase warmup prompts |
| Container exits during heavy tests | OOM on 8K/8K c=64 | Reduce `--gpu_memory_utilization`, or run that config separately |
| `transformers` version conflict | ATOM >=5 vs vLLM <5 | Safe to ignore for benchmarking |
| JIT compilation hangs | Stale lock file | Clear `$WORK_DIR/aiter/aiter/jit/build/` and `*.so` |
| Health check non-200 | Model still loading | Wait and retry; `ps aux | grep vllm` to confirm alive |
| Model weights not found at `/models/` | Weights missing or wrong mount path | Run Model Weights Validation; ask user for correct path or download |
| `lm_eval` command not found | Not installed in container | `pip install lm-eval` inside container |
| `lm_eval` connection refused | vllm serve not ready or wrong port | Verify health check returns 200 before running lm_eval |
| `lm_eval` accuracy unexpectedly low | Quantization error or model loading issue | Check model path, verify with a simple curl prompt test first |
| `lm_eval` returns 404 Not Found | `lm_eval` sends requests to `base_url` directly without appending `/completions` | Use `base_url=http://localhost:PORT/v1/completions` (full path) instead of just `/v1` |
| `ImportError: cannot import name 'QuantType' from 'aiter'` | Host-mounted `aiter` git repo shadows the installed `aiter` package | `cd /tmp` before running `vllm serve` so Python doesn't pick up the local directory |
| `lm_eval` fails with `trust_remote_code` error | Tokenizer requires custom code execution | Add `trust_remote_code=True` to model_args, or use `--trust_remote_code` flag |
| Qwen3.5-397B-A17B-FP8 fails to initialize attention plugin | Model requires disabling vLLM plugin attention path | Set `export ATOM_DISABLE_VLLM_PLUGIN_ATTENTION=1` before `vllm serve` |

## File Layout

```
<skill-directory>/                                     # This skill (self-contained)
├── SKILL.md                                           # This file
├── benchmark_serving.py                               # Bundled: benchmark client
├── backend_request_func.py                            # Bundled: async HTTP request functions
└── benchmark_utils.py                                 # Bundled: PyTorch benchmark format helper

$WORK_DIR/bench_serving/                               # Deployed into container (Step 1.5)
├── benchmark_serving.py
├── backend_request_func.py
└── benchmark_utils.py

$WORK_DIR/benchmark_results_YYYYMMDD/
├── benchmark_summary_YYYYMMDD.xlsx                    # All models (one sheet per model, accuracy sheet)
├── benchmark_comparison_PREVDATE_vs_YYYYMMDD.xlsx     # Step 5: regression/improvement report
├── {MODEL_NAME}_tp{TP}_serve.log                      # vLLM serve logs (TP in filename)
├── accuracy_eval/                                     # Step 3: lm_eval results (TP in filename)
│   ├── DeepSeek-R1-0528_tp8_lm_eval.json
│   ├── DeepSeek-R1-0528_tp8_lm_eval.log
│   ├── DeepSeek-R1-0528-MXFP4_tp8_lm_eval.json
│   ├── Kimi-K2-Thinking-MXFP4_tp8_lm_eval.json
│   ├── Kimi-K2-Thinking-MXFP4_tp4_lm_eval.json       # Same model, different TP = separate eval
│   ├── gpt-oss-120b_tp1_lm_eval.json
│   └── Qwen3.5-397B-A17B-FP8_tp8_lm_eval.json
├── ds_fp8_result/                                     # DeepSeek-R1-0528 FP8 TP=8
│   └── ds_fp8_result_isl*_osl*_c*.json
├── ds_fp4_result/                                     # DeepSeek-R1-0528 MXFP4 TP=8
│   └── ds_fp4_result_isl*_osl*_c*.json
├── kimi_k2_fp4_result/                                # Kimi-K2-Thinking-MXFP4 TP=8
│   └── kimi_k2_fp4_result_isl*_osl*_c*.json
├── kimi_k2_fp4_tp4_result/                            # Kimi-K2-Thinking-MXFP4 TP=4
│   └── kimi_k2_fp4_tp4_result_isl*_osl*_c*.json
├── gpt_oss_120b_tp1_result/                           # gpt-oss-120b TP=1
│   └── gpt_oss_120b_tp1_result_isl*_osl*_c*.json
└── qwen3_5_fp8_result/                                # Qwen3.5-397B-A17B-FP8 TP=8
    └── qwen3_5_fp8_result_isl*_osl*_c*.json
```
