---
name: vllm-upgrade-validation
description: >-
  End-to-end validation workflow after upgrading vLLM on ROCm (Podman): launch or reuse
  container, optional ATOM/aiter build from source, single-model manual serve (server_vllm.sh),
  automated accuracy-only sweeps (lm_eval gsm8k) for DeepSeek and Kimi, and optional full
  performance benchmarks. Covers health checks, model paths under /models, env vars
  (VLLM_ROCM_USE_AITER, ATOM_ENABLE_QK_NORM_ROPE_CACHE_QUANT_FUSION), lm_eval installation,
  and monitoring long runs. Use when upgrading vLLM or ROCm images, validating ATOM OOT
  plugin behavior, running gsm8k accuracy on Kimi/DeepSeek/gpt-oss, or debugging serve +
  lm_eval pipelines on AMD MI355 class GPUs.
---

# vLLM Upgrade Validation (ROCm + ATOM + Podman)

## Purpose

Single reference for **what to run in order** after bumping a **vLLM (ROCm) image** or rebuilding **ATOM/aiter**: get a container, optionally rebuild the stack, **serve**, **wait for `/health`**, run **`lm_eval`** (default: **gsm8k**), then optionally run **throughput/latency** benchmarks. This skill complements **`llm-benchmark-workflow`** (full automated benchmark sweeps); here the focus is **upgrade validation** and **accuracy-first** checks.

**In this repository:** the skill lives at **`SKILL/workload/vllm-upgrade-validation/`**. **`SKILL.md`** is the doc; **`scripts/`** holds the same shell files as the embedded blocks (launch, build, serve, accuracy automation). Mount the repo home into the container (see **`launch_docker.sh`**) so paths like **`$HOME/LLM-Booster/SKILL/workload/vllm-upgrade-validation/scripts/run_accuracy_kimi_deepseek.sh`** work, or copy **`scripts/`** under **`~/ATOM-script/scripts/private/`** if you keep that layout.

## Scope

| Track | What | When |
|-------|------|------|
| **A. Container + optional build** | Podman run, mount models + home, `build.sh` if custom image | First time per upgrade |
| **B. Manual single-model serve** | Edit `server_vllm.sh`, run `vllm serve` | Quick sanity / debug one model |
| **C. Accuracy-only automation** | `run_accuracy_kimi_deepseek.sh` (or equivalent): kill → serve → health → `lm_eval` → next model | Regression on **DeepSeek + Kimi + gpt-oss** after vLLM change |
| **D. Full benchmark** | Deploy `benchmark_serving.py` trio + `run_all_benchmarks` loop | See **`llm-benchmark-workflow`** skill |

## Prerequisites

- **Podman** (preferred on shared hosts; `docker` may hit socket permission denied).
- **GPUs**: ROCm visible in container (`rocm-smi`).
- **Weights** on host, mounted as **`/models/<ModelDir>`** inside container (typical host path: `/shared/data/amd_int/models` or `/shared/data/models` — **must match `-v` in launch**).
- **`lm-eval`**: `pip install 'lm-eval[api]'` if `lm_eval` / `python3 -m lm_eval` missing.

## Paths (this repository)

| Artifact | Location |
|----------|----------|
| Launch container | `SKILL/workload/vllm-upgrade-validation/scripts/launch_docker.sh` |
| Build ATOM/aiter (custom image) | `SKILL/workload/vllm-upgrade-validation/scripts/build.sh` |
| Manual serve (one model) | `SKILL/workload/vllm-upgrade-validation/scripts/server_vllm.sh` |
| Accuracy-only: Kimi + DeepSeek + gpt-oss (5 configs) | `SKILL/workload/vllm-upgrade-validation/scripts/run_accuracy_kimi_deepseek.sh` (writes under **`$VALIDATION_OUTPUT_ROOT/vllm_upgrade_validation_report_<vLLM版本>_<YYYYMMDD>/`**, default **`VALIDATION_OUTPUT_ROOT` = `$WORK_DIR` ≈ home**) |
| Single-task accuracy template | `SKILL/workload/vllm-upgrade-validation/scripts/accuracy.sh` |

