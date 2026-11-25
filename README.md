# PLE agent harness

The E0 control uses the official PLE local-model starter at kit revision `5cf736f`. Its agent loop and task bridge are unchanged. The pilot uses the served model ID `Qwen/Qwen3.8-Flash-Next` through a local OpenAI-compatible endpoint.

## Set up the evaluator

From the repository root, install the locked Python 3.12 environment, which includes Harbor 0.20.0. Keep the PLE kit in `../ple` and the verified dev tasks in `dataset/tasks/`.

```bash
uv sync --locked --python 3.12
export PATH="$PWD/.venv/bin:$PATH"
export PYTHONPATH="$(realpath ../ple)"
python -m kit validate .
```

Set `PLE_MODEL_BASE_URL` to the vLLM base URL ending in `/v1`. Set `MODEL_API_KEY` in the environment or a private `../local.env` file outside this repository. Check the endpoint and container before starting the pilot.

```bash
python -m kit check . --model-base-url "$PLE_MODEL_BASE_URL" --env-file ../local.env
```

## Run the E0 pilot

After the offline checks, run the real Qwen pilot with a new run name. The launcher runs `kit check`, then the evaluator with a single trial at a time. It writes the evaluator results, a score and usage TSV, and the harness and kit revisions under `../ple/runs/<run-name>/`.

```bash
bash scripts/run-e0.sh e0-initial small
bash scripts/run-e0.sh e0-1 full
bash scripts/run-e0.sh e0-2 full
```

Use the `site` suite for a one-task diagnostic. Run the `full` suite after provisioning enough Docker memory for the 8 GB task containers and serve stack. It spans all four disciplines and uses automated checks. The separate `judged` suite covers `lv-cable-sizing` and `engineers-estimate-check` and requires a configured judge.

Every selected task must have a measured score and finish without a harness error. At least one score must exceed zero. Compare the two full repeats under the same settings before introducing ADK. See the [E0 evidence checklist](docs/e0-baseline.md) and [ADK implementation plan](docs/adk-integration.md).
