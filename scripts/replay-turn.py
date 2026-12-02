"""Replay a saved trajectory's context against the model and report one reply.

Rebuilds the starter's system prompt, task instruction, and tool exchanges from
a `trajectory.json`, sends one streamed request with the starter's tools, and
prints the finish reason, token usage, reasoning length, visible text length,
and any tool calls. Use it to test request settings on a turn that failed.

Example:
  .venv/bin/python scripts/replay-turn.py runs/<run>/artifacts/<task>/trajectory.json \
      --effort xhigh --max-output 16000 --thinking-budget 8000
"""

import argparse
import json
from pathlib import Path
import sys
import time

from dotenv import dotenv_values
import openai
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import harness as serve  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("trajectory", type=Path)
    entry_model = yaml.safe_load((ROOT / "submission.yaml").read_text())["model_api"].split("/", 1)[1]
    parser.add_argument("--model", default=entry_model)
    parser.add_argument("--workdir", default="/app/files", help="Workdir shown in the system prompt")
    parser.add_argument("--effort", default="xhigh", help="reasoning_effort, or 'off' to disable thinking")
    parser.add_argument("--max-output", type=int, default=16000)
    parser.add_argument("--thinking-budget", type=int, default=0)
    parser.add_argument("--nudge", help="Extra user message appended before the request")
    parser.add_argument("--notes", action="store_true", help="Send the starter's compaction notes request")
    parser.add_argument("--no-tools", action="store_true",
                        help="Send no tools at all, as NOTES_WITHOUT_TOOLS does for the notes request")
    parser.add_argument("--raw", action="store_true",
                        help="Also print the raw content, reasoning and tool-call text")
    parser.add_argument("--steps", type=int, help="Replay only the first N trajectory steps")
    parser.add_argument("--save-reasoning", type=Path, help="Write the streamed reasoning to this file")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    args = parser.parse_args()

    env = dotenv_values(args.env_file)
    steps = json.loads(args.trajectory.read_text(encoding="utf-8"))["steps"][: args.steps]
    messages = [
        {"role": "system", "content": serve.SYSTEM.format(workdir=args.workdir, mcp="", minutes=359)},
        {"role": "user", "content": steps[0]["message"]},
    ]
    for step in steps[1:]:
        calls = step.get("tool_calls") or []
        messages.append({
            "role": "assistant",
            "content": step.get("message") or None,
            "tool_calls": [
                {"id": c["tool_call_id"], "type": "function",
                 # trajectories record the starter's bash tool as exec
                 "function": {"name": "bash" if c["function_name"] == "exec" else c["function_name"],
                              "arguments": json.dumps(c["arguments"])}}
                for c in calls
            ],
        })
        for result in (step.get("observation") or {}).get("results", []):
            messages.append({"role": "tool", "tool_call_id": result["source_call_id"],
                             "content": result["content"]})
    if args.notes:
        # as compact(): old tool results over 600 chars cut to 400, the last KEEP_RECENT_RESULTS kept
        tools = [m for m in messages if m["role"] == "tool"]
        for m in tools[:-serve.KEEP_RECENT_RESULTS]:
            if len(m["content"]) > 600:
                m["content"] = m["content"][:400] + "\n[... removed to save context; run the tool again if needed ...]"
        messages.append({"role": "user", "content": serve.SUMMARY_PROMPT + serve.VERIFY_NOTES})
    elif args.nudge:
        messages.append({"role": "user", "content": args.nudge})

    extra_body: dict = {}
    options: dict = {}
    if args.effort == "off":
        extra_body["chat_template_kwargs"] = {"enable_thinking": False}
    else:
        options["reasoning_effort"] = args.effort
    if args.thinking_budget:
        extra_body["thinking_token_budget"] = args.thinking_budget
    if extra_body:
        options["extra_body"] = extra_body

    if args.raw:  # the request as sent, messages summarised
        print(json.dumps({
            "model": args.model, "messages": f"{len(messages)} messages, last role {messages[-1]['role']}",
            "tools": None if args.no_tools else [t["function"]["name"] for t in serve.TOOLS],
            "tool_choice": None if args.no_tools else ("none" if args.notes else "auto"),
            "max_completion_tokens": args.max_output, **options,
        }, indent=1))
    client = openai.OpenAI(base_url=env["PLE_MODEL_BASE_URL"], api_key=env["MODEL_API_KEY"])
    started = time.time()
    stream = client.chat.completions.create(
        model=args.model, messages=messages,
        **({} if args.no_tools else {"tools": serve.TOOLS, "tool_choice": "none" if args.notes else "auto"}),
        stream=True, stream_options={"include_usage": True},
        max_completion_tokens=args.max_output, **options,
    )
    text = reasoning = ""
    calls: dict[int, dict[str, str]] = {}
    finish = usage = None
    for chunk in stream:
        usage = chunk.usage or usage
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        finish = chunk.choices[0].finish_reason or finish
        text += delta.content or ""
        reasoning += getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None) or ""
        for part in delta.tool_calls or []:
            call = calls.setdefault(part.index, {"name": "", "args": ""})
            if part.function and part.function.name:
                call["name"] += part.function.name
            if part.function and part.function.arguments:
                call["args"] += part.function.arguments
    if args.save_reasoning:
        args.save_reasoning.write_text(reasoning, encoding="utf-8")
    print(json.dumps({
        "effort": args.effort, "max_output": args.max_output, "thinking_budget": args.thinking_budget,
        "finish": finish, "seconds": round(time.time() - started),
        "prompt_tokens": usage.prompt_tokens if usage else None,
        "completion_tokens": usage.completion_tokens if usage else None,
        "reasoning_chars": len(reasoning), "visible_text_chars": len(serve.visible(text)),
        "tool_calls": [(c["name"], c["args"][:150]) for c in calls.values()],
    }, indent=1))
    if args.raw:
        print(json.dumps({
            "finish_reason": finish, "content_chars": len(text),
            "content_head": text[:800], "content_tail": text[-800:],
            "reasoning_head": reasoning[:400], "reasoning_tail": reasoning[-800:],
            "tool_calls_raw": [(c["name"], c["args"][:800]) for c in calls.values()],
        }, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
