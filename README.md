# PLE agent harness

The E0 control uses the official PLE local-model starter at kit revision `5cf736f`. `serve.py` is the WebSocket entry point and runs the agent in `harness.py`. Its agent loop and task bridge are unchanged except for the opt-in `THINKING_TOKEN_BUDGET` setting, which keeps Qwen from spending whole calls on hidden reasoning ([E0 evidence](docs/e0-baseline.md)). The pilot uses the served model ID `Qwen/Qwen3.8-Flash-Next` through a local OpenAI-compatible endpoint.

## Set up the evaluator

From the repository root, install the locked Python 3.12 environment, which includes Harbor 0.20.0. Keep the PLE kit in `../ple` and the verified dev tasks in `dataset/tasks/`.

```bash
uv sync --locked --python 3.12
export PATH="$PWD/.venv/bin:$PATH"
export PYTHONPATH="$(realpath ../ple)"
export PYTHONDONTWRITEBYTECODE=1
python -m kit validate .
```

Each model has a git-ignored profile in `models/<name>.env` with `PLE_MODEL_BASE_URL` (ending in `/v1`), `MODEL_API_KEY`, and `PLE_MODEL_API`, the `model_api` for that run. A profile can also override the entry's env values with `PLE_SET_<NAME>=value`, where an empty value removes the setting. `models/example.env.example` shows the format. Pick a profile per run with `PLE_ENV_FILE=models/<name>.env`; `.env` is the default. The launcher applies the profile to the run's own copy of the entry and records it in `e0-revisions.txt`, so switching models needs no commit. The committed `submission.yaml` stays the default.

## E0.1 exit check

E0.1 adds `EXIT_CHECKS` to the E0 starter. When the model answers without a tool call, the loop asks it to verify every deliverable on disk instead of ending the run, up to that many times. It accepts the answer once the model has used a tool since the last check, or near the deadline. Each check and its outcome are logged as `exit_check` lines in the run's `agent/ple-agent-harness.txt`. Run the offline tests with:

```bash
PYTHONPATH=. MODEL_NAME=test .venv/bin/python -m unittest discover -s tests
```

## E1 workspace inventory

E1 adds `RECON` to E0.1. Before the first model call, one shell command in the task container lists example, template, schema and contract files, revision markers in file names, the importable format libraries, conversion tools, and the file tree. The output is appended to the task message, so compaction keeps it. Two system-prompt rules ask the model to prefer an installed library over hand-written file syntax, and to check each deliverable against the task's own example or contract with a script. The run log records `recon ok chars=N` or `recon failed`.

## E2 verification

E2 adds `VERIFY` to E1. When an exit check fires, the harness runs `task_scripts/probe.py` in the task container over deliverable-format files changed since the task started, recursing into `.zip`, and appends the report to the check. It reports IFC units, entities and SI extents; DXF `$INSUNITS` and extents; spreadsheet formulas without cached values, error cells and unprefixed modern functions; CSV rows and empty cells; and PDF and DOCX pages, paragraphs and tables. The probe uses the standard library, plus `ifcopenshell`, `ezdxf` or PyMuPDF when installed, and the agent cannot change it.

System-prompt rules ask the agent for several things:

- a checklist in `/tmp/checklist.md`;
- a measurement against a known real quantity, with no rescaling of a check;
- spacing counts derived from the clause's end conditions;
- an explicit criterion for "governing";
- live formulas with cached values;
- a backup of a passing deliverable.

A one-time warning arrives with 15 minutes left. Recon and the probe scan the project roots that exist: the workdir, `/filesystem`, `/app/files`, and `/app/output`. Both skip task tool servers, meaning any folder holding `mcp.json`. Recon lists files with `task_scripts/inventory.py`, which summarizes the largest folders only when the list exceeds its budget.

## E2.1 additions

E2.1 extends `VERIFY`. The IFC probe triangulates each model once, in world coordinates. From that pass it reports:

- extents;
- clashes over 2 mm, using `ifcopenshell.geom.tree` with flow segments and fittings tested against all other solids, and spatial elements and openings excluded;
- near contacts within 25 mm of a flow segment, which insulation or clearance rules can turn into clashes.

The clash checks are skipped above 3,000 solids or 300,000 triangles, because a search is one C++ call that cannot be interrupted. Near contacts are reported for information and never count as defects. The probe also flags deliverable scripts in an output folder that are newer than their outputs, and counts ticked and unticked items in `/tmp/checklist.md`. It ends with a `file_sanity_flags: N` total (named `defects: N` before E4).

The harness runs the probe at four points:

- on the first `write_file` or `edit_file` of a deliverable format;
- every 15 turns, on files changed since the last run;
- with the 15-minute warning;
- at each exit check.

The probe's time limit never runs into the time kept for the final summary. While the probe reports defects and more than 15 minutes remain, an exit check is repeated, up to `EXIT_CHECKS` times.

