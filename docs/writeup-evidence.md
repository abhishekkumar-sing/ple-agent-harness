# Evidence for the Stage 1 writeup

Findings from our runs worth citing in the writeup, each with its source.

## A file checker can push the agent away from the task's own rules (E3 mechanical)

- **Source:** `runs/e3-nrl-qwen-1/attempt1/jobs/dev/data-hall-mep-routing__vf8YwEL/agent/serve.log`, lines 78 and 80.
- **What happened:** the harness probe read the IFC model under the file's declared unit (all lengths in millimetres). The task's own convention places elements in metres inside a millimetre file. Under the probe's reading, the first saved model showed `IFC clashes over 2 mm: 8890`, and the probe counted them as defects (`defects: 8927`). The next probe showed 13 clashes. Most likely the agent had moved the model toward the probe's unit reading, away from the task's.
- **Interpretation:** 8,890 overlaps is probably what a correct metre-placement model looks like when it is read as all-millimetre. A check that does not know the task's convention reported a correct model as broken, and the agent obeyed the check rather than the task. E3 mechanical scored 0.
- **Change (E4, commit `9ba9ee1`):**
  - the probe reports file and syntax sanity only (`file_sanity_flags`);
  - it states the unit reading it used and says the task text governs;
  - IFC overlaps are informational and never counted;
  - the auditor's findings need a witness (a script output, or a quoted clause beside the conflicting text), and a witnessed finding outweighs the probe.
- **Lesson for the writeup:** deterministic checks help only where they encode the grader's actual contract. A generic check that is confidently wrong is worse than no check, because agents treat tool output as ground truth.
