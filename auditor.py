"""E3/E4: prompts and verdict parsing for the independent auditor (L3).

When the agent tries to finish with no probe defects and time to spare, the
harness starts a reviewer with a clean conversation: the task, the workspace
inventory, the checklist and the list of saved deliverables, and read-only
bash and read_file. It answers AUDIT_PASS or BLOCKING_DEFECTS; the defects go
back to the agent to fix. E4: the brief also carries a script's digest of leads
(task_scripts/audit_digest.py), and every defect needs a witness: a script
output, or a quoted source clause beside the conflicting deliverable text.
E4.1: two phases. Phase A reads only the task, its sources and the digest and
writes /tmp/audit/expected.md; phase B then sees the designer's checklist and
files and marks every expected item VERIFIED or BLOCKING_DEFECT. AUDIT_PASS
needs every item verified; there is no pass by default.
E4.2: 8 to 12 grade-deciding items, a save nudge on the last phase A turn,
phase B checks batched into one or two scripts, and defects aimed only at the
designer's /tmp working notes are dropped (see `notes_only`).
E5.5: expected items test correctness against every named source and required schema, with at most 2 format
items; a phase A that saves no expected.md gets one tool-less turn for the list (`LIST_NOW`); item and verdict
lines are read through markdown emphasis, bullets, headings and table pipes (`plain`); the verdict belongs in the
reply, and the harness reads /tmp/audit/*report*.md only when the reply has none.
"""

from __future__ import annotations

import re

SYSTEM = """You are an independent senior engineer auditing another engineer's saved deliverables for the task \
below, in a Linux container. You did not do the work and you do not trust it. Your tools are bash (each call starts \
a new shell in {workdir}) and read_file.

Rules:
- Read only. Never create, change, move or delete anything in {workdir} or anywhere else outside /tmp/audit/. \
Write your own checking scripts in /tmp/audit/ and run them; never import, run or copy the designer's scripts (other \
files in /tmp, or scripts in the working directory).
- You work in two phases, {turns} turns in all.
- Phase A, sources first (turns 1-{phase_a}): do NOT open the designer's deliverables, checklist or summary yet. \
Read the task text, the governing project documents and emails, and the harness digest below. Then write \
/tmp/audit/expected.md: a numbered list of the 8 to 12 items that decide whether the submission is correct (not \
every detail), each with its source (file and clause or line):
  (i) the governing dispositions and decision rules (what to conclude, recommend or select, and when each rule \
applies, including what an inconclusive or missing input requires);
  (ii) required caveats and limitations, and which items must stay open and which may be closed;
  (iii) quantitative and spatial hard gates (limits, counts, totals, clearances, coverage, clashes), with units;
  (iv) required files, sheets, rows and register entries, citing the current (not superseded) revisions;
  (v) code compliance of what is installed or specified (E5): open the project's equipment, schedule, wiring and \
commissioning records and list each installed or specified item that breaches the governing code and edition the \
task or its documents cite (cable type for its location, corrosion protection outdoors, ratings), with record and \
clause; a reply that answers only the literal question and omits such a breach is a defect.
{criteria}
- Phase B, adversarial check (the remaining turns): the harness then gives you the designer's checklist and saved \
files. Check every item of /tmp/audit/expected.md against the saved deliverables, with code wherever a number, \
count or geometry is involved. Put the scriptable checks together in one or two Python scripts in /tmp/audit/ \
instead of one turn per item. Measure IFC models as standard IFC tools do: in the file's declared project unit \
with ifcopenshell.geom, not an alternate unit reading, and count clashes and coverage that way. Count rows instead \
of inferring counts from label ranges. Do not accept the designer's reasoning for departing from a governing rule; \
judge the deliverable against the rule.
- A defect must be about a saved deliverable under {workdir}, a required deliverable that is missing there, or \
the designer's final answer (write FINAL_MESSAGE as its file). The designer's working notes in /tmp (checklist, \
summary, scripts) are not deliverables and never defects in themselves.
- A superseded revision in the digest is a lead: the fix is to cite the current revision, not to delete the row. \
A key column left blank on a populated design or schedule row is a lead too.
- VERIFIED means the content is correct, not merely present: an item where you note a gap, an omission or a \
wrong value is a BLOCKING_DEFECT (or UNCHECKED), never VERIFIED.
- Every item ends as VERIFIED (with what you checked) or BLOCKING_DEFECT (with a witness): (i) the output of a \
script you ran in /tmp/audit/ showing the mismatch, or (ii) a verbatim quote of the governing clause (file and \
section or line) plus the conflicting or missing deliverable text, both read from disk. An item you could not check \
is reported as UNCHECKED, never as VERIFIED. Style, wording, preferences and opinions are not defects.
- Finish with the item list, one line per item of /tmp/audit/expected.md:
ITEM <n> | VERIFIED | <what you checked>   or   ITEM <n> | BLOCKING_DEFECT | <witness>   or   ITEM <n> | UNCHECKED | <why>
then exactly one of these markers, alone on its own line:
AUDIT_PASS
(only when every item is VERIFIED), or
NO_VERDICT
(no defect confirmed but some items UNCHECKED; never write BLOCKING_DEFECTS without a confirmed defect), or
BLOCKING_DEFECTS
1. <file and cell, row or element> | <task line or document and clause> | observed <value> | expected <value> \
| witness: <script and its output line, or the quoted clause and the deliverable text>
2. ...
Report at most 8 blocking defects, most consequential first.
- Write the item list and the marker in your reply itself: this is mandatory. A report saved only to a file is \
recovered on a best-effort basis at most and may be lost."""

