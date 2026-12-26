# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tool-calling harness for any OpenAI-compatible model endpoint; serve.py runs it.

Connects to `MODEL_BASE_URL` using `MODEL_API_KEY` and `MODEL_NAME`. The model
works in the task container through four built-in tools (`bash`, `read_file`,
`write_file`, `edit_file`) plus the task's own MCP tools, and finishes when it
provides a complete answer without calling a tool. That answer becomes the final
message. Calls go to the Chat Completions API, or to the Responses API for
OpenAI's GPT-6 models (`RESPONSES_MODELS`).

Optional environment variables: `MAX_OUTPUT_TOKENS` (default `32000`),
`COMPACT_AT_TOKENS` (default `150000`), and `REASONING_EFFORT` (default `max`
for Claude, GLM, GPT-6 and DeepSeek-V4, `high` for other models).
`THINKING_TOKEN_BUDGET` (unset by default) caps hidden reasoning per call on
vLLM servers through their `thinking_token_budget` request field.
`EXIT_CHECKS` (default `0`) is how many times an answer without a tool call
gets a request to verify the deliverables on disk instead of ending the run.
`RECON` (unset by default) adds a workspace inventory and format rules (E1).
`VERIFY` (unset by default) adds checking rules, a read-only probe of the saved
deliverables in each exit check, and a 15-minute wrap-up warning (E2); the
probe also runs every 15 turns, exit checks repeat while it finds defects, a
checklist is seeded, and failed compaction notes fall back to trimming (E2.1).
`OFFLOAD_OBS` (unset by default) keeps long bash output in files and stubs
repeated reads of unchanged files (E3.0).
E3, with `VERIFY`: the probe reads deliverables under the workdir only and flags
deliverable files written outside it; periodic probes skip unchanged files; an
empty notes reply is asked once more, then replaced by notes from the saved
state; a turn that calls tools never becomes the final message, which falls back
to /tmp/summary.md and the saved deliverables. `NOTES_EXTRA_BODY` (JSON, unset by
default) replaces the thinking settings of notes calls, for vLLM models only.
`AUDITS` (default `0`) is how many independent audits (`auditor.py`) a final
answer can get before it is accepted.
E4, with `VERIFY`: the probe's count is `file_sanity_flags` (file and syntax
sanity, not the grader), it states its IFC unit reading and lists every class,
and IFC overlaps are shown but never counted. An audit starts from
a script's digest of leads (task_scripts/audit_digest.py), reports only
witnessed defects, and its full text goes to the log and /tmp/audit_report.md.
Every compaction re-sends the standing rules and /tmp/checklist.md, empty notes
are logged raw, and a stray `<think>` counts as text when notes run without
thinking.
E4.1: E4 hid IFC overlaps behind the task's unit wording, and the agent then
built a model the grader measured with 59,314 clashes. The probe now checks
STEP framing as text, runs ifcopenshell.validate where it is installed, and
counts clashes over 2 mm in the declared units again. An audit runs in two
phases (E5.2: 8 of 20 turns in phase A, 3 of 8 under 30 minutes left): sources
only, writing /tmp/audit/expected.md, then the designer's files, every expected
item VERIFIED or BLOCKING_DEFECT.

E4.2: the auditor is nudged to save expected.md on its last phase A turn, keeps
8 to 12 items, and a defect aimed only at the designer's /tmp notes is dropped.
Partial streamed text no longer replaces a saved final-message fallback, and a
notes reply under 80 characters counts as empty. Profile-scoped settings for
hosted models: STRIP_REASONING_CONTENT, COMPACT_MODE=summarize and
VISION_READ_FILE. The probe reports each IFC class's lowest underside.

E5.3: open soft defects get up to SOFT_CHECKS more checks after the exit
checks while their count falls, and then the audit runs with them open instead
of the answer being accepted unaudited. A required deliverable that does not
exist at 180 and at 60 minutes left gets one nudge each. The probe flags an IFC
product whose ObjectPlacement is not a placement.

