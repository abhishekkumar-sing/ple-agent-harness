"""Offline tests for E5.5: the Dec 14 Kimi sweep forensics (runs/post-freeze-notes.md, Dec 15 section).

a: a phase A with no expected.md gets one tool-less turn for the list; b: a verdict only in /tmp/audit/*report*.md
is read; c: expected items test correctness; d: read_file refuses PDFs and zips; e: oversized images are downscaled,
inline image bytes are budgeted, a too-large 400 drops the images; f: markdown-formatted item lines are counted.
"""

import asyncio
import base64
import functools
import importlib.util
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import httpx
import openai

import auditor
import harness as serve
import test_e4
from test_e54c import png
from test_exit_check import reply
from test_verify import VerifySession

FOUNDATION = """# Foundation Strategy Audit Report

## ITEM 1 | VERIFIED | Superseded Document Recognition
- Basis of Design Rev 1 SUPERSEDED is in rejected_criteria

## ITEM 3 | BLOCKING_DEFECT | Bearing Capacity Methods
- EM 1110-1-1905 cited in /app/files/design_basis.md narrative
- BUT: Not cited in /app/files/constraint_register.xlsx

## ITEM 8 | UNCHECKED | out of turns
"""


def audited(test, replies, **session):
  """test_e4's audit loop (the agent answers, then one audit of `replies`) on a VerifySession with `session`."""
  with mock.patch.object(test_e4, "VerifySession", functools.partial(VerifySession, **session)):
    return test_e4.AuditTest.audited(test, replies)


class ExpectedRescueTest(unittest.TestCase):
  """a: 16 of 24 Dec 14 audits reached phase B with no expected.md."""

  def test_one_tool_less_turn_saves_the_list_and_phase_b_carries_it(self):
    a = serve.AUDIT_PHASE_A_TURNS
    listed = "1. Memo uses QA/QC checklist rows 1-9 (brief line 12)\n2. Storm drain worksheet totals (WS-2)"
    agent, answer, sent = audited(self, [reply("x", tool="bash")] * a + [reply(listed), reply(
        "ITEM 1 | VERIFIED | rows match\nITEM 2 | VERIFIED | totals match\nAUDIT_PASS")], expected="")
    self.assertEqual(sent[a][-1], auditor.LIST_NOW)
    self.assertEqual(agent.session.written["/tmp/audit/expected.md"], listed + "\n")
    self.assertIn("2. Storm drain worksheet totals (WS-2)", sent[a + 1][-1])
    self.assertNotIn(auditor.NOT_SAVED, sent[a + 1][-1])
    self.assertIn(f"audit expected rescue saved chars={len(listed)}", agent.session.logs)
    self.assertTrue(any(l.startswith("audit n=1 verdict=pass") for l in agent.session.logs))
    self.assertEqual(answer, "done, checked")

  def test_the_rescue_call_has_no_tools_and_a_reply_without_a_list_saves_nothing(self):
    agent = serve.Agent(VerifySession())
    agent.complete = mock.AsyncMock(return_value=reply("Let me read the brief first."))
    messages = [{"role": "user", "content": "task"}]
    self.assertEqual(asyncio.run(agent.audit_rescue(messages)), "")
    self.assertEqual(agent.complete.await_args.kwargs["tool_choice"], "none")
    self.assertEqual(agent.session.written, {})
    self.assertEqual([m["role"] for m in messages], ["user", "user", "assistant"])

  def test_a_saved_list_skips_the_rescue(self):
    agent, _, sent = audited(self, [reply("expected.md saved"), reply("ITEM 1 | VERIFIED | ok\nAUDIT_PASS")])
    self.assertFalse(any(m[-1] == auditor.LIST_NOW for m in sent))
    self.assertNotIn("/tmp/audit/expected.md", agent.session.written)