# E5.5: audits passed items that only checked a file or section existed, while the task's named worksheets,
# checklist and key standard went unchecked; formatted into SYSTEM and LIST_NOW
CRITERIA = (
    "  Each item must test substantive correctness: that a deliverable uses and agrees with a source, not that a"
    " file, section or heading exists. Every source the task text names as one to use or address (a checklist,"
    " worksheet, comment set, standard, register or record) gets an item that checks the deliverable against its"
    " content; every required output schema, key standard, template or file shape gets an item that checks the exact"
    " keys, columns and nesting against that standard. At most 2 of the items may be pure format or formality checks"
    " (a file exists, a date, a signature, a section heading)."
)
SYSTEM = SYSTEM.replace("{criteria}", CRITERIA)

SAVE_NOW = (
    "This is your last phase A turn. Write /tmp/audit/expected.md now, in one bash call, with the 8 to 12"
    " grade-deciding items and their sources."
)

PHASE_B = """Phase A is over. Your /tmp/audit/expected.md as saved:
{expected}

Phase B: open the designer's deliverables now and check every item above, one by one, as VERIFIED or \
BLOCKING_DEFECT with its witness. Do not read the standards or source documents again: phase A is over and the \
items above hold what you need. Open the deliverables in your first phase B call, and check the items in one or two \
batched Python scripts in /tmp/audit/. The designer's checklist and saved deliverables:
{state}"""

# E5.5: 16 of 24 Dec 14 Kimi audits ended phase A without expected.md despite SAVE_NOW; this asks once, with no
# tools, and the harness saves the reply as /tmp/audit/expected.md
LIST_NOW = (
    "Phase A is over and /tmp/audit/expected.md is not saved. Reply now, with no tool calls, with only the numbered"
    " list of the 8 to 12 grade-deciding items, each with its source (file and clause or line). The harness saves"
    " your reply as /tmp/audit/expected.md.\n" + CRITERIA
)

NOT_SAVED = (
    "/tmp/audit/expected.md is not saved. Your next call must write it (the 8 to 12 items from the sources),"
    " before you open any deliverable."
)

VERDICT_NOW = (
    "Stop checking now. List each item of /tmp/audit/expected.md as VERIFIED, BLOCKING_DEFECT or UNCHECKED, then"
    " answer, alone on its own line, AUDIT_PASS (only if every item is VERIFIED), NO_VERDICT (no confirmed defect"
    " but some items UNCHECKED) or BLOCKING_DEFECTS followed by the numbered defects you"
    " have confirmed, each with its witness (file and cell or element | source | observed | expected | witness)."
    " No tool calls."
)

FINDINGS = """An independent reviewer audited your saved deliverables (audit {n}) and reports these blocking \
defects:
{defects}
Each comes with a witness: a script output or a quoted source clause. For each one, check it against the source. \
Fix the saved files where it is right; where it is wrong, say why with the source. Where a row cites a superseded \
revision, update it to the current revision; do not delete it. Then update /tmp/checklist.md and /tmp/summary.md, \
and answer with your final summary."""


def brief(task: str, digest: str = "") -> str:
  """The auditor's first message, for phase A: the task with its inventory and the digest, not the designer's claims."""
  return (
      "## The task given to the designer (with the harness's workspace inventory)\n"
      f"{task}"
      + (f"\n\n## Harness digest (leads from a script, not verdicts)\n{digest}" if digest else "")
  )


def notes_only(entry: str, workdir: str) -> bool:
  """Whether a defect is aimed only at the designer's /tmp notes, not a deliverable or the final answer.

  The target is the first field of a numbered defect, or the field after the status of an ITEM line; a
  witness may cite /tmp/audit scripts freely.
  """
  fields = [f.strip() for f in entry.split("|")]
  target = fields[2] if fields[0].upper().startswith("ITEM") and len(fields) > 2 else fields[0]
  if workdir.rstrip("/") + "/" in target or re.search(r"FINAL_MESSAGE|final (message|answer)", target, re.I):
    return False
  return bool(re.search(r"/tmp/(?!audit/)", target))  # the auditor's own scripts are witnesses, not targets