**`SKILL_DIR`** (inside container, after home mount): e.g. `/home/<USER>/LLM-Booster/SKILL/workload/vllm-upgrade-validation` — then scripts are **`${SKILL_DIR}/scripts/*.sh`**.

**Home mount:** **`launch_docker.sh`** maps **`$(realpath "$HOME")` → `/home/$(whoami)`** in the container. **`build.sh`** uses **`WORK_DIR="${WORK_DIR:-$HOME}"`**; if you run as **root** inside the container, **`export WORK_DIR=/home/<login>`** so it matches that mount.

## Reference scripts (embedded — copy and customize)

The following match **`scripts/`** next to this **`SKILL.md`**. Customize **`IMAGE`** and the **models** volume. For long runs, prefer **`podman run` without `--rm`** and **`--name`**. The embedded **`launch_docker.sh`** uses **`--rm`** for short interactive sessions.

### `launch_docker.sh`

```bash
#!/usr/bin/env bash
# Mount host home -> /home/<login> in container (same username as on host).

IMAGE="docker.io/vllm/vllm-openai-rocm:v0.18.0"
if ! podman image exists "$IMAGE"; then
    podman pull --storage-opt ignore_chown_errors=true "$IMAGE"
fi

HOST_HOME="$(realpath "${HOME}")"
CONTAINER_HOME="/home/$(whoami)"

podman run --rm -it \
    --device=/dev/kfd \
    --device=/dev/dri \
    --group-add keep-groups \
    --network host \
    --shm-size=16G \
    -v "${HOST_HOME}:${CONTAINER_HOME}" \
    -v /shared/data/amd_int/models:/models \
    --entrypoint /bin/bash \
    "$IMAGE"
```

### `build.sh`

Run **inside** the container with **aiter** and **ATOM** under **`WORK_DIR`** (default **`$HOME`**). If **`${WORK_DIR}/aiter`** or **`${WORK_DIR}/ATOM`** is missing, the script **clones** from **`ROCm/aiter`** and **`ROCm/ATOM`** and checks out **`main`**. Override URLs with **`AITER_REMOTE`** / **`ATOM_REMOTE`**. Adjust **`PYTORCH_ROCM_ARCH`** for your GPU (e.g. `gfx950` on MI355).