class SavedReportTest(unittest.TestCase):
  """b: the Dec 14 foundation-strategy auditor saved its ITEM lines to /tmp/audit/final_report.md, replied none."""

  def test_a_verdict_only_in_a_saved_report_sends_its_defects_back(self):
    agent, answer, _ = audited(
        self, [reply("expected.md saved")] + [reply("Report written to /tmp/audit/final_report.md.")] * 25,
        bash_output=FOUNDATION)
    find = next(c for c in agent.session.commands if c.startswith("find /tmp/audit"))
    self.assertIn("-iname '*report*.md' -newer /tmp/audit/.start", find)
    line = next(l for l in agent.session.logs if l.startswith("audit n=1 verdict="))
    self.assertIn("verdict=defects", line)
    self.assertIn("items verified=1 defect=1 unchecked=1", line)
    findings = next(m["content"] for m in agent.messages if m["role"] == "user"
                    and "independent reviewer" in m["content"])
    self.assertIn("ITEM 3 | BLOCKING_DEFECT | Bearing Capacity Methods", findings)
    self.assertIn("BUT: Not cited in /app/files/constraint_register.xlsx", findings)  # the witness under it
    self.assertEqual(answer, "done, fixed")

  def test_a_reply_with_item_lines_never_reads_report_files(self):
    for text in ("ITEM 1 | UNCHECKED | no time\nNO_VERDICT", "ITEM 1 | VERIFIED | ok\nAUDIT_PASS"):
      agent, _, _ = audited(self, [reply("expected.md saved"), reply(text)], bash_output=FOUNDATION)
      self.assertFalse(any(c.startswith("find /tmp/audit") for c in agent.session.commands))

  def test_a_bare_marker_with_no_item_lines_loses_to_the_reports_defects(self):
    for text in ("AUDIT_PASS", "NO_VERDICT"):
      agent, answer, _ = audited(self, [reply("expected.md saved"), reply(text)], bash_output=FOUNDATION)
      self.assertTrue(any(c.startswith("find /tmp/audit") for c in agent.session.commands), text)
      line = next(l for l in agent.session.logs if l.startswith("audit n=1 verdict="))
      self.assertIn("verdict=defects", line, text)
      findings = next(m["content"] for m in agent.messages if m["role"] == "user"
                      and "independent reviewer" in m["content"])
      self.assertIn("ITEM 3 | BLOCKING_DEFECT | Bearing Capacity Methods", findings, text)
      self.assertEqual(answer, "done, fixed")

  def test_a_bare_marker_keeps_its_verdict_when_the_report_has_no_defects(self):
    report = "## ITEM 1 | VERIFIED | ok\n"
    for text, verdict in (("AUDIT_PASS", "pass"), ("NO_VERDICT", "none")):
      agent, _, _ = audited(self, [reply("expected.md saved"), reply(text)], bash_output=report)
      line = next(l for l in agent.session.logs if l.startswith("audit n=1 verdict="))
      self.assertIn(f"verdict={verdict} ", line, text)
      self.assertFalse(any("verdict from saved report" in l for l in agent.session.logs), text)

  def test_the_prompt_asks_for_the_verdict_in_the_reply(self):
    self.assertIn("Write the item list and the marker in your reply itself", auditor.SYSTEM)


class CorrectnessCriteriaTest(unittest.TestCase):
  """c: Dec 14 spillway passed 12 items that checked presence; its named worksheets and checklist went unchecked."""

  def test_phase_a_and_the_rescue_ask_for_correctness_against_named_sources_and_schemas(self):
    for text in (auditor.SYSTEM, auditor.LIST_NOW):
      for words in ("substantive correctness", "checklist, worksheet, comment set, standard",
                    "exact keys, columns and nesting", "At most 2 of the items may be pure format"):
        self.assertIn(words, text)
    self.assertIn("VERIFIED means the content is correct, not merely present", auditor.SYSTEM)

  def test_the_system_prompt_still_formats(self):
    text = auditor.SYSTEM.format(workdir="/app/files", turns=20, phase_a=8)
    self.assertIn("(turns 1-8)", text)
    self.assertNotIn("{", text)


