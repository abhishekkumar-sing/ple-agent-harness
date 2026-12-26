# Verify-First PE Agent Harness

Autonomous engineering agent harness for **Google – Agent Harness on Physical-Engineering's Last Exam (PLE)**.

Engineering agents rarely fail because they cannot write code; they fail on silent file errors, unseen CAD drawings, context blowups, untouched starter placeholders, and false completion signals. This harness replaces self-reported completion with deterministic deliverable probes, vision and payload guards, a fresh-context two-phase PE auditor, and bounded repair with verified rollback, with no task-ID branching and no new dependencies since the baseline harness (`pyproject.toml` and `uv.lock` unchanged).

- **Stage 2 model (`submission.yaml`):** `google-cloud/gemini-4-neon`
- **Dev benchmark (29 tasks, local `Qwen3.8-Flash-Next`, same `gemini-4-hydrogen-judge`):** `0.2840` → **`0.3658` weighted (+28.8%)**; `0.3117` → **`0.3997` unweighted**
- **Live frontier calibration (`gemini-4-neon`, full vision):** **`0.9491`** on `data-hall-device-takeoff` (242 image reads, 0 HTTP errors) and **`0.3524`** on `mv-conveyance-study`
- **Verification:** `python -m kit artifacts .` passes **29/29** dev tasks (`226.5 MiB`, `683` files, max trajectory `8.0 MiB`); `kit check` passes **8/8** stages against live `gemini-4-neon`; **208** offline unit tests (`207` pass, `1` skipped)

---

## Architecture

Only the core agent loop and the PE auditor call the LLM; workspace recon and deliverable probing are deterministic and run read-only inside the task container.

1. **Zero-LLM recon & input guards (`task_scripts/inventory.py`, `harness.py`)**
   - Deterministic workspace inventory (examples, templates, schemas, contracts, file names with revision markers, file sizes) plus MCP tool hints, shown to the agent before its first turn.
   - PNG/JPEG framing validation before images are sent, downscaling above `3000 px` or `2 MB`, a `10 MB` inline image budget, trimming each serialized request toward `18.5 MB`, and refusal of raw binary PDF/ZIP/Office reads with an extraction hint.
2. **Guarded core loop (`harness.py`)**
   - Offloads Bash outputs over `4,000` characters to `/tmp/obs_*.txt` with head/tail previews; repeated reads of unchanged files are detected by SHA-256.
   - Summarizes context into structured notes that keep a "Hard Side Constraints & Negative Rules" section (`COMPACT_MODE=summarize`), force-trims on overflow, batch-clears stale images, and recovers from HTTP 413 and bad-request errors by retrying against the freshly compacted conversation.
   - `STRIP_REASONING_CONTENT=1` strips reasoning text while preserving Gemini 4 tool-call `thought_signature` fields across multi-turn calls.
3. **Read-only deliverable probe (`task_scripts/probe.py`)**
   - Checks IFC STEP syntax, `ifcopenshell.validate`, declared project units, world-space extents, lowest undersides (clear-height rules), and overlaps over `2 mm`; DXF `$INSUNITS` and extents; XLSX uncached formulas, error cells, and modern functions missing their `_xlfn.` prefix; CSV, PDF, and DOCX facts.
   - Treats starter placeholder files not modified since the run started as missing, logs real file defects apart from unticked `/tmp/checklist.md` items, and keeps the last flags if a probe crashes.
4. **Fresh-context two-phase PE auditor (`auditor.py`, `task_scripts/audit_digest.py`)**
   - **Phase A** reads only the task, its sources, and a deterministic digest, and writes an independent `/tmp/audit/expected.md` (freshness-checked, with a tool-free rescue turn if it is missing).
   - **Phase B** audits the saved deliverables item by item (`VERIFIED`, `BLOCKING_DEFECT`, `UNCHECKED`); the verdict (`BLOCKING_DEFECTS`, `AUDIT_PASS`, `NO_VERDICT`) is parsed through markdown formatting, with a saved-report fallback. `AUDIT_PASS` needs every item verified.
5. **Bounded repair & safe exit (`harness.py`)**
   - Up to 3 time-gated re-check passes, verified rollback to a passing snapshot (re-probed before its flags clear), and a wrap-up reserve before the deadline.

---

## Results Summary

### Same-judge 29-task dev sweep (`gemini-4-hydrogen-judge` for 17 judged tasks, automated checks for 12)