```bash
#!/usr/bin/env bash
# aiter/ and ATOM/ are under WORK_DIR. Default: $HOME (matches launch_docker home mount).
# If you run inside the container as root, set: export WORK_DIR=/home/<your-login>

WORK_DIR="${WORK_DIR:-$HOME}"

AITER_DIR="${WORK_DIR}/aiter"
AITER_REMOTE="${AITER_REMOTE:-git@github.com:ROCm/aiter.git}"
if [ ! -d "${AITER_DIR}/.git" ]; then
  if [ -e "${AITER_DIR}" ]; then
    echo ">>> ERROR: ${AITER_DIR} exists but is not a git clone. Remove it or set WORK_DIR." >&2
    exit 1
  fi
  echo ">>> Cloning aiter -> ${AITER_DIR}"
  git clone "${AITER_REMOTE}" "${AITER_DIR}"
fi
cd "${AITER_DIR}" || exit 1
git fetch origin
git checkout main
git pull --ff-only origin main 2>/dev/null || true

ATOM_DIR="${WORK_DIR}/ATOM"
ATOM_REMOTE="${ATOM_REMOTE:-git@github.com:ROCm/ATOM.git}"
if [ ! -d "${ATOM_DIR}/.git" ]; then
  if [ -e "${ATOM_DIR}" ]; then
    echo ">>> ERROR: ${ATOM_DIR} exists but is not a git clone. Remove it or set WORK_DIR." >&2
    exit 1
  fi
  echo ">>> Cloning ATOM -> ${ATOM_DIR}"
  git clone "${ATOM_REMOTE}" "${ATOM_DIR}"
fi
cd "${ATOM_DIR}" || exit 1
git fetch origin
git checkout main
git pull --ff-only origin main 2>/dev/null || true

export MAX_JOBS=$(nproc)
export PYTORCH_ROCM_ARCH="gfx950"
export CCACHE_DIR="${WORK_DIR}/.ccache"
export CCACHE_MAXSIZE=20G
if command -v ccache &>/dev/null; then
    export PATH="/usr/lib/ccache:$PATH"
    export CMAKE_CXX_COMPILER_LAUNCHER=ccache
    export CMAKE_C_COMPILER_LAUNCHER=ccache
fi

rm -rf "${WORK_DIR}/aiter/aiter/jit/build/"
rm -f "${WORK_DIR}/aiter/aiter/jit/"*.so
pip uninstall -y aiter
pip uninstall -y amd-aiter
cd "${WORK_DIR}/aiter"
pip install -r requirements.txt
python3 setup.py develop

pip install --upgrade triton
pip install git+https://github.com/foundation-model-stack/fastsafetensors.git

cd "${ATOM_DIR}"
pip install -e . 2>&1 | tee build.log
```

### `server_vllm.sh`

Edit **`model_path`**, **`--tensor-parallel-size`**, and profiler settings before running. Comment/uncomment a single **`model_path=`** line for the model you want.

```bash

export SAFETENSORS_FAST_GPU=1
export VLLM_ROCM_USE_AITER=1
export VLLM_RPC_TIMEOUT=1800000

#export AITER_QUICK_REDUCE_QUANTIZATION=INT4
export ATOM_ENABLE_QK_NORM_ROPE_CACHE_QUANT_FUSION=1
export VLLM_CACHE_ROOT=/root/.cache/vllm
export TORCHINDUCTOR_CACHE_DIR=/root/.cache/inductor
rm -rf /root/.cache/vllm

model_path=/models/DeepSeek-R1-0528

vllm serve $model_path \
    --host localhost \
    --port 8000 \
    --tensor-parallel-size 1 \
    --trust-remote-code \
    --gpu_memory_utilization 0.9 \
    --async-scheduling \
    --compilation-config '{"cudagraph_mode": "FULL_AND_PIECEWISE"}' \
    --kv-cache-dtype fp8 \
    --max-num-batched-tokens 16384 \
    --max-model-len 16384 \
    --no-enable-prefix-caching \
    --load-format fastsafetensors
```

## Step 1 — Launch container (once per session)

Use the embedded **`launch_docker.sh`** above, or the minimal template:

```bash
IMAGE="docker.io/vllm/vllm-openai-rocm:v0.18.0"   # or rocm/atom-dev:vllm-latest, etc.
HOST_HOME="$(realpath "$HOME")"
CONTAINER_HOME="/home/$(whoami)"
podman run -it --device=/dev/kfd --device=/dev/dri --group-add keep-groups \
  --network host --shm-size=16G \
  -v "${HOST_HOME}:${CONTAINER_HOME}" \
  -v /shared/data/amd_int/models:/models \
  --entrypoint /bin/bash \
  "$IMAGE"
```

- **Do not use `--rm`** if jobs are long-lived; reuse **`podman start -ai <name>`** after detach.
- Find ID: **`podman ps`**.

## Step 2 — Custom image only: build ATOM + aiter

If the image is **not** `rocm/atom-dev:vllm-latest`, run the embedded **`build.sh`** (see **Reference scripts**): reinstall **aiter** from `/home/.../aiter`, then **`pip install -e .`** in **ATOM**. Adjust **`PYTORCH_ROCM_ARCH`** and home paths for your clone locations. Skip if the image already ships ATOM/aiter and you only validate inference.

