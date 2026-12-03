# Evidence for the Stage 1 writeup

Findings from our runs worth citing in the writeup, each with its source.

## Telling the agent to discount a correct check cost the mechanical task (E3 → E4)

- **E3** (`runs/e3-nrl-qwen-1/.../data-hall-mep-routing__vf8YwEL`):
  - The task text asks for "millimetre project units (but placement-matrix translations in metres!)". The harness probe reads IFC files the way standard tools do (`ifcopenshell.geom`, every length scaled by the declared unit).
  - Under that reading it flagged `IFC clashes over 2 mm: 8890` on an early model (`agent/serve.log` line 78).
  - The agent then kept the whole file in millimetres and recorded that as a deviation. The next probe showed 13 clashes.
  - **Grader:** `valid 1.0`, `clash_count 31`, cable tray and chilled-water coverage 1.0 in every row. It failed only on the busway class.
- **E4** (`runs/e4-nrl-qwen-1/.../data-hall-mep-routing__bjTHkhA`, commit `7d94054`):
  - We had guessed the 8,890 clashes were the probe misreading a correct metre-placement model. So we made overlaps informational, and the probe said "if the task states another convention (e.g. placements in metres in a millimetre file), the task governs".
  - The probe then reported 17,600 overlaps 12 times. The agent followed the task text literally: metre translations in a millimetre file.
  - **Grader:** `clash_count 59314`, coverage 0 in rows B–F, 20 of 22 chilled-water consumers unreached, score 0.
- **Lesson:**
  - The probe's reading matched the grader's. Our guess that it did not was the error.
  - A deterministic check that measures the file the way the standard toolchain does is evidence. The harness should not tell the agent to discount it on the strength of prose.
  - When task prose and the toolchain disagree, the file has to satisfy the toolchain, because graders are built on it.
- **Second lesson, about our process:** we changed a check on a hypothesis that one run could have tested. A metre-placement model measured in the grader's toolchain would have shown the clash count before we changed the probe.

## A missing STEP header zeroed a solved task (E4 civil)

- **Source:** `runs/e4-nrl-qwen-1/.../data-center-site-model__8ZX9ZVM/verifier/metrics.json`, which reports `file:parse_error`, "Unable to parse IFC SPF header". E3 scored 1.000 on the same task.
- **What happened:**
  - The agent wrote its own STEP serializer and left out the `HEADER;` line.
  - It had read `docs/example.ifc`, which has that line, three times.
  - Its own checker parsed only entity lines. Our probe's text fallback did the same, because that container has no ifcopenshell, and so reported `file_sanity_flags: 0`.
  - The auditor caught a different real defect (unbracketed coordinate lists), but missed the header.
- **Lesson:** a file-syntax check has to check the file's framing, not only its records.
