#!/usr/bin/env bash
# Accuracy-only pipeline for Kimi + DeepSeek (matches llm-benchmark-workflow SKILL).
# Run inside container, e.g.:
#   podman exec 737a0fda0ed1 bash "$HOME/ATOM-script/scripts/private/run_accuracy_kimi_deepseek.sh"
#
# Optional env:
#   WORK_DIR   — defaults to $HOME; if you run as root in the container, set to /home/<your-login> (same as launch mount)
#   VALIDATION_OUTPUT_ROOT — parent directory for all artifacts (default: WORK_DIR, i.e. home)
#   VLLM_VERSION — override detected vLLM version string used in the output folder name
#   EVAL_ROOT — full path to result dir (overrides default folder naming below)
#   PORT=8000
#   SKIP_DS_MXFP4=1      (skip DeepSeek-R1-0528-MXFP4)
#   SKIP_KIMI_TP4=1      (skip Kimi @ TP=4)
#   SKIP_GPT_OSS=1       (skip gpt-oss-120b @ TP=1)
#   REPORT_MIN_GSM8K_FLEXIBLE=<float>  — if set, validation report flags models below this GSM8K flexible-extract score
#
# All logs and lm_eval outputs go under one folder:
#   ${VALIDATION_OUTPUT_ROOT}/vllm_upgrade_validation_report_<vLLM_version>_<YYYYMMDD>/
# If that path already exists, a suffix _HHMMSS is appended to avoid overwriting.

set -uo pipefail

WORK_DIR="${WORK_DIR:-$HOME}"
OUTPUT_ROOT="${VALIDATION_OUTPUT_ROOT:-$WORK_DIR}"
PORT="${PORT:-8000}"
HEALTH_URL="http://localhost:${PORT}/health"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-2400}"
HEALTH_INTERVAL="${HEALTH_INTERVAL:-30}"

detect_vllm_version() {
  if [ -n "${VLLM_VERSION:-}" ]; then
    printf '%s' "${VLLM_VERSION}"
    return 0
  fi
  local v
  v=$(python3 -c "import vllm; print(vllm.__version__)" 2>/dev/null) || true
  if [ -n "${v}" ]; then
    printf '%s' "${v}"
    return 0
  fi
  v=$(python3 -c "import importlib.metadata as m; print(m.version('vllm'))" 2>/dev/null) || true
  if [ -n "${v}" ]; then
    printf '%s' "${v}"
    return 0
  fi
  printf '%s' "unknown"
}

sanitize_dir_component() {
  local s="${1:-unknown}"
  printf '%s' "${s}" | tr '/ ' '__' | tr -d '\r\n\t' | sed 's/[^a-zA-Z0-9._+-]/_/g' | head -c 120
}

default_eval_root() {
  local ver date_part base
  ver="$(sanitize_dir_component "$(detect_vllm_version)")"
  date_part="$(date +%Y%m%d)"
  base="${OUTPUT_ROOT}/vllm_upgrade_validation_report_${ver}_${date_part}"
  if [ -e "${base}" ]; then
    printf '%s' "${base}_$(date +%H%M%S)"
  else
    printf '%s' "${base}"
  fi
}

EVAL_ROOT="${EVAL_ROOT:-$(default_eval_root)}"
mkdir -p "${EVAL_ROOT}"
echo ">>> All artifacts (serve logs, lm_eval JSON/log, report): ${EVAL_ROOT}"
REPORT_MD="${EVAL_ROOT}/vllm_upgrade_validation_report.md"
STATUS_TSV="${EVAL_ROOT}/_run_status.tsv"
: >"${STATUS_TSV}"

if command -v lm_eval >/dev/null 2>&1; then
  LM_EVAL=(lm_eval)
else
  LM_EVAL=(python3 -m lm_eval)
fi

kill_gpu_services() {
  echo ">>> Stopping vLLM / torchrun..."
  pkill -f "vllm serve" 2>/dev/null || true
  pkill -f "vllm.entrypoints.openai.api_server" 2>/dev/null || true
  pkill -f "python -m atom" 2>/dev/null || true
  pkill -f "torchrun" 2>/dev/null || true
  sleep 5
}

wait_for_health() {
  local elapsed=0
  echo ">>> Waiting for ${HEALTH_URL} (timeout=${HEALTH_TIMEOUT}s)..."
  while [ "${elapsed}" -lt "${HEALTH_TIMEOUT}" ]; do
    local code
    code=$(curl -s -o /dev/null -w '%{http_code}' "${HEALTH_URL}" 2>/dev/null || echo "000")
    if [ "${code}" = "200" ]; then
      echo ">>> Health OK after ${elapsed}s"
      return 0
    fi
    sleep "${HEALTH_INTERVAL}"
    elapsed=$((elapsed + HEALTH_INTERVAL))
    echo "    ... ${elapsed}s / ${HEALTH_TIMEOUT}s (http ${code})"
  done
  echo ">>> ERROR: health check timed out"
  return 1
}

