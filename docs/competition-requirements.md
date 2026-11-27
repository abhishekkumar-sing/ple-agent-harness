# Competition requirements

These requirements come from the Kaggle competition Overview and Rules pages as rendered on 2026-11-26. The full text and screenshots are in `../../docs/kaggle/` in the workspace, and `../../docs/kaggle/README.md` describes how to take a new snapshot. Where this page and the kit's `docs/rules.md` differ, the Kaggle page is newer. [Kaggle competition](https://www.kaggle.com/competitions/physical-engineerings-last-exam/overview)

## Deadlines

| Date (23:59 UTC) | Event |
| --- | --- |
| 5 January 2027 | Final deadline for the Kaggle Writeup and the committed repository with `artifacts/` |
| 19 January 2027 | Stage 1 judging complete; the top 100 advance |
| 26 January 2027 | Stage 2 complete and winners announced |

Each team submits once. A submitted Writeup can be withdrawn, edited, and resubmitted until the deadline. Drafts that are not submitted are not judged.

## What to submit

- **Writeup.** One Kaggle Writeup of at most 2,000 words. Put the repository URL under Project Links and the 40-character commit SHA at the top. Include a Media Gallery cover image and three figures: an architecture diagram, a score-versus-cost plot, and a failure breakdown on the 29 dev tasks.
- **Repository commit.** Include `submission.yaml`, `serve.py`, `harness.py`, an MIT or Apache-2.0 `LICENSE`, and the unpacked `artifacts/` from `uv run python eval/run.py`. The commit must pass `uv run python -m kit check` and `uv run python -m kit artifacts`. `artifacts/` is limited to 512 MiB and 10,000 files, with no Git LFS or symlinks. A private repository needs the `ple-submission` GitHub App and must be public at competition close.
- **Model.** Set `model_api` to one of the 11 `google-cloud/<id>` models. The Overview also mentions "8 official" models, but its own table and the kit list 11.
- **Local artifacts.** `artifacts/` may be generated with a self-hosted open-weight model or a personal API model and judge. Switch `model_api` to the target sponsored model before committing, and state the actual model and judge in the Writeup. Organizers re-score `artifacts/` with the official judge.

## Stage 1 rubric

| Criterion | Points | What judges look for |
| --- | ---: | --- |
| Insight and failure analysis | 25 | Real dev-set failures, controlled ablations stated as "we added X and the dev score went from A to B", and ideas that failed |
| Engineering reasoning | 25 | One dev task's trajectory compared with a licensed engineer's workflow, showing where reasoning held and which domain skills mattered |
| Cross-model generalizability | 15 | Results on the 29 dev tasks with at least two models, local models included, showing which changes help every model and how model choice shifts accuracy and token cost |
| Efficiency and scaling | 20 | Dev score plotted against compute budget, with the plateau and remaining headroom marked |
| Clarity and visuals | 15 | Writing for an ML reader without an engineering background, the headline finding near the top, and the three figures |

Entries must pass the kit's automated checks before the Writeup is scored, and may be pre-screened on a small subset of hidden tasks.

## Stage 2

- The evaluator clones the commit and runs `install` once on Debian Bookworm, with a 30-minute limit and `/opt/harness` capped at 2 GiB compressed. It then runs the smoke test: the server must bind `0.0.0.0:$PORT` within 120 seconds, write a test file, and send `done`.
- It grades the committed `artifacts/` and reruns a random sample of dev tasks live. A failed reproducibility check or hard-coded output disqualifies the entry.
- It runs the 56 hidden tasks (23 mechanical, 18 electrical, 9 civil, 6 structural) three times each. Each task gets 2 CPUs, 4 GB RAM, a read-only `/opt/harness`, 1 GB each of writable `/tmp` and `$HOME`, and 6 hours. Claude Opus 5.5 judges open-ended deliverables.
- Cost is the average at Vertex AI Model Garden list prices. [Google models](https://cloud.google.com/model-garden/pricing) · [Partner models](https://cloud.google.com/model-garden/partner-models/pricing)
- Prizes go to the top three systems by mean score among those on the score-versus-cost Pareto frontier, with a mean of at least 0.138. Ties break on the Writeup score, then the earlier submission.
- Evaluator faults and sponsored-endpoint outages are retried without penalty. HTTP 400 responses, unrecovered crashes, and timeouts count against the score.

## Gaps in the current entry

- The repository has no `harness.py`. Add one before the Stage 2 commit.
- Request shapes have not been tested on a sponsored model. A rejected parameter returns a 400 that counts against the score.
- The dev runs so far use one model. The rubric needs at least two.
