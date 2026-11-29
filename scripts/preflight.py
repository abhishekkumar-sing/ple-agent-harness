"""Check the run environment before any task spends model time.

Fails when the model refuses the configured request settings (the kit counts a
400 as a harness failure) or when Docker has less memory than a selected task
needs. Warns when pypi.org is unreachable for a task whose image installs
packages; an image already in Docker's cache does not need it.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib
import urllib.request

from dotenv import dotenv_values
import openai
import yaml


def probe(env: dict[str, str], base_url: str, key: str, model: str) -> str | None:
  """Sends one small request with the entry's settings; returns an error or None."""
  options: dict = {"max_completion_tokens": int(env.get("MAX_OUTPUT_TOKENS", "32000"))}
  # send the effort serve.py would send, including its default when unset
  os.environ.update(MODEL_NAME=model, REASONING_EFFORT=env.get("REASONING_EFFORT", ""))
  sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
  import harness as serve  # pylint: disable=import-outside-toplevel
  options["reasoning_effort"] = serve.EFFORT
  if int(env.get("THINKING_TOKEN_BUDGET") or 0):
    options["extra_body"] = {"thinking_token_budget": int(env["THINKING_TOKEN_BUDGET"])}
  if not key:
    return "no MODEL_API_KEY in the env file or environment"
  client = openai.OpenAI(base_url=base_url, api_key=key, timeout=180, max_retries=0)
  try:
    client.chat.completions.create(
        model=model, messages=[{"role": "user", "content": "Reply with OK."}], **options)
  except openai.BadRequestError as exc:
    return str(exc)[:300]
  except openai.APIConnectionError as exc:  # includes timeouts
    return f"model endpoint {base_url} unreachable ({type(exc).__name__})"
  return None


# the largest task memory that may run alongside another
SMALL_TASK_MB = 4096


def docker_memory_mb() -> int:
  # Docker names the field MemTotal; Podman's docker-compatible CLI calls it Host.MemTotal
  for field in ("{{.MemTotal}}", "{{.Host.MemTotal}}"):
    out = subprocess.run(["docker", "info", "--format", field], capture_output=True, text=True)
    if out.returncode == 0 and out.stdout.strip().isdigit():
      return int(out.stdout.strip()) // (1024 * 1024)
  raise RuntimeError("docker info reports no total memory")


def pypi_reachable() -> bool:
  try:
    urllib.request.urlopen("https://pypi.org/simple/pip/", timeout=15).read(1)
    return True
  except OSError:
    return False


def main() -> int:
  parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
  parser.add_argument("entry", type=Path)
  parser.add_argument("--tasks", required=True)
  parser.add_argument("--tasks-dir", type=Path, required=True)
  parser.add_argument("--env-file", type=Path)
  parser.add_argument("--model-base-url", required=True)
  parser.add_argument("--trials", type=int, default=1, help="tasks the evaluator runs at once")
  args = parser.parse_args()

  submission = yaml.safe_load((args.entry / "submission.yaml").read_text())
  env = {k: str(v) for k, v in (submission.get("env") or {}).items()}
  secrets = dotenv_values(args.env_file) if args.env_file else {}
  model = submission["model_api"].split("/", 1)[1]
  failed = False

  # a google-cloud model is reached through the kit's model proxy and its key
  key_var = "MODEL_PROXY_KEY" if submission["model_api"].startswith("google-cloud/") else "MODEL_API_KEY"
  error = probe(env, args.model_base_url, secrets.get(key_var) or os.environ.get(key_var, ""), model)
  print(f"probe: {'failed: ' + error if error else 'ok'} "
        f"({json.dumps({k: env.get(k) for k in ('REASONING_EFFORT', 'THINKING_TOKEN_BUDGET', 'MAX_OUTPUT_TOKENS')})})")
  failed |= error is not None

  memory = docker_memory_mb()
  needs_pypi, needs = [], {}
  for task in args.tasks.split(","):
    folder = args.tasks_dir / task
    limits = tomllib.loads((folder / "task.toml").read_text()).get("environment", {})
    needs[task] = int(limits.get("memory_mb", 0))
    if needs[task] > memory:
      print(f"memory: {task} needs {needs[task]} MB, Docker has {memory} MB")
      failed = True
  if args.trials > 1:
    big = [t for t, n in needs.items() if n > SMALL_TASK_MB]
    if big:
      print(f"concurrency: {args.trials} at once is only for tasks of {SMALL_TASK_MB} MB or less;"
            f" run {', '.join(big)} with PLE_TRIALS=1")
      failed = True
    elif sum(sorted(needs.values(), reverse=True)[:args.trials]) > memory:
      print(f"memory: {args.trials} tasks at once need more than Docker's {memory} MB")
      failed = True
    others = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True).stdout.split()
    if any(n.startswith("param-dap") for n in others):
      print("warning: param-dap containers are running and share Docker's memory with the tasks")
  for task in needs:
    dockerfile = args.tasks_dir / task / "environment" / "Dockerfile"
    if dockerfile.exists() and "pip install" in dockerfile.read_text():
      needs_pypi.append(task)
  if needs_pypi and not pypi_reachable():
    print(f"warning: pypi.org is unreachable; {', '.join(needs_pypi)} will fail"
          " unless its image is already in Docker's cache")

  print(f"preflight: {'FAIL' if failed else 'ok'}")
  return 1 if failed else 0


if __name__ == "__main__":
  sys.exit(main())
