---
name: llm-profile-workflow
description: >-
  Profile LLM model inference on AMD MI355 GPUs using ATOM/vLLM with torch profiler.
  Supports two modes: vLLM OOT profiling (benchmark_serving --profile) and ATOM native
  server profiling (with rocprofiler image and tuned GEMM kernels). Captures GPU kernel
  traces viewable in chrome://tracing or Perfetto. Use when the user wants to profile
  a model, capture GPU traces, analyze kernel performance, or investigate latency breakdown.
---

# LLM Profile Workflow (ATOM + vLLM on AMD MI355)

## Overview

Capture GPU profiler traces for LLM inference on AMD MI355 GPUs (8x). Two modes available:
- **Mode A: vLLM OOT** — Quick profiling via `benchmark_serving.py --profile`
- **Mode B: ATOM Native** — Deep profiling with `rocprofiler` image and tuned GEMM kernels

## Prerequisites

- AMD MI355 GPU node (8x GPU, gfx950) with podman and ROCm drivers
- Model weights available (see **Model Weights Validation** below)
- Benchmark tools deployed inside container (see **Step 1.5** in `llm-benchmark-workflow` — the scripts are bundled with that skill)

## Model Weights Validation

Default model weights path: `/shared/data/models/` (host) → `/models/` (container).

**Before starting the workflow, the agent MUST check whether the required model weights exist on the host.** Run:

```bash
MODEL_DIR="/shared/data/models"
for model in DeepSeek-R1-0528 DeepSeek-R1-0528-MXFP4 Kimi-K2-Thinking-MXFP4 gpt-oss-120b; do
    if [ -d "${MODEL_DIR}/${model}" ] && [ "$(ls -A ${MODEL_DIR}/${model}/*.safetensors 2>/dev/null)" ]; then
        echo "✓ ${model} — found at ${MODEL_DIR}/${model}"
    else
        echo "✗ ${model} — MISSING at ${MODEL_DIR}/${model}"
    fi
done
```

**If any model weights are missing**, the agent should:

1. **Inform the user** which models are missing from `/shared/data/models/`.
2. **Ask the user** to provide an alternative model weights path, OR ask whether the agent should download the weights directly.
3. If the user provides a **custom path**, update the `-v` mount accordingly (e.g. `-v /custom/path:/models`).
4. If the user wants to **download the weights**, see the download instructions in the `llm-benchmark-workflow` skill.

## Environment Setup (run first)

All scripts below use `$HOST_HOME` (host path) and `$WORK_DIR` (container path).
Run this **once per session** before any other step:

```bash
HOST_HOME=$(realpath "$HOME")
WORK_DIR="/home/$(whoami)"
```

The container mount maps `$HOST_HOME` → `$WORK_DIR` so paths are consistent inside and outside.

## Target Models

| Model | Path (inside container) | Architecture | Quantization | Default TP |
|-------|------------------------|--------------|--------------|-----------|
| DeepSeek-R1-0528 | `/models/DeepSeek-R1-0528` | DeepseekV3ForCausalLM | FP8 | 8 |
| DeepSeek-R1-0528-MXFP4 | `/models/DeepSeek-R1-0528-MXFP4` | DeepseekV3ForCausalLM | MXFP4 | 8 |
| Kimi-K2-Thinking-MXFP4 | `/models/Kimi-K2-Thinking-MXFP4` | DeepseekV3ForCausalLM | MXFP4 | 8 |
| gpt-oss-120b | `/models/gpt-oss-120b` | GptOssForCausalLM | MXFP4 | **1** |

## Docker Image Modes

Both Mode A and Mode B support **two docker image modes**:

| Mode | Image | Build Step | When to Use |
|------|-------|------------|-------------|
| **Default** | `rocm/atom-dev:vllm-latest` | **Skip** build step (ATOM/aiter pre-installed) | Normal profiling — fastest setup |
| **Custom Docker** | User-specified image | **Run** build step (install latest aiter + ATOM from source) | Testing a specific vLLM/ROCm base image |

