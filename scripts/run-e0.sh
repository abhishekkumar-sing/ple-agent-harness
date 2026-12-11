#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
run_name=${1:-}
if [[ ! "$run_name" =~ ^[a-z0-9][a-z0-9-]*$ || $# -gt 2 ]]; then
  echo "Usage: bash scripts/run-e0.sh RUN_NAME [site|small|full|judged|task,task,...]" >&2
  exit 2
fi
case "${2:-small}" in
  site) tasks=data-center-site-model ;;
  small) tasks=data-center-site-model,data-hall-mep-routing ;;
  full) tasks=data-center-site-model,data-hall-mep-routing,mv-conveyance-study,wind-diaphragm-shear ;;
  judged) tasks=lv-cable-sizing,engineers-estimate-check ;;
  *)
    tasks=$2  # or a comma-separated list of task ids
    for t in ${tasks//,/ }; do
      [[ -f "dataset/tasks/$t/task.toml" ]] || { echo "Unknown E0 suite or task: $t" >&2; exit 2; }
    done ;;
esac

env_file=${PLE_ENV_FILE:-.env}
config=()
from_env() {  # a value from the process environment, else the profile
  local v="${!1:-}"
  if [[ -z "$v" && -f "$env_file" ]]; then
    v=$(.venv/bin/python -c 'from dotenv import dotenv_values; import sys; print(dotenv_values(sys.argv[1]).get(sys.argv[2]) or "")' "$env_file" "$1")
  fi
  printf '%s' "$v"
}
if [[ -f "$env_file" ]]; then
  config+=(--env-file "$env_file")
elif [[ -n "${PLE_ENV_FILE:-}" || -z "${MODEL_API_KEY:-}" ]]; then
  echo "Missing private env file: $env_file" >&2
  exit 2
fi
if [[ "$(from_env PLE_MODEL_API)" == google-cloud/* ]]; then
  # the kit reaches google-cloud models through MODEL_PROXY_URL from the env file
  proxy=$(from_env MODEL_PROXY_URL)
  : "${proxy:?Set MODEL_PROXY_URL in the profile for a google-cloud model}"
  PLE_MODEL_BASE_URL="${proxy%/}"; [[ "$PLE_MODEL_BASE_URL" == */v1 ]] || PLE_MODEL_BASE_URL+="/v1"
else
  PLE_MODEL_BASE_URL=$(from_env PLE_MODEL_BASE_URL)
  : "${PLE_MODEL_BASE_URL:?Set PLE_MODEL_BASE_URL to the model server URL ending in /v1}"
  config+=(--model-base-url "$PLE_MODEL_BASE_URL")
fi

export PATH="$PWD/.venv/bin:$PATH"
# a docker shim kept for PLE alone (e.g. ~/ple-bin/docker translating Docker CLI forms for
# rootless Podman); it is put first only for this launcher's commands
if [[ -d "${PLE_BIN:-$HOME/ple-bin}" ]]; then export PATH="${PLE_BIN:-$HOME/ple-bin}:$PATH"; fi
export PYTHONPATH="$(realpath ../ple)"
# temporary files (Harbor's compose files, Podman's build scratch space) go under runs/,
# not the system /tmp, which can be on a small root filesystem; PLE_TMPDIR overrides it
export TMPDIR="${PLE_TMPDIR:-$PWD/runs/.tmp}"
mkdir -p "$TMPDIR"
export PYTHONDONTWRITEBYTECODE=1
out="$PWD/runs/$run_name"
entry="$PWD/runs/entries/$run_name"
if [[ -e "$out" || -e "$entry" ]]; then
  echo "Choose an unused E0 run name: $run_name" >&2
  exit 2
fi
# a queued job waits on this PID (scripts/wait-run.sh), not on a pgrep pattern that can match itself;
# a PID file, not a held flock, because Podman's conmon would inherit the lock descriptor
mkdir -p runs/.locks
echo $$ > "runs/.locks/$run_name.pid"
trap 'rm -f "runs/.locks/$run_name.pid"' EXIT

if ! git diff HEAD --quiet -- || [[ -n "$(git ls-files --others --exclude-standard)" ]]; then
  echo "Commit the E0 entry before running it." >&2
  exit 2
fi

# The kit requires output outside the submitted checkout.
mkdir -p "$(dirname "$entry")"
git clone --quiet --no-hardlinks -- "$PWD" "$entry"
harness_commit=$(git -C "$entry" rev-parse HEAD)
kit_commit=$(git -C "$PYTHONPATH" rev-parse HEAD)
# the profile (PLE_ENV_FILE, default .env) picks the model and its settings
profile_args=()
if [[ -f "$env_file" ]]; then profile_args=(--env-file "$env_file"); fi
profile=$(.venv/bin/python scripts/apply-profile.py "$entry/submission.yaml" "${profile_args[@]}")
echo "$profile"
# commit the rewrite in the throwaway clone, so kit check sees a clean entry (no keys go in submission.yaml)
git -C "$entry" diff --quiet || git -C "$entry" -c user.name=ple-launcher -c user.email=launcher@localhost \
  commit --quiet -am "Apply the run profile"
# PLE_TRIALS tasks run at once (default 1); the preflight allows more only for 4 GB tasks
# PLE_ATTEMPTS caps runs per task after evaluator faults (kit default 3); paid test runs use 1
trials=${PLE_TRIALS:-1}
preflight=(--tasks "$tasks" --tasks-dir dataset/tasks --model-base-url "$PLE_MODEL_BASE_URL" --trials "$trials")
if [[ -f "$env_file" ]]; then preflight+=(--env-file "$env_file"); fi
.venv/bin/python scripts/preflight.py "$entry" "${preflight[@]}"
# E4.2: also checks that a cancelled task still ends in done with its final message
.venv/bin/python -m kit check "$entry" "${config[@]}" --cancel-test
status=0
.venv/bin/python ../ple/eval/run.py "$entry" "${config[@]}" \
  --tasks-dir dataset/tasks --tasks "$tasks" --trials "$trials" ${PLE_ATTEMPTS:+--attempts "$PLE_ATTEMPTS"} --no-export --out "$out" || status=$?
if [[ -f "$out/results.json" ]]; then
  printf 'harness_commit=%s\nkit_commit=%s\n%s\n' "$harness_commit" "$kit_commit" "$profile" > "$out/e0-revisions.txt"
  .venv/bin/python scripts/summarize-e0.py "$out/results.json" --tasks "$tasks" | tee "$out/e0-summary.tsv" || {
    if [[ $status -eq 0 ]]; then status=1; fi
  }
elif [[ $status -eq 0 ]]; then
  echo "Evaluator exited without writing results.json." >&2
  status=1
fi
exit "$status"