Recon seeds the checklist, and the agent is reminded once at turn 18 if the file is still the seed. On tasks with their own tools, recon adds a hint to read the records those tools hold before designing.

For compaction:

- Notes requests use a 2,000-token thinking budget.
- Notes a model tried to save with `write_file` are recovered from the call.
- When notes still fail, older tool results are trimmed.
- `NOTES_WITHOUT_TOOLS=1`, which is off by default and untested live, sends notes requests with no tools.

## E3.0 cost and throughput

`OFFLOAD_OBS=1`, which is off by default so that E2.1 comparisons stay clean, adds two token guards. Bash output over 4,000 characters is saved to `/tmp/obs_*.txt` in the task container, and the model sees its first and last 1,500 characters and the path. A read is replaced by a short note only when its SHA-256 equals the last read of that path and the earlier tool message still starts with exactly that content. An edited, truncated, trimmed or compacted file is read in full.

`PLE_TRIALS=N` runs N tasks at once. The preflight allows more than one only when every selected task needs 4,096 MB or less, checks that the N largest fit in Docker's memory together, and warns when `param-dap` containers are running.

## E4 probe, audit and compaction changes

E4 acts on the E3 post-mortem. In mechanical, the agent rejected a correct audit finding (the task wants placement translations in metres in a millimetre file) by citing the probe's all-SI reading. Now:

- **Probe.** The total is `file_sanity_flags`: file and syntax sanity only, not the grader. The IFC section states its unit reading, says that the task text overrides it, and lists every product class. IFC overlaps are still shown but never counted.
- **Audit.** `AUDITS=1`, and an audit has 12 turns. Before the first turn, `task_scripts/audit_digest.py` runs in the container and adds leads to the brief:
  - (a) IFC classes named in the task, against the classes and example element names in the saved files;
  - (b) superseded inputs (marked in their path, or a lower revision of a document that exists at a higher one), and deliverable lines that mention them;
  - (c) rows with a quantity but zero labour, or zero in every cost cell;
  - (d) every saved file, `.zip` members included, with its sheets and tables.

  Every reported defect needs a witness: a script output, or a quoted source clause next to the conflicting deliverable text. The full audit text goes to the log and to `/tmp/audit_report.md`. The findings message tells the agent that a witnessed finding outweighs the probe.
- **Compaction.** Every compaction appends the standing rules and the current `/tmp/checklist.md` to the notes. An empty notes reply is logged with its raw content and any tool calls. When notes run without thinking, an unclosed `<think>` counts as text. The Qwen profiles compact at 95,000 tokens, down from 170,000.

## E4.1 changes

E4 hid IFC overlaps behind the task's unit wording. The agent then built the mechanical model the grader measured with 59,314 clashes; in E3, it had 31. E4 civil scored 0 on a file with no `HEADER;` line. E4.1 changes:

- **Probe.** Every `.ifc` file has its ISO-10303-21 framing checked as plain text:
  - the sections must come in order: `ISO-10303-21;`, `HEADER;`, the three `FILE_*` records, `ENDSEC;`, `DATA;`, `ENDSEC;`, `END-ISO-10303-21;`;
  - the file must not start with a UTF-8 byte order mark.

  Where ifcopenshell is installed, the probe also runs `ifcopenshell.validate` on the file path. Broken framing, parse errors, schema errors and clashes over 2 mm all count in `file_sanity_flags`. IFC files are measured in their declared project unit, as standard IFC tools read them. The prompt asks for IFC written with ifcopenshell and checked with its validator.
- **Audit.** 16 turns in two phases:
  - **Phase A** (turns 1–5) sees the task and the digest only. It writes `/tmp/audit/expected.md`: the governing rules, the caveats and open items, the hard gates, and the required rows.
  - **Phase B** then gets that file and the designer's checklist and file list. It marks every item `VERIFIED`, `BLOCKING_DEFECT` or `UNCHECKED`.

  `AUDIT_PASS` needs every item verified. An item line marked `BLOCKING_DEFECT` blocks even if the auditor also writes `AUDIT_PASS`.
- **Digest.**
  - The revision section says to update a row to the current revision, not delete it. The standing rules and the findings message say the same.
  - A new section (e) lists rows that leave a column blank when every other row fills it.
- **Notes.** The Qwen profiles set `NOTES_WITHOUT_TOOLS=1`.

## E4.2 changes

In E4.1, the civil audit blocked on a defect in the designer's `/tmp/checklist.md` and never saved `/tmp/audit/expected.md`. MEP scored 0 on 12 `clear_height` violations: containment heads with their underside at 2.1 m, against a 2.6 m rule. The probe's geometric clash count was right (0); it did not show elevations. E4.2 changes:

