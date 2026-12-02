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
    self.assertIn("mention a superseded revision (check each cites the current one): 1", out)
    self.assertIn("R-020 IEDS Rev 2", out)
    # (c) zero labour on a material line is a lead; no material on excavation and a subcontract are not
    self.assertIn("rows: 1\n", out)
    self.assertIn("DUCT-CE spacers): quantity 102, zero in labor mh", out)
    # (d) the zip members are listed with their sheets
    self.assertIn("output/submission.zip!study.xlsx: sheet 'Takeoff' 5 rows", out)


class AuditTest(unittest.TestCase):

  def audited(self, audit_replies):
    session = VerifySession(probe_output="file_sanity_flags: 0")
    session.left = 3 * 3600
    agent = serve.Agent(session)
    main = iter([reply("done"), reply("checking", tool="bash"), reply("done, checked"),
                 reply("fixing", tool="bash"), reply("done, fixed")])
    audit, briefs = iter(audit_replies), []

    async def complete(**kw):
      if kw.get("messages") is not None:
        return await serve.Agent.complete(agent, **kw)
      return next(main)

    async def stream(messages, tool_choice, reserve, head=None):
      briefs.append(messages[1]["content"])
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
    return agent, answer, briefs

  def test_digest_in_the_brief_full_text_logged_and_findings_outrank_the_probe(self):
    defect = ("BLOCKING_DEFECTS\n1. model.ifc Bus-EW-01 | task line 41 | observed IfcElectricDistributionBoard"
              " | expected a busway segment | witness: /tmp/audit/classes.py printed 'Bus-EW-01 IFCELECTRIC...'")
    agent, answer, briefs = self.audited([reply(defect)])
    self.assertEqual(serve.AUDIT_TURNS, 12)
    self.assertIn("## Harness digest (leads from a script, not verdicts)", briefs[0])
    digest_cmd = next(c for c in agent.session.commands if "DIGEST" in c)
    self.assertIn("audit_digest", serve.DIGEST_SCRIPT[:200])
    self.assertTrue(digest_cmd.startswith("python3 - /app/files 1700000000"))
    self.assertTrue(any(l.startswith("audit n=1 text:\n") and "witness:" in l for l in agent.session.logs))
    self.assertTrue(any(c.startswith("cat >> /tmp/audit_report.md") and "Bus-EW-01" in c
                        for c in agent.session.commands))
    sent = next(m["content"] for m in agent.messages if m["role"] == "user" and "independent reviewer" in m["content"])
    self.assertIn("A witnessed finding outweighs the harness probe", sent)
    self.assertEqual(answer, "done, fixed")

  def test_the_witness_rule_is_in_the_auditor_prompt(self):
    self.assertIn("Each one needs a witness", auditor.SYSTEM)
    self.assertIn("verbatim quote of the governing clause", auditor.SYSTEM)


class NotesTest(unittest.TestCase):

  notes_agent = test_verify.E21Test.notes_agent  # the helper only, not E21Test's tests

  def test_rules_and_checklist_are_pinned_after_compaction(self):
    agent, _ = self.notes_agent(["Notes long enough to count as notes for the next turns."])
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
    agent, _ = self.notes_agent(["<think>", "<think>\nThe memo is saved at output/memo.docx; checklist 3 of 4 ticked."])
    with mock.patch.multiple(serve, VERIFY=True, NOTES_EXTRA_BODY=off):
      asyncio.run(agent.compact())
    self.assertIn("output/memo.docx", agent.messages[2]["content"])
    self.assertTrue(any("content[:500]='<think>'" in l and "tool_calls=[]" in l for l in agent.session.logs))


if __name__ == "__main__":
  unittest.main()