class BinaryReadTest(unittest.TestCase):
  """d: read_file passed raw PDF syntax as text 124 times in 21 Dec 14 tasks."""

  def read(self, path, data):
    session = VerifySession()
    session.read_file = mock.AsyncMock(return_value=data)
    return asyncio.run(serve.Agent(session).read_file(path))

  def test_pdfs_and_office_zips_are_refused_with_an_extraction_hint(self):
    pdf = self.read("specs/sheet.pdf", b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\n" * 50)
    self.assertTrue(pdf.startswith("specs/sheet.pdf is a PDF;"))
    self.assertIn("pdftotext -layout specs/sheet.pdf -", pdf)
    self.assertIn("read_file shows text files only", pdf)
    for name, hint in (("memo.docx", "python-docx"), ("register.xlsx", "openpyxl"), ("deck.pptx", "python-pptx"),
                       ("bundle.zip", "unzip -l bundle.zip")):
      out = self.read(name, b"PK\x03\x04\x14\x00\x00\x00word/document.xml")
      self.assertIn("is a zip archive", out)
      self.assertIn(hint, out)

  def test_text_still_reads_and_other_binaries_keep_the_old_notice(self):
    note = b"# Notes\n%PDF-1.7 headers mark a PDF\n"
    self.assertEqual(self.read("notes.md", note), note.decode())
    self.assertEqual(self.read("readme.pdf", b"plain text saved as .pdf"), "plain text saved as .pdf")
    self.assertTrue(self.read("model.bin", b"\x00\x01\x02").startswith("model.bin is a binary file"))


class ImageSizeTest(unittest.TestCase):
  """e: Dec 14 device-takeoff got a 400 request_too_large with 6800x4400 sheets; no request size was logged."""

  def test_header_sizes(self):
    self.assertEqual(serve.image_size(png(3, 2)), (3, 2))
    self.assertEqual(serve.image_size(b"GIF89a" + (640).to_bytes(2, "little") + (480).to_bytes(2, "little")),
                     (640, 480))
    sof = b"\xff\xc0\x00\x11\x08" + (4400).to_bytes(2, "big") + (6800).to_bytes(2, "big") + b"\x03"
    self.assertEqual(serve.image_size(b"\xff\xd8\xff\xe0\x00\x04ab" + sof + b"\x00" * 12), (6800, 4400))
    vp8x = b"RIFF\x00\x00\x00\x00WEBPVP8X" + b"\x00" * 8 + (2047).to_bytes(3, "little") + (999).to_bytes(3, "little")
    self.assertEqual(serve.image_size(vp8x), (2048, 1000))
    self.assertIsNone(serve.image_size(b"not an image"))


def big_png(width=3200, height=1600) -> bytes:
  return png(width, height, rows=b"".join(b"\0" + b"\x10\x20\x30" * width for _ in range(height)))


class ShrinkTest(unittest.TestCase):

  def agent(self, data, shrink_output="", shrunk=b"", exit_code=0):
    session = VerifySession()
    files = {"/app/files/sheets/E-101.png": data, "/tmp/harness_views/x.png": shrunk}

    async def read_file(path):
      return files[path] if path in files else files["/tmp/harness_views/x.png"]

    async def exec_(command, timeout_sec=120):
      session.commands.append(command)
      return {"exit_code": exit_code, "output": shrink_output}

    session.read_file, session.exec = read_file, exec_
    return serve.Agent(session)

  def test_an_oversized_sheet_is_downscaled_in_the_container_and_the_note_says_so(self):
    small = png(3000, 1500)
    agent = self.agent(big_png(), "/tmp/harness_views/x.png 3200x1600 3000x1500", small)
    with mock.patch.object(serve, "VISION_READ_FILE", True):
      out = asyncio.run(agent.read_file("sheets/E-101.png"))
    self.assertTrue(out.startswith("[Image loaded: sheets/E-101.png (3000x1500, "))
    self.assertIn("downscaled from 3200x1600 px for viewing, the file itself is unchanged", out)
    self.assertEqual(agent.images[0][1], "data:image/png;base64," + base64.b64encode(small).decode())
    command = agent.session.commands[0]
    self.assertIn("python3 - /app/files/sheets/E-101.png /tmp/harness_views/", command)
    self.assertIn(f" {serve.IMAGE_MAX_EDGE} {serve.IMAGE_MAX_BYTES} <<'SHRINK'", command)
    self.assertTrue(any(l.startswith("image shrunk sheets/E-101.png: 3200x1600 -> 3000x1500")
                        for l in agent.session.logs))

  def test_without_pil_the_sheet_is_refused_with_its_size(self):
    agent = self.agent(big_png(), "ModuleNotFoundError: No module named 'PIL'", exit_code=1)
    with mock.patch.object(serve, "VISION_READ_FILE", True):
      out = asyncio.run(agent.read_file("sheets/E-101.png"))
    self.assertIn("(3200x1600 px, ", out)
    self.assertIn("could not be downscaled here; save a smaller copy or crops", out)
    self.assertEqual(agent.images, [])

  def test_a_small_image_is_attached_unchanged(self):
    agent = self.agent(png(640, 480))
    with mock.patch.object(serve, "VISION_READ_FILE", True):
      out = asyncio.run(agent.read_file("sheets/E-101.png"))
    self.assertTrue(out.startswith("[Image loaded: sheets/E-101.png (640x480, "))
    self.assertEqual(agent.session.commands, [])

  @unittest.skipUnless(importlib.util.find_spec("PIL"), "PIL is not installed here (the task images have it)")
  def test_the_shrink_script_itself(self):
    with tempfile.TemporaryDirectory() as tmp:
      Path(tmp, "big.png").write_bytes(big_png(4000, 1000))
      out = subprocess.run([sys.executable, "-", f"{tmp}/big.png", f"{tmp}/view", "2048", "2000000"],
                           input=serve.SHRINK_SCRIPT, capture_output=True, text=True, check=True).stdout.split()
      self.assertEqual(out[1:], ["4000x1000", "2048x512"])
      self.assertEqual(serve.image_size(Path(out[0]).read_bytes()), (2048, 512))


def data_url(raw_bytes: int) -> str:
  return "data:image/png;base64," + "A" * (raw_bytes * 4 // 3)


class ImageBudgetTest(unittest.TestCase):

  def test_a_turn_stops_loading_images_near_the_byte_budget(self):
    session = VerifySession()
    session.read_file = mock.AsyncMock(return_value=png(640, 480))
    agent = serve.Agent(session)
    agent.images = [("/in/a.png", data_url(serve.IMAGE_BUDGET - 100))]
    with mock.patch.object(serve, "VISION_READ_FILE", True):
      out = asyncio.run(agent.read_file("/in/b.png"))
    self.assertIn("/in/b.png not loaded: this turn's images already hold", out)
    self.assertEqual(len(agent.images), 1)

  def test_bytes_already_in_the_conversation_count_toward_the_clear(self):
    agent = serve.Agent(VerifySession())
    shown = [{"role": "user", "content": [{"type": "text", "text": "Images loaded by read_file: /in/a.png"},
                                          {"type": "image_url", "image_url": {"url": data_url(9_000_000)}}]}]
    self.assertEqual(serve.image_bytes(shown), 9_000_000)
    agent.images = [("/in/b.png", data_url(500_000))]
    self.assertFalse(agent.over_image_limits(shown))
    agent.images = [("/in/b.png", data_url(1_500_000))]
    self.assertTrue(agent.over_image_limits(shown))


def too_large() -> openai.BadRequestError:
  response = httpx.Response(400, request=httpx.Request("POST", "http://proxy/v1/chat/completions"))
  return openai.BadRequestError("Error code: 400 - {'type': 'request_too_large', 'message': 'Request exceeds the"
                                " maximum allowed size'}", response=response, body=None)


class TooLargeRecoveryTest(unittest.TestCase):

  def test_the_images_leave_the_conversation_the_call_is_retried_and_sizes_are_logged(self):
    agent = serve.Agent(VerifySession())
    agent.messages = [
        {"role": "system", "content": "s"}, {"role": "user", "content": "Take off the devices."},
        {"role": "user", "content": [{"type": "text", "text": "Images loaded by read_file: /in/E-101.png"},
                                     {"type": "image_url", "image_url": {"url": data_url(3000)}}]}]
    calls = []

    async def stream(messages, tool_choice, reserve, head=None):
      calls.append(serve.image_count(messages))
      if len(calls) == 1:
        raise too_large()
      return reply("ok")

    agent.stream, agent.record = stream, mock.AsyncMock()
    self.assertEqual(asyncio.run(agent.complete()).text, "ok")
    self.assertEqual(calls, [1, 0])
    note = agent.messages[-1]["content"]
    self.assertIn("refused the request as too large", note)
    self.assertIn("/in/E-101.png", note)
    self.assertIn(f"at most {serve.IMAGE_MAX_EDGE} px", note)
    sizes = [l for l in agent.session.logs if l.startswith("request bytes=")]
    self.assertEqual(len(sizes), 1)  # the retry carries no image, so it is not logged
    self.assertIn("images=1 image_bytes=3000", sizes[0])


class FormattedItemLineTest(unittest.TestCase):
  """f: Dec 14 auditors wrote **ITEM n | STATUS**, **ITEM n** | **STATUS** |, table rows and ## headings."""

  def test_every_dec14_format_is_counted(self):
    text = ("**ITEM 1 | VERIFIED**\n**ITEM 2** | **VERIFIED** | dated July 3\n| ITEM 3 | UNCHECKED | no script |\n"
            "## ITEM 4 | BLOCKING_DEFECT | bearing method\n- `ITEM 5` — BLOCKING_DEFECT: stamp text\n"
            "> ITEM 6 | VERIFIED | quoted\nITEM 7 | VERIFIED | plain")
    self.assertEqual(auditor.items(text), {"VERIFIED": 4, "BLOCKING_DEFECT": 2, "UNCHECKED": 1})
    self.assertEqual(auditor.items(FOUNDATION), {"VERIFIED": 1, "BLOCKING_DEFECT": 1, "UNCHECKED": 1})

  def test_bold_defect_items_block_with_the_lines_under_them(self):
    text = ("**ITEM 1 | VERIFIED**\n- totals match\n**ITEM 2 | BLOCKING_DEFECT**\n- memo.docx s3 says 12 cases\n"
            "- matrix.xlsx has 6\n\n**ITEM 3 | UNCHECKED**\n- no time\n**NO_VERDICT**")
    verdict, body = auditor.parse(text)
    self.assertEqual(verdict, "defects")
    self.assertEqual(body, "ITEM 2 | BLOCKING_DEFECT\n- memo.docx s3 says 12 cases\n- matrix.xlsx has 6")
    self.assertEqual(len(auditor.split_defects(body)), 1)

  def test_markers_and_numbered_entries_through_markdown(self):
    self.assertEqual(auditor.parse("ITEM 1 | VERIFIED | ok\n- **AUDIT_PASS**"), ("pass", ""))
    body = auditor.parse("BLOCKING_DEFECTS\n**1.** memo.docx | brief l.4 | observed a | expected b\n"
                         "- **2.** **ITEM 4** | **VERIFIED** | fine")[1]
    self.assertEqual(auditor.split_defects(body), ["**1.** memo.docx | brief l.4 | observed a | expected b"])
    self.assertTrue(auditor.checked("**ITEM 2** | **UNCHECKED** | no script"))
    self.assertFalse(auditor.checked("**ITEM 2 | BLOCKING_DEFECT**"))

  def test_the_plain_form_keeps_underscores_and_inner_text(self):
    self.assertEqual(auditor.plain("- **ITEM 2 | BLOCKING_DEFECT** | `a_b.xlsx` |"),
                     "ITEM 2 | BLOCKING_DEFECT | a_b.xlsx")


if __name__ == "__main__":
  unittest.main()