E5.5: a phase A that saves no expected.md gets one tool-less turn for the
list, a reply without item lines reads /tmp/audit/*report*.md, expected items test
correctness against named sources and schemas, and markdown item lines count
(auditor.py). read_file refuses PDFs and zips with an extraction hint,
downscales images over 3000 px or 2 MB in the task container, keeps a turn's
inline images under IMAGE_BUDGET bytes, and a 400 request_too_large drops the
attached images; image-bearing requests log their size.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import shlex
import sys
import time
import types
import zlib
from typing import Any

import openai
import auditor
import taskbridge

MODEL = os.environ.get("MODEL_NAME", "")
# The model's highest reasoning level: max for Claude, GLM, GPT-6 and
# DeepSeek-V4, high for the others (Gemini refuses max). REASONING_EFFORT
# overrides it.
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
EFFORT = os.environ.get("REASONING_EFFORT") or (
    "max" if any(m in MODEL.lower() for m in MAX_EFFORT_MODELS) else "high"
)
# OpenAI's GPT-6 models only support function tools combined with
# reasoning_effort on the Responses API. Other models also switch to
# /v1/responses if /v1/chat/completions returns a 400 directing them there.
RESPONSES_MODELS = ("gpt-6",)
RESPONSES_ONLY = re.compile(
    r"/v1/responses|not supported.{0,80} in /v1/chat/completions"
)
# Claude reuses a cached prompt prefix only where a request marks one
# (marked()); other models cache on their own.
CACHE_MARK = "claude" in MODEL.lower()
COMPACT_AT_TOKENS = int(os.environ.get("COMPACT_AT_TOKENS", "150000"))
# A reasoning model can spend a call's whole output limit on hidden reasoning
# and return no text or tool call. vLLM ends reasoning at this many tokens.
THINKING_TOKEN_BUDGET = int(os.environ.get("THINKING_TOKEN_BUDGET") or 0)
# A model can answer without a tool call before its deliverables exist. Up to
# EXIT_CHECKS times, such an answer gets EXIT_CHECK instead of ending the run;
# it ends once the model has used a tool since the last check.
EXIT_CHECKS = int(os.environ.get("EXIT_CHECKS") or 0)
EXIT_CHECK = (
    "Before finishing, use a tool to verify on disk that every deliverable the"
    " task requires exists at its exact path, is non-empty and valid, and"
    " matches your summary. If anything is missing, incomplete or unverified,"
    " continue working with tools. Only if everything is already verified on"
    " disk, reply without calling a tool and restate your complete final"
    " summary: the exact path of each deliverable and the key verified results."
)
# E1: with RECON set, one shell command inventories the workspace before the
# first model call, and RECON_RULES join the system prompt.
RECON = os.environ.get("RECON", "") not in ("", "0")
# the project roots tasks use; recon and the probe scan the ones that exist
# where the inventory looks for task inputs; deliverables are found under the workdir only
RECON_ROOTS = ". /filesystem /app/files"
RECON_COMMAND = r"""
echo "## Python modules"
python3 - <<'PY' 2>/dev/null || echo "python3 not available"
import importlib.util
mods = "ifcopenshell ezdxf openpyxl xlsxwriter docx pptx reportlab fitz pdfplumber pypdf numpy scipy pandas shapely networkx pint sympy matplotlib trimesh".split()
print("available:", " ".join(m for m in mods if importlib.util.find_spec(m)) or "none")
print("missing:", " ".join(m for m in mods if not importlib.util.find_spec(m)) or "none")
PY
echo "## Command-line tools"
for c in libreoffice soffice ssconvert pdftotext pandoc gmsh freecadcmd IfcConvert; do command -v "$c" >/dev/null && printf '%s ' "$c"; done; echo
echo "## Drawings and images (E5: read cropped tiles of title blocks, schedules, legends and plan areas before taking counts or coordinates from them)"
for r in """ + RECON_ROOTS + r"""; do [ -d "$r" ] && find "$r" -maxdepth 7 -type f \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.tif' -o -iname '*.tiff' -o -iname '*.pdf' -o -iname '*.dxf' -o -iname '*.dwg' \) -not -path '*/output/*' -not -path '*/submission/*' 2>/dev/null; done | sort -u | head -60
# examples, revisions, then the file list last, so clipping cuts only the list
python3 - 9000 """ + RECON_ROOTS + """ <<'INVENTORY'
""" + (Path(__file__).parent / "task_scripts" / "inventory.py").read_text() + """
INVENTORY
"""
RECON_RULES = """
- Prefer an installed library for a file format (see the workspace inventory) over writing the format's raw \
syntax by hand.
- When the task gives an example, template, schema or contract for a deliverable, check your file against it with \
a script: the same records, field counts, order and types. Where a library can parse the format, also open your \
file with it."""
# E2: with VERIFY set, VERIFY_RULES join the system prompt, every exit check
# carries the read-only probe's report on the saved deliverables, and the
# loop warns WRAP_UP_SEC before the deadline.
VERIFY = os.environ.get("VERIFY", "") not in ("", "0")
PROBE_SCRIPT = (Path(__file__).parent / "task_scripts" / "probe.py").read_text()
DIGEST_SCRIPT = (Path(__file__).parent / "task_scripts" / "audit_digest.py").read_text()
VERIFY_RULES = """
- Keep a checklist in /tmp/checklist.md from early on, outside the deliverable folders: every requirement (document \
and clause) crossed with each scenario or entity it applies to, every required table row or register id, and every \
input fact you rely on (value, unit, source file and clause). Mark an item verified only after checking it in the \
saved files, and finish only when every item is verified.
- Measure each saved deliverable with an independent reader and compare it with a known real quantity from the \
inputs, such as a room, site or span dimension, a total load or a count. A mismatch by a round factor (10, 12, 25.4, \
1000) is a bug in the deliverable: never change a check's units, scale or tolerance to make it agree, and never \
report intended values instead of measured ones.
- A check inside your own model only covers what you modelled. Before trusting a clean clash, clearance or \
coverage result, check the modelled background (positions, sizes and counts of existing elements, envelopes such \
as insulation or clearance zones the task says count) against the source drawings and schedules, element by element. \
For drawing images or PDFs, render and crop zoomed high-resolution tiles of schedules, grid dimensions, legends and \
plan areas in Python before reading counts or coordinates from them. When you build a CAD or BIM model from \
drawings, render a scaled plan and elevation preview of the model (background and new work, on a 1 m grid) to an \
image in Python and compare it with those crops: obstacle counts, positions and envelopes such as insulation.
- For a count set by spacing, quote the clause's end and edge conditions and minimum count, compute the count for \
those conditions, and check in code that the resulting on-centre spacing is within the limit.
- Where a document asks for the governing case, establish from that document and the element it designs whether \
governing means an intensity (per length or area, pressure, percent) or a total demand (reaction, force, moment, \
current), record the criterion and its clause, and do not invent tie-break rules.
- In spreadsheets keep formulas live and also store their computed values: recalculate with LibreOffice or \
ssconvert if installed, else write each formula with its value (xlsxwriter's write_formula value), else add the \
cached value to each formula cell. Use classic functions (SUM, SUMPRODUCT, INDEX/MATCH, IF, MIN, MAX, ROUNDUP), \
not XLOOKUP, LET or FILTER.
- Once a deliverable passes your checks, keep a copy before editing it further, and restore the copy if a later \
edit breaks it.
- If the task offers its own tools, use them early to read the records they hold (messages, logs, databases, \
documents), and add what governs the work to your checklist.
- Answer more than the literal question: read every project-specific equipment, schedule, wiring and commissioning \
record, check each installed or specified item against the governing code and edition the task or its documents \
cite (cable type for its location, corrosion protection outdoors, ratings), and report each breach with its \
record and clause.
- State every condition, basis and number the work depends on explicitly in the deliverable ("condition X: met, \
because Y; value Z from file and clause"), not only by implication.
- Save every deliverable inside your working directory, at the exact path the task names; the graders read \
nothing outside it. Keep /tmp/summary.md current as deliverables are finished: each deliverable's path, what it \
holds and the key results. If the run ends early, it becomes your final message."""
VERIFY_NOTES = " Include the path and state of your checklist."
# E2.1: the probe also runs every PROBE_EVERY turns on files changed since its
# last run, and an exit check is repeated while it reports defects and more
# than WRAP_UP_SEC remain. Recon seeds CHECKLIST_SEED; the agent is reminded
# once at CHECKLIST_TURN if the file is still the seed.
PROBE_EVERY = 15
# E5.4: a reply whose output limit ran out in hidden reasoning (no text, no tool call) gets this nudge, up to
# LENGTH_EMPTY_MAX in a row, then the run wraps up; such replies ended a run after 3 (Dec 12)
LENGTH_EMPTY_MAX = 6
LENGTH_EMPTY = (
    "Your previous reply used the whole {limit}-token output limit on reasoning and called no tool."
    " Keep your reasoning short and make one concise tool call now."
)
CHECKLIST_TURN = 18
CHECKLIST_SEED = """# Checklist: tick an item ([x]) only after checking it in the saved files
## Deliverables (exact path and format of each)
- [ ] list each deliverable here
## Requirements (document and clause) x each scenario or entity they apply to
- [ ] list each requirement here
## Input facts (value, unit, source file and clause)
- [ ] list each fact you rely on here
## Project records: each installed or specified item (equipment, cable and wiring, materials) x the governing code and edition it must meet
- [ ] list each item from the project's equipment, schedule and commissioning records with its code check (write n/a if the task has no such records)
## Final checks on the saved files
- [ ] every deliverable re-opened with an independent reader and measured
"""
CHECKLIST_REMINDER = (
    "/tmp/checklist.md is still the empty template. Fill it in now from the task and its documents:"
    " every deliverable, every requirement crossed with the scenarios or entities it applies to,"
    " and every input fact with its source."
)
# E4.2: shown when the probe ends without its file_sanity_flags line
PROBE_CRASHED = (
    "PROBE ERROR: the harness probe exited (code {code}) before finishing, so the files after the last one"
    " listed were NOT checked; a reader such as ifcopenshell can crash on malformed geometry. Open each"
    " deliverable with the standard library yourself (for IFC: ifcopenshell.open, ifcopenshell.validate, then"
    " ifcopenshell.geom on each element) and fix what fails to load."
)
DEFECT_CHECK = (
    "The harness probe still reports file sanity flags in the saved files (see below). Fix each one, or"
    " record in your deliverable why it is not a defect, before finishing. "
)
# thinking budget for compaction notes, where the notes themselves matter
NOTES_THINKING_BUDGET = 2000
# E3: request settings for notes calls only, as JSON, e.g. {"chat_template_kwargs": {"enable_thinking": false}}
# for a local vLLM Qwen; they replace the thinking budget and reasoning_effort for that call. Unset for
# hosted models, which refuse vLLM's fields.
NOTES_EXTRA_BODY = json.loads(os.environ.get("NOTES_EXTRA_BODY") or "{}")
MIN_NOTES = 80  # visible characters below which a notes reply counts as empty (E4.1 Qwen answered just "notes")
# E4: added after every compaction's notes, with the current /tmp/checklist.md, so notes cannot drop them
PINNED_RULES = (
    "Standing rules (re-sent by the harness after every compaction):\n"
    "- Save every deliverable inside the working directory {workdir}, at the exact path and format the task names.\n"
    "- The task text and its project documents govern content: element classes, decision rules, revisions, formats."
    " Files must still read correctly in standard tools, in their declared units (IFC: ifcopenshell).\n"
    "- Cite only the current revision of each document. Update a row that cites a superseded revision to the"
    " current one; never delete rows to clear revision warnings, unless the requirement itself was revoked.\n"
    "- The harness probe reports file sanity (framing, schema, clashes in declared units), not the grader.\n"
    "- Keep /tmp/checklist.md and /tmp/summary.md current; tick an item only after checking the saved file."
)
# E3: up to AUDITS independent audits (auditor.py) of a final answer that the probe passes, each a clean
# conversation of at most AUDIT_TURNS turns with read-only tools; only with more than AUDIT_MIN_LEFT seconds
# left, and an audit stops when fewer than AUDIT_STOP_LEFT remain, leaving the agent time to fix.
# E5: 15 and 8 minutes, and AUDIT_FAST_TURNS when it starts with under 30 minutes left.
AUDITS = int(os.environ.get("AUDITS") or 0)
AUDIT_TURNS = 20  # E4.1: phase A (sources only) then phase B (the deliverables); E5 16, E4 12, E3 18
AUDIT_PHASE_A_TURNS = 8  # E5.2: was 5; 2 of 3 Kimi backfeed audits ended phase A with no expected.md
AUDIT_MIN_LEFT = 15 * 60  # E5: was 45 min; Qwen's answers came at 12-40 min left, so only 2 of 13 were audited
AUDIT_STOP_LEFT = 8 * 60  # E5: was 30 min (it must stay under AUDIT_MIN_LEFT)
# E5: an audit that starts with under AUDIT_FAST_LEFT left gets a short budget
AUDIT_FAST_LEFT = 30 * 60
AUDIT_FAST_TURNS, AUDIT_FAST_PHASE_A = 8, 3
AUDIT_TOOLS = ("bash", "read_file")
# NOTES_WITHOUT_TOOLS=1 sends compaction requests with no tools at all; off by
# default until an endpoint is shown to accept tool history without tools
NOTES_WITHOUT_TOOLS = os.environ.get("NOTES_WITHOUT_TOOLS", "") not in ("", "0")
# E4.2, profile-scoped settings for hosted models:
# STRIP_REASONING_CONTENT=1 drops reasoning_content from the assistant turns sent back, for endpoints that
# refuse it; provider fields (Gemini's extra_content thought signature) still go back unchanged.
STRIP_REASONING_CONTENT = os.environ.get("STRIP_REASONING_CONTENT", "") not in ("", "0")
# COMPACT_MODE=summarize: compaction always replaces older turns with notes and never trims old tool results
# in place, so the prompt prefix an endpoint caches stays unchanged between compactions.
COMPACT_MODE = os.environ.get("COMPACT_MODE", "trim")
# VISION_READ_FILE=1: read_file on an image answers with a short note in the tool result and attaches the
# image in a user message (image_url is refused in tool messages). Only for vision models.
VISION_READ_FILE = os.environ.get("VISION_READ_FILE", "") not in ("", "0")
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp"}
# E5.4b: the model learns that read_file shows images (a Dec 13 run that was not told decoded PNGs into braille text)
VISION_TOOL_NOTE = (
    " It also opens PNG, JPEG, GIF and WebP images (8 per turn; images over 2 MB or 3000 px are shown downscaled)"
    " and shows them to you as pictures:"
    " view drawings this way instead of decoding pixels into text. For detail on a large sheet, save a cropped or"
    " enlarged region as a new PNG with python3 and read that."
)
VISION_HINT = (
    "\n\nread_file shows the PNG, JPEG, GIF and WebP files listed above as pictures (8 per turn; images over 2 MB or"
    " 3000 px are shown downscaled, so crop them for detail)."
    " Look at the drawings that way first. For detail, make a few targeted crops (a schedule, a legend, one plan"
    " area), not dozens of small tiles, and read them. Save crops with PIL, matplotlib.image.imsave or cv2 when one"
    " is installed; only without them write the PNG with numpy and zlib, as a standard 8-bit RGB PNG (color type 2,"
    " filter byte 0 on every row). Do not convert images into ASCII or braille text. Write down what you read from"
    " each image (in your checklist or notes) before moving on; older image data is cleared in batches to stay under"
    " the image limit."
)
VISION_FILE = re.compile(r"\.(png|jpe?g|gif|webp)$", re.I | re.M)
# E5.4c: images read_file refuses before sending (a hand-written crop got HTTP 400 "malformed or corrupted" and
# ended a Dec 13 run), and the 400s after which the image data leaves the conversation, at most IMAGE_RETRIES times
IMAGE_RESAVE = (
    "Save it again as a standard 8-bit RGB PNG (PIL, matplotlib.image.imsave or cv2 when installed; otherwise numpy"
    " and zlib with color type 2 and filter byte 0 on every row) and read that."
)
IMAGE_REFUSED = re.compile(r"malformed or corrupted|could not be decoded|unable to process input image|invalid image",
                           re.I)
IMAGE_RETRIES = 3
PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
PNG_DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}


def png_problem(data: bytes) -> str:
  """Returns why `data` is not a PNG a model server can decode, or "" (chunks, CRCs, IDAT, scanlines)."""
  if data[:8] != b"\x89PNG\r\n\x1a\n":
    return "it does not start with the PNG signature"
  pos, header, idat, ended = 8, None, [], False
  while pos + 12 <= len(data):
    size, kind = int.from_bytes(data[pos:pos + 4], "big"), data[pos + 4:pos + 8]
    body, crc = data[pos + 8:pos + 8 + size], data[pos + 8 + size:pos + 12 + size]
    if len(crc) < 4:
      return f"chunk {kind!r} runs past the end of the file"
    if zlib.crc32(kind + body) != int.from_bytes(crc, "big"):
      return f"chunk {kind!r} has a wrong CRC"
    if header is None and kind != b"IHDR":
      return "the first chunk is not IHDR"
    if kind == b"IHDR":
      header = body
    elif kind == b"IDAT":
      idat.append(body)
    elif kind == b"IEND":
      ended = True
      break
    pos += 12 + size
  if not ended:
    return "it has no IEND chunk (truncated)"
  if header is None or len(header) != 13 or not idat:
    return "it has no valid IHDR or no IDAT chunk"
  width, height = int.from_bytes(header[:4], "big"), int.from_bytes(header[4:8], "big")
  depth, color, interlace = header[8], header[9], header[12]
  if not width or not height or depth not in PNG_DEPTHS.get(color, ()):
    return f"its header is invalid ({width}x{height}, bit depth {depth}, color type {color})"
  row = 1 + -(-width * PNG_CHANNELS[color] * depth // 8)
  expected = height * row
  try:
    inflate = zlib.decompressobj()
    raw = inflate.decompress(b"".join(idat), expected + 1)  # never more than the header promises
  except zlib.error as exc:
    return f"its IDAT data does not decompress ({exc})"
  if interlace:
    return ""  # interlaced scanline sizes vary by pass; the stream decompressed
  if len(raw) != expected:
    return f"its pixel data is {len(raw)} bytes where {width}x{height} needs {expected}"
  if not inflate.eof:
    return "its IDAT stream is truncated (no zlib end)"
  bad = next((y for y in range(height) if raw[y * row] > 4), None)
  return "" if bad is None else f"row {bad} has filter byte {raw[bad * row]} (0 to 4 are valid)"


def image_problem(data: bytes, kind: str) -> str:
  """Returns why an image of MIME type `kind` would be refused, or "" (full PNG check, header and end for others)."""
  if kind == "image/png":
    return png_problem(data)
  if kind == "image/jpeg":
    ok = data[:3] == b"\xff\xd8\xff" and data.rstrip(b"\0")[-2:] == b"\xff\xd9"
    return "" if ok else "it is not a complete JPEG (start or end marker missing)"
  if kind == "image/gif":
    ok = data[:6] in (b"GIF87a", b"GIF89a") and data.rstrip(b"\0")[-1:] == b";"
    return "" if ok else "it is not a complete GIF (header or trailer missing)"
  if kind == "image/webp":
    ok = data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= int.from_bytes(data[4:8], "little") + 8
    return "" if ok else "it is not a complete WebP (RIFF header or size wrong)"
  return ""
IMAGE_MAX_BYTES = 2_000_000
# E5.5: a run died on a 400 request_too_large with 6800x4400 drawing sheets attached; larger images are
# downscaled in the task container (its python3 with PIL) to this long edge, the file on disk stays full size
IMAGE_MAX_EDGE = 3000
# E5.5: raw image bytes inline in one request (Vertex refuses inline data over 20 MB, base64 adds a third)
IMAGE_BUDGET = 10_000_000
# E5.5.1: the whole serialized request (text, tools, base64 images), kept under Vertex's 20 MB request limit
REQUEST_MAX_BYTES = 18_500_000
IMAGE_TOO_LARGE = re.compile(
    r"request_too_large|exceeds the maximum allowed size|payload too large|request entity too large", re.I)
# E5.5: read_file returned raw PDF syntax as text 124 times in 21 Dec 14 tasks (it only refused NUL bytes)
BINARY_HINTS = (
    (b"%PDF", "a PDF; extract its text with bash: pdftotext -layout FILE - | head -200, or python3 with pypdf"
              " or pdfplumber"),
    (b"PK\x03\x04", "a zip archive (docx, xlsx and pptx are zips); inspect it with bash: unzip -l FILE, or python3"
                    " with python-docx (docx), openpyxl (xlsx), python-pptx (pptx) or zipfile"),
)
# E5.5: downscales an image in the task container: argv path, out stem, max edge, max bytes; prints the saved path
SHRINK_SCRIPT = """
import os, sys
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
src, stem, edge, cap = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
im = Image.open(src)
size = im.size
im.thumbnail((edge, edge))
im = im.convert("RGB")
out = stem + ".png"
im.save(out, "PNG", optimize=True)
if os.path.getsize(out) > cap:
  out = stem + ".jpg"
  im.save(out, "JPEG", quality=85)
print(f"{out} {size[0]}x{size[1]} {im.size[0]}x{im.size[1]}")
"""
IMAGE_TOKENS = 1_500  # rough prompt cost of one attached image, for the context estimate
# images kept in the conversation: hosted models refuse requests with more than about 10; reaching this many
# triggers a compaction first, so earlier messages are not changed between compactions
IMAGE_LIMIT = 8
# a write to one of these is a deliverable save; the first one is probed at once
DELIVERABLE_SUFFIXES = (".ifc", ".dxf", ".xlsx", ".xlsm", ".csv", ".pdf", ".docx", ".zip")
MCP_HINT = (
    "\n\nThis task has its own tools (listed in the system prompt). Before designing, use them to read"
    " the records they hold, such as messages, logs, databases and documents, and add what governs"
    " the work to /tmp/checklist.md. Open every project-specific equipment, schedule and commissioning"
    " record they hold (not only its name) and check each installed item against the governing code."
)
WRAP_UP_SEC = 900
# E5: hard flags (probe.py HARD: a required deliverable missing, or a file a grader cannot read) block a final
# answer: after the exit checks, up to HARD_CHECKS more, while more than WRAP_UP_SEC are left
HARD_CHECKS = 3
# E5.3: open soft defects (probe flags that are not hard) get up to SOFT_CHECKS more checks after the exit checks,
# the second and later only while their count falls; then the audit runs with them open (E5.2 Gemma answers were
# accepted unaudited with 57 and 5 open defects and 340+ minutes left)
SOFT_CHECKS = 3
# E5.3: at these minutes left, a run where none of the required deliverables exists gets one nudge each (three
# Qwen runs ended after 6 h with no required archive saved)
MISSING_NUDGE_MIN = (180, 60)
MISSING_NUDGE = (
    "\nNone of the required deliverables exists yet ({paths}) and {mins} minutes are left. The graders score a"
    " missing file as zero, whatever the work behind it: save a first complete version at that exact path now,"
    " then improve it."
)
HARD_CHECK = (
    "The harness probe reports HARD flags (see hard_flags below): a required deliverable is missing, or a saved"
    " file a grader cannot read (an IFC product with no tessellatable body, a shape assigned to no product, a file"
    " that does not parse or has broken framing, an IFC entity that breaks the schema, an empty file). The graders"
    " score such a file as zero. Fix every one with tools before finishing. "
)
# Paid test runs only: once the reported tokens cost SPEND_CAP_USD at SPEND_PRICES ("in,out" or, E5.4,
# "in,cached_in,out" $ per 1M tokens; with two values cached input costs `in`), the deadline moves to a minute
# past the finish margin, so the run wraps up and is still graded. Unset: no cap.
SPEND_CAP_USD = float(os.environ.get("SPEND_CAP_USD") or 0)
SPEND_PRICES = [float(x) for x in (os.environ.get("SPEND_PRICES") or "0,0").split(",")]
SPEND_PRICES = SPEND_PRICES if len(SPEND_PRICES) == 3 else [SPEND_PRICES[0], SPEND_PRICES[0], SPEND_PRICES[-1]]
# E5: paths the task text names in backticks under an output folder are required deliverables
REQUIRED_PATH = re.compile(r"`([^`\s<>{}*]+)`")
REQUIRED_DIRS = ("output", "outputs", "submission", "deliverables")
# E5: a periodic probe that finds no changed file still shows a missing required deliverable once this share of
# the time has passed, at most every MISSING_WARN_TURNS turns
MISSING_WARN_SHARE, MISSING_WARN_TURNS = 0.25, 30
# E5: with VISION_READ_FILE, an exit check after an IFC or DXF save asks once for a rendered preview read back
PREVIEW_CHECK = (
    " You saved a CAD or BIM model but have not looked at a rendering of it since. Render a scaled top-down plan"
    " and an elevation of the saved model (background and new work, 1 m grid, clearance and insulation envelopes)"
    " to PNG in Python, read the images with read_file, and compare them with cropped tiles of the source"
    " drawings: element counts, positions, extents and envelopes."
)
# E5 Phase 2: once the saved files pass (hard flags and file sanity flags 0) and a copy is kept in BEST, a task
# with an objective gets one bounded optimization pass; the copy is restored if the files regress
OBJECTIVE = re.compile(
    r"\b(minimi[sz]\w*|least[- ]cost|lowest[- ](?:cost|total|price|life)|life[- ]cycle[- ]cost|LCC"
    r"|optimi[sz]\w*|cheapest|most economical)\b", re.I)
PHASE2_MIN_LEFT = 25 * 60
BEST = "/tmp/best_passing"
# E5.2: run in BEST; restores each file to /<its path> unless it is a workbook, or an archive of workbooks, whose
# copy has fewer live formulas than the current file. Prints the kept count, then the restored count.
RESTORE = r"""
import io, os, re, shutil, zipfile
BOOKS = (".xlsx", ".xlsm")
def formulas(data, name):
  z = zipfile.ZipFile(io.BytesIO(data))
  if name.endswith(BOOKS):
    return sum(len(re.findall(rb"<(?:\w+:)?f[\s>/]", z.read(n))) for n in z.namelist() if n.startswith("xl/worksheets/"))
  return sum(formulas(z.read(n), n.lower()) for n in z.namelist() if n.lower().endswith(BOOKS))
def count(path):
  try:
    with open(path, "rb") as fh:
      return formulas(fh.read(), path.lower())
  except Exception:
    return None
kept = n = 0
for root, _, files in os.walk("."):
  for f in files:
    src = os.path.join(root, f)
    dst = "/" + os.path.relpath(src, ".")
    if f.lower().endswith(BOOKS + (".zip",)) and os.path.exists(dst):
      old, new = count(src), count(dst)
      if old is not None and new is not None and old < new:
        kept += 1
        continue
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    n += 1
print(kept)
print(n)
"""
PHASE2 = (
    "Your saved deliverables pass the harness checks, and the harness kept a copy of them in " + BEST + "."
    " The task has an objective (cost, life-cycle cost or another quantity to minimize or optimize). Spend a bounded"
    " effort on it: write the decision variables, the objective and every hard constraint from the task and its"
    " documents into one Python script, search the feasible options (scipy.optimize, OR-Tools if installed, or an"
    " exhaustive or discrete search over the allowed choices), and keep a change only if your constraint checks"
    " still pass on the saved files. If any check fails or the result is not better, restore " + BEST + " (cp -a"
    " " + BEST + "/<absolute path> back to the path). Then answer with your final summary."
)
PHASE2_REGRESSED = (
    "After the optimization pass the harness probe reports flags in the saved files, so the harness restored the"
    " last passing copy from " + BEST + ". Check the restored files and answer with your final summary."
)
# E5: deliverables unchanged for CONVERGE_TURNS turns after every gate passed get one FINALIZE note
CONVERGE_TURNS = 10
FINALIZE = (
    "\nThe harness sees no change to your deliverables for " + str(CONVERGE_TURNS) + " turns, and every check has"
    " passed (probe, audit, optimization). Unless something is still wrong, answer now with your final summary."
)
WRAP_UP = (
    "About 15 minutes are left. Stop exploring: make sure the best version of every deliverable is saved at its"
    " exact path, opens, and passes your checks, restoring your backup if a later edit broke it."
)
# E3.0: with OFFLOAD_OBS set, bash output over OFFLOAD_CHARS is saved to a file
# in the task container and summarized, and a repeated read of an unchanged
# file is stubbed while the earlier result is still in context.
OFFLOAD_OBS = os.environ.get("OFFLOAD_OBS", "") not in ("", "0")
OFFLOAD_CHARS = 4000
TOOL_RESULT_CHARS = 30_000
# MCP tools are offered as functions up to this many characters of JSON in all
DIRECT_MCP_CHARS = 40_000
# functions one request may offer (OpenAI's limit), the built-in four included
MAX_TOOLS = 128
KEEP_RECENT_RESULTS = 12
FINISH_MARGIN_SEC = 180
# about 18 minutes in all, so a local server restart does not end the task;
# each wait is skipped when it would run into the deadline
RETRY_WAITS = (5, 15, 30, 60, 120, 240, 300, 300)
# How endpoints word an error saying the conversation no longer fits (xAI's:
# "maximum prompt length is N but the request contains M tokens"). OpenAI's
# error for too many tools ("'tools': array too long") does not match.
CONTEXT_FULL = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many"
    r" tokens|prompt is too long|maximum prompt length"
    r"|(input|prompt|request|messages?)\b[^.]{0,40}(too long|exceed)"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
# The context window and the prompt's share of it, as vLLM, OpenAI, Anthropic,
# Gemini and xAI word them in such an error.
WINDOW_RE = re.compile(
    r"maximum context length (?:is |of )?(\d+)"
    r"|context (?:window|length|size)(?: limit)?(?: is| of)? (\d+)"
    r"|tokens? > (\d+) maximum|maximum number of tokens allowed \((\d+)\)"
    r"|maximum prompt length is (\d+)",
    re.I,
)
PROMPT_RE = re.compile(
    r"(\d+) input tokens|(\d+) in the messages|prompt is too long: (\d+)"
    r"|input token count \((\d+)\)|request contains (\d+) tokens",
    re.I,
)
MIN_OUTPUT = 1024  # the fewest output tokens to ask for
# characters an unread tool result keeps, however full the context
UNREAD_KEEP = 600
# tokens left free in the window, since tokenizers count a little differently
CONTEXT_MARGIN = 1024
# How endpoints word an error refusing a parameter or value outright, unlike one
# that names a smaller maximum.
UNSUPPORTED = re.compile(
    r"unsupported|unrecogni[sz]ed|unknown|not supported|does not support|not"
    r" (allowed|permitted)"
    r"|extra (inputs|fields)|unexpected",
    re.I,
)
# The standard fields of a streamed tool call, of its function, and of a reply's
# delta. Any other field an endpoint sends goes back with the message: Gemini
# refuses a tool call without its thought signature, which comes in the call's
# extra_content.
CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {
    "role",
    "content",
    "tool_calls",
    "function_call",
    "refusal",
    "audio",
    "annotations",
    "reasoning_content",
    "reasoning",
}

client = openai.AsyncOpenAI(
    base_url=os.environ.get("MODEL_BASE_URL"),
    api_key=os.environ.get("MODEL_API_KEY") or "none",
    max_retries=0,
    timeout=900,
)

SYSTEM = """You are an expert engineer working on a task in a Linux container. Your tools act inside it: bash (it \
starts in {workdir}), read_file, write_file and edit_file. The container has no internet access.{mcp}

How to work:
- Read the whole task, then look at the files you were given before choosing an approach.
- Work in small, verified steps. Compute numbers with code rather than by hand, and check units.
- When the task says how the result is checked (a time limit, a format, a test), check it that way yourself.
- Write each deliverable exactly where, under the name and in the format the task asks for. Write it early, then \
improve it.
- Produce office and binary formats (docx, xlsx, pdf, ...) with code, such as python3 and the libraries in the \
container, so they are real files of that format. Write IFC with ifcopenshell, never by printing STEP text, and \
check it with ifcopenshell.validate: graders read a file the way standard tools do, in its declared units.
- Before you finish, open every deliverable again and check that it is complete and readable.
- You have about {minutes} minutes in total; the time left is shown after the results of your tools.

When the work is done, answer without calling a tool: a short summary of what you delivered (the path of each file) \
and the key results. That answer is graded together with your files."""

MCP_DIRECT = """

The task also offers its own tools (the functions named <server>__<tool>)."""

MCP_CATALOG = """

The task also offers its own tools, listed below by server. Call mcp_find to see a tool's parameters, then mcp_call \
to run it.
{catalog}"""

# "Write notes" alone led Qwen to call write_file; with tools refused, its reply came back empty.
SUMMARY_PROMPT = """The conversation is getting long, so the earlier turns will be removed. Reply with \
notes as the plain text of this reply, under the heading "## Notes" (do not call a tool or write a file; a reply of \
just the word "notes" is lost), that let you continue without them: what the task requires (each governing value with its unit and source file), what you found \
in the files (and which documents you set aside as superseded), every file you created or changed (with its path and \
state), each deliverable's path and whether it exists and has passed your checks, the numbers and decisions so far, \
and what remains to do. Be specific. End with a section headed "## Hard Side Constraints & Negative Rules" that \
copies verbatim every prohibition and "never"/"must not" rule, which items must stay open and which may be closed, \
every minimum clearance or limit with its unit, and any exact wording the deliverables must use, each with its \
source file."""


def tool(
    name: str, description: str, required: list[str], **properties: Any
) -> dict[str, Any]:
  """Builds an OpenAI function-tool definition dictionary.

  Args:
    name: Tool function name.
    description: Human-readable tool description.
    required: List of required parameter names.
    **properties: Parameter JSON Schema definitions keyed by parameter name.

  Returns:
    An OpenAI function-tool specification dictionary.
  """
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": properties,
              "required": required,
          },
      },
  }


TOOLS = [
    tool(
        "bash",
        "Run a bash command in the task container and return its exit code and"
        " output. Each call starts a new shell in the working directory: only"
        " files persist between calls.",
        ["command"],
        command={"type": "string"},
        timeout_sec={
            "type": "integer",
            "description": (
                "Stop the command after this many seconds (default 120)."
            ),
        },
    ),
    tool(
        "read_file",
        "Read a text file from the task container." + (VISION_TOOL_NOTE if VISION_READ_FILE else ""),
        ["path"],
        path={"type": "string"},
    ),
    tool(
        "write_file",
        "Create or overwrite a file in the task container; parent directories"
        " are created.",
        ["path", "content"],
        path={"type": "string"},
        content={"type": "string"},
        append={
            "type": "boolean",
            "description": (
                "Add to the end of the file instead (write a large file in"
                " parts)."
            ),
        },
    ),
    tool(
        "edit_file",
        "Replace exact text in a file. old_text must occur exactly once unless"
        " replace_all is true.",
        ["path", "old_text", "new_text"],
        path={"type": "string"},
        old_text={"type": "string"},
        new_text={"type": "string"},
        replace_all={"type": "boolean"},
    ),
]
MCP_TOOLS = [
    tool(
        "mcp_find",
        "Show the description and parameters of the task's own tools that match"
        " a query.",
        ["query"],
        query={
            "type": "string",
            "description": "A tool name, or words describing what you need.",
        },
    ),
    tool(
        "mcp_call",
        "Run one of the task's own tools.",
        ["tool", "arguments"],
        tool={"type": "string", "description": "The tool's name as listed."},
        arguments={"type": "object"},
    ),
]


def required_paths(instruction: str) -> list[str]:
  """E5: deliverable paths the task text names in backticks under an output folder, in order, once each."""
  out = []
  for p in REQUIRED_PATH.findall(instruction or ""):
    parts = p.strip("/").split("/")
    if (p.lower().endswith(DELIVERABLE_SUFFIXES + (".json", ".md", ".txt"))
        and any(d in parts[:-1] for d in REQUIRED_DIRS) and p not in out):
      out.append(p)
  return out


def clip(text: str, limit: int = TOOL_RESULT_CHARS) -> str:
  """Truncates `text` in the middle if it exceeds `limit` characters.

  Args:
    text: String to clip.
    limit: Maximum character length before truncation.

  Returns:
    The original string if within `limit`, or a middle-truncated string.
  """
  if len(text) <= limit:
    return text
  head = limit * 2 // 3
  return (
      f"{text[:head]}\n[... {len(text) - limit} characters cut"
      f" ...]\n{text[-(limit - head):]}"
  )


def parse_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
  """Parses a tool call's arguments into a dict or returns an error string.

  Rewrites `call["arguments"]` as canonical JSON (`"{}"` when invalid) because
  endpoints reject conversations containing malformed tool-call arguments.

  Args:
    call: Tool-call dictionary with an `arguments` JSON string field.

  Returns:
    The parsed arguments dictionary, or an error string for the model.
  """

  def reject(constant):
    raise ValueError(f"{constant} is not valid JSON")

  try:
    args = json.loads(call["arguments"] or "{}", parse_constant=reject)
    if not isinstance(args, dict):
      raise ValueError("the arguments must be a JSON object")
    call["arguments"] = (
        json.dumps(args, ensure_ascii=False)
        .encode("utf-8", "replace")
        .decode("utf-8")
    )
    return args
  except ValueError as exc:
    call["arguments"] = "{}"
    return (
        f"error: the arguments are not a valid JSON object ({exc}); send the"
        " call again"
    )


def unique_name(name: str, taken: Any) -> str:
  """Truncates `name` to 64 chars and appends `_2`, `_3`, ... if in `taken`.

  Args:
    name: Desired function name.
    taken: Collection or mapping of already-used function names.

  Returns:
    A unique function name of at most 64 characters.
  """
  candidate, n = name[:64], 1
  while candidate in taken:
    n += 1
    candidate = f"{name[:63 - len(str(n))]}_{n}"
  return candidate


def visible(text: str, open_think: bool = True) -> str:
  """Strips `<think>...</think>` reasoning blocks from `text`.

  Args:
    text: Assistant response content string.
    open_think: Also strip an unclosed `<think>` to the end. False when thinking
      is off: then a stray `<think>` is the model's text, not reasoning (E4).

  Returns:
    The trimmed response text with inline `<think>` blocks removed.
  """
  end = "(</think>|$)" if open_think else "</think>"
  return re.sub(rf"<think>.*?{end}", "", text or "", flags=re.S).strip()


def extra_fields(part: Any, known: set[str]) -> dict[str, Any]:
  """Extracts non-null extra fields from a streamed SDK object `part`.

  The OpenAI SDK stores undeclared provider fields in `part.model_extra`.

  Args:
    part: Streamed Pydantic model object (delta, tool call, or function).
    known: Set of standard field names to exclude.

  Returns:
    Dictionary of extra fields not in `known` whose values are not `None`.
  """
  fields = getattr(part, "model_extra", None) or {}
  return {k: v for k, v in fields.items() if k not in known and v is not None}


def merged(old: Any, new: Any, key: str = "") -> Any:
  """Merges a single delta's extra field value `new` into `old`.

  Merges dictionaries key-by-key, concatenates lists, and replaces scalars.
  Delegates `thinking_blocks` lists to `thinking_blocks()`.

  Args:
    old: Accumulated field value so far.
    new: Incoming delta field value.
    key: Field name being merged.

  Returns:
    The merged field value.
  """
  if key == "thinking_blocks" and isinstance(new, list):
    return thinking_blocks(old if isinstance(old, list) else [], new)
  if isinstance(old, dict) and isinstance(new, dict):
    return {**old, **{k: merged(old.get(k), v, k) for k, v in new.items()}}
  if isinstance(old, list) and isinstance(new, list):
    return old + new
  return new


def thinking_blocks(
    blocks: list[dict[str, Any]], new: list[Any]
) -> list[dict[str, Any]]:
  """Accumulates streamed Claude `thinking_blocks` deltas.

  Joins consecutive deltas into the current block until a `signature` closes it;
  redacted blocks (containing `data`) arrive whole and are kept separate.

  Args:
    blocks: Existing list of accumulated thinking blocks.
    new: New list of thinking block deltas from the stream chunk.

  Returns:
    Updated list of thinking block dictionaries.
  """
  out = [dict(b) for b in blocks]
  for b in new:
    if not isinstance(b, dict):
      continue
    last = out[-1] if out else None
    if (
        last is None
        or last.get("signature")
        or last.get("data")
        or b.get("data")
        or last.get("type") != b.get("type")
    ):
      out.append(dict(b))
      continue
    last["thinking"] = (last.get("thinking") or "") + (b.get("thinking") or "")
    if b.get("signature"):
      last["signature"] = b["signature"]
  return out


def signed(block: Any) -> bool:
  """Returns whether `block` has a `signature` or redacted `data` field.

  Args:
    block: Candidate thinking block dictionary.

  Returns:
    `True` if Claude will accept `block` in a subsequent turn, else `False`.
  """
  return isinstance(block, dict) and bool(
      block.get("signature") or block.get("data")
  )


def drop_thinking(
    message: dict[str, Any], unless: Any = lambda block: False
) -> dict[str, Any]:
  """Filters `thinking_blocks` in `message`, keeping blocks matching `unless`.

  Args:
    message: Assistant message dictionary to modify in place.
    unless: Predicate `unless(block)` returning `True` for blocks to keep.

  Returns:
    The modified `message` dictionary.
  """
  if isinstance(message.get("thinking_blocks"), list):
    message["thinking_blocks"] = [
        b for b in message["thinking_blocks"] if unless(b)
    ]
  fields = message.get("provider_specific_fields")
  if isinstance(fields, dict) and isinstance(
      fields.get("thinking_blocks"), list
  ):
    message["provider_specific_fields"] = {
        **fields,
        "thinking_blocks": [b for b in fields["thinking_blocks"] if unless(b)],
    }
  return message


def outbound(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """The Chat Completions messages as sent: `marked`, then with `reasoning_content` and `reasoning` dropped
  from assistant turns when STRIP_REASONING_CONTENT is set (E4.2). Provider fields such as a tool call's
  `extra_content` (Gemini's thought signature) are kept. The stored conversation stays as it is.
  """
  out = marked(messages)
  if not STRIP_REASONING_CONTENT:
    return out
  return [{k: v for k, v in m.items() if k not in ("reasoning_content", "reasoning")}
          if m.get("role") == "assistant" else m for m in out]


def image_count(messages: list[dict[str, Any]]) -> int:
  """How many image_url parts `messages` carry."""
  return sum(isinstance(p, dict) and p.get("type") == "image_url"
             for m in messages if isinstance(m.get("content"), list) for p in m["content"])


def request_bytes(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> int:
  """E5.5.1: the size of a request's serialized JSON body: messages (base64 images included) and tools."""
  return len(json.dumps({"messages": messages, "tools": tools}))


def image_bytes(messages: list[dict[str, Any]]) -> int:
  """E5.5: the raw bytes of the image data `messages` carry inline (base64 is 4/3 of it)."""
  return sum(len(p["image_url"]["url"].partition(",")[2]) * 3 // 4
             for m in messages if isinstance(m.get("content"), list) for p in m["content"]
             if isinstance(p, dict) and p.get("type") == "image_url")


def image_size(data: bytes) -> tuple[int, int] | None:
  """E5.5: (width, height) from a PNG, GIF, WebP or JPEG header, or None."""
  if data[:8] == b"\x89PNG\r\n\x1a\n":
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
  if data[:6] in (b"GIF87a", b"GIF89a"):
    return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
  if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
    if data[12:16] == b"VP8X":
      return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    if data[12:16] == b"VP8L":
      bits = int.from_bytes(data[21:25], "little")
      return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if data[12:16] == b"VP8 ":
      return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
    return None
  if data[:2] == b"\xff\xd8":
    i = 2
    while i + 9 < len(data) and data[i] == 0xFF:
      marker, length = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
      if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
        return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
      i += 2 + length
  return None


def drop_old_images(messages: list[dict[str, Any]], keep: int = 1) -> None:
  """E4.2: replaces the image data of every attached-image message but the newest `keep` with a short note."""
  shown = [m for m in messages if isinstance(m.get("content"), list)
           and any(isinstance(p, dict) and p.get("type") == "image_url" for p in m["content"])]
  for m in shown[:len(shown) - keep]:
    m["content"] = [p for p in m["content"] if p.get("type") != "image_url"] + [
        {"type": "text", "text": "[image data removed to save context; read the file again to see it]"}]


def marked(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Returns the messages a Chat Completions call sends.

  For Claude, this is a copy whose system prompt and newest message carry
  `cache_control` (2 of Claude's 4 cache breakpoints), so every turn reads the
  conversation so far from the cache instead of paying for all of it again.
  The stored conversation stays as it is.

  Args:
    messages: The conversation so far.

  Returns:
    `messages` itself for other models, or the marked copy for Claude.
  """
  if not CACHE_MARK:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


def response_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Converts Chat Completions messages into Responses API input items.

  Assistant turns produced by the Responses API are replayed using their saved
  output items (including encrypted reasoning). Each function call takes its id
  and name from the turn's stored tool call, and its arguments as
  `parse_arguments` rewrote them.

  Args:
    messages: Conversation messages in Chat Completions format.

  Returns:
    The `input` list for a Responses API call.
  """
  items = []
  for m in messages:
    if m["role"] == "tool":
      items.append({
          "type": "function_call_output",
          "call_id": m["tool_call_id"],
          "output": m["content"],
      })
    elif m["role"] != "assistant":
      items.append({"role": m["role"], "content": m["content"]})
    elif "output_items" in m:
      calls = iter(m.get("tool_calls") or [])
      for item in m["output_items"]:
        call = None
        if item.get("type") == "function_call":
          call = next(calls, None)
        if call:
          item = {
              **item,
              "call_id": call["id"],
              "name": call["function"]["name"],
              "arguments": call["function"]["arguments"],
          }
        items.append(item)
    else:
      if m.get("content"):
        items.append({"role": "assistant", "content": m["content"]})
      items += [
          {
              "type": "function_call",
              "call_id": c["id"],
              "name": c["function"]["name"],
              "arguments": c["function"]["arguments"],
          }
          for c in m.get("tool_calls") or []
      ]
  return items


def chat_usage(usage: Any) -> Any:
  """Returns Responses API `usage` in the shape `record` and `report` read.

  Args:
    usage: A Responses API usage object, or None.

  Returns:
    An object with `prompt_tokens`, `completion_tokens` and
    `prompt_tokens_details.cached_tokens`, as Chat Completions reports them, or
    None.
  """
  if usage is None:
    return None
  details = getattr(usage, "input_tokens_details", None)
  return types.SimpleNamespace(
      prompt_tokens=usage.input_tokens or 0,
      completion_tokens=usage.output_tokens or 0,
      prompt_tokens_details=types.SimpleNamespace(
          cached_tokens=getattr(details, "cached_tokens", 0) or 0
      ),
  )


class MCPServer(taskbridge.MCPClient):
  """Client wrapper for a single task MCP server and its discovered tools."""

  def __init__(self, session: taskbridge.Session, spec: dict[str, Any]):
    super().__init__(session, spec["url"], client="custom-harness")
    self.name = spec["name"]
    self.tools: list[dict[str, Any]] = []

  async def start(self) -> None:
    """Initializes the MCP session and fetches the server's tool list."""
    await self.initialize()
    self.tools = await self.list_tools()

  async def call(self, name: str, arguments: dict[str, Any]) -> str:
    """Calls tool `name` on the MCP server and formats the result as text.

    Args:
      name: Unprefixed MCP tool name on this server.
      arguments: Tool input arguments dictionary.

    Returns:
      Formatted text output (prefixed with `error: ` if `isError` is set).
    """
    result = await self.call_tool(name, arguments)
    parts = []
    content = (
        result.get("content") if isinstance(result.get("content"), list) else []
    )
    for item in content:
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        parts.append(str(item.get("text", "")))
      elif kind == "resource":
        parts.append(json.dumps(item.get("resource"))[:TOOL_RESULT_CHARS])
      elif kind == "resource_link":  # its uri, name and mimeType
        parts.append(json.dumps(item)[:TOOL_RESULT_CHARS])
      else:
        parts.append(f"[{kind or 'unknown'} content not shown]")
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    return f"error: {text}" if result.get("isError") else text


class Reply:
  """Accumulates a streamed chat-completion response and its tool calls."""

  def __init__(self):
    self.text, self.reasoning, self.calls, self.usage, self.finish = (
        "",
        "",
        {},
        None,
        None,
    )
    self.extra = {}  # fields beyond DELTA_FIELDS, sent back with the message
    self._by_index, self._by_id, self._last = {}, {}, None

  def add_call(self, part: Any) -> None:
    """Adds one streamed tool-call delta to the accumulated calls.

    Groups deltas by `index`, or by `id` when an endpoint omits or reuses
    `index`. Deltas with neither continue the most recent call unless
    `_another_call` detects a new call boundary. Preserves provider-specific
    extra fields on both the call and its `function`.

    Args:
      part: Streamed tool-call delta object from a completion chunk.
    """
    index, call_id = (
        getattr(part, "index", None),
        getattr(part, "id", None) or "",
    )
    function = getattr(part, "function", None)
    name = (getattr(function, "name", None) or "") if function else ""
    key = self._by_index.get(index) if index is not None else None
    if (
        key is not None
        and call_id
        and self.calls[key]["id"] not in ("", call_id)
    ):
      key = None
    if (
        key is not None
        and not call_id
        and name
        and self._another_call(self.calls[key], name)
    ):
      key = None
    if key is None and call_id:
      key = self._by_id.get(call_id)
    if (
        key is None
        and index is None
        and not call_id
        and self._last is not None
        and not (name and self._another_call(self.calls[self._last], name))
    ):
      key = self._last
    if key is None:
      key = len(self.calls)
      self.calls[key] = {
          "id": "",
          "name": "",
          "arguments": "",
          "extra": {},
          "function_extra": {},
      }
    if index is not None:
      self._by_index[index] = key
    if call_id:
      self._by_id[call_id] = key
    call = self.calls[key]
    call["id"] = call["id"] or call_id
    call["name"] = call["name"] or name
    call["arguments"] += (
        (getattr(function, "arguments", None) or "") if function else ""
    )
    call["extra"] = merged(call["extra"], extra_fields(part, CALL_FIELDS))
    if function:
      call["function_extra"] = merged(
          call["function_extra"], extra_fields(function, FUNCTION_FIELDS)
      )
    self._last = key

  @staticmethod
  def _another_call(call: dict[str, Any], name: str) -> bool:
    """Checks whether a nameless-ID delta for `name` starts a new tool call.

    Returns `True` when `call` already has a function name and either `name`
    differs or `call["arguments"]` is already a complete JSON object.

    Args:
      call: Currently accumulating tool-call dictionary.
      name: Function name on the incoming delta.

    Returns:
      `True` if the delta begins a separate tool call, else `False`.
    """
    if not call["name"]:
      return False
    if name != call["name"]:
      return True
    try:
      return isinstance(json.loads(call["arguments"]), dict)
    except ValueError:
      return False

  def message(self) -> dict[str, Any]:
    """Builds the assistant message dict for the conversation history.

    Preserves provider-specific fields while stripping unsigned thinking blocks
    that Claude would reject.

    Returns:
      The formatted assistant message dictionary.
    """
    message = {**self.extra, "role": "assistant", "content": self.text or None}
    if self.calls:
      message["tool_calls"] = [
          {
              **c["extra"],
              "id": c["id"],
              "type": "function",
              "function": {
                  **c["function_extra"],
                  "name": c["name"],
                  "arguments": c["arguments"],
              },
          }
          for c in self.calls.values()
      ]
    if self.reasoning:
      message["reasoning_content"] = self.reasoning
    return drop_thinking(message, unless=signed)


class OutOfTime(Exception):  # pylint: disable=g-bad-exception-name
  """Raised when retrying a failed model call would exceed the time budget."""


class CutOff(asyncio.TimeoutError):  # pylint: disable=g-bad-exception-name
  """Raised when a streamed reply is cut off by its per-call deadline."""


class StreamBadRequest(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream reports a non-retryable bad request error.

  OpenAI streams report errors via `type` and `code` strings (such as
  `invalid_request_error` or `context_length_exceeded`) instead of an HTTP 400
  status. Treating them as 400-equivalent allows `remedy()` to adjust the
  request rather than retrying it unchanged.
  """


# `type` or `code` values of an in-stream error that mark a bad request
BAD_REQUEST = frozenset({
    "invalid_request_error",
    "context_length_exceeded",
    "invalid_value",
    "invalid_prompt",
})


def stream_error(error: Any) -> openai.OpenAIError:
  """Classifies an in-stream error object as a bad request or a truncated stream.

  Args:
    error: Error object or dict reported inside an SSE stream.

  Returns:
    `StreamBadRequest` if the error type, code, or message indicates an invalid
    request or context overflow; otherwise `StreamCut` so the call is retried.
  """
  def field(name: str) -> Any:
    if isinstance(error, dict):
      return error.get(name)
    return getattr(error, name, None)

  message = str(field("message") or "")
  named = {field("type"), field("code")} & BAD_REQUEST
  if named or CONTEXT_FULL.search(message):
    return StreamBadRequest(message)
  return StreamCut(f"the stream reported an error: {message}")


class StreamCut(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream ends before reporting a finish reason.

  Indicates a dropped connection, proxy timeout, or transient in-stream error.
  The partial response is discarded and the call is retried.
  """


class Agent:
  """Manages the conversation, tool execution, and context compaction loop."""

  def __init__(self, session: taskbridge.Session):
    self.session = session
    self.tools = list(TOOLS)
    self.mcp: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
    self.messages: list[dict[str, Any]] = []
    self.prompt_tokens = 0
    self.spent, self.spend_capped = 0.0, False  # SPEND_CAP_USD
    # E5.4: no OFFLOAD_OBS while an audit runs: its file names come from main-loop counters that stand still
    self.auditing = False
    # Each call asks for output_limit(): output_ceiling (MAX_OUTPUT_TOKENS,
    # lowered by shrink_output when the endpoint refuses that many), or less
    # when the context window has less room beside the prompt.
    self.output_ceiling = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
    self.context_window: int | None = None  # learned from a context-full error
    self.max_output = self.output_ceiling  # the limit the last call asked for
    # max_tokens once an endpoint refuses this one
    self.token_limit = "max_completion_tokens"
    # empty once an endpoint refuses it
    self.effort = {"reasoning_effort": EFFORT}
    # empty once an endpoint refuses it
    self.extra_body = (
        {"thinking_token_budget": THINKING_TOKEN_BUDGET}
        if THINKING_TOKEN_BUDGET > 0
        else {}
    )
    # whether calls go to the Responses API rather than Chat Completions
    self.responses = MODEL.lower().startswith(RESPONSES_MODELS)
    self.finish_margin = FINISH_MARGIN_SEC
    # exit checks sent, tools run since the last one, and whether the next reply
    # answers one; turns counts model replies for the log
    self.exit_checks, self.tools_since_check = 0, 0
    self.check_pending, self.turns = False, 0
    # failed notes calls in a row, and the turn before which none is retried
    self.notes_failures, self.notes_retry_turn = 0, 0
    # E2: the container's clock at the start, and whether WRAP_UP was sent
    self.start_epoch, self.wrapped_up = 0, False
    # E2.1: the probe's last run (container clock) and defect count
    self.last_probe_epoch, self.defects, self.saved_deliverable = 0, 0, False
    self.no_tools = False  # set while a compaction request goes without tools
    # E3.0: by path, the SHA-256 of the last read and the tool message holding it
    self.reads: dict[str, tuple[str, dict[str, Any]]] = {}
    # E3: whether the model has given a final answer (else final_message is the saved-state fallback)
    self.answered = False
    self.audits = 0  # independent audits run
    self.images: list[tuple[str, str]] = []  # E4.2: (path, data URI) read_file loaded this turn
    self.image_retries = 0  # E5.4c: 400s that refused an image so far
    # E5: required deliverable paths from the task text, the last full probe's hard flags, extra checks sent
    self.required: list[str] = []
    self.hard, self.hard_checks, self.missing_warned = 0, 0, -MISSING_WARN_TURNS
    self.probe_failed = False  # E5.5.1: the last probe crashed or timed out, so the counts are not current
    self.total_left: float | None = None
    # E5.3: soft-defect checks sent and the defect count at the last one; MISSING_NUDGE_MIN marks passed
    self.soft_checks, self.soft_last, self.nudged = 0, 0, set()
    # E5: turn of the last IFC/DXF the probe measured, and of the last image read (preview check)
    self.model_turn, self.image_turn, self.preview_asked = 0, 0, False
    # E5 Phase 2: a passing copy in BEST, the optimization pass, its re-verification, convergence
    self.best_saved, self.phase2_done, self.phase2_verify = False, False, False
    self.last_verdict, self.converge, self.finalized = "", ("", 0), False

  async def run(self) -> str:
    """Runs the agent tool-calling loop until the task is complete.

    Returns:
      The final summary message produced by the agent.
    """
    mcp = await self.connect_mcp()
    left = self.session.time_left()
    # time kept for the final summary: FINISH_MARGIN_SEC, or a quarter of a
    # short task's time
    self.finish_margin = (
        FINISH_MARGIN_SEC
        if left is None
        else min(FINISH_MARGIN_SEC, max(left, 0) / 4)
    )
    self.messages = [
        {
            "role": "system",
            "content": SYSTEM.format(
                workdir=self.session.workdir,
                mcp=mcp,
                minutes=int(left / 60) if left else "unlimited",
            ) + (RECON_RULES if RECON else "") + (VERIFY_RULES if VERIFY else ""),
        },
        {"role": "user", "content": self.session.instruction},
    ]
    if VERIFY:
      self.start_epoch = await self.container_time()
      self.required, self.total_left = required_paths(self.session.instruction), left
      await self.seed_checklist()
    if RECON:
      await self.recon()
    # head: the text of an answer cut off at the output limit
    nudges, head, stuck = 0, "", 0
    while True:
      left = self.session.time_left()
      if left is not None and left < self.finish_margin:
        return await self.finish("Time is almost up.")
      try:
        reply = await self.complete(head=head)
      except OutOfTime:
        return await self.finish(
            "Time is almost up, and the model is not answering."
        )
      # what it streamed is the answer if the summary call fails too
      except CutOff:
        return await self.finish("Time is almost up.")
      self.turns += 1
      if self.check_pending:
        self.check_pending = False
        outcome = "resumed_tools" if reply.calls else "answered_again"
        await self.session.log(f"exit_check outcome={outcome} turn={self.turns}")
      arguments = [parse_arguments(call) for call in reply.calls.values()]
      if reply.text or reply.calls:
        # A turn with neither (its output went to hidden reasoning, or a content
        # filter stopped it) is not sent back: endpoints refuse an assistant
        # message with null content and no tool calls.
        self.messages.append(reply.message())
      text = visible(head + reply.text)
      if text and not reply.calls:  # narration beside tool calls is not a summary
        self.session.final_message, self.answered = text, True
      if not reply.calls:
        if visible(reply.text) and reply.finish == "length":
          # cut off at the output limit: ask for the rest, and reset the
          # empty-turn count
          nudges, head = 0, head + reply.text
          self.messages.append({
              "role": "user",
              "content": (
                  f"Your reply was cut off at the {self.max_output}-token"
                  " output limit. Continue where it stopped, and put long"
                  " content in files with write_file rather than in a reply."
              ),
          })
          continue
        stuck = 0 if visible(reply.text) else stuck
        if not visible(reply.text) and reply.finish == "length":  # E5.4: not an empty turn
          stuck += 1
          await self.session.log(f"length_empty n={stuck} turn={self.turns}")
          if stuck > LENGTH_EMPTY_MAX:
            return await self.finish("Your replies keep spending the output limit on reasoning.")
          self.messages.append({"role": "user", "content": LENGTH_EMPTY.format(limit=self.max_output)})
          continue
        due = visible(reply.text) and self.exit_check_due()
        report, recheck = "", False
        if due and VERIFY:
          report = await self.probe(self.start_epoch)
        elif visible(reply.text) and self.defect_recheck_due():
          report = await self.probe(self.start_epoch)
          due = recheck = self.defects > 0 or self.probe_failed  # E5.5.1: an unmeasured state is not clean
        elif visible(reply.text) and self.hard_recheck_due():
          report = await self.probe(self.start_epoch)
          due = recheck = self.hard > 0
          if due:
            self.hard_checks += 1
        elif visible(reply.text) and self.soft_recheck_due():
          report = await self.probe(self.start_epoch)
          due = recheck = self.defects > 0 and (not self.soft_checks or self.defects < self.soft_last)
          if due:
            self.soft_checks, self.soft_last = self.soft_checks + 1, self.defects
        if due:
          self.exit_checks += 1
          self.tools_since_check, nudges, head = 0, 0, ""
          self.check_pending = True
          left = self.session.time_left()
          await self.session.log(
              f"exit_check sent={self.exit_checks} turn={self.turns}"
              f" time_left={'-' if left is None else f'{left / 60:.1f}m'}"
          )
          preview = ""
          if VISION_READ_FILE and self.model_turn > self.image_turn and not self.preview_asked:
            preview, self.preview_asked = PREVIEW_CHECK, True
            await self.session.log("preview check sent")
          self.messages.append({
              "role": "user",
              "content": (DEFECT_CHECK if recheck else "") + (HARD_CHECK if self.hard else "")
              + EXIT_CHECK + preview + report,
          })
          continue
        if visible(reply.text) and self.audit_due():
          found = await self.audit()
          if found:
            self.tools_since_check, nudges, head = 0, 0, ""
            self.messages.append({"role": "user", "content": auditor.FINDINGS.format(
                n=self.audits, defects=clip(found, 6_000))})
            continue
        if visible(reply.text) and await self.phase2_step():
          nudges, head = 0, ""
          continue
        if visible(reply.text) or nudges >= 2:
          if self.exit_checks and visible(reply.text):
            await self.session.log(f"exit_check outcome=accepted_final turn={self.turns}")
          await self.rollback_if_regressed()
          return text or self.session.final_message
        nudges += 1  # only consecutive empty turns end the run
        self.messages.append({
            "role": "user",
            "content": (
                "Continue the task; when it is done, answer with "
                "your summary of the deliverables."
            ),
        })
        continue
      nudges, head, stuck = 0, "", 0
      self.tools_since_check += len(reply.calls)
      for call, args in zip(reply.calls.values(), arguments):
        result = (
            await self.run_tool(call["name"], args)
            if isinstance(args, dict)
            else args
        )
        if reply.finish == "length" and isinstance(args, str):
          result += (
              f" Your reply hit the {self.max_output}-token output limit; write"
              " large files in parts."
          )
        read = OFFLOAD_OBS and call["name"] == "read_file" and isinstance(args, dict)
        if read:
          path, digest = str(args.get("path", "")), hashlib.sha256(result.encode()).hexdigest()
          if self.read_still_shown(path, digest, result):
            result = f"{path} is unchanged since you last read it; that result is still above."
        self.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
        if read and not result.endswith("that result is still above."):
          self.reads[path] = (digest, self.messages[-1])
        if call["name"] == "read_file" and isinstance(args, dict) and os.path.splitext(
            str(args.get("path", "")))[1].lower() in IMAGE_TYPES:
          self.image_turn = self.turns
      left = self.session.time_left()
      if left is not None:
        self.messages[-1]["content"] += f"\n[{int(left // 60)} minutes left]"
        if VERIFY and left < WRAP_UP_SEC and not self.wrapped_up:
          self.wrapped_up = True
          self.messages[-1]["content"] += (
              "\n" + WRAP_UP + await self.probe(self.start_epoch)
          )
          await self.session.log("wrap_up sent")
        if VERIFY and self.required and not self.wrapped_up:
          self.messages[-1]["content"] += await self.missing_nudge(left)
      first_save = VERIFY and not self.saved_deliverable and any(
          c["name"] in ("write_file", "edit_file") and isinstance(a, dict)
          and str(a.get("path", "")).lower().endswith(DELIVERABLE_SUFFIXES)
          for c, a in zip(reply.calls.values(), arguments))
      if VERIFY and not self.wrapped_up and (first_save or self.turns % PROBE_EVERY == 0):
        # E5.2: while hard flags stand, the periodic probe measures every file, so a repair clears them
        report = await (self.probe(self.start_epoch) if self.hard or self.probe_failed
                        else self.probe(self.last_probe_epoch or self.start_epoch, changed_only=True))
        self.saved_deliverable |= bool(report)
        if report and self.hard:
          report = "\n\n" + HARD_CHECK + report
        if report:
          self.messages[-1]["content"] += report
          if not self.answered:  # what the graders get if the run ends before a summary
            self.session.final_message = await self.saved_summary() or self.session.final_message
      if VERIFY and not self.finalized and await self.converged():
        self.finalized = True
        self.messages[-1]["content"] += FINALIZE  # the newest message only: the cached prefix stays as it was
        await self.session.log(f"finalize sent turn={self.turns}")
      if VERIFY and self.turns == CHECKLIST_TURN and await self.checklist_untouched():
        self.messages[-1]["content"] += "\n" + CHECKLIST_REMINDER
        await self.session.log("checklist reminder sent")
      if self.images and self.over_image_limits(self.messages):
        # E5.4d: one batch clear of all older image data, not a compaction (60 in one Dec 13 run): the prefix
        # changes once, then the conversation only grows again until the limit is next reached
        drop_old_images(self.messages, keep=0)
        await self.session.log("context: older image data batch-cleared to stay under the image limit")
      self.attach_images(self.messages)  # last, after every tool message: the notes above go into a string
      if self.prompt_tokens > self.compact_at():
        await self.compact()

  def read_still_shown(self, path: str, digest: str, result: str) -> bool:
    """Whether this exact read is still shown in full in the conversation.

    The earlier tool message must hold the same content, byte for byte; the
    harness only ever appends to it. Compaction and trimming break the match.
    """
    seen = self.reads.get(path)
    return bool(
        seen and len(result) > 600 and seen[0] == digest
        and any(m is seen[1] for m in self.messages)
        and seen[1]["content"][:len(result)] == result
    )

  async def container_time(self) -> int:
    """Returns the task container's clock in epoch seconds, or 0 if unknown."""
    try:
      result = await self.session.exec("date +%s", timeout_sec=30)
      return int((result.get("output") or "0").strip() or 0)
    except (taskbridge.TaskError, ValueError):
      return 0

  async def probe(self, since: int, changed_only: bool = False) -> str:
    """Runs the read-only probe on deliverables changed after `since`.

    Records the defect count and the probe's clock. Returns the report to show
    the model, or "" when the start time is unknown, the probe fails, or
    `changed_only` is set and no deliverable changed.
    """
    if not since:  # unknown start: every input file would count as changed
      return ""
    left = self.session.time_left()
    limit = 180 if left is None else int(min(180, left - self.finish_margin))
    if limit < 15:  # no time to measure and still finish
      return ""
    command = (
        f"python3 - {since} {shlex.quote(self.session.workdir)}"
        f"{' --changed' if changed_only else ''} --strays {self.start_epoch or since}"
        + (f" --require {shlex.quote(json.dumps(self.required))}" if self.required else "")
        + f" <<'PROBE'\n{PROBE_SCRIPT}\nPROBE"
    )
    try:
      result = await self.session.exec(command, timeout_sec=limit)
    except taskbridge.TaskError as exc:
      self.probe_failed = True  # E5.5.1: unmeasured is not clean
      await self.session.log(f"probe failed: {str(exc)[:200]}")
      return ""
    output = (result.get("output") or "").strip()
    split = re.search(r"^defect_split: (.*)\n?", output, re.M)  # E5.5.1: telemetry, not shown to the model
    if split:
      output = (output[:split.start()] + output[split.end():]).strip()
    stamp = re.match(r"probe_time=(\d+)\n?", output)
    if stamp:
      self.last_probe_epoch = int(stamp.group(1))
      output = output[stamp.end():]
    found = re.search(r"^file_sanity_flags: (\d+)", output, re.M)
    hard = re.search(r"^hard_flags: (\d+)", output, re.M)
    # E5.5.1: a crashed or cut-off probe keeps the last measured counts and marks the state unverified
    if found:
      self.defects = int(found.group(1))
      if not changed_only:  # a changed-files probe does not re-measure the rest
        self.hard = int(hard.group(1)) if hard else 0
        self.probe_failed = False
    else:
      self.probe_failed = True
    if re.search(r"\.(ifc|dxf) \(\d+ bytes\)", output, re.I):
      self.model_turn = self.turns
    if not found:  # E4.2: a crash (e.g. a segfault in a file reader) or a timeout is not a clean probe
      code = result.get("exit_code")
      await self.session.log(f"probe crashed: exit={code} chars={len(output)}")
      output = (output + "\n\n" if output else "") + PROBE_CRASHED.format(code=code)
    # nothing changed: the report is dropped, unless it is the periodic missing-deliverable warning
    quiet = changed_only and output.startswith("no deliverable-format files")
    warn = quiet and "REQUIRED DELIVERABLE MISSING" in output and self.missing_warn_due()
    if changed_only and hard and (warn or not quiet):  # E5.2: a changed file's hard flag blocks too
      self.hard = max(self.hard, int(hard.group(1)))  # E5.3: before the log line, so the log shows it
    await self.session.log(f"probe chars={len(output)} defects={self.defects} hard={self.hard}")
    if split:
      await self.session.log(f"probe split {split.group(1)}")
    elif not found:
      await self.session.log("probe split unknown (probe failed)")
    print(f"harness: probe chars={len(output)} defects={self.defects} hard={self.hard}"
          + (f" ({split.group(1)})" if split else "" if found else " (probe failed)")
          + "".join(f"\nharness:   {l}" for l in output.splitlines() if "outside the workdir" in l or l.startswith("file_sanity_flags:")),
          file=sys.stderr, flush=True)
    if found and not changed_only and not self.defects and not self.hard:
      await self.snapshot()
    if warn:
      self.missing_warned = self.turns
      await self.session.log(f"missing deliverable warning turn={self.turns}")
    elif quiet or not output:
      return ""
    return (
        "\n\nThe harness measured the saved files (read-only file and syntax sanity facts, not the grader;"
        " the task text governs content, and files must read correctly in standard tools in their declared"
        " units):\n" + clip(output, 8_000)
    )

  def hard_recheck_due(self) -> bool:
    """E5: whether a final answer gets another check because hard flags remain.

    After the exit checks are spent (defect_recheck_due covers the rest), up to
    HARD_CHECKS more while more than WRAP_UP_SEC are left.
    """
    if not VERIFY or not self.exit_checks or not self.hard or self.hard_checks >= HARD_CHECKS:
      return False
    left = self.session.time_left()
    return left is None or left > WRAP_UP_SEC

  def soft_recheck_due(self) -> bool:
    """E5.3: whether a final answer gets another check because soft defects remain (the caller re-probes and
    sends it only if the count is still above 0 and, after the first, below the last check's)."""
    if (not VERIFY or not self.exit_checks or self.exit_checks < EXIT_CHECKS or self.hard or not self.defects
        or self.soft_checks >= SOFT_CHECKS):
      return False
    left = self.session.time_left()
    return left is None or left > WRAP_UP_SEC

  async def missing_nudge(self, left: float) -> str:
    """E5.3: at each MISSING_NUDGE_MIN mark the run started above, a nudge when no required deliverable exists."""
    marks = {m for m in MISSING_NUDGE_MIN if left <= m * 60 and m not in self.nudged
             and self.total_left is not None and self.total_left > m * 60}
    if not VERIFY or not self.required or not marks:
      return ""
    self.nudged |= marks
    paths = " ".join(shlex.quote(p) for p in self.required)
    try:
      found = (await self.session.exec(
          # E5.5.1: written since the start, so an untouched starter file does not count
          f"cd {shlex.quote(self.session.workdir)} && find {paths} -maxdepth 0 -type f -size +0"
          f" -newermt @{self.start_epoch or 0} -printf 'found\\n' 2>/dev/null; true",
          timeout_sec=30)).get("output") or ""
    except taskbridge.TaskError:
      return ""
    if "found" in found:
      return ""
    await self.session.log(f"missing deliverable nudge left={int(left // 60)}m turn={self.turns}")
    return MISSING_NUDGE.format(paths=", ".join(self.required), mins=int(left // 60))

  def missing_warn_due(self) -> bool:
    """E5: whether a periodic probe shows a missing required deliverable now."""
    if self.turns - self.missing_warned < MISSING_WARN_TURNS:
      return False
    left = self.session.time_left()
    if left is None or not self.total_left:
      return True
    return (self.total_left - left) / self.total_left >= MISSING_WARN_SHARE

  def deliverable_find(self) -> str:
    """A find command listing deliverable-format files saved under the workdir since the start."""
    names = " -o ".join(f"-iname '*{s}'" for s in DELIVERABLE_SUFFIXES)
    wd = self.session.workdir.rstrip("/")
    skip = " ".join(f"-not -path {shlex.quote(f'{wd}/{d}/*')} -not -path {shlex.quote(f'{wd}/*/{d}/*')}"
                    for d in ("work", "tmp", "scratch", ".git", "__pycache__"))  # probe.py SKIP_DIRS, below wd
    return (f"find {shlex.quote(wd)} -newermt @{self.start_epoch or 0} -type f"
            f" \\( {names} \\) {skip} -print0 2>/dev/null")

  async def snapshot(self) -> None:
    """E5: keeps a copy of the passing deliverables in BEST (absolute paths below it)."""
    try:
      result = await self.session.exec(
          f"rm -rf {BEST} && mkdir -p {BEST} && {self.deliverable_find()}"
          f" | xargs -0 -r cp --parents -p -t {BEST}; find {BEST} -type f | wc -l", timeout_sec=60)
      n = int((result.get("output") or "0").strip().splitlines()[-1] or 0)
    except (taskbridge.TaskError, ValueError, IndexError):
      return
    self.best_saved = n > 0
    await self.session.log(f"snapshot files={n} turn={self.turns}")

  async def restore(self) -> int:
    """E5: copies every file in BEST back to its path; returns how many.

    E5.2: a workbook (or an archive holding workbooks) whose copy has fewer live formulas than the current file
    stays as it is: a copy that passed by replacing formulas with values is not a better version.
    """
    try:
      result = await self.session.exec(f"cd {BEST} && python3 - <<'RESTORE'\n{RESTORE}\nRESTORE", timeout_sec=60)
      kept, n = (int(x) for x in (result.get("output") or "").strip().splitlines()[-2:])
    except (taskbridge.TaskError, ValueError):
      return 0
    if kept:
      await self.session.log(f"restore kept {kept} file(s) with more live formulas than the copy")
    return n

  async def rollback_if_regressed(self) -> None:
    """E5: restores the passing copy when the last full probe found hard flags."""
    if not VERIFY or not self.best_saved or not self.hard:
      return
    n = await self.restore()
    await self.session.log(f"rollback restored={n} hard={self.hard}")

  async def phase2_step(self) -> bool:
    """E5: on a final answer, starts the optimization pass or checks its result; True when the loop goes on."""
    if not VERIFY:
      return False
    if self.phase2_verify:
      self.phase2_verify = False
      await self.probe(self.start_epoch)
      if self.hard or self.defects or self.probe_failed:
        n = await self.restore()
        await self.session.log(f"phase2 regressed: restored={n} defects={self.defects} hard={self.hard}")
        if n:  # E5.5.1: measure the restored copy rather than assume it is clean; nothing restored keeps the flags
          await self.probe(self.start_epoch)
          await self.session.log(f"phase2 restored copy: defects={self.defects} hard={self.hard}")
        self.messages.append({"role": "user", "content": PHASE2_REGRESSED})
        return True
      return False
    left = self.session.time_left()
    if (self.phase2_done or not self.best_saved or self.hard or self.defects or self.probe_failed
        or not OBJECTIVE.search(self.session.instruction)
        or (left is not None and left < PHASE2_MIN_LEFT)):
      return False
    self.phase2_done = self.phase2_verify = True
    await self.session.log(f"phase2 sent turn={self.turns}")
    self.messages.append({"role": "user", "content": PHASE2})
    return True

  async def converged(self) -> bool:
    """E5: every gate passed and the deliverables' hashes unchanged for CONVERGE_TURNS turns."""
    gates = (self.best_saved and not self.hard and not self.defects and not self.probe_failed
             and (self.audits >= AUDITS) and self.last_verdict != "defects"
             and (self.phase2_done or not OBJECTIVE.search(self.session.instruction)))
    if not gates:
      self.converge = ("", 0)
      return False
    try:
      result = await self.session.exec(
          f"{self.deliverable_find()} | sort -z | xargs -0 -r sha256sum | sha256sum", timeout_sec=60)
    except taskbridge.TaskError:
      return False
    digest = (result.get("output") or "").strip()
    same = digest == self.converge[0]
    self.converge = (digest, self.converge[1] + 1 if same else 0)
    return bool(digest) and self.converge[1] >= CONVERGE_TURNS

  def defect_recheck_due(self) -> bool:
    """Whether a final answer gets another check because defects remain.

    Applies after the usual check was answered, while checks remain and more
    than WRAP_UP_SEC are left, so a fix is still possible.
    """
    if not VERIFY or not self.exit_checks or self.exit_checks >= EXIT_CHECKS:
      return False
    left = self.session.time_left()
    return left is None or left > WRAP_UP_SEC

  async def seed_checklist(self) -> None:
    """Writes CHECKLIST_SEED to /tmp/checklist.md unless the file exists."""
    command = (
        "test -e /tmp/checklist.md || { cat > /tmp/checklist.md <<'SEED'\n"
        + CHECKLIST_SEED + "SEED\ncp /tmp/checklist.md /tmp/.checklist.seed; }"
    )
    try:
      await self.session.exec(command, timeout_sec=30)
    except taskbridge.TaskError as exc:
      await self.session.log(f"checklist seed failed: {str(exc)[:200]}")

  async def checklist_untouched(self) -> bool:
    """Whether /tmp/checklist.md still equals the seed."""
    try:
      result = await self.session.exec(
          "cmp -s /tmp/checklist.md /tmp/.checklist.seed && echo untouched", timeout_sec=30
      )
    except taskbridge.TaskError:
      return False
    return "untouched" in (result.get("output") or "")

  async def recon(self) -> None:
    """Adds the workspace inventory from RECON_COMMAND to the task message."""
    try:
      result = await self.session.exec(RECON_COMMAND, timeout_sec=60)
    except taskbridge.TaskError as exc:
      await self.session.log(f"recon failed: {str(exc)[:200]}")
      return
    output = (result.get("output") or "").strip()
    if not output:
      await self.session.log(f"recon failed: exit={result.get('exit_code')}, no output")
      return
    # in the task message, which compaction keeps
    self.messages[1]["content"] += (
        "\n\nWorkspace inventory, collected by the harness before your first"
        " turn:\n" + clip(output, 16_000) + (MCP_HINT if VERIFY and self.mcp else "")
        + (VISION_HINT if VISION_READ_FILE and VISION_FILE.search(output) else "")
    )
    await self.session.log(f"recon ok chars={len(output)}")

  def audit_due(self) -> bool:
    """Whether a final answer gets an independent audit before it is accepted (E5: down to 15 min left).

    E5.3: open soft defects no longer skip it (their checks come first); hard flags still do.
    """
    if not VERIFY or self.audits >= AUDITS or self.hard:
      return False
    left = self.session.time_left()
    return left is None or left > AUDIT_MIN_LEFT

  async def audit(self) -> str:
    """Runs one independent audit in a clean conversation; returns its blocking defects, or ""."""
    self.audits += 1
    names = " -o ".join(f"-iname '*{s}'" for s in DELIVERABLE_SUFFIXES)
    try:
      state = (await self.session.exec(
          "mkdir -p /tmp/audit; touch /tmp/audit/.start;"  # E5.5: reports newer than this are this audit's
          " echo '### /tmp/checklist.md'; head -c 8000 /tmp/checklist.md 2>/dev/null; echo;"
          " echo '### Deliverable-format files saved under the working directory since the start';"
          f" find {shlex.quote(self.session.workdir)} -newermt @{self.start_epoch or 0} -type f"
          f" \\( {names} \\) 2>/dev/null | head -100", timeout_sec=60)).get("output") or ""
    except taskbridge.TaskError as exc:
      state = f"(could not list them: {str(exc)[:200]})"
    digest = await self.audit_digest()
    left = self.session.time_left()
    fast = left is not None and left < AUDIT_FAST_LEFT  # E5: a late audit gets a short budget
    turns, phase_a = (AUDIT_FAST_TURNS, AUDIT_FAST_PHASE_A) if fast else (AUDIT_TURNS, AUDIT_PHASE_A_TURNS)
    messages = [
        {"role": "system", "content": auditor.SYSTEM.format(
            workdir=self.session.workdir, turns=turns, phase_a=phase_a)},
        {"role": "user", "content": auditor.brief(self.messages[1]["content"], digest)},
    ]
    phase_b = False
    kept, self.tools = self.tools, [t for t in TOOLS if t["function"]["name"] in AUDIT_TOOLS]
    self.auditing = True
    verdict, body, turn, final, dropped = "none", "", 0, "", 0
    try:
      for turn in range(1, turns + 1):
        left = self.session.time_left()
        if left is not None and left < AUDIT_STOP_LEFT:
          break
        last = turn == turns
        if not phase_b and turn == phase_a and not await self.audit_expected():
          messages.append({"role": "user", "content": auditor.SAVE_NOW})  # E4.2
        if not phase_b and turn > phase_a:  # E4.1: the designer's claims only after expected.md
          messages.append({"role": "user", "content": await self.audit_phase_b(state, messages)})
          phase_b = True
        if last:
          messages.append({"role": "user", "content": auditor.VERDICT_NOW})
        try:  # the main loop's request path: same settings, retries and 400 remedies
          reply = await self.complete(tool_choice="none" if last else "auto", messages=messages)
        except (openai.APIError, StreamBadRequest, StreamCut, OutOfTime, asyncio.TimeoutError) as exc:
          await self.session.log(f"audit failed: {str(exc)[:200]}")
          break
        if reply.calls and not last:
          messages.append(reply.message())
          for call in reply.calls.values():
            args = parse_arguments(call)
            result = (await self.run_tool(call["name"], args)
                      if isinstance(args, dict) and call["name"] in AUDIT_TOOLS
                      else args if isinstance(args, str) else f"{call['name']} is not available to the auditor")
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": clip(result, 8_000)})
          if self.over_image_limits(messages):
            drop_old_images(messages, keep=0)
          self.attach_images(messages)
          continue
        final = visible(reply.text)
        if not phase_b:  # a reply ends phase A early; a verdict before phase B does not count
          messages.append(reply.message())
          messages.append({"role": "user", "content": await self.audit_phase_b(state, messages)})
          phase_b = True
          continue
        verdict, body, n = self.judge(final)
        dropped += n
        if verdict != "none" or last or auditor.MARKER.search(final):  # E4.2.1: NO_VERDICT is an answer
          break
        if reply.text:
          messages.append(reply.message())
        messages.append({"role": "user", "content": auditor.VERDICT_NOW})
    finally:
      self.tools, self.auditing = kept, False
    if not any(auditor.items(final).values()):  # E5.5: no item lines in the reply, even with a marker
      saved = await self.audit_saved_report()
      saved_verdict, saved_body, n = self.judge(saved) if saved else ("none", "", 0)
      # a report's defects beat the reply's AUDIT_PASS or NO_VERDICT; any report verdict beats no marker at all
      if saved and verdict != "defects" and (saved_verdict == "defects" or not auditor.MARKER.search(final)):
        verdict, body = saved_verdict, saved_body
        dropped += n
        final = (final + "\n\n" if final else "") + "[read from /tmp/audit report files]\n" + saved
        await self.session.log(f"audit n={self.audits} verdict from saved report chars={len(saved)}")
    counts = auditor.items(final)
    self.last_verdict = verdict
    line = (f"audit n={self.audits} verdict={verdict} turns={turn} defects_chars={len(body)}"
            f" items verified={counts['VERIFIED']} defect={counts['BLOCKING_DEFECT']}"
            f" unchecked={counts['UNCHECKED']} notes_only_dropped={dropped}")
    await self.session.log(line)
    print(f"harness: {line}", file=sys.stderr, flush=True)  # serve.log, while the run is live
    if final:  # E4: the auditor's full verdict text, for review after the run
      await self.session.log(f"audit n={self.audits} text:\n{final}")
      print(f"harness: audit n={self.audits} text:\n{final}", file=sys.stderr, flush=True)
      try:
        await self.session.exec(
            f"cat >> /tmp/audit_report.md <<'AUDIT_EOF'\n## Audit {self.audits}: {verdict}\n{final}\nAUDIT_EOF",
            timeout_sec=30)
      except taskbridge.TaskError:
        pass
    return body if verdict == "defects" else ""

  def judge(self, text: str) -> tuple[str, str, int]:
    """An auditor reply's (verdict, blocking defects, defects dropped as aimed only at the designer's notes)."""
    verdict, body = auditor.parse(text)
    if verdict != "defects":
      return verdict, body, 0
    entries = auditor.split_defects(body)  # E4.2: numbered entries and ITEM lines only
    kept = [d for d in entries if not auditor.notes_only(d, self.session.workdir)]
    # every defect was about the notes: a pass; a heading over no entries: no verdict
    return ("defects" if kept else "pass" if entries else "none"), "\n".join(kept), len(entries) - len(kept)

  async def audit_saved_report(self) -> str:
    """E5.5: the text of /tmp/audit/*report*.md files this audit wrote (an auditor saved its ITEM
    lines to /tmp/audit/final_report.md and its reply held no verdict), or ""; in name order."""
    try:
      return ((await self.session.exec(
          "find /tmp/audit -maxdepth 1 -type f -iname '*report*.md' -newer /tmp/audit/.start -print0"
          " 2>/dev/null | sort -z | xargs -0 -r cat 2>/dev/null | head -c 16000", timeout_sec=30)).get("output")
              or "").strip()
    except taskbridge.TaskError:
      return ""

  async def audit_rescue(self, messages: list[dict[str, Any]]) -> str:
    """E5.5: one tool-less turn for the expected items when phase A saved none; saves the list and returns it."""
    messages.append({"role": "user", "content": auditor.LIST_NOW})
    try:
      reply = await self.complete(tool_choice="none", messages=messages)
    except (openai.APIError, StreamBadRequest, StreamCut, OutOfTime, asyncio.TimeoutError) as exc:
      await self.session.log(f"audit expected rescue failed: {str(exc)[:200]}")
      messages.pop()
      return ""
    text = visible(reply.text).strip()
    messages.append(reply.message() if not reply.calls else {"role": "assistant", "content": text or "(no list)"})
    if not re.search(r"^\W*\d+[.)]\s", text, re.M):
      await self.session.log(f"audit expected rescue: no numbered list (chars={len(text)})")
      return ""
    text = text[:8000]
    try:
      await self.session.write_file("/tmp/audit/expected.md", text + "\n")
    except taskbridge.TaskError as exc:  # E5.5.1: phase B still gets the list, from memory
      await self.session.log(f"audit expected rescue: save failed, list kept in memory only chars={len(text)}:"
                             f" {str(exc)[:200]}")
      return text
    await self.session.log(f"audit expected rescue saved chars={len(text)}")
    return text

  async def audit_expected(self) -> str:
    """The auditor's /tmp/audit/expected.md saved during this audit (its first 8,000 characters), or "".

    E5.5.1: a list older than this audit's /tmp/audit/.start is an earlier audit's and does not count.
    """
    try:
      return ((await self.session.exec(
          "[ /tmp/audit/expected.md -nt /tmp/audit/.start ] && head -c 8000 /tmp/audit/expected.md 2>/dev/null",
          timeout_sec=30))
              .get("output") or "").strip()
    except taskbridge.TaskError:
      return ""

  async def audit_phase_b(self, state: str, messages: list[dict[str, Any]]) -> str:
    """The phase B message: the auditor's saved /tmp/audit/expected.md, then the designer's checklist and files.

    E5.5: when none is saved, `audit_rescue` asks for the list once without tools (it adds to `messages`).
    """
    expected = await self.audit_expected() or await self.audit_rescue(messages)
    await self.session.log(f"audit phase B expected_chars={len(expected)}")
    return auditor.PHASE_B.format(expected=expected or auditor.NOT_SAVED, state=state)

  async def audit_digest(self) -> str:
    """Runs audit_digest.py in the container: leads for the auditor's first turn, or "" when it fails."""
    named = sorted(set(re.findall(r"\bIfc[A-Z][A-Za-z]+", self.messages[1]["content"])))
    command = (
        f"python3 - {shlex.quote(self.session.workdir)} {self.start_epoch or 0}"
        f" {' '.join(shlex.quote(n) for n in named)} <<'DIGEST'\n{DIGEST_SCRIPT}\nDIGEST"
    )
    try:
      output = ((await self.session.exec(command, timeout_sec=120)).get("output") or "").strip()
    except taskbridge.TaskError as exc:
      await self.session.log(f"audit digest failed: {str(exc)[:200]}")
      return ""
    await self.session.log(f"audit digest chars={len(output)}")
    return clip(output, 8_000)

  def exit_check_due(self) -> bool:
    """Returns whether a final answer should get EXIT_CHECK instead of ending.

    The first final answer always gets a check while checks remain. A later one
    gets another only if the model used no tool since the last check. Near the
    deadline the answer is accepted, leaving the time for the summary.
    """
    if self.exit_checks >= EXIT_CHECKS:
      return False
    if self.exit_checks and self.tools_since_check:
      return False
    left = self.session.time_left()
    return left is None or left > 2 * self.finish_margin

  async def finish(self, why: str) -> str:
    """Prompts the model for a final summary without tools when time is up.

    Args:
      why: Reason string prepended to the wrap-up prompt.

    Returns:
      The final summary text, falling back to `self.session.final_message`.
    """
    await self.rollback_if_regressed()  # E5: the wrap-up probe's hard flags against the passing copy
    self.messages.append({
        "role": "user",
        "content": (
            f"{why} Stop working now and answer with your final "
            "summary: what you delivered, where, and the key results."
        ),
    })
    left = self.session.time_left()
    # the summary call gets taskbridge.time_share(left, 30) seconds, and at
    # least 5
    reserve = (
        0 if left is None else left - max(5, taskbridge.time_share(left, 30))
    )
    try:
      text = visible(
          (
              await self.complete(tool_choice="none", reserve=reserve, head="")
          ).text
      )
    except (CutOff, openai.OpenAIError, OutOfTime):
      text = ""
    if not text and not self.answered and VERIFY:
      self.session.final_message = await self.saved_summary() or self.session.final_message
    return text or self.session.final_message

  async def saved_summary(self) -> str:
    """The run's summary from /tmp/summary.md and the deliverables saved under the workdir."""
    names = " -o ".join(f"-iname '*{s}'" for s in DELIVERABLE_SUFFIXES)
    command = (
        "head -c 8000 /tmp/summary.md 2>/dev/null; echo; echo 'Deliverables saved under the working directory:';"
        f" find {shlex.quote(self.session.workdir)} -newermt @{self.start_epoch or 0} -type f"
        f" \\( {names} \\) 2>/dev/null | head -50"
    )
    try:
      result = await self.session.exec(command, timeout_sec=30)
    except taskbridge.TaskError:
      return ""
    return (result.get("output") or "").strip()

  async def connect_mcp(self) -> str:
    """Connects to the task's MCP servers and registers their tools.

    Exposes a small set of MCP tools directly as OpenAI functions; for larger
    tool sets, lists their names in the system prompt and exposes `mcp_find`
    and `mcp_call`.

    Returns:
      The system-prompt section describing the available MCP tools.
    """
    for spec in self.session.mcp_servers:
      server = MCPServer(self.session, spec)
      try:
        await server.start()
      except (taskbridge.TaskError, RuntimeError, ValueError) as exc:
        await self.session.log(f"MCP server {server.name} unavailable: {exc}")
        continue
      for t in server.tools:
        name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{server.name}__{t['name']}")
        self.mcp[unique_name(name, self.mcp)] = (server, t)
      await self.session.log(
          f"MCP server {server.name}: {len(server.tools)} tools"
      )
    if not self.mcp:
      return ""
    functions = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": (t.get("description") or t["name"])[:1024],
                "parameters": (
                    {
                        k: v
                        for k, v in (t.get("inputSchema") or {}).items()
                        if k != "$schema"
                    }
                    or {"type": "object", "properties": {}}
                ),
            },
        }
        for name, (_, t) in self.mcp.items()
    ]
    if (
        len(json.dumps(functions)) <= DIRECT_MCP_CHARS
        and len(self.tools) + len(functions) <= MAX_TOOLS
    ):
      self.tools += functions
      return MCP_DIRECT
    self.tools += MCP_TOOLS
    servers: dict[str, list[str]] = {}
    for name, (server, _) in self.mcp.items():
      servers.setdefault(server.name, []).append(name)
    return MCP_CATALOG.format(
        catalog="\n".join(
            f"{s}: {', '.join(names)}" for s, names in servers.items()
        )
    )

  def find_mcp(self, query: str) -> str:
    """Finds MCP tools matching `query` and formats their schemas.

    Returns as many matching tool schemas as fit within `TOOL_RESULT_CHARS`
    (always at least one, without truncating any individual schema).

    Args:
      query: Tool name or search keywords.

    Returns:
      Formatted descriptions and JSON parameter schemas of matching tools.
    """
    words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

    def score(item):
      name, (_, t) = item
      text = f"{name} {t.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    best = [
        item
        for item in sorted(self.mcp.items(), key=score, reverse=True)[:8]
        if score(item) > 0
    ]
    if not best:
      return (
          f"no tool matches {query!r}; the names are listed in the system"
          " prompt"
      )
    found = [
        f"{name}: {(t.get('description') or '')[:400]}\nparameters:"
        f" {json.dumps(t.get('inputSchema') or {})}"
        for name, (_, t) in best
    ]
    while len(found) > 1 and len("\n\n".join(found)) > TOOL_RESULT_CHARS:
      found.pop()
    return "\n\n".join(found)

  async def complete(
      self,
      tool_choice: str = "auto",
      reserve: float | None = None,
      head: str | None = None,
      messages: list[dict[str, Any]] | None = None,
  ) -> Reply:
    """Streams one model completion with retries and context-limit recovery.

    Stops streaming `reserve` seconds before the task deadline. Automatically
    adapts token limit parameters, shrinks output ceilings, or compacts the
    conversation when the endpoint reports a context-length error.

    Args:
      tool_choice: OpenAI `tool_choice` value (`"auto"` or `"none"`).
      reserve: Seconds before the task deadline at which to cut off the call.
      head: Prefix text from a prior length-truncated reply, if continuing.
      messages: Another conversation to send instead of `self.messages` (the
        auditor's); its size does not update `prompt_tokens`.

    Returns:
      The completed `Reply` object.

    Raises:
      OutOfTime: If a transient error occurs and there is not enough time left
        to wait and retry.
      CutOff: If the response is still streaming when `reserve` is reached.
      openai.APIError: If a non-retryable API error occurs or retries are
        exhausted.
      StreamCut: If every stream, retries included, ends without a finish
        reason.
    """
    reserve = self.finish_margin if reserve is None else reserve
    waits = iter(RETRY_WAITS)
    while True:
      # E5.5.1: read each try, since a forced compaction replaces self.messages; the auditor's list is edited in place
      sent = self.messages if messages is None else messages
      await self.fit_request(sent, main=messages is None)
      if image_count(sent):  # E5.5: log request sizes that carry images
        await self.session.log(f"request bytes={len(json.dumps(sent))} images={image_count(sent)}"
                               f" image_bytes={image_bytes(sent)}")
      try:
        reply = await self.stream(sent, tool_choice, reserve, head)
        if reply.finish is None:
          raise StreamCut("the stream ended without a finish reason")
        await (self.record(reply) if messages is None else self.report(reply))
        return reply
      except openai.APIStatusError as exc:
        if exc.status_code == 413 and (  # E5.5.1: Payload Too Large takes the too-large image path, then compaction
            await self.drop_bad_images(str(exc), sent, too_large=True)
            or (messages is None and await self.compact(force=True))):
          continue
        if exc.status_code == 400 and (await self.drop_bad_images(str(exc), sent)
                                       or await self.remedy(str(exc), main=messages is None)):
          continue
        if not (exc.status_code in (408, 409, 429) or exc.status_code >= 500):
          raise
        failure = exc
      except StreamBadRequest as exc:
        if await self.drop_bad_images(str(exc), sent) or await self.remedy(str(exc), main=messages is None):
          continue
        raise
      # a connection error, a timeout, or a stream that errored or ended early
      except (openai.APIError, StreamCut) as exc:
        failure = exc
      wait = next(waits, None)
      if wait is None:
        raise failure
      left = self.session.time_left()
      if left is not None and left - wait < reserve:
        await self.session.log(
            f"model call failed ({str(failure)[:300]}); no time left to wait"
            f" {wait}s"
        )
        raise OutOfTime(str(failure)[:300]) from failure
      await self.session.log(
          f"model call failed ({str(failure)[:300]}); again in {wait}s"
      )
      await asyncio.sleep(wait)

  async def fit_request(self, messages: list[dict[str, Any]], main: bool = True) -> None:
    """E5.5.1: before a call, evicts inline images (all but the newest message's, then those too) while the whole
    serialized request (messages, tools, base64 images) is over REQUEST_MAX_BYTES; then, for the main
    conversation, clips unread tool results. A request still over is sent, and a 400 or 413 takes the usual path."""
    tools = [] if self.no_tools else self.tools
    size = request_bytes(messages, tools)
    if size <= REQUEST_MAX_BYTES:
      return
    for keep in (1, 0):
      if image_count(messages) > keep:
        drop_old_images(messages, keep=keep)
        await self.session.log(f"request bytes={size} over {REQUEST_MAX_BYTES}: images evicted keep={keep}")
        size = request_bytes(messages, tools)
        if size <= REQUEST_MAX_BYTES:
          return
    if main and self.cut_unread():
      size = request_bytes(messages, tools)
      await self.session.log(f"request over {REQUEST_MAX_BYTES}: unread tool results clipped, bytes={size}")

  async def drop_bad_images(self, error: str, messages: list[dict[str, Any]], too_large: bool = False) -> bool:
    """E5.4c: after a 400 that refuses an image, removes the image data from `messages`, says which files, retries.

    At most IMAGE_RETRIES times a run, so a server that keeps refusing cannot loop forever.
    """
    too_large = too_large or bool(IMAGE_TOO_LARGE.search(error))  # E5.5
    if not (too_large or IMAGE_REFUSED.search(error)) or self.image_retries >= IMAGE_RETRIES:
      return False
    shown = [m for m in messages if isinstance(m.get("content"), list)
             and any(isinstance(p, dict) and p.get("type") == "image_url" for p in m["content"])]
    if not shown:
      return False
    paths = [p["text"].removeprefix("Images loaded by read_file: ") for m in shown for p in m["content"]
             if isinstance(p, dict) and p.get("type") == "text" and p.get("text", "").startswith("Images loaded")]
    drop_old_images(messages, keep=0)
    self.image_retries += 1
    await self.session.log(f"image 400 n={self.image_retries}: dropped images of {', '.join(paths)[:300]}")
    if too_large:
      messages.append({"role": "user", "content": (
          "The model server refused the request as too large, so the attached images were removed from the"
          f" conversation: {', '.join(paths) or 'the last attached images'}. Read fewer images per turn, or crops"
          f" of the regions you need (at most {IMAGE_MAX_EDGE} px on the long edge).")})
      return True
    messages.append({"role": "user", "content": (
        "The model server refused an attached image as malformed or corrupted, so the images were removed from"
        f" the conversation: {', '.join(paths) or 'the last attached images'}. Do not read those files again as"
        " they are. " + IMAGE_RESAVE.replace("Save it", "Save each one"))})
    return True

  async def remedy(self, error: str, main: bool = True) -> bool:
    """Adjusts request parameters for the next call after a bad request.

    Args:
      error: The error message returned by a 400 response or stream failure.
      main: False for another conversation (the auditor's): compaction and cut_unread work on the main one only.

    Returns:
      True if the request parameters were adjusted and the call can be retried.
    """
    if CONTEXT_FULL.search(error):
      # The conversation does not fit. Try in this order:
      # 1. fewer output tokens, when the error shows that alone makes room
      #    (restored as the prompt shrinks);
      # 2. compact() what the model has already read;
      # 3. fewer output tokens anyway, when the error did not give the
      #    prompt's size;
      # 4. cut_unread(), the tool results the model has not read yet.
      sent, measured = self.max_output, self.learn_context(error)
      if (
          measured
          and self.room() >= MIN_OUTPUT
          and self.output_limit() < sent
      ):
        return True
      if not main:  # E5.5.1: compacting the main conversation does not shrink the auditor's
        return not measured and self.output_limit() < sent
      return bool(
          await self.compact(force=True)
          or (not measured and self.output_limit() < sent)
          or self.cut_unread()
      )
    return (
        self.use_responses(error)
        or self.use_max_tokens(error)
        or self.drop_effort(error)
        or self.drop_thinking_budget(error)
        or self.shrink_output(error)
    )

  def drop_thinking_budget(self, error: str) -> bool:
    """Stops sending `thinking_token_budget` once an endpoint refuses it.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if the budget was being sent and is now dropped.
    """
    if not self.extra_body or "thinking_token_budget" not in error:
      return False
    self.extra_body = {}
    return True

  def use_responses(self, error: str) -> bool:
    """Switches to the Responses API if a Chat Completions 400 points there.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if calls now go to the Responses API.
    """
    if self.responses or not RESPONSES_ONLY.search(error):
      return False
    self.responses = True
    return True

  def use_max_tokens(self, error: str) -> bool:
    """Switches to `max_tokens` if `error` rejects `max_completion_tokens`.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if the token limit parameter was switched to `max_tokens`.
    """
    if (
        self.token_limit != "max_completion_tokens"
        or "max_completion_tokens" not in error
        or not UNSUPPORTED.search(error)
    ):
      return False
    self.token_limit = "max_tokens"
    return True

  def drop_effort(self, error: str) -> bool:
    """Stops sending `reasoning_effort` once an endpoint refuses it.

    A model without reasoning, or a server that does not know the parameter,
    answers `400` naming it (`reasoning.effort` on the Responses API).

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `reasoning_effort` was being sent and is now dropped.
    """
    if not self.effort or not re.search(r"reasoning[._]effort", error):
      return False
    self.effort = {}
    return True

  def shrink_output(self, error: str) -> bool:
    """Lowers `output_ceiling` when `error` indicates a smaller output limit.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `output_ceiling` was reduced, else `False`.
    """
    if UNSUPPORTED.search(error):
      return False
    limit = re.search(r"(\d+)\s*\(exclusive\)", error)
    stated = re.search(
        r"at most (\d+)|(\d+), which is the maximum|maximum (?:allowed"
        r" )?(?:number of )?(?:output|"
        r"completion) tokens (?:is |of )?(\d+)",
        error,
        re.I,
    )
    if limit:
      new = int(limit.group(1)) - 1
    elif stated:
      new = int(next(g for g in stated.groups() if g))
    elif re.search(
        r"max_?(completion_)?tokens|maxOutputTokens|output tokens", error, re.I
    ):
      new = self.max_output // 2
    else:
      return False
    if new >= self.max_output or new < MIN_OUTPUT:
      return False
    self.output_ceiling = new
    return True

  def learn_context(self, error: str) -> bool:
    """Extracts context window and prompt token counts from `error`.

    Args:
      error: Error message string from a context-length `APIStatusError`.

    Returns:
      `True` if both `context_window` and `prompt_tokens` are now known.
    """
    window, prompt = WINDOW_RE.search(error), PROMPT_RE.search(error)
    if window:
      self.context_window = int(next(g for g in window.groups() if g))
    if prompt:
      self.prompt_tokens = int(next(g for g in prompt.groups() if g))
    return bool(prompt and self.context_window)

  def room(self) -> int | None:
    """Returns remaining output token capacity in the known context window.

    Returns:
      Available tokens beside the prompt, or `None` if the window size is
      unknown.
    """
    return (
        self.context_window - self.prompt_tokens - CONTEXT_MARGIN
        if self.context_window
        else None
    )

  def output_limit(self) -> int:
    """Computes the max output tokens to request on the next completion call.

    Returns:
      `output_ceiling`, clamped down to `room()` when known (never below
      `MIN_OUTPUT`).
    """
    room = self.room()
    return (
        self.output_ceiling
        if room is None
        else max(MIN_OUTPUT, min(self.output_ceiling, room))
    )

  def compact_at(self) -> int:
    """Returns the prompt token threshold at which to trigger compaction.

    Returns:
      `COMPACT_AT_TOKENS`, or a lower threshold when the known context window
      requires more room for output.
    """
    if not self.context_window:
      return COMPACT_AT_TOKENS
    room = min(self.output_ceiling, self.context_window // 2)
    return max(
        self.context_window // 4,
        min(COMPACT_AT_TOKENS, self.context_window - room - CONTEXT_MARGIN),
    )

  def estimate_prompt_tokens(self) -> int:
    """Estimates prompt token count at four JSON characters per token.

    Skips `output_items`, which repeat a Responses API turn's text and calls
    plus encrypted reasoning whose length does not track its token count.

    Returns:
      Estimated number of tokens in `self.messages`.
    """
    return sum(
        len(json.dumps({k: v for k, v in m.items() if k != "output_items"}, default=str)) // 4
        if not isinstance(m.get("content"), list) or not any(
            p.get("type") == "image_url" for p in m["content"] if isinstance(p, dict))
        else len(json.dumps([p for p in m["content"] if p.get("type") != "image_url"])) // 4
        + IMAGE_TOKENS * sum(p.get("type") == "image_url" for p in m["content"])
        for m in self.messages
    )

  async def stream(
      self,
      messages: list[dict[str, Any]],
      tool_choice: str,
      reserve: float,
      head: str | None = None,
  ) -> Reply:
    """Streams a single chat completion call up to `reserve` seconds before end.

    If `head` is provided and the stream is cut off or cancelled, updates
    `self.session.final_message` with `visible(head + reply.text)`, unless that
    would replace a saved fallback with mid-loop narration (E4.2): only the
    wrap-up call (no tools), a continued long answer, or an empty fallback.

    Args:
      messages: Conversation message list to send.
      tool_choice: OpenAI `tool_choice` setting (`"auto"` or `"none"`).
      reserve: Seconds to hold back before the session deadline.
      head: Prefix text from an earlier truncated response, or `None`.

    Returns:
      The accumulated `Reply` instance.

    Raises:
      CutOff: If the stream times out at `left - reserve`.
      asyncio.CancelledError: If the task is cancelled during streaming.
    """
    left = self.session.time_left()
    self.max_output = self.output_limit()
    reply = Reply()

    async def read():
      if self.responses:
        await self.respond(reply, messages, tool_choice)
        return
      stream = await client.chat.completions.create(
          model=MODEL,
          messages=outbound(messages),
          **({} if self.no_tools else {"tools": self.tools, "tool_choice": tool_choice}),
          stream=True,
          stream_options={"include_usage": True},
          **self.effort,
          **{self.token_limit: self.max_output},
          **({"extra_body": self.extra_body} if self.extra_body else {}),
      )
      async for chunk in stream:
        reply.usage = chunk.usage or reply.usage
        if not chunk.choices:
          continue
        delta = chunk.choices[0].delta
        reply.finish = chunk.choices[0].finish_reason or reply.finish
        reply.text += delta.content or ""
        reply.reasoning += (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or ""
        )
        reply.extra = merged(reply.extra, extra_fields(delta, DELTA_FIELDS))
        for part in delta.tool_calls or []:
          reply.add_call(part)

    try:
      await asyncio.wait_for(read(), None if left is None else left - reserve)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
      if head is not None and not reply.calls and (  # a turn calling tools is not a summary
          tool_choice == "none" or head or not self.session.final_message):
        self.session.final_message = (
            visible(head + reply.text) or self.session.final_message
        )
      if isinstance(exc, asyncio.CancelledError):
        raise
      raise CutOff() from None
    except openai.APIError as exc:
      # the SDK raises an error sent inside a chat stream as an APIError
      said = {
          "message": getattr(exc, "message", None) or str(exc),
          "type": getattr(exc, "type", None),
          "code": getattr(exc, "code", None),
      }
      if isinstance(exc, openai.APIStatusError) or isinstance(
          stream_error(said), StreamCut
      ):
        raise
      raise StreamBadRequest(said["message"]) from exc
    for n, call in reply.calls.items():
      call["id"] = call["id"] or f"call_{n}_{len(self.messages)}"
      # some open models leak chat-template tokens into it
      call["name"] = call["name"].split("<|")[0].strip()
    return reply

  async def respond(
      self, reply: Reply, messages: list[dict[str, Any]], tool_choice: str
  ) -> None:
    """Streams a single Responses API call into `reply`.

    Keeps the conversation in Chat Completions format and converts it on each
    call via `response_input`. Because `store=False`, each response's output
    items (including encrypted reasoning) are saved and echoed back on
    subsequent turns. If the stream ends before `response.completed` or
    `response.incomplete`, `reply.finish` remains `None` so the call is retried.

    Args:
      reply: The `Reply` to populate as events arrive.
      messages: Conversation message list to send.
      tool_choice: `"auto"` or `"none"`.

    Raises:
      StreamCut: If the stream reports a transient error.
      StreamBadRequest: If the stream reports a non-retryable bad request.
    """
    effort = self.effort.get("reasoning_effort")
    stream = await client.responses.create(
        model=MODEL,
        input=response_input(messages),
        tools=[
            {"type": "function", **t["function"], "strict": False}
            for t in self.tools
        ],
        tool_choice=tool_choice,
        stream=True,
        store=False,
        include=["reasoning.encrypted_content"],
        max_output_tokens=self.max_output,
        **({"reasoning": {"effort": effort}} if effort else {}),
    )
    async for event in stream:
      kind = getattr(event, "type", "")
      if kind == "response.output_text.delta":
        reply.text += event.delta or ""
      elif kind in ("error", "response.failed"):
        raise stream_error(
            getattr(getattr(event, "response", None), "error", None) or event
        )
      elif kind in ("response.completed", "response.incomplete"):
        done = event.response
        items = [i.model_dump(exclude_none=True) for i in done.output or []]
        reply.extra = {"output_items": items}
        reply.text = "".join(
            part.get("text", "")
            for item in items
            if item.get("type") == "message"
            for part in item.get("content") or []
            if part.get("type") == "output_text"
        )
        for item in items:
          if item.get("type") == "function_call":
            reply.calls[len(reply.calls)] = {
                "id": item.get("call_id") or "",
                "name": item.get("name") or "",
                "arguments": item.get("arguments") or "",
                "extra": {},
                "function_extra": {},
            }
        reply.usage = chat_usage(done.usage)
        reason = getattr(done.incomplete_details, "reason", None)
        if kind == "response.completed":
          reply.finish = "tool_calls" if reply.calls else "stop"
        else:
          reply.finish = reason if reason == "content_filter" else "length"

  async def record(self, reply: Reply) -> None:
    """Updates `prompt_tokens` from `reply` and reports token usage.

    Args:
      reply: Completed `Reply` from `stream()`.
    """
    if reply.usage is None:
      self.prompt_tokens = self.estimate_prompt_tokens()
      return
    self.prompt_tokens = reply.usage.prompt_tokens or 0
    await self.report(reply)

  async def report(self, reply: Reply) -> None:
    """Reports token usage from `reply` to the evaluator session if present.

    Args:
      reply: Completed `Reply` whose `usage` should be reported.
    """
    usage = reply.usage
    if usage is None:
      return
    cached = (
        getattr(
            getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
        )
        or 0
    )
    await self.session.usage(
        MODEL, usage.prompt_tokens or 0, usage.completion_tokens or 0, cached
    )
    prompt = usage.prompt_tokens or 0
    cached = min(cached, prompt)  # prompt_tokens includes the cached tokens
    self.spent += ((prompt - cached) * SPEND_PRICES[0] + cached * SPEND_PRICES[1]
                   + (usage.completion_tokens or 0) * SPEND_PRICES[2]) / 1e6
    if SPEND_CAP_USD and self.spent >= SPEND_CAP_USD and not self.spend_capped:
      self.spend_capped = True
      end = time.monotonic() + getattr(self, "finish_margin", FINISH_MARGIN_SEC) + 60
      self.session.deadline = end if self.session.deadline is None else min(self.session.deadline, end)
      await self.session.log(f"spend cap reached spent=${self.spent:.2f}")

  async def run_tool(self, name: str, args: dict[str, Any]) -> str:
    """Dispatches a tool call by `name` and returns its clipped text output.

    Args:
      name: Tool function name (`bash`, `read_file`, `write_file`, `edit_file`,
        `mcp_find`, `mcp_call`, or a direct MCP tool name).
      args: Parsed tool arguments dictionary.

    Returns:
      The tool output or error string.
    """
    await self.session.log(f"{name} {json.dumps(args)[:400]}")
    try:
      if name == "mcp_call":
        name, args = str(args.get("tool", "")), args.get("arguments") or {}
        args = json.loads(args) if isinstance(args, str) else args
        if name not in self.mcp:
          return f"error: no tool named {name!r}; use mcp_find"
      if name in self.mcp:
        server, t = self.mcp[name]
        return clip(await server.call(t["name"], args))
      if name == "mcp_find":
        return self.find_mcp(str(args.get("query", "")))
      handler = {
          "bash": self.bash,
          "read_file": self.read_file,
          "write_file": self.write_file,
          "edit_file": self.edit_file,
      }.get(name)
      return (
          clip(await handler(**args))
          if handler
          else f"error: there is no tool named {name}"
      )
    except taskbridge.TaskError as exc:
      return f"error: {exc}"
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  def path(self, path: str) -> str:
    """Resolves `path` relative to `self.session.workdir` if not absolute.

    Args:
      path: Absolute or workdir-relative file path.

    Returns:
      The resolved container path string.
    """
    return (
        path
        if path.startswith("/")
        else posixpath.join(self.session.workdir, path)
    )

  async def bash(self, command: str, timeout_sec: int = 120) -> str:
    """Executes `command` with bash in the task container.

    Args:
      command: Shell command string to run.
      timeout_sec: Timeout in seconds, cut to end before the time kept for the
        final summary.

    Returns:
      Formatted exit code and command output string.
    """
    cap = int(self.session.limits.get("exec_timeout_sec") or 600)
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, max(1, int(left - self.finish_margin)))
    result = await self.session.exec(
        command, taskbridge.positive_int(timeout_sec, 120, cap)
    )
    note = " (timed out)" if result.get("timed_out") else ""
    output = result["output"] or "(no output)"
    if OFFLOAD_OBS and len(output) > OFFLOAD_CHARS and not self.auditing:
      path = f"/tmp/obs_{self.turns}_{len(self.messages)}.txt"
      try:
        await self.session.write_file(path, output)
        output = (
            output[:1500] + f"\n[... {len(output) - 3000} characters omitted; the full output is in"
            f" {path} ...]\n" + output[-1500:]
        )
      except taskbridge.TaskError:
        pass  # keep the full output when it cannot be saved
    return f"exit code {result['exit_code']}{note}\n{output}"

  async def read_file(self, path: str) -> str:
    """Reads a UTF-8 text file from `path` in the task container.

    Args:
      path: File path inside the task container.

    Returns:
      Decoded file contents, or a notice if the file is binary or empty.
    """
    data = await self.session.read_file(self.path(path))
    kind = IMAGE_TYPES.get(Path(path).suffix.lower()) if VISION_READ_FILE else None
    if kind:
      if len(self.images) >= IMAGE_LIMIT:
        return f"{path} not loaded: at most {IMAGE_LIMIT} images per turn; read it in a later turn"
      problem = image_problem(data, kind)
      if problem:
        await self.session.log(f"image refused {path}: {problem}")
        return f"{path} was not loaded: {problem}. " + IMAGE_RESAVE
      dims, note = image_size(data), ""
      if len(data) > IMAGE_MAX_BYTES or (dims and max(dims) > IMAGE_MAX_EDGE):
        shrunk = await self.shrink_image(path)
        if not shrunk:
          size = f"{dims[0]}x{dims[1]} px, " if dims else ""
          return (f"{path} ({size}{len(data) // 1000} KB) is over the {IMAGE_MAX_EDGE} px /"
                  f" {IMAGE_MAX_BYTES // 1_000_000} MB limit for viewing and could not be downscaled here; save a"
                  " smaller copy or crops of the regions you need (python3 with PIL) and read those")
        data, kind, dims, note = shrunk
      pending = self.pending_image_bytes()
      if pending + len(data) > IMAGE_BUDGET:
        return (f"{path} not loaded: this turn's images already hold {pending // 1000} KB, near the request size"
                " limit; read it in a later turn")
      self.images.append((path, f"data:{kind};base64,{base64.b64encode(data).decode()}"))
      size = f"{dims[0]}x{dims[1]}, " if dims else ""
      return f"[Image loaded: {path} ({size}{len(data) // 1000} KB{note}); attached in the next user message]"
    hint = next((h for sig, h in BINARY_HINTS if data.startswith(sig)), None)  # by content: .pdf, .docx ...
    if hint:
      return f"{path} is {hint.replace('FILE', shlex.quote(path))}. read_file shows text files only."
    if b"\0" in data[:8192]:
      return (
          f"{path} is a binary file ({len(data)} bytes); inspect it with bash"
          " (python3, unzip -l, ...)"
      )
    return data.decode("utf-8", "replace") or "(empty file)"

  async def shrink_image(self, path: str) -> tuple[bytes, str, tuple[int, int], str] | None:
    """E5.5: a copy of an oversized image downscaled in the task container with its python3 and PIL, as (data,
    MIME type, size, note), or None when that fails (no PIL there, an unreadable file)."""
    stem = "/tmp/harness_views/" + hashlib.sha1(path.encode()).hexdigest()[:12]
    command = (f"mkdir -p /tmp/harness_views && python3 - {shlex.quote(self.path(path))} {stem} {IMAGE_MAX_EDGE}"
               f" {IMAGE_MAX_BYTES} <<'SHRINK'\n{SHRINK_SCRIPT}\nSHRINK")
    try:
      result = await self.session.exec(command, timeout_sec=120)
      out, full, shown = ((result.get("output") or "").strip().splitlines() or [""])[-1].split(" ")
      data = await self.session.read_file(out)
    except (taskbridge.TaskError, ValueError) as exc:
      await self.session.log(f"image shrink failed {path}: {str(exc)[:200]}")
      return None
    if result.get("exit_code") or len(data) > IMAGE_MAX_BYTES:
      await self.session.log(f"image shrink failed {path}: exit {result.get('exit_code')}, {len(data)} bytes")
      return None
    width, height = (int(v) for v in shown.split("x"))
    await self.session.log(f"image shrunk {path}: {full} -> {shown}, {len(data)} bytes")
    kind = "image/jpeg" if out.endswith(".jpg") else "image/png"
    return data, kind, (width, height), (f"; downscaled from {full} px for viewing, the file itself is unchanged:"
                                         " crop regions of it for detail")

  def over_image_limits(self, messages: list[dict[str, Any]]) -> bool:
    """Whether `messages` plus this turn's images pass the image count (E4.2) or the inline byte budget (E5.5)."""
    return (image_count(messages) + len(self.images) > IMAGE_LIMIT
            or image_bytes(messages) + self.pending_image_bytes() > IMAGE_BUDGET)

  def pending_image_bytes(self) -> int:
    """E5.5: the raw bytes of the images read_file loaded this turn."""
    return sum(len(u.partition(",")[2]) * 3 // 4 for _, u in self.images)

  def attach_images(self, messages: list[dict[str, Any]]) -> None:
    """E4.2: appends the images read_file loaded this turn as one user message (never in a tool message)."""
    if not self.images:
      return
    messages.append({"role": "user", "content": [
        {"type": "text", "text": "Images loaded by read_file: " + ", ".join(p for p, _ in self.images)}]
        + [{"type": "image_url", "image_url": {"url": url}} for _, url in self.images]})
    self.images = []

  async def write_file(
      self, path: str, content: str, append: bool = False
  ) -> str:
    """Writes or appends `content` to `path` in the task container.

    Args:
      path: Destination file path inside the task container.
      content: Text content to write.
      append: Whether to append to the file instead of overwriting.

    Returns:
      Confirmation string with the resulting file size in bytes.
    """
    size = await self.session.write_file(
        self.path(path), content, append=bool(append)
    )
    return f"{path} now holds {size} bytes"

  async def edit_file(
      self, path: str, old_text: str, new_text: str, replace_all: bool = False
  ) -> str:
    """Replaces `old_text` with `new_text` in `path` inside the task container.

    Args:
      path: Target file path inside the task container.
      old_text: Substring to search for.
      new_text: Replacement string.
      replace_all: Whether to replace all occurrences instead of requiring one.

    Returns:
      Confirmation string or an error message if `old_text` is missing or
      ambiguous.
    """
    text = (await self.session.read_file(self.path(path))).decode("utf-8")
    count = text.count(old_text) if old_text else 0
    if count == 0:
      return f"error: old_text was not found in {path}"
    if count > 1 and not replace_all:
      return (
          f"error: old_text occurs {count} times in {path}; add context to make"
          " it unique, or set replace_all"
      )
    await self.session.write_file(
        self.path(path),
        text.replace(old_text, new_text, -1 if replace_all else 1),
    )
    return f"replaced {count if replace_all else 1} occurrence(s) in {path}"

  def unread(self) -> list[dict[str, Any]]:
    """Returns tool result messages appended after the last assistant turn.

    Returns:
      List of unread `"tool"` role message dictionaries.
    """
    last = max(
        (n for n, m in enumerate(self.messages) if m["role"] == "assistant"),
        default=0,
    )
    return [m for m in self.messages[last:] if m["role"] == "tool"]

  async def compact(self, force: bool = False) -> bool:
    """Compacts conversation history without modifying unread tool results.

    First truncates older read tool outputs (keeping `KEEP_RECENT_RESULTS`
    unless `force` is `True`). If that is insufficient, summarizes older turns
    via a model call. Claude's thinking blocks stay on the kept turns: a block's
    signature does not depend on the turns before it, and Claude refuses a tool
    loop whose newest turn lost its block.

    Args:
      force: Whether compaction was triggered by a context-full error.

    Returns:
      `True` if any tool results were truncated or turns were summarized.
    """
    unread = {id(m) for m in self.unread()}
    results = [
        (n, m) for n, m in enumerate(self.messages) if m["role"] == "tool"
    ]
    # with `force`, the endpoint's own count of the prompt wins when it is
    # larger: the estimate can run low
    cuts, size = [], max(
        self.estimate_prompt_tokens(), self.prompt_tokens if force else 0
    )
    # E4.2: COMPACT_MODE=summarize trims only when the context is full (force)
    trimmable = results if force else [] if COMPACT_MODE == "summarize" else results[:-KEEP_RECENT_RESULTS]
    for n, m in trimmable:
      if force and self.context_window and size <= self.compact_at():
        break
      if len(m["content"]) > 600 and id(m) not in unread:
        size -= (len(m["content"]) - 400) // 4
        m["content"] = (
            m["content"][:400]
            + "\n[... removed to save context; run the tool again if needed"
            " ...]"
        )
        cuts.append(n)
    if cuts:
      await self.session.log(f"context: cut {len(cuts)} old tool results")
      self.prompt_tokens = self.estimate_prompt_tokens()
      if (
          not force
          or not self.context_window
          or self.prompt_tokens <= self.compact_at()
      ):
        return True
    cut = len(self.messages) - 6
    # the kept turns must not start with tool results whose call was replaced by
    # the notes
    while cut > 3 and self.messages[cut]["role"] == "tool":
      cut -= 1
    if cut < 10:  # too few turns to be worth a notes call
      return bool(cuts)
    if not force and self.turns < self.notes_retry_turn:
      return bool(cuts)
    saved, effort = self.extra_body, self.effort
    if NOTES_EXTRA_BODY:
      self.extra_body = {**{k: v for k, v in saved.items() if k != "thinking_token_budget"},
                         **NOTES_EXTRA_BODY}
      self.effort = {}
    elif VERIFY and saved.get("thinking_token_budget"):  # vLLM only: the notes matter, not their reasoning
      self.extra_body = {**saved, "thinking_token_budget": min(
          saved["thinking_token_budget"], NOTES_THINKING_BUDGET)}
    self.no_tools = VERIFY and NOTES_WITHOUT_TOOLS
    least = MIN_NOTES if VERIFY else 1
    open_think = NOTES_EXTRA_BODY.get("chat_template_kwargs", {}).get("enable_thinking") is not False
    try:
      # with VERIFY, an empty reply (a thinking budget spent, then a stop) gets one more try
      for attempt in range(2 if VERIFY else 1):
        try:
          notes = await self.stream(
              self.messages[:cut]
              + [{"role": "user", "content": SUMMARY_PROMPT + (VERIFY_NOTES if VERIFY else "")}],
              "none",
              self.finish_margin,
          )
        except (openai.APIError, StreamBadRequest, StreamCut, asyncio.TimeoutError) as exc:
          await self.notes_failed(f"notes failed ({str(exc)[:200] or 'out of time'})")
          return bool(cuts)
        await self.report(notes)
        if notes.finish is None:
          await self.notes_failed("the notes were cut short, so the turns are kept")
          return bool(cuts)
        text = visible(notes.text, open_think)
        if len(text) >= least:
          break
        out = getattr(notes.usage, "completion_tokens", None)
        # E4: the raw reply too, to tell a stray <think> from a tool call or nothing at all
        empty = (f"the notes came back empty (finish={notes.finish}, {out} output"
                 f" tokens, {len(notes.reasoning)} reasoning chars; content[:500]={notes.text[:500]!r},"
                 f" tool_calls={[(c.get('name'), str(c.get('arguments', ''))[:200]) for c in notes.calls.values()]!r})")
        print(f"harness: context: {empty}", file=sys.stderr, flush=True)
        if not VERIFY:
          await self.notes_failed(empty + ", so the turns are kept")
          return bool(cuts)
        await self.session.log(f"context: {empty}" + ("; asking once more" if attempt == 0 else ""))
    finally:
      self.extra_body, self.effort, self.no_tools = saved, effort, False
    fallback = len(text) < least
    if fallback:
      text = await self.saved_state_notes()
      await self.session.log("context: notes written by the harness from the saved state")
    if notes.finish == "length":
      text += "\n[the notes were cut off at the output limit]"
    self.messages = (
        self.messages[:2]
        + [{
            "role": "user",
            "content": (
                "Your notes on the work so far (earlier "
                "turns were removed to save context):\n"
                + text + (("\n\n" + await self.pinned(checklist=not fallback)) if VERIFY else "")
            ),
        }]
        + self.messages[cut:]
    )
    self.notes_failures = 0
    drop_old_images(self.messages)
    await self.session.log(f"context: replaced {cut - 2} messages with notes")
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True

  async def pinned(self, checklist: bool = True) -> str:
    """PINNED_RULES, plus the current /tmp/checklist.md unless the notes already carry it."""
    rules = PINNED_RULES.format(workdir=self.session.workdir)
    if not checklist:
      return rules
    try:
      state = (await self.session.exec("head -c 6000 /tmp/checklist.md 2>/dev/null", timeout_sec=30)).get("output") or ""
    except taskbridge.TaskError:
      state = ""
    return rules + (f"\n\n## /tmp/checklist.md (current)\n{state.strip()}" if state.strip() else "")

  async def notes_failed(self, why: str) -> None:
    """Logs a failed notes call and waits longer before the next one.

    Each failed call re-sends the whole conversation, so retrying every turn
    can cost more than the context it would save.
    """
    self.notes_failures += 1
    wait = min(5 * 2 ** (self.notes_failures - 1), 40)
    self.notes_retry_turn = self.turns + wait
    await self.session.log(f"context: {why}; next notes call in {wait} turns")
    if VERIFY and COMPACT_MODE != "summarize":  # E4.2: summarize mode never trims in place
      masked = self.mask_old_results()
      if masked:
        await self.session.log(f"context: masked {masked} older tool results")

  async def saved_state_notes(self) -> str:
    """Notes the harness writes when the model's come back empty twice.

    Keeps the previous notes and adds the checklist, /tmp/summary.md and the
    files changed since the start, so compaction never loses the saved state.
    """
    previous = self.messages[2]["content"] if len(self.messages) > 2 and str(
        self.messages[2].get("content", "")).startswith("Your notes on the work so far") else ""
    previous = previous.split(":\n", 1)[-1].split("\n\nStanding rules (re-sent", 1)[0] if previous else ""
    files = shlex.quote(self.session.workdir)
    command = (
        "echo '## /tmp/checklist.md'; head -c 6000 /tmp/checklist.md 2>/dev/null;"
        " echo; echo '## /tmp/summary.md'; head -c 4000 /tmp/summary.md 2>/dev/null;"
        f" echo; echo '## Files changed since the start (workdir and /tmp)';"
        f" find {files} /tmp -newermt @{self.start_epoch or 0} -type f -not -path '*/.*'"
        " 2>/dev/null | head -80"
    )
    try:
      state = (await self.session.exec(command, timeout_sec=60)).get("output") or ""
    except taskbridge.TaskError as exc:
      state = f"(the saved state could not be read: {str(exc)[:200]})"
    return (
        "[Your notes came back empty, so the harness wrote these from the saved"
        " state. Earlier turns are gone: re-read files before relying on them.]\n"
        + (f"## Previous notes\n{clip(previous, 12_000)}\n" if previous else "")
        + clip(state, 12_000)
    )

  def mask_old_results(self, keep: int = 4) -> int:
    """Trims every tool result but the last `keep` to a short stub.

    The fallback when notes fail, so the context still shrinks.
    """
    n = 0
    for m in [m for m in self.messages if m["role"] == "tool"][:-keep]:
      if len(m["content"]) > 600:
        m["content"] = (
            m["content"][:300] + f"\n[... {len(m['content']) - 300} characters trimmed to"
            " save context; run the tool again if needed ...]"
        )
        n += 1
    if n:
      self.prompt_tokens = self.estimate_prompt_tokens()
    return n

  def cut_unread(self) -> bool:
    """Truncates unread tool results as a last resort when context is full.

    Clips each unread tool output exceeding `2 * UNREAD_KEEP` to an equal share
    of the remaining context window (or halves it when the window size is
    unknown).

    Returns:
      `True` if at least one unread tool result was shortened, else `False`.
    """
    unread = [m for m in self.unread() if len(m["content"]) > 2 * UNREAD_KEEP]
    if not unread:
      return False
    share = None
    if self.context_window:
      rest = (
          self.estimate_prompt_tokens()
          - sum(len(m["content"]) for m in unread) // 4
      )
      share = (self.compact_at() - rest) * 4 // len(unread)
    for m in unread:
      size = len(m["content"])
      # a share within 100 characters of the size would barely shrink it
      keep = size // 2 if share is None or share >= size - 100 else share
      m["content"] = clip(m["content"], max(UNREAD_KEEP, keep))
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True


async def solve(session: taskbridge.Session) -> str:
  """Runs `Agent` on `session` and returns the final answer.

  Args:
    session: Active task session.

  Returns:
    The final summary string returned by the agent.
  """
  print(
      f"task: workdir {session.workdir}, model {MODEL},"
      f" {len(session.mcp_servers)} MCP server(s)",
      file=sys.stderr,
  )
  return await Agent(session).run()