| Model | Harness | Unweighted | Weighted | Mech | Elec | Civil | Struct |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen3.8-Flash-Next (local) | Baseline | 0.3117 | 0.2840 | 0.1856 | 0.3803 | 0.3739 | 0.2377 |
| Qwen3.8-Flash-Next (local) | Intermediate | 0.3807 | 0.3618 | 0.3362 | 0.3782 | 0.4899 | 0.2183 |
| Qwen3.8-Flash-Next (local) | **Final** | **0.3997** | **0.3658** | 0.2883 | **0.4244** | **0.5374** | 0.2293 |
| Gemma 4 (local) | Baseline | 0.0819 | 0.0785 | 0.0619 | 0.1092 | 0.0955 | 0.0248 |
| Gemma 4 (local) | **Final** | **0.0854** | **0.0839** | 0.0820 | 0.0982 | 0.1069 | 0.0143 |

- **Kimi K2.5 on AWS Bedrock (GLM-5 judge, baseline vs. intermediate build capped at `SPEND_CAP_USD=3.50`):** weighted score rose `0.1650` → `0.1804` while 29-task spend fell from USD 69.78 to USD 67.13; 3-run repeats on 3 tasks lifted the pooled score `0.222` → `0.360` (+62%).
- **Live frontier calibration (paid Gemini API via AI Studio, full vision; list-rate token estimates):**

| Task | Model | Score | Agent time | Cached input | Est. cost |
| --- | --- | --- | --- | --- | --- |
| `data-hall-device-takeoff` | `gemini-4-neon` (final) | **0.9491** | 67.4 min | 91.17% | USD 9.14 |
| `mv-conveyance-study` | `gemini-4-neon` (final) | **0.3524** | 55.6 min | 94.14% | USD 10.53 |
| `mv-conveyance-study` | `gemini-4-hydrogen` (pre-final) | 0.3128 | 48.9 min | 89.6% | USD 6.05 (cap hit) |

> **Artifact disclosure:** The 29 committed dev `artifacts/` were generated by this submitted harness running local `Qwen3.8-Flash-Next` (17 judge-graded tasks scored with `gemini-4-hydrogen-judge`; 12 deterministic tasks scored by automated checks). `submission.yaml` targets `google-cloud/gemini-4-neon` for Stage 2.

---

## Repository layout

```text
.
├── serve.py           # WebSocket server entry point for the PLE kit
├── harness.py         # Core agent loop, guards, compaction, repair, rollback
├── auditor.py         # Fresh-context two-phase PE auditor and verdict parser
├── taskbridge.py      # Task container bridge
├── task_scripts/      # Read-only container scripts (inventory, probe, audit_digest)
├── submission.yaml    # Stage 2 submission manifest (google-cloud/gemini-4-neon)
├── artifacts/         # 29/29 dev task artifacts
├── tests/             # 208 offline unit tests
├── models/            # Model profiles (git-ignored; models/example.env.example shows the format)
├── scripts/           # Preflight checks and evaluation runners
├── docs/              # Development history and technical notes
├── pyproject.toml     # Locked Python 3.12 dependencies (Harbor 0.20.0)
├── uv.lock
└── LICENSE            # MIT
```

---

## Setup & verification

Install the locked Python 3.12 environment from the repository root, with the PLE kit in `../ple` and the dev tasks in `dataset/tasks/`:

```bash
uv sync --locked --python 3.12
export PATH="$PWD/.venv/bin:$PATH"
export PYTHONPATH="$(realpath ../ple)"
export PYTHONDONTWRITEBYTECODE=1
```

Validate the submission manifest, the committed artifacts, and the offline unit tests:

```bash
python -m kit validate .
python -m kit artifacts .
PYTHONPATH=. MODEL_NAME=test .venv/bin/python -m unittest discover -s tests
```

### Model profiles and local runs

Each model has a git-ignored profile in `models/<name>.env` (see `models/example.env.example`) with `PLE_MODEL_BASE_URL` (ending in `/v1`), `MODEL_API_KEY`, `PLE_MODEL_API`, and optional `PLE_SET_<NAME>=value` overrides, so switching models needs no change to `submission.yaml`.

```bash
# RUN_NAME, then a task set: site, small (default), full, judged, or a comma-separated task list
PLE_ENV_FILE=models/<name>.env bash scripts/run-e0.sh <run-name> small
```

Before any task spends model time, `scripts/preflight.py` fails if the model refuses the configured request settings or Docker has less memory than a selected task needs, and warns when pypi.org is unreachable for a task whose image installs packages. Run output goes to the git-ignored `runs/<run-name>/`.

---

## License

MIT License. See [LICENSE](LICENSE).
