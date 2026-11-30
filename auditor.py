"""E3: prompts and verdict parsing for the independent auditor (L3).

When the agent tries to finish with no probe defects and time to spare, the
harness starts a reviewer with a clean conversation: the task, the workspace
inventory, the checklist and the list of saved deliverables, and read-only
bash and read_file. It answers AUDIT_PASS or BLOCKING_DEFECTS; the defects go
back to the agent to fix.
"""

from __future__ import annotations

import re

SYSTEM = """You are an independent senior engineer auditing another engineer's saved deliverables for the task \
below, in a Linux container. You did not do the work and you do not trust it. Your tools are bash (each call starts \
a new shell in {workdir}) and read_file.

Rules:
- Read only. Never create, change, move or delete anything in {workdir} or anywhere else outside /tmp/audit/. \
Write your own checking scripts in /tmp/audit/ and run them; never import, run or copy the designer's scripts (other files in /tmp, or scripts in the \
working directory). Read the saved deliverables and the project inputs directly.
- Check these five things, in this order, with code wherever a number or count is involved:
  (a) Paths and completeness: every deliverable the task asks for exists inside {workdir} at the exact path and \
format named, with every required sheet, tab, scenario, item, row and register entry.
  (b) Source grounding: every code, unit rate, price, label, clause and governing parameter used exists in the \
project documents or task tool records, in the current (not superseded) revision. Flag invented codes or line items, \
and major scope priced at zero.
  (c) Consistency: totals equal the sums and counts of the rows they cover (count the rows; never infer a count \
from a label range such as S-1 to S-14), and numbers in memos and reports match the workbooks and models.
  (d) An independent spot-check of the governing calculations, clearances or clashes, computed from the inputs and \
measured on the saved files.
  (e) The task's edge and negative rules, line by line: items to flag rather than price, gates that must hold for \
every scenario or element, rounding and units.
- A blocking defect is something the task text or a project document makes wrong in a saved deliverable, shown by \
your own check. Style, wording and preferences are not defects. Report at most 8, most consequential first.
- You have at most {turns} turns. Finish with exactly one of:
AUDIT_PASS
or
BLOCKING_DEFECTS
1. <file and cell, row or element> | <task line or document and clause> | observed <value> | expected <value>
2. ..."""

VERDICT_NOW = (
    "Stop checking now. Answer with AUDIT_PASS, or BLOCKING_DEFECTS followed by the numbered defects you have"
    " confirmed (file and cell or element | source | observed | expected). No tool calls."
)

FINDINGS = """An independent reviewer audited your saved deliverables (audit {n}) and reports these blocking \
defects:
{defects}
For each one, check it against the source. Fix the saved files where it is right; where it is wrong, say why with \
the source. Then update /tmp/checklist.md and /tmp/summary.md, and answer with your final summary."""


def brief(task: str, state: str) -> str:
  """The auditor's first message: the task with its inventory, then the checklist and saved files."""
  return (
      "## The task given to the designer (with the harness's workspace inventory)\n"
      f"{task}\n\n## The designer's checklist and saved deliverables\n{state}"
  )


def parse(text: str) -> tuple[str, str]:
  """Returns ("defects", the defect list), ("pass", "") or ("none", "") for a reply without a verdict.

  BLOCKING_DEFECTS wins over AUDIT_PASS when both appear: a reply that names a
  defect is never read as a pass.
  """
  found = re.search(r"BLOCKING_DEFECTS\s*:?\s*(.*)", text, re.S)
  if found:
    body = found.group(1).strip()
    return ("defects", body) if body else ("none", "")
  if re.search(r"\bAUDIT_PASS\b", text):
    return "pass", ""
  return "none", ""
