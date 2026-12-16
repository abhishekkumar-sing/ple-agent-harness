"""Offline tests for E4: the audit digest, witnessed and logged audits, pinned rules, and notes observability."""

import asyncio
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

import auditor
import harness as serve
import subprocess
import test_e3
from test_exit_check import reply
import test_verify
from test_verify import VerifySession

DIGEST = os.path.join(os.path.dirname(__file__), "..", "task_scripts", "audit_digest.py")
spec = importlib.util.spec_from_file_location("audit_digest", DIGEST)
digest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(digest)

SHEET = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
         '<row r="1"><c r="A1" t="inlineStr"><is><t>code</t></is></c><c r="B1" t="inlineStr"><is><t>quantity</t></is></c>'
         '<c r="C1" t="inlineStr"><is><t>labor_mh</t></is></c><c r="D1" t="inlineStr"><is><t>material_usd</t></is></c>'
         '<c r="E1" t="inlineStr"><is><t>subcontract_usd</t></is></c></row>'
         '<row r="2"><c r="A2" t="inlineStr"><is><t>DUCT-CE spacers</t></is></c><c r="B2"><v>102</v></c>'
         '<c r="C2"><v>0</v></c><c r="D2"><v>3250</v></c><c r="E2"><v>0</v></c></row>'
         '<row r="3"><c r="A3" t="inlineStr"><is><t>EX-MACH excavation</t></is></c><c r="B3"><v>622</v></c>'
         '<c r="C3"><v>9.5</v></c><c r="D3"><v>0</v></c><c r="E3"><v>0</v></c></row>'
         '<row r="4"><c r="A4" t="inlineStr"><is><t>SUB-HDD bore</t></is></c><c r="B4"><v>1</v></c>'
         '<c r="C4"><v>0</v></c><c r="D4"><v>0</v></c><c r="E4"><v>91000</v></c></row>'
         '<row r="5"><c r="A5" t="inlineStr"><is><t>R-020 IEDS Rev 2 clause 2.3</t></is></c></row>'
         '</sheetData></worksheet>')
IFC = ("ISO-10303-21;\nDATA;\n#10=IFCCABLECARRIERSEGMENT('g1',$,'Tray-01',$,$,$,$,$,.CABLETRAYSEGMENT.);\n"
       "#11=IFCELECTRICDISTRIBUTIONBOARD('g2',$,'Bus-EW-01',$,$,$,$,$,.USERDEFINED.);\nENDSEC;\nEND-ISO-10303-21;\n")


def workbook() -> bytes:
  buf = io.BytesIO()
  with zipfile.ZipFile(buf, "w") as z:
    z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               '<sheets><sheet name="Takeoff" sheetId="1"/></sheets></workbook>')
    z.writestr("xl/worksheets/sheet1.xml", SHEET)
  return buf.getvalue()


def touch(path, data, mtime=None):
  os.makedirs(os.path.dirname(path), exist_ok=True)
  with open(path, "wb") as fh:
    fh.write(data)
  if mtime:
    os.utime(path, (mtime, mtime))


class DigestTest(unittest.TestCase):

  def test_finds_the_e3_misses_inside_a_submission_zip(self):
    with tempfile.TemporaryDirectory() as d:
      start, old = time.time() - 5, time.time() - 3600
      work = f"{d}/work"
      touch(f"{work}/criteria/IEDS_Design_Standard_Rev3.pdf", b"%PDF", old)
      touch(f"{work}/criteria/archive/IEDS_Design_Standard_Rev2_SUPERSEDED.pdf", b"%PDF", old)
      touch(f"{work}/data/Settings_Schedule_RevC.xlsx", b"x", old)
      touch(f"{work}/data/Settings_Schedule_RevD.xlsx", b"x", old)
      buf = io.BytesIO()
      with zipfile.ZipFile(buf, "w") as z:
        z.writestr("study.xlsx", workbook())
        z.writestr("model.ifc", IFC)
      touch(f"{work}/output/submission.zip", buf.getvalue())
      out = io.StringIO()
      with mock.patch.object(digest, "ROOTS", ()), mock.patch.object(
          sys, "argv", ["x", work, str(start), "IfcCableSegment", "IfcCableCarrierSegment"]), contextlib.redirect_stdout(out):
        digest.main()
    out = out.getvalue()
    # (a) the busway modelled as a distribution board shows by class and name
    self.assertIn("named but absent from the saved IFC files: IfcCableSegment", out)
    self.assertIn("IFCELECTRICDISTRIBUTIONBOARD: 1, e.g. Bus-EW-01", out)
    # (b) superseded by folder and by a higher revision; the register row citing Rev 2 is found
    self.assertIn("IEDS_Design_Standard_Rev2_SUPERSEDED.pdf (revision 2)", out)
    self.assertIn("Settings_Schedule_RevC.xlsx (revision C)", out)
    self.assertNotIn("Rev3.pdf (revision", out)
    self.assertIn("not to delete it, unless the requirement was revoked): 1", out)
    self.assertIn("R-020 IEDS Rev 2", out)
    # (c) zero labour on a material line is a lead; no material on excavation and a subcontract are not
    self.assertIn("rows: 1\n", out)
    self.assertIn("DUCT-CE spacers): quantity 102, zero in labor mh", out)
    # (e) a note row filling one column is not an incomplete design row
    self.assertIn("## (e) populated rows with a blank key column that the other rows fill\nrows: 0\n", out)
    # (d) the zip members are listed with their sheets
    self.assertIn("output/submission.zip!study.xlsx: sheet 'Takeoff' 5 rows", out)