run_lm_eval() {
  local model_path="$1"
  local out_stem="$2"
  echo ">>> lm_eval gsm8k -> ${EVAL_ROOT}/${out_stem}.*"
  set +o pipefail 2>/dev/null || true
  "${LM_EVAL[@]}" \
    --model local-completions \
    --model_args "model=${model_path},base_url=http://localhost:${PORT}/v1/completions,num_concurrent=16,max_retries=3,tokenized_requests=False,trust_remote_code=True" \
    --tasks gsm8k \
    --num_fewshot 3 \
    --output_path "${EVAL_ROOT}/${out_stem}.json" \
    2>&1 | tee "${EVAL_ROOT}/${out_stem}.log"
  local rc=${PIPESTATUS[0]:-$?}
  set -o pipefail 2>/dev/null || true
  return "${rc}"
}

# model_path|tp|output_label
MODELS=(
  "/models/DeepSeek-R1-0528|8|DeepSeek-R1-0528_tp8"
  "/models/DeepSeek-R1-0528-MXFP4|8|DeepSeek-R1-0528-MXFP4_tp8"
  "/models/Kimi-K2-Thinking-MXFP4|8|Kimi-K2-Thinking-MXFP4_tp8"
  "/models/Kimi-K2-Thinking-MXFP4|4|Kimi-K2-Thinking-MXFP4_tp4"
  "/models/gpt-oss-120b|1|gpt-oss-120b_tp1"
)

for MODEL_ENTRY in "${MODELS[@]}"; do
  IFS='|' read -r model_path tp out_stem <<< "${MODEL_ENTRY}"

  if [ "${model_path}" = "/models/DeepSeek-R1-0528-MXFP4" ] && [ "${SKIP_DS_MXFP4:-0}" = "1" ]; then
    echo ">>> SKIP (SKIP_DS_MXFP4): ${model_path}"
    printf '%s\t%s\t%s\t%s\t%s\n' "${out_stem}" "${model_path}" "${tp}" "SKIP" "env_SKIP_DS_MXFP4" >>"${STATUS_TSV}"
    continue
  fi
  if [ "${out_stem}" = "Kimi-K2-Thinking-MXFP4_tp4" ] && [ "${SKIP_KIMI_TP4:-0}" = "1" ]; then
    echo ">>> SKIP (SKIP_KIMI_TP4): ${model_path} TP=${tp}"
    printf '%s\t%s\t%s\t%s\t%s\n' "${out_stem}" "${model_path}" "${tp}" "SKIP" "env_SKIP_KIMI_TP4" >>"${STATUS_TSV}"
    continue
  fi
  if [ "${out_stem}" = "gpt-oss-120b_tp1" ] && [ "${SKIP_GPT_OSS:-0}" = "1" ]; then
    echo ">>> SKIP (SKIP_GPT_OSS): ${model_path} TP=${tp}"
    printf '%s\t%s\t%s\t%s\t%s\n' "${out_stem}" "${model_path}" "${tp}" "SKIP" "env_SKIP_GPT_OSS" >>"${STATUS_TSV}"
    continue
  fi

  echo ""
  echo "################################################################"
  echo "# $(date)  ${model_path}  TP=${tp}"
  echo "################################################################"

  if [ ! -d "${model_path}" ]; then
    echo ">>> SKIP: missing weights: ${model_path}"
    printf '%s\t%s\t%s\t%s\t%s\n' "${out_stem}" "${model_path}" "${tp}" "SKIP" "missing_weights" >>"${STATUS_TSV}"
    continue
  fi

  kill_gpu_services

  export SAFETENSORS_FAST_GPU=1
  export VLLM_ROCM_USE_AITER=1
  export VLLM_RPC_TIMEOUT=1800000
  export AITER_QUICK_REDUCE_QUANTIZATION=INT4
  export ATOM_ENABLE_QK_NORM_ROPE_CACHE_QUANT_FUSION=1
  export VLLM_CACHE_ROOT=/root/.cache/vllm
  export TORCHINDUCTOR_CACHE_DIR=/root/.cache/inductor
  rm -rf /root/.cache/vllm 2>/dev/null || true

  echo ">>> Starting vllm serve..."
  cd /tmp
  vllm serve "${model_path}" \
    --host localhost \
    --port "${PORT}" \
    --tensor-parallel-size "${tp}" \
    --trust-remote-code \
    --gpu_memory_utilization 0.9 \
    --async-scheduling \
    --load-format fastsafetensors \
    --compilation-config '{"cudagraph_mode": "FULL_AND_PIECEWISE"}' \
    --kv-cache-dtype fp8 \
    --max-num-batched-tokens 16384 \
    --max-model-len 16384 \
    --no-enable-prefix-caching \
    >"${EVAL_ROOT}/serve_${out_stem}.log" 2>&1 &
  SERVE_PID=$!
  echo ">>> vllm PID=${SERVE_PID}"

  if ! wait_for_health; then
    echo ">>> FAILED: server not healthy, killing PID ${SERVE_PID}"
    printf '%s\t%s\t%s\t%s\t%s\n' "${out_stem}" "${model_path}" "${tp}" "SERVE_FAIL" "health_timeout" >>"${STATUS_TSV}"
    kill "${SERVE_PID}" 2>/dev/null || true
    kill_gpu_services
    continue
  fi

  printf '%s\t%s\t%s\t%s\t%s\n' "${out_stem}" "${model_path}" "${tp}" "SERVE_OK" "-" >>"${STATUS_TSV}"

  if run_lm_eval "${model_path}" "${out_stem}"; then
    printf '%s\t%s\t%s\t%s\t%s\n' "${out_stem}" "${model_path}" "${tp}" "LM_EVAL_OK" "-" >>"${STATUS_TSV}"
  else
    echo ">>> WARNING: lm_eval exited non-zero for ${out_stem}"
    printf '%s\t%s\t%s\t%s\t%s\n' "${out_stem}" "${model_path}" "${tp}" "LM_EVAL_FAIL" "nonzero_exit" >>"${STATUS_TSV}"
  fi

  echo ">>> Stopping vllm (PID ${SERVE_PID})..."
  kill "${SERVE_PID}" 2>/dev/null || true
  kill_gpu_services