## Step 3 — Manual serve (sanity)

1. Edit the embedded **`server_vllm.sh`** (or your copy): **`model_path`**, **`--tensor-parallel-size`**, profiler toggles.
2. Typical exports (match your recipe):

```bash
export SAFETENSORS_FAST_GPU=1
export VLLM_ROCM_USE_AITER=1
export VLLM_RPC_TIMEOUT=1800000
export ATOM_ENABLE_QK_NORM_ROPE_CACHE_QUANT_FUSION=1   # set 0 if debugging qkv None issues
```

3. Run **`vllm serve`** (foreground or `tee` log). Wait until **`curl -s -o /dev/null -w '%{http_code}' http://localhost:8000/health`** returns **200**.

## Step 4 — Accuracy validation (`lm_eval`)

**Contract** (same as **`llm-benchmark-workflow`**):

- **Model**: `local-completions`
- **URL**: `base_url=http://localhost:8000/v1/completions`
- **Task**: `gsm8k` (default), **`--num_fewshot 3`**
- **Args**: `num_concurrent=16`, `max_retries=3`, `tokenized_requests=False`, **`trust_remote_code=True`**

**CLI resolution**: prefer `lm_eval`; else **`python3 -m lm_eval`**.

Example one-liner:

```bash
lm_eval --model local-completions \
  --model_args model=/models/DeepSeek-R1-0528,base_url=http://localhost:8000/v1/completions,num_concurrent=16,max_retries=3,tokenized_requests=False,trust_remote_code=True \
  --tasks gsm8k --num_fewshot 3 \
  --output_path ./gsm8k_DeepSeek.json
```

## Step 5 — Automated accuracy-only: Kimi + DeepSeek (recommended after vLLM upgrade)

Script: **`run_accuracy_kimi_deepseek.sh`** (inside container).

**Flow per model configuration:**

1. Kill existing **`vllm serve`**
2. Set env (workflow-aligned): `SAFETENSORS_FAST_GPU`, `VLLM_ROCM_USE_AITER`, `AITER_QUICK_REDUCE_QUANTIZATION=INT4`, `ATOM_ENABLE_QK_NORM_ROPE_CACHE_QUANT_FUSION`, clear **`/root/.cache/vllm`** as needed
3. **`cd /tmp`** then **`vllm serve`** with **`--load-format fastsafetensors`**, **`--kv-cache-dtype fp8`**, **`--compilation-config '{"cudagraph_mode": "FULL_AND_PIECEWISE"}'`**, etc.
4. **Wait for health** (default timeout **2400 s**, interval **30 s**)
5. **`lm_eval`** → JSON + tee log under **one directory** (see below)
6. Stop server, next entry

**Output directory (single folder for the whole run)** — default parent is **`$WORK_DIR`** (usually **`$HOME`** in the container):

`$VALIDATION_OUTPUT_ROOT/vllm_upgrade_validation_report_<vLLM版本号>_<YYYYMMDD>/`

- **vLLM 版本号**: from `python3 -c "import vllm; print(vllm.__version__)"`, or override with **`VLLM_VERSION`**.
- **日期**: `YYYYMMDD` (local time). If a folder with that name already exists, the script appends **`_HHMMSS`** to avoid overwriting.
- **Override**: set **`EVAL_ROOT`** to a full path to choose the directory exactly; or set **`VALIDATION_OUTPUT_ROOT`** only to change the parent (e.g. a shared disk) while keeping the same folder name pattern.

Everything for that run lives here: **`serve_*.log`**, **`<stem>.log`**, **`<stem>*.json`**, **`vllm_upgrade_validation_report.md`**, **`_run_status.tsv`**.

**Completion report** (written when the script exits):