class AuditTest(unittest.TestCase):

  def audited(self, audit_replies):
    session = VerifySession(probe_output="file_sanity_flags: 0")
    session.left = 3 * 3600
    agent = serve.Agent(session)
    main = iter([reply("done"), reply("checking", tool="bash"), reply("done, checked"),
                 reply("fixing", tool="bash"), reply("done, fixed")])
    audit, sent = iter(audit_replies), []

    async def complete(**kw):
      if kw.get("messages") is not None:
        return await serve.Agent.complete(agent, **kw)
      return next(main)

    async def stream(messages, tool_choice, reserve, head=None):
      sent.append([m.get("content") or "" for m in messages])
      return next(audit)

    async def none(*_):
      return None

    async def no_mcp():
      return ""

    async def tool(name, args):
      return "tool output"

    agent.complete, agent.stream, agent.report, agent.connect_mcp, agent.run_tool = complete, stream, none, no_mcp, tool
    with mock.patch.multiple(serve, VERIFY=True, RECON=False, EXIT_CHECKS=3, AUDITS=1):
      answer = asyncio.run(agent.run())
    return agent, answer, sent

  def test_two_phases_sources_first_then_the_designers_files_full_text_logged(self):
    defect = ("BLOCKING_DEFECTS\n1. model.ifc Bus-EW-01 | task line 41 | observed IfcElectricDistributionBoard"
              " | expected a busway segment | witness: /tmp/audit/classes.py printed 'Bus-EW-01 IFCELECTRIC...'")
    agent, answer, sent = self.audited([reply("x", tool="bash"), reply("expected.md saved"), reply(defect)])
    self.assertEqual((serve.AUDIT_TURNS, serve.AUDIT_PHASE_A_TURNS), (20, 8))
    # phase A sees the task and the digest, never the designer's checklist or file list
    self.assertIn("## Harness digest (leads from a script, not verdicts)", sent[0][1])
    self.assertNotIn("/tmp/checklist.md", sent[0][1])
    # phase B starts when the auditor stops calling tools: expected.md, then the designer's state
    phase_b = sent[2][-1]
    self.assertTrue(phase_b.startswith("Phase A is over. Your /tmp/audit/expected.md as saved:"))
    self.assertIn("The designer's checklist and saved deliverables:", phase_b)
    self.assertTrue(any(c.startswith("mkdir -p /tmp/audit; touch /tmp/audit/.start;")
                        and "echo '### /tmp/checklist.md'" in c for c in agent.session.commands))
    self.assertTrue(any(c.startswith("head -c 8000 /tmp/audit/expected.md") for c in agent.session.commands))
    digest_cmd = next(c for c in agent.session.commands if "DIGEST" in c)
    self.assertTrue(digest_cmd.startswith("python3 - /app/files 1700000000"))
    self.assertTrue(any(l.startswith("audit n=1 text:\n") and "witness:" in l for l in agent.session.logs))
    self.assertTrue(any(c.startswith("cat >> /tmp/audit_report.md") and "Bus-EW-01" in c
                        for c in agent.session.commands))
    findings = next(m["content"] for m in agent.messages if m["role"] == "user" and "independent reviewer" in m["content"])
    self.assertIn("update it to the current revision; do not delete it", findings)
    self.assertNotIn("task text governs", findings)
    self.assertEqual(answer, "done, fixed")

  def test_phase_b_begins_after_phase_a_turns_even_while_the_auditor_keeps_calling_tools(self):
    a = serve.AUDIT_PHASE_A_TURNS
    _, _, sent = self.audited([reply("x", tool="bash")] * a + [reply("AUDIT_PASS")])
    self.assertEqual([m[-1].startswith("Phase A is over") for m in sent], [False] * a + [True])

  def test_the_prompt_asks_for_every_item_and_has_no_pass_by_default(self):
    self.assertIn("write /tmp/audit/expected.md", auditor.SYSTEM)
    self.assertIn("declared project unit", auditor.SYSTEM)
    self.assertIn("(only when every item is VERIFIED)", auditor.SYSTEM)
    self.assertNotIn("If no witness holds, answer AUDIT_PASS", auditor.SYSTEM)

  def test_an_item_marked_blocking_blocks_even_under_a_pass(self):
    text = "ITEM 1 | VERIFIED | totals match\nITEM 2 | BLOCKING_DEFECT | memo s6 advances without study\nAUDIT_PASS"
    self.assertEqual(auditor.parse(text), ("defects", "ITEM 2 | BLOCKING_DEFECT | memo s6 advances without study"))
    self.assertEqual(auditor.parse("No BLOCKING_DEFECT found.\nAUDIT_PASS"), ("pass", ""))


