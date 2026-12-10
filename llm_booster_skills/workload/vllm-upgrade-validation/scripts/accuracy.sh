#!/usr/bin/env bash
set -euo pipefail

model_path=/models/gpt-oss-120b

if command -v lm_eval >/dev/null 2>&1; then
  LM_EVAL=(lm_eval)
elif command -v python3 >/dev/null 2>&1 && python3 -c "import lm_eval" 2>/dev/null; then
  LM_EVAL=(python3 -m lm_eval)
else
  echo "lm-eval not found. Install with: pip install 'lm-eval[api]'" >&2
  exit 1
fi

"${LM_EVAL[@]}" \
  --model local-completions \
  --model_args "model=${model_path},base_url=http://localhost:8000/v1/completions,num_concurrent=100,max_retries=3,tokenized_requests=False" \
  --tasks gsm8k \
  --num_fewshot 3
