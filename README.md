# PLE agent harness

The E0 control uses the official PLE local-model starter at kit revision `5cf736f`. Its agent loop and task bridge are unchanged. The pilot uses `Qwen3.8-Flash-Next` through a local OpenAI-compatible endpoint.

## Set up the evaluator

From the repository root, install the locked Python 3.12 environment, which includes Harbor 0.20.0. Keep the PLE kit in `../ple` and the verified dev tasks in `dataset/tasks/`.

```bash
uv sync --locked --python 3.12
export PATH="$PWD/.venv/bin:$PATH"
export PYTHONPATH="$(realpath ../ple)"
python -m kit validate .
```

Set `PLE_MODEL_BASE_URL` to the vLLM base URL ending in `/v1`. Store `MODEL_API_KEY` in a private `../local.env` file outside this repository. Check the endpoint and container before starting the pilot.

```bash
python -m kit check . --model-base-url "$PLE_MODEL_BASE_URL" --env-file ../local.env
```

## Run the E0 pilot

Run the two checks-only tasks serially. Use a new output directory outside this repository for each repeat.

```bash
python ../ple/eval/run.py . \
  --model-base-url "$PLE_MODEL_BASE_URL" \
  --env-file ../local.env \
  --tasks-dir dataset/tasks \
  --tasks data-center-site-model,data-hall-mep-routing \
  --trials 1 --no-export --out ../ple/runs/e0-1
```

Keep a measured score for both tasks and require at least one score above zero before advancing. Check the per-task results for evaluator or harness failures. Repeat E0 with the same model settings and dataset before comparing ADK routing.
