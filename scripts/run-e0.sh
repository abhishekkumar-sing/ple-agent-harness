#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
run_name=${1:-}
if [[ ! "$run_name" =~ ^[a-z0-9][a-z0-9-]*$ || $# -gt 2 ]]; then
  echo "Usage: bash scripts/run-e0.sh RUN_NAME [site|small|full|judged]" >&2
  exit 2
fi
case "${2:-small}" in
  site) tasks=data-center-site-model ;;
  small) tasks=data-center-site-model,data-hall-mep-routing ;;
  full) tasks=data-center-site-model,data-hall-mep-routing,mv-conveyance-study,wind-diaphragm-shear ;;
  judged) tasks=lv-cable-sizing,engineers-estimate-check ;;
  *) echo "Unknown E0 suite: $2" >&2; exit 2 ;;
esac

: "${PLE_MODEL_BASE_URL:?Set PLE_MODEL_BASE_URL to the Qwen base URL ending in /v1}"
config=(--model-base-url "$PLE_MODEL_BASE_URL")
if [[ -n "${PLE_ENV_FILE:-}" ]]; then
  if [[ ! -f "$PLE_ENV_FILE" ]]; then
    echo "Missing private env file: $PLE_ENV_FILE" >&2
    exit 2
  fi
  config+=(--env-file "$PLE_ENV_FILE")
elif [[ -z "${MODEL_API_KEY:-}" ]]; then
  config+=(--env-file ../local.env)
fi

export PATH="$PWD/.venv/bin:$PATH"
export PYTHONPATH="$(realpath ../ple)"
out="$PYTHONPATH/runs/$run_name"
if [[ -e "$out" ]]; then
  echo "Choose a new E0 run name. Output already exists: $out" >&2
  exit 2
fi

harness_commit=$(git rev-parse HEAD)
kit_commit=$(git -C "$PYTHONPATH" rev-parse HEAD)
.venv/bin/python -m kit check . "${config[@]}"
status=0
.venv/bin/python ../ple/eval/run.py . "${config[@]}" \
  --tasks-dir dataset/tasks --tasks "$tasks" --trials 1 --no-export --out "$out" || status=$?
if [[ -f "$out/results.json" ]]; then
  printf 'harness_commit=%s\nkit_commit=%s\n' "$harness_commit" "$kit_commit" > "$out/e0-revisions.txt"
  .venv/bin/python scripts/summarize-e0.py "$out/results.json" --tasks "$tasks" | tee "$out/e0-summary.tsv" || {
    if [[ $status -eq 0 ]]; then status=1; fi
  }
elif [[ $status -eq 0 ]]; then
  echo "Evaluator exited without writing results.json." >&2
  status=1
fi
exit "$status"