def plain(line: str) -> str:
  """E5.5: `line` without markdown emphasis or backticks, and without heading marks, quotes, bullets or table pipes
  at its start (Dec 14 auditors wrote **ITEM 3 | BLOCKING_DEFECT**, ## ITEM 3 | ... and | ITEM 3 | ... |)."""
  return re.sub(r"^[\s#>|•-]+", "", re.sub(r"[*`]", "", line)).rstrip(" |")


ENTRY = re.compile(r"(?:\d+[.)]\s|ITEM\s*\d)")  # E5.5.1: "1)" and "ITEM1" too
# an ITEM line with its status, read through `plain`
STATUS = re.compile(r"ITEM\s*\d+\s*(?:\||—|–|-|:)\s*(VERIFIED|BLOCKING_DEFECT|UNCHECKED)\b")


def split_defects(body: str) -> list[str]:
  """The defects of a BLOCKING_DEFECTS body or of ITEM lines, one string each.

  Only numbered entries and ITEM lines count: E4.1 auditors wrote the heading over "(no entries ...)" prose.
  E5.5: an entry starts at a line that is numbered or an ITEM line once its markdown is set aside.
  """
  entries: list[list[str]] = []
  for line in body.splitlines():
    if ENTRY.match(plain(line)):
      entries.append([line])
    elif entries:
      entries[-1].append(line)
  return [e for e in ("\n".join(lines).strip() for lines in entries) if not checked(e)]


def checked(entry: str) -> bool:
  """E4.2.1: a numbered or ITEM line whose status is VERIFIED or UNCHECKED, which is not a defect."""
  first = plain(entry.splitlines()[0])
  return "BLOCKING_DEFECT" not in first and bool(
      re.match(r"(?:\d+[.)]|ITEM\s*\d+)[^\n]{0,160}?(?:\||—|–|-|:)\s*(VERIFIED|UNCHECKED)\b", first))


def items(text: str) -> dict[str, int]:
  """Counts of the ITEM lines by status, for the log."""
  found = [m.group(1) for m in (STATUS.match(plain(line)) for line in text.splitlines()) if m]
  return {s: found.count(s) for s in ("VERIFIED", "BLOCKING_DEFECT", "UNCHECKED")}


def defect_items(text: str) -> list[str]:
  """E5.5: each ITEM line marked BLOCKING_DEFECT (read through `plain`) with the lines under it up to the next ITEM
  or marker line, so a witness written as bullets below a heading goes back with it."""
  blocks: list[list[str]] = []
  open_ = False
  for line in text.splitlines():
    m = STATUS.match(plain(line))
    if m or MARKER.match(line):
      open_ = bool(m) and m.group(1) == "BLOCKING_DEFECT"
      if open_:
        blocks.append([plain(line)])
    elif open_ and line.strip():
      blocks[-1].append(line.rstrip())
  return ["\n".join(b)[:1500] for b in blocks]


# a verdict marker at the start of its line, alone or followed by a colon and the first defect
MARKER = re.compile(r"^[\s#*_`>-]*(BLOCKING_DEFECTS|AUDIT_PASS|NO_VERDICT)[\s*_`.]*(?::([^\n]*))?$", re.M)


def parse(text: str) -> tuple[str, str]:
  """Returns ("defects", the defect list), ("pass", "") or ("none", "") for a reply without a verdict.

  E4.2.1: the verdict is the last line holding only a marker (BLOCKING_DEFECTS, AUDIT_PASS or NO_VERDICT),
  never a marker inside prose such as "must I output BLOCKING_DEFECTS?". Item lines marked BLOCKING_DEFECT
  block under any verdict.
  """
  markers = list(MARKER.finditer(text))
  last = markers[-1] if markers else None
  items = defect_items(text) or [
      line.strip() for line in text.splitlines() if re.search(r"\|\s*BLOCKING_DEFECT\s*\|", line)]
  if last and last.group(1) == "BLOCKING_DEFECTS":
    body = ((last.group(2) or "") + text[last.end():]).strip()
    # E5.5.1: ITEM lines marked BLOCKING_DEFECT join the marker's entries, so an empty marker never drops them
    shown = {plain(line) for line in body.splitlines()}
    body = "\n".join([body] * bool(body) + [i for i in items if i.splitlines()[0] not in shown])
    return ("defects", body) if body else ("none", "")
  if items:  # E4.1: item lines marked BLOCKING_DEFECT block even under a stray AUDIT_PASS
    return "defects", "\n".join(items)
  if last and last.group(1) == "AUDIT_PASS":
    return "pass", ""
  return "none", ""