- **Default mode** uses the official pre-built image from [rocm/atom-dev Docker Hub](https://hub.docker.com/r/rocm/atom-dev/tags?name=vllm). It ships with aiter, ATOM, and vLLM already installed, so you skip the build step and go straight to starting the server.
- **Custom Docker mode** is activated when the user explicitly provides a docker image (e.g. `rocm/vllm-private:preview_xxx` or `rocm/pytorch-private:xxx`). In this mode, after launching the container you must run the build step to install the latest aiter and ATOM from the user's local source trees.

> **Exception:** Mode B always uses the `rocprofiler` image (`rocm/pytorch-private:*_rocprofiler`) for deep GPU kernel analysis. In Mode B, the build step is always required regardless of docker mode, because the rocprofiler image does not ship with ATOM pre-installed.

---

## Mode A: vLLM OOT Profiling

### A1. Launch Container

**Default mode** (recommended — no build needed):

```bash
IMAGE="docker.io/rocm/atom-dev:vllm-latest"

if ! podman image exists "$IMAGE"; then
    podman pull --storage-opt ignore_chown_errors=true "$IMAGE"
fi

podman run --rm -it \
    --device=/dev/kfd \
    --device=/dev/dri \
    --group-add video \
    --network host \
    --shm-size=16G \
    -v ${HOST_HOME}:${WORK_DIR} \
    -v /shared/data/models:/models \
    "$IMAGE" \
    /bin/bash
```

**Custom Docker mode** (when user specifies an image):

```bash
# Replace with the user-specified image
IMAGE="<user-specified-image>"
# e.g. IMAGE="docker.io/rocm/vllm-private:preview_0.17.0_rocm7.2.1RC5_build78_20260306"
# e.g. IMAGE="docker.io/rocm/vllm-dev:nightly_main_20260118"

if ! podman image exists "$IMAGE"; then
    podman pull --storage-opt ignore_chown_errors=true "$IMAGE"
fi

podman run --rm -it \
    --device=/dev/kfd \
    --device=/dev/dri \
    --group-add video \
    --network host \
    --shm-size=16G \
    -v ${HOST_HOME}:${WORK_DIR} \
    -v /shared/data/models:/models \
    "$IMAGE" \
    /bin/bash
```

After launch, find container ID: `podman ps`

### A2. Build ATOM Stack (Custom Docker mode ONLY — skip for default mode)

This step is **only needed when using a custom docker image**. The default `rocm/atom-dev:vllm-latest` image already has aiter and ATOM pre-installed.

```bash
# Run inside container, ONLY for custom docker mode
export MAX_JOBS=$(nproc)
export PYTORCH_ROCM_ARCH="gfx950"
export CCACHE_DIR=$WORK_DIR/.ccache
export CCACHE_MAXSIZE=20G
if command -v ccache &>/dev/null; then
    export PATH="/usr/lib/ccache:$PATH"
    export CMAKE_CXX_COMPILER_LAUNCHER=ccache
    export CMAKE_C_COMPILER_LAUNCHER=ccache
fi

rm -rf $WORK_DIR/aiter/aiter/jit/build/
rm -f $WORK_DIR/aiter/aiter/jit/*.so
pip uninstall -y aiter
pip uninstall -y amd-aiter
cd $WORK_DIR/aiter
pip install -r requirements.txt
GPU_ARCHS="gfx950" python3 setup.py develop

pip install git+https://github.com/foundation-model-stack/fastsafetensors.git

cd $WORK_DIR/ATOM
pip install -e . 2>&1 | tee build.log
```

### A3. Start vLLM Serve with Profiler Config

```bash
# Run inside container
export SAFETENSORS_FAST_GPU=1
export VLLM_ROCM_USE_AITER=1
export VLLM_RPC_TIMEOUT=1800000
export AITER_QUICK_REDUCE_QUANTIZATION=INT4
export ATOM_ENABLE_QK_NORM_ROPE_CACHE_QUANT_FUSION=1

export VLLM_CACHE_ROOT=/root/.cache/vllm
export TORCHINDUCTOR_CACHE_DIR=/root/.cache/inductor
rm -rf /root/.cache/

# Select model
model_path=/models/DeepSeek-R1-0528              # TP=8
# model_path=/models/DeepSeek-R1-0528-MXFP4     # TP=8
# model_path=/models/Kimi-K2-Thinking-MXFP4     # TP=8
# model_path=/models/gpt-oss-120b               # TP=1

# Set TP based on model (gpt-oss-120b uses TP=1, all others TP=8)
MODEL_NAME=$(basename $model_path)
if [ "$MODEL_NAME" = "gpt-oss-120b" ]; then
    TP=1
else
    TP=8
fi

export VLLM_CUSTOM_SCOPES_FOR_PROFILING=1
PROFILER_DIR="$WORK_DIR/profile_results/${MODEL_NAME}_vllm_oot_$(date +%Y%m%d)"
mkdir -p "$PROFILER_DIR"
PROFILER_CONFIG="{\"profiler\":\"torch\",\"torch_profiler_dir\":\"${PROFILER_DIR}\",\"torch_profiler_with_stack\":true,\"torch_profiler_record_shapes\":false,\"torch_profiler_with_flops\":false,\"torch_profiler_use_gzip\":true,\"torch_profiler_dump_cuda_time_total\":true,\"torch_profiler_with_memory\":false,\"ignore_frontend\":false,\"delay_iterations\":0,\"max_iterations\":0}"
export VLLM_TORCH_PROFILER_DIR="$PROFILER_DIR"

vllm serve $model_path \
    --host localhost \
    --port 8000 \
    --tensor-parallel-size $TP \
    --trust-remote-code \
    --gpu_memory_utilization 0.9 \
    --async-scheduling \
    --load-format fastsafetensors \
    --compilation-config '{"cudagraph_mode": "FULL_AND_PIECEWISE"}' \
    --kv-cache-dtype fp8 \
    --max-num-batched-tokens 16384 \
    --max-model-len 16384 \
    --no-enable-prefix-caching \
    --profiler-config "$PROFILER_CONFIG"
```

**Verify readiness:**

```bash
podman exec <container_id> curl -s -o /dev/null -w '%{http_code}' http://localhost:8000/health
# Returns 200 when ready
```

### A4. Run Benchmark with --profile

Profiling parameters can be customized by the user. Defaults:

| Parameter | Default | Description |
|-----------|---------|-------------|
| `ISL` | 1024 | Input sequence length |
| `OSL` | 20 | Output sequence length |
| `CONCURRENCY` | 32 | Max concurrent requests |
| `NUM_PROMPTS` | CONCURRENCY x 2 | Total number of prompts (auto-calculated) |

```bash
# Run inside container (in another terminal / podman exec)
MODEL=/models/DeepSeek-R1-0528    # must match model in A3
# MODEL=/models/DeepSeek-R1-0528-MXFP4
# MODEL=/models/Kimi-K2-Thinking-MXFP4
# MODEL=/models/gpt-oss-120b
PORT=8000
MODEL_NAME=$(basename $MODEL)
log_dir=$WORK_DIR/profile_results/${MODEL_NAME}_vllm_oot_$(date +%Y%m%d)
mkdir -p ${log_dir}
RESULT_FILENAME=profile_result.json

# Profiling parameters (user-configurable, defaults below)
ISL=${ISL:-1024}
OSL=${OSL:-20}
CONCURRENCY=${CONCURRENCY:-32}
NUM_PROMPTS=$((CONCURRENCY * 2))

python $WORK_DIR/bench_serving/benchmark_serving.py \
    --model=$MODEL --backend=vllm --base-url=http://localhost:$PORT \
    --trust-remote-code \
    --dataset-name=random \
    --random-input-len=${ISL} --random-output-len=${OSL} \
    --random-range-ratio 0.8 \
    --num-prompts=${NUM_PROMPTS} \
    --max-concurrency=${CONCURRENCY} \
    --request-rate=inf --ignore-eos \
    --save-result --result-dir=${log_dir} --result-filename=$RESULT_FILENAME \
    --percentile-metrics="ttft,tpot,itl,e2el" \
    --profile
```

> **User override examples:** `ISL=8192 OSL=100 CONCURRENCY=64` runs with 8192/100 input/output, 64 concurrent, 128 prompts.

Traces saved as `*.pt.trace.json.gz` in `$WORK_DIR/profile_results/<model_name>_vllm_oot_YYYYMMDD/`, one per GPU rank + async_llm.

---

## Mode B: ATOM Native Server Profiling

Uses the `rocprofiler` image for deeper GPU kernel analysis with tuned GEMM kernels.

> **Note:** Mode B always requires the build step (B2) because the rocprofiler image does not ship with ATOM pre-installed. The default/custom docker distinction does not apply here — the rocprofiler image is always used.

### B1. Launch Container with Profiler Image

```bash
IMAGE="docker.io/rocm/pytorch-private:81_ubuntu24.04_py3.13_pytorch_release-2.9_rocprofiler"

if ! podman image exists "$IMAGE"; then
    podman pull --storage-opt ignore_chown_errors=true "$IMAGE"
fi

podman run --rm -it \
    --device=/dev/kfd \
    --device=/dev/dri \
    --group-add video \
    --network host \
    --shm-size=16G \
    -v ${HOST_HOME}:${WORK_DIR} \
    -v /shared/data/models:/models \
    "$IMAGE" \
    /bin/bash
```

### B2. Build Inside Container (always required for Mode B)

```bash
# Fix python version constraint for py3.13
sed -i 's/requires-python = ">=3.10,<3.13"/requires-python = ">=3.10,<3.14"/' \
    $WORK_DIR/ATOM/pyproject.toml

# Build ATOM stack (latest from source)
export MAX_JOBS=$(nproc)
export PYTORCH_ROCM_ARCH="gfx950"
export CCACHE_DIR=$WORK_DIR/.ccache
export CCACHE_MAXSIZE=20G
if command -v ccache &>/dev/null; then
    export PATH="/usr/lib/ccache:$PATH"
    export CMAKE_CXX_COMPILER_LAUNCHER=ccache
    export CMAKE_C_COMPILER_LAUNCHER=ccache
fi

rm -rf $WORK_DIR/aiter/aiter/jit/build/
rm -f $WORK_DIR/aiter/aiter/jit/*.so
pip uninstall -y aiter
pip uninstall -y amd-aiter
cd $WORK_DIR/aiter
pip install -r requirements.txt
GPU_ARCHS="gfx950" python3 setup.py develop

pip install git+https://github.com/foundation-model-stack/fastsafetensors.git

cd $WORK_DIR/ATOM
pip install -e . 2>&1 | tee build.log

pip install tiktoken
```

### B3. Start ATOM Native Server

```bash
# Select model
model_path=/models/Kimi-K2-Thinking-MXFP4       # TP=8
# model_path=/models/DeepSeek-R1-0528           # TP=8
# model_path=/models/DeepSeek-R1-0528-MXFP4     # TP=8
# model_path=/models/gpt-oss-120b               # TP=1

# Set TP based on model (gpt-oss-120b uses TP=1, all others TP=8)
MODEL_NAME=$(basename $model_path)
if [ "$MODEL_NAME" = "gpt-oss-120b" ]; then
    TP=1
else
    TP=8
fi

export ATOM_PROFILER_MORE=1

PROFILER_DIR="$WORK_DIR/profile_results/${MODEL_NAME}_atom_native_$(date +%Y%m%d)"
mkdir -p "$PROFILER_DIR"

python -m atom.entrypoints.openai_server \
    --model $model_path \
    -tp $TP --kv_cache_dtype fp8 \
    --torch-profiler-dir "$PROFILER_DIR"
```

### B4. Run Benchmark with Profiling

Same configurable parameters as A4 (ISL, OSL, CONCURRENCY). See the defaults table in A4.

```bash
MODEL=/models/Kimi-K2-Thinking-MXFP4    # must match model in B3
# MODEL=/models/DeepSeek-R1-0528
# MODEL=/models/DeepSeek-R1-0528-MXFP4
# MODEL=/models/gpt-oss-120b
PORT=8000
MODEL_NAME=$(basename $MODEL)
log_dir=$WORK_DIR/profile_results/${MODEL_NAME}_atom_native_$(date +%Y%m%d)
mkdir -p ${log_dir}
RESULT_FILENAME=profile_result.json

# Profiling parameters (user-configurable, defaults below)
ISL=${ISL:-1024}
OSL=${OSL:-20}
CONCURRENCY=${CONCURRENCY:-32}
NUM_PROMPTS=$((CONCURRENCY * 2))

python $WORK_DIR/bench_serving/benchmark_serving.py \
    --model=$MODEL --backend=vllm --base-url=http://localhost:$PORT \
    --trust-remote-code \
    --dataset-name=random \
    --random-input-len=${ISL} --random-output-len=${OSL} \
    --random-range-ratio 0.8 \
    --num-prompts=${NUM_PROMPTS} \
    --max-concurrency=${CONCURRENCY} \
    --request-rate=inf --ignore-eos \
    --save-result --result-dir=${log_dir} --result-filename=$RESULT_FILENAME \
    --percentile-metrics="ttft,tpot,itl,e2el" \
    --profile
```

---

## Viewing Traces

Trace files are `*.pt.trace.json.gz` (torch profiler format, gzip compressed).

**View options:**
- `chrome://tracing` — paste/load the `.json.gz` file
- [Perfetto UI](https://ui.perfetto.dev/) — drag and drop
- `torch.profiler` Python API — programmatic analysis

**Typical trace sizes:** 44 MB ~ 233 MB per rank depending on run duration.

## Key Profiler Metrics to Look For

| Category | Kernels | Typical % |
|----------|---------|-----------|
| MoE | `ck_moe_stage1`, `ck_moe_stage2` | ~39% |
| All-Reduce | `qr_all_reduce`, `reduce_scatter_cross_device_store` | ~18% |
| Attention | `fmha_v3_varlen_fwd`, `mla_a8w8_*` | ~12% |
| GEMM | `aten::mm` | ~16% |
| Normalization | `add_rmsnorm` | ~3% |
| Quantization | `dynamic_per_group_scaled_quant_fp4` | ~1% |

## Troubleshooting

| Problem | Cause | Fix |
|---------|-------|-----|
| Shared memory broadcast timeout (60s) | Trace dump blocking GPU workers | Use async trace export or reduce trace size |
| Missing kernels in trace | Profiler overhead inflating bubbles | Compare with non-profiled E2E latency |
| Trace file too large (>500 MB) | Long profiling run | Reduce `--num-prompts` or use `max_iterations` in profiler config |
| GEMM shapes not tuned | Missing entries in `bf16_tuned_gemm.csv` | Add model-specific shapes to tuned config |
| `transformers` version conflict | ATOM >=5 vs vLLM <5 | Safe to ignore |
| JIT compilation hangs | Stale lock file | Clear `$WORK_DIR/aiter/aiter/jit/build/` and `*.so` |
| Health check non-200 | Model still loading | Wait and retry; `ps aux | grep vllm` to confirm alive |
| Model weights not found at `/models/` | Weights missing or wrong mount path | Run Model Weights Validation; ask user for correct path or download |
 JIT compilation hangs | Stale lock file | Clear `$WORK_DIR/aiter/aiter/jit/build/` and `*.so` |
| Health check non-200 | Model still loading | Wait and retry; `ps aux | grep vllm` to confirm alive |
| Model weights not found at `/models/` | Weights missing or wrong mount path | Run Model Weights Validation; ask user for correct path or download |
