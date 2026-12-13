"""Apply a model profile to a run's copy of submission.yaml.

A profile is an env file (or the process environment) that may set
PLE_MODEL_API, which replaces model_api, and PLE_SET_<NAME>=value, which
sets <NAME> in the entry's env (an empty value removes it). The committed
submission.yaml stays as the default, so switching models needs no commit.
Prints the resulting model and env for the run record.
"""

import argparse
import os
from pathlib import Path

from dotenv import dotenv_values
import yaml


def apply(submission: dict, profile: dict[str, str]) -> dict:
  if profile.get("PLE_MODEL_API"):
    submission["model_api"] = profile["PLE_MODEL_API"]
  if not submission["model_api"].startswith("openai-compatible/"):
    submission.pop("model_base_url", None)  # the kit takes it only with an openai-compatible model
  env = submission.setdefault("env", {})
  for key, value in profile.items():
    if key.startswith("PLE_SET_"):
      if value:
        env[key[len("PLE_SET_"):]] = value
      else:
        env.pop(key[len("PLE_SET_"):], None)
  return submission


def main() -> None:
  parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
  parser.add_argument("submission", type=Path)
  parser.add_argument("--env-file", type=Path)
  args = parser.parse_args()
  profile = {k: v for k, v in os.environ.items() if k.startswith("PLE_")}
  if args.env_file:
    profile.update({k: v or "" for k, v in dotenv_values(args.env_file).items()})
  submission = apply(yaml.safe_load(args.submission.read_text()), profile)
  args.submission.write_text(yaml.safe_dump(submission, sort_keys=False))
  print(f"model_api={submission['model_api']}")
  print("env=" + ",".join(f"{k}={v}" for k, v in submission.get("env", {}).items()))


if __name__ == "__main__":
  main()