| File | Contents |
|------|----------|
| **`vllm_upgrade_validation_report.md`** | Summary: **functional** PASS/FAIL (serve `/health` + `lm_eval` exit 0 per config), **accuracy** line (GSM8K flexible-extract min/max when parsed from JSON or log), per-model table |
| **`_run_status.tsv`** | One row per phase: `SKIP`, `SERVE_FAIL`, `LM_EVAL_OK`, `LM_EVAL_FAIL`, etc. |

- **Functional “正常”**: at least one full run completed and no serve timeout / non-zero `lm_eval` for attempted configs (see Summary table).
- **精度 “正常”**: compare **GSM8K flexible-extract** in the report to your baseline or CI; optionally set **`REPORT_MIN_GSM8K_FLEXIBLE`** (e.g. `0.38` for gpt-oss smoke) so the report adds a WARN if any successful run is below the threshold.

**Default five entries** (each needs correct **TP** and VRAM):

| Model path | TP |
|------------|-----|
| `/models/DeepSeek-R1-0528` | 8 |
| `/models/DeepSeek-R1-0528-MXFP4` | 8 |
| `/models/Kimi-K2-Thinking-MXFP4` | 8 |
| `/models/Kimi-K2-Thinking-MXFP4` | 4 |
| `/models/gpt-oss-120b` | 1 |

**Optional skips**: `SKIP_DS_MXFP4=1`, `SKIP_KIMI_TP4=1`, `SKIP_GPT_OSS=1`. **Optional accuracy gate**: `REPORT_MIN_GSM8K_FLEXIBLE=0.35` (example) appends a threshold line to the Markdown report.

**Run:**

```bash
SKILL_DIR="/home/<USER>/LLM-Booster/SKILL/workload/vllm-upgrade-validation"
podman exec -it <CONTAINER_ID> bash "${SKILL_DIR}/scripts/run_accuracy_kimi_deepseek.sh"
```

**Background + host log:**

```bash
SKILL_DIR="/home/<USER>/LLM-Booster/SKILL/workload/vllm-upgrade-validation"
nohup podman exec <CONTAINER_ID> bash "${SKILL_DIR}/scripts/run_accuracy_kimi_deepseek.sh" \
  >> ~/accuracy_kimi_deepseek_runner.log 2>&1 &
```

**Monitor:** `tail -f accuracy_kimi_deepseek_runner.log`, and **`serve_*.log`** under the result directory.

## Step 6 — Full performance benchmark (optional)

For **ISL/OSL/concurrency sweeps**, warmup, and **xlsx**-style summaries, follow **`llm-benchmark-workflow`** (deploy `benchmark_serving.py` + friends, `run_all_benchmarks` pattern, gpt-oss in the matrix).

## Operational notes

- **First `/health` can take many minutes** (load + compile + CUDA graphs); do not treat HTTP `000` as immediate failure.
- **Same model, different TP** = separate serve + separate **`lm_eval`** (dedup key `model_path@tp{N}`).
- **ATOM plugin / fusion**: if **`attention_mha.py`** errors on **`qkv[:num_actual_tokens]`** with **`qkv is None`**, fusion path may be off; align **`ATOM_ENABLE_QK_NORM_ROPE_CACHE_QUANT_FUSION`** with model support or patch plugin to guard **`qkv`** (see ATOM `atom/plugin/attention_mha.py`).
- **Podman vs Docker**: use **`podman exec`** if **`docker.sock`** is denied.

## Agent instructions

When the user asks to **validate a vLLM upgrade**:

1. Confirm **container ID** or **launch** with correct **`-v …:/models`**.
2. Confirm **weights** exist for requested models.
3. Prefer **accuracy-only script** for **Kimi + DeepSeek**; expand to **gpt-oss** using the same **`lm_eval`** contract.
4. **Install `lm-eval`** in container if missing; use **`python3 -m lm_eval`** when the console script is absent.
5. For **full benchmarks**, switch to **`llm-benchmark-workflow`** instead of duplicating its tables here.