class StepFramingTest(unittest.TestCase):

  GOOD = (b"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('x'),'2;1');\nFILE_NAME('m.ifc','',(''),(''),'','','');\n"
          b"FILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n#1=IFCPROJECT('g',$,'p',$,$,$,$,$,$);\nENDSEC;\nEND-ISO-10303-21;\n")

  def test_a_missing_header_line_a_bom_and_a_truncated_file_are_caught_as_text(self):
    self.assertEqual(test_e3.probe.step_framing(self.GOOD), [])
    self.assertEqual(test_e3.probe.step_framing(self.GOOD.replace(b"HEADER;\n", b"")), ["no HEADER;"])
    self.assertEqual(test_e3.probe.step_framing(b"\xef\xbb\xbf" + self.GOOD), ["starts with a UTF-8 byte order mark"])
    self.assertEqual(test_e3.probe.step_framing(self.GOOD[:self.GOOD.index(b"#1")]),
                     ["no ENDSEC; after the data (it must follow the previous section)", "no END-ISO-10303-21;"])

  def test_the_probe_counts_the_e4_civil_failure_without_ifcopenshell(self):
    with tempfile.TemporaryDirectory() as d:
      touch(f"{d}/model.ifc", self.GOOD.replace(b"HEADER;\n", b""))
      env = {**os.environ, "HOME": d}
      out = subprocess.run([sys.executable, test_e3.PROBE, "0", d], capture_output=True, text=True, check=True,
                           env=env).stdout
    self.assertIn("STEP framing BROKEN, IFC readers reject the file: no HEADER;", out)
    self.assertIn("IFC files with broken STEP framing: 1", out)


class BlankKeyTest(unittest.TestCase):

  def test_a_design_row_missing_a_column_every_other_row_fills_is_a_lead(self):
    cells = lambda r, vals: "".join(f'<c r="{c}{r}" t="inlineStr"><is><t>{v}</t></is></c>' for c, v in zip("ABC", vals) if v)
    rows = [("item_id", "type", "cable_size")] + [(f"C0{i}", "CEDB", "500") for i in range(1, 6)] + [("C06", "OH", "")]
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
             + "".join(f'<row r="{n}">{cells(n, v)}</row>' for n, v in enumerate(rows, 1)) + "</sheetData></worksheet>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
      z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                 '<sheets><sheet name="Items" sheetId="1"/></sheets></workbook>')
      z.writestr("xl/worksheets/sheet1.xml", sheet)
    self.assertEqual(digest.blank_keys("study.xlsx", buf.getvalue()),
                     ["study.xlsx!Items C06: cable_size is blank (5 of 6 rows fill it)"])


class NotesTest(unittest.TestCase):

  notes_agent = test_verify.E21Test.notes_agent  # the helper only, not E21Test's tests

  def test_rules_and_checklist_are_pinned_after_compaction(self):
    agent, _ = self.notes_agent(["Notes long enough to count as notes for the next turns: the memo is saved and the register is next."])
    with mock.patch.object(serve, "VERIFY", True):
      asyncio.run(agent.compact())
    notes = agent.messages[2]["content"]
    self.assertIn("Standing rules (re-sent by the harness after every compaction)", notes)
    self.assertIn("inside the working directory /app/files", notes)
    self.assertIn("## /tmp/checklist.md (current)\n## /tmp/checklist.md\n- [x] memo saved", notes)

  def test_saved_state_notes_carry_the_rules_once(self):
    agent, _ = self.notes_agent(["", ""])
    agent.messages[2:2] = [{"role": "user", "content": "Your notes on the work so far (earlier turns were removed"
                            " to save context):\nold notes\n\n" + serve.PINNED_RULES.format(workdir="/app/files")}]
    with mock.patch.object(serve, "VERIFY", True):
      asyncio.run(agent.compact())
    notes = agent.messages[2]["content"]
    self.assertIn("old notes", notes)
    self.assertEqual(notes.count("Standing rules"), 1)
    self.assertNotIn("(current)", notes)  # the saved state already carries the checklist

  def test_a_stray_think_counts_as_notes_when_thinking_is_off_and_empty_replies_log_raw(self):
    self.assertEqual(serve.visible("<think>plan\nNotes: memo saved"), "")
    self.assertEqual(serve.visible("<think>plan\nNotes: memo saved", open_think=False), "<think>plan\nNotes: memo saved")
    self.assertEqual(serve.visible("<think>a</think>Notes", open_think=False), "Notes")
    off = {"chat_template_kwargs": {"enable_thinking": False}}
    agent, _ = self.notes_agent(["<think>", "<think>\nThe memo is saved at output/memo.docx; checklist 3 of 4 ticked; the register remains to do."])
    with mock.patch.multiple(serve, VERIFY=True, NOTES_EXTRA_BODY=off):
      asyncio.run(agent.compact())
    self.assertIn("output/memo.docx", agent.messages[2]["content"])
    self.assertTrue(any("content[:500]='<think>'" in l and "tool_calls=[]" in l for l in agent.session.logs))


if __name__ == "__main__":
  unittest.main()