done

echo ""
echo "################################################################"
echo "# Done. Results under: ${EVAL_ROOT}"
echo "################################################################"

# --- Markdown report: functionality + accuracy ---
python3 - "${EVAL_ROOT}" "${STATUS_TSV}" "${REPORT_MD}" "${HOSTNAME:-$(hostname)}" "$(date -u +"%Y-%m-%dT%H:%M:%SZ")" <<'PY'
import glob
import json
import os
import re
import sys

eval_root, status_tsv, report_path, host, ts_utc = sys.argv[1:6]

def flex_from_log(log_path):
    if not os.path.isfile(log_path):
        return None
    with open(log_path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    # lm_eval markdown table line: |gsm8k| ... |flexible-extract| ... |0.xxxx|
    for line in text.splitlines():
        if "flexible-extract" in line and "|gsm8k|" in line:
            parts = [p.strip() for p in line.split("|")]
            # find numeric in last columns
            for p in reversed(parts):
                if re.match(r"^0\.\d+$", p) or re.match(r"^\d+\.\d+$", p):
                    return p
    return None

def flex_from_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    r = d.get("results", {}).get("gsm8k") or d.get("results", {}).get("gsm8k,")
    if not isinstance(r, dict):
        return None
    for key in (
        "exact_match,flexible-extract",
        "flexible-extract,exact_match",
    ):
        if key in r and isinstance(r[key], (int, float)):
            return f"{float(r[key]):.4f}"
    # nested
    for k, v in r.items():
        if "flexible" in k.lower() and isinstance(v, (int, float)):
            return f"{float(v):.4f}"
    return None

rows = []
if os.path.isfile(status_tsv):
    with open(status_tsv, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) < 5:
                continue
            stem, mpath, tp, phase, detail = parts[0], parts[1], parts[2], parts[3], parts[4]
            if phase == "SERVE_OK":
                continue
            if phase == "SKIP":
                rows.append(
                    {
                        "stem": stem,
                        "path": mpath,
                        "tp": tp,
                        "serve": "—",
                        "lm_eval": "—",
                        "flex": "—",
                        "note": "skipped (" + detail + ")",
                    }
                )
                continue
            if phase == "SERVE_FAIL":
                rows.append(
                    {
                        "stem": stem,
                        "path": mpath,
                        "tp": tp,
                        "serve": "FAIL",
                        "lm_eval": "—",
                        "flex": "—",
                        "note": detail,
                    }
                )
                continue
            if phase == "LM_EVAL_OK":
                flex = None
                for jp in sorted(glob.glob(os.path.join(eval_root, stem + "*.json"))):
                    flex = flex_from_json(jp)
                    if flex:
                        break
                if flex is None:
                    flex = flex_from_log(os.path.join(eval_root, stem + ".log"))
                rows.append(
                    {
                        "stem": stem,
                        "path": mpath,
                        "tp": tp,
                        "serve": "OK",
                        "lm_eval": "OK",
                        "flex": flex or "see log",
                        "note": "—",
                    }
                )
                continue
            if phase == "LM_EVAL_FAIL":
                flex = flex_from_log(os.path.join(eval_root, stem + ".log"))
                rows.append(
                    {
                        "stem": stem,
                        "path": mpath,
                        "tp": tp,
                        "serve": "OK",
                        "lm_eval": "FAIL",
                        "flex": flex or "—",
                        "note": detail,
                    }
                )
                continue

# Dedupe by stem: keep last
by_stem = {}
for r in rows:
    by_stem[r["stem"]] = r
rows = list(by_stem.values())
rows.sort(key=lambda x: x["stem"])

serve_fail = sum(1 for r in rows if r["serve"] == "FAIL")
lm_ok = sum(1 for r in rows if r["lm_eval"] == "OK")
lm_fail = sum(1 for r in rows if r["lm_eval"] == "FAIL")
skipped = sum(1 for r in rows if "skipped" in r["note"])

attempted = lm_ok + lm_fail + serve_fail
functional_pass = attempted > 0 and serve_fail == 0 and lm_fail == 0
functional_label = "PASS" if functional_pass else ("N/A (no full runs)" if attempted == 0 else "FAIL / partial")
# accuracy: any LM_EVAL_OK with numeric flex
nums = []
for r in rows:
    if r["lm_eval"] == "OK" and r["flex"] and re.match(r"^\d+\.\d+$", str(r["flex"])):
        nums.append(float(r["flex"]))
acc_summary = (
    f"GSM8K flexible-extract min={min(nums):.4f} max={max(nums):.4f} (n={len(nums)})"
    if nums
    else "No numeric GSM8K flexible-extract values parsed (see per-model logs/JSON)."
)

lines = []
lines.append("# vLLM upgrade validation report")
lines.append("")
lines.append(f"- **Generated (UTC)**: {ts_utc}")
lines.append(f"- **Host**: `{host}`")
lines.append(f"- **Result directory**: `{eval_root}`")
lines.append("")
lines.append("## 1. Summary")
lines.append("")
lines.append("| Item | Value |")
lines.append("|------|--------|")
lines.append(f"| Functional (serve + lm_eval) | **{functional_label}** |")
lines.append(f"| Models with successful lm_eval | {lm_ok} |")
lines.append(f"| Serve failures | {serve_fail} |")
lines.append(f"| lm_eval failures | {lm_fail} |")
lines.append(f"| Skipped configurations | {skipped} |")
lines.append("")
lines.append("### Accuracy (GSM8K)")
lines.append("")
lines.append(acc_summary)
lines.append("")
if os.environ.get("REPORT_MIN_GSM8K_FLEXIBLE"):
    thr = float(os.environ["REPORT_MIN_GSM8K_FLEXIBLE"])
    below = [r for r in rows if r["lm_eval"] == "OK" and r["flex"] and re.match(r"^\d+\.\d+$", str(r["flex"])) and float(r["flex"]) < thr]
    lines.append(
        f"- Optional threshold `REPORT_MIN_GSM8K_FLEXIBLE={thr}`: **{'PASS' if not below else 'WARN'}**"
    )
    if below:
        lines.append(f"- Below threshold: {', '.join(r['stem'] for r in below)}")
lines.append("")
lines.append("## 2. Per-model")
lines.append("")
lines.append("| Model (stem) | Path | TP | Serve | lm_eval | GSM8K flexible-extract | Notes |")
lines.append("|--------------|------|----|-------|---------|---------------------------|-------|")
for r in rows:
    lines.append(
        f"| {r['stem']} | `{r['path']}` | {r['tp']} | {r['serve']} | {r['lm_eval']} | {r['flex']} | {r['note']} |"
    )
lines.append("")
lines.append("## 3. Artifacts")
lines.append("")
lines.append(f"- Status TSV: `{status_tsv}`")
lines.append(f"- Per-model: `serve_<stem>.log`, `<stem>.log`, `<stem>*.json` under `{eval_root}`")
lines.append("")
lines.append(
    "*Interpretation: **Functional** = vLLM answered `/health` and `lm_eval` finished successfully for that configuration. **Accuracy** = GSM8K `flexible-extract` exact_match from lm_eval JSON or log (higher is better; compare to your baseline or CI thresholds per model).*"
)

with open(report_path, "w", encoding="utf-8") as out:
    out.write("\n".join(lines) + "\n")
print(report_path)
PY

echo ">>> Report written: ${REPORT_MD}"
if [ -f "${REPORT_MD}" ]; then
  head -80 "${REPORT_MD}"
fi
