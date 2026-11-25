# ADK implementation plan

Add ADK after the scored E0 control. E1 changes workflow routing and keeps the starter's model, prompts, tool capabilities, task release, and limits fixed. Measure reconnaissance, Rust verification, auditing, and context compaction in their own comparisons.

## Pin dependencies when E1 starts

Add a Python 3.12-compatible `google-adk` 2.x release to `pyproject.toml` and regenerate `uv.lock`. When repository code starts importing Pydantic for boundary schemas, declare it as a direct dependency. Keep the starter's WebSocket and OpenAI SDK pins for E1 unless the resolver requires a change. Record any such change in the experiment log. Use the same repo-local `.venv` and locked kit build. [ADK installation](https://adk.dev/get-started/installation/)

## Keep ADK imports at the orchestration boundary

| File | ADK components | Contract |
| --- | --- | --- |
| `harness.py` | `Agent`, `Workflow`, `Runner`, in-memory sessions | Build the root graph for the current PLE task. Drive graph events and return the final outcome to `serve.py`. |
| `pcove/tools.py` | `FunctionTool` | Wrap async actions backed by the current `taskbridge.Session`. |
| `pcove/auditor.py` | `Agent`, separate in-memory session | Review saved deliverables from an explicit evidence packet in the later auditor experiment. |
| `pcove/governor.py` | Optional `EventsCompactionConfig` | Apply session and context limits. Keep the wall-clock guard independent of ADK. |

`serve.py` owns the PLE WebSocket lifecycle. `taskbridge.py` transports evaluator requests. Keep ADK imports out of both files, the domain schemas and recon code, and the Rust verifier. Bind the task to its own tools and sessions and release them at task completion. [Graph routes](https://adk.dev/graphs/routes/) · [ADK sessions](https://adk.dev/sessions/session/index)

## Expose tools through the active task bridge

Create named async callables and register each with `FunctionTool(func=...)`. The callable supplies the name and docstring. Preserve the starter's tool names and equivalent argument semantics for E1, including edit and MCP actions where the starter exposes them. [FunctionTool source](https://github.com/google/adk-python/blob/main/src/google/adk/tools/function_tool.py)

- **Execute commands.** Await `Session.exec()` and return its `exit_code`, `output`, `truncated`, and `timed_out` fields as structured data. Pass a timeout bounded by the remaining task time. Let cancellation propagate to the workflow.
- **Read files.** Treat `Session.read_file()` as a bytes boundary. Decode bounded text when appropriate. Keep large and binary files in the task container and return extracted fields or retrievable references. Preserve the protocol's 10 MB per-read limit and distinguish a failed or truncated read from complete content.
- **Write files.** Preserve the path, content, and append behavior supported by `Session.write_file()`. Report the actual byte count or error. Keep write actions out of the auditor's tool set.
- **Preserve the task boundary.** Pass project commands and file operations through the evaluator bridge. Keep native CAD and document parsing in the task container. Use the bundled Rust verifier for deterministic checks on compact inputs.

## Drive one graph through the declared model

Use documented Python `Workflow` edges with callable and agent nodes. Start E1 with the existing solver behavior. Add explicit transitions for reconnaissance, saved-candidate verification, review, repair, and finalization as the later experiments land. Route on typed state such as the Rust result, remaining repair attempts, and the deadline. Keep Rust responsible for deterministic calculations, coverage, and candidate comparison. [ADK graph routes](https://adk.dev/graphs/routes/)

Pass a model connector to each agent that uses the evaluator-provided `MODEL_NAME`, `MODEL_BASE_URL`, and `MODEL_API_KEY`. Use the same connector for the solver, auditor, and any enabled summarizer. Verify streaming chunks, tool-call identifiers, finish reasons, usage, and provider-specific request limits before the first scored ADK run. [ADK model connectors](https://adk.dev/agents/models/)

## Isolate the auditor and preserve evidence

Run the auditor in a new in-memory session with read-only task tools. Give it governing sources and revisions, expected entity and constraint pairs, the Rust results, and references to saved files. Have it return findings with evidence and proposed repairs. Keep candidate promotion, writes, and the bounded repair loop in the main workflow. Test that the actual auditor model request contains no designer transcript or unrelated state. [ADK agent context](https://adk.dev/agents/llm-agents/)

Keep the governing ledger and `_state/params.json` in task-local storage. Clip tool output before it enters model history and retain a handle for retrieving the original observation. Restore the governing ledger when rendering compacted context. Leave `EventsCompactionConfig` disabled for E1 and enable it only for its own comparison. Count any summarizer requests and verify that an older quantity, its unit, and its source remain retrievable. The deadline guard must still cancel outstanding work and leave time to restore the best verified candidate. [ADK context compaction](https://adk.dev/context/compaction/)

## Check the runtime before scoring E1

Disable cloud tracing, remote log exporters, remote session and artifact stores, and hosted tools. Keep only redacted, local dev metrics. Run the kit's container checks with the expected outbound route limited to the model endpoint. Verify startup, streamed tool calls, MCP, tool timeouts, cancellation, and absence of cross-task state. Measure peak memory against the serve container's 4 GB cap. [ADK Cloud Trace configuration](https://adk.dev/integrations/cloud-trace/) · [PLE rules](https://github.com/google-research/ple/blob/main/docs/rules.md)