- **Audit.**
  - On the last phase A turn, if `/tmp/audit/expected.md` is missing, the auditor is told to write it now. Phase B then starts by requiring it.
  - The list has 8 to 12 grade-deciding items, and phase B batches scriptable checks into one or two scripts.
  - A defect whose target is a `/tmp` path other than `/tmp/audit` (the designer's notes) is dropped. Defects on a file under the workdir, a missing deliverable, or `FINAL_MESSAGE` still block. If nothing is left, the verdict is a pass.
  - Only numbered defect entries and `ITEM` lines count as defects. In E4.1, five auditors wrote the heading over "(no entries …)" text and still blocked. A heading with no entries is logged as `verdict=none`.
  - The log line counts verified, defect and unchecked items and the dropped defects. Unchecked items never block.
- **Probe.** The IFC section lists each class's lowest underside (world z, with the lowest element's name), for clear-height and headroom rules.
- **Final message.** Text streamed before a cancel replaces a saved fallback only in the wrap-up call (no tools), in a continued long answer, or when no fallback is saved.
- **Notes.** A notes reply under 80 visible characters counts as empty: one retry, then notes written from the saved state. The prompt no longer says "Answer with notes", which Qwen echoed as the single word `notes`.
- **Hosted-model settings,** off by default and set per profile:
  - `STRIP_REASONING_CONTENT=1` drops `reasoning_content` from the assistant turns sent back. Provider fields such as Gemini's `extra_content` thought signature are kept on the call they came with.
  - `COMPACT_MODE=summarize` never trims old tool results in place, so the cached prompt prefix survives between compactions. It still trims when the context is full.
  - `VISION_READ_FILE=1` makes `read_file` on a PNG, JPEG, GIF or WebP image (at most 2 MB) return a short note in the tool result. The image itself goes in a following user message, because tool messages cannot carry images. Only the newest image keeps its data after a compaction. The Chat Completions path only.
  - At most 8 images stay in the conversation. A turn that would pass 8 compacts first, so earlier messages are not changed between compactions. When no notes can be written that turn, older image data is removed. A turn loads at most 8 images. The image message always follows every tool reply of its turn.
- **Probe errors.** A probe that ends without its `file_sanity_flags` line (a crash in a file reader, or a timeout) is logged as `probe crashed`. The agent gets a `PROBE ERROR` notice saying the files were not all checked. The probe's preamble now matches the standing rules: the task governs content, and files must read correctly in standard tools in their declared units. It no longer says the task text overrides unit conventions.
- **Notes.** Every set of notes ends with a `## Hard Side Constraints & Negative Rules` section. It copies verbatim the prohibitions, the open and closed items, the clearance minimums and limits with units, and any required exact wording.
- **Launcher.** `kit check` runs with `--cancel-test`.

## E4.2.1 audit verdict lines

In E4.2 the civil auditor deliberated in its reply ("must I output BLOCKING_DEFECTS?") and ended with `AUDIT_PASS`; the parser read the earlier mention as 5,630 characters of defects. Now:

- A verdict is the last marker at the start of a line: `BLOCKING_DEFECTS`, `AUDIT_PASS` or `NO_VERDICT`, alone or followed by a colon. A marker inside a sentence is ignored.
- Under `BLOCKING_DEFECTS`, numbered and `ITEM` lines marked `VERIFIED` or `UNCHECKED` are not defects. When none remain, the log says `verdict=none` and the answer is accepted.
- The prompt adds `NO_VERDICT` for "no defect confirmed, some items unchecked". Any marker ends the audit.
- The probe line-buffers its output and prints broken STEP framing at once, so a segfault in `ifcopenshell.geom` (exit 139, seen 11 times on the E4.2 MEP model) cannot hide it or the files measured before it.

## Run the E0 pilot

After the offline checks, run the real Qwen pilot with a new run name. The launcher first runs `scripts/preflight.py`, which sends one request with the entry's reasoning settings and stops on a 400, stops when Docker has less memory than a selected task needs, and warns when pypi.org is unreachable for a task image that installs packages. The launcher prepares a checkout of the committed entry under ignored `runs/entries/`, runs `kit check`, then runs the evaluator with a single trial at a time. It writes the evaluator results, a score and usage TSV, and the harness and kit revisions under `runs/<run-name>/`. Use the sibling PLE kit and downloaded dataset as read-only inputs.

```bash
bash scripts/run-e0.sh e0-initial small
bash scripts/run-e0.sh e0-1 full
bash scripts/run-e0.sh e0-2 full
```

Use the `site` suite for a one-task diagnostic. Run the `full` suite after provisioning enough Docker memory for the 8 GB task containers and serve stack. It spans all four disciplines and uses automated checks. The separate `judged` suite covers `lv-cable-sizing` and `engineers-estimate-check` and requires a configured judge.

Every selected task must have a measured score and finish without a harness error. At least one score must exceed zero. Compare the two full repeats under the same settings before introducing ADK. See the [competition requirements](docs/competition-requirements.md), [E1 results](docs/e1-results.md), [E2 results](docs/e2-results.md), [entry plan](docs/ple-kaggle-entry-plan.md), [E0 evidence checklist](docs/e0-baseline.md), and [ADK implementation plan](docs/adk-integration.md).
