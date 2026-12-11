"""Offline tests for E3: the workdir guard, change-gated probes, the auditor and the final-message guard."""

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

import auditor
import harness as serve
from test_exit_check import reply
from test_verify import VerifySession, run

PROBE = os.path.join(os.path.dirname(__file__), "..", "task_scripts", "probe.py")
spec = importlib.util.spec_from_file_location("probe", PROBE)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def touch(path, data=b"x"):
  os.makedirs(os.path.dirname(path), exist_ok=True)
  with open(path, "wb") as fh:
    fh.write(data)


class WorkdirGuardTest(unittest.TestCase):

  def test_files_outside_the_workdir_are_defects_but_tmp_and_tool_servers_are_not(self):
    with tempfile.TemporaryDirectory() as fs:
      start = time.time() - 5
      touch(f"{fs}/app/files/output/memo.docx")      # inside the workdir: fine
      touch(f"{fs}/app/output/memo.docx")            # the fire-memo mistake
      touch(f"{fs}/tmp/draft.xlsx")                  # scratch space: not a stray root
      touch(f"{fs}/var/cache/report.pdf")            # a system folder: not a stray root
      touch(f"{fs}/app/tools/mcp.json")
      touch(f"{fs}/app/tools/out/reply.docx")        # a task tool server's own file
      touch(f"{fs}/filesystem/old.pdf")
      os.utime(f"{fs}/filesystem/old.pdf", (start - 100, start - 100))  # an input, untouched
      probe.DEFECTS.clear()
      lines = probe.strays([f"{fs}/app", f"{fs}/filesystem", f"{fs}/missing"], f"{fs}/app/files", start)
    self.assertEqual(len(lines), 1)
    self.assertIn("/app/output/memo.docx", lines[0])
    self.assertEqual(probe.DEFECTS, [("deliverable files outside the workdir", 1)])

  def test_harness_probes_only_the_workdir_and_asks_for_strays(self):
    session = VerifySession()
    run(session, [reply("done"), reply("checking", tool="bash"), reply("done again")])
    command = next(c for c in session.commands if c.startswith("python3 - "))
    self.assertTrue(command.startswith("python3 - 1700000000 /app/files --strays 1700000000 <<'PROBE'"))
    self.assertNotIn("/app/output", serve.RECON_COMMAND)


class ProbeOutputTest(unittest.TestCase):

  def test_changed_skips_identical_rewrites_and_defects_add_up_by_kind(self):
    with tempfile.TemporaryDirectory() as d, mock.patch.object(probe, "HASHES", f"{d}/.hashes.json"):
      work = f"{d}/work"
      sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
               '<row r="1"><c r="A1" t="e"><v>#REF!</v></c></row></sheetData></worksheet>')
      os.makedirs(work)
      with zipfile.ZipFile(f"{work}/book.xlsx", "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheets><sheet name="A" sheetId="1"/><sheet name="B" sheetId="2"/></sheets></workbook>')
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/worksheets/sheet2.xml", sheet)
      first = probe.unchanged_skipped([f"{work}/book.xlsx"])
      os.utime(f"{work}/book.xlsx")  # rewritten, same bytes
      again = probe.unchanged_skipped([f"{work}/book.xlsx"])
      env = {**os.environ, "HOME": d}
      out = subprocess.run([sys.executable, PROBE, "0", work], capture_output=True, text=True, check=True,
                           env=env).stdout
    self.assertEqual((len(first), again), (1, []))
    self.assertIn("file_sanity_flags: 3 (spreadsheet error cells: 2; ", out)  # 1 per sheet, one entry


class AuditorTest(unittest.TestCase):

  def test_parse(self):
    self.assertEqual(auditor.parse("All checks hold.\nAUDIT_PASS"), ("pass", ""))
    self.assertEqual(auditor.parse("BLOCKING_DEFECTS\n1. memo.docx | C-8 | observed 14 EA | expected 10 EA"),
                     ("defects", "1. memo.docx | C-8 | observed 14 EA | expected 10 EA"))
    self.assertEqual(auditor.parse("Draft AUDIT_PASS? no.\nBLOCKING_DEFECTS: 1. x | y | 1 | 2")[0], "defects")
    # E4.2.1: a marker inside a sentence is not a verdict
    self.assertEqual(auditor.parse("AUDIT_PASS? no: BLOCKING_DEFECTS 1. x | y | 1 | 2")[0], "none")
    self.assertEqual(auditor.parse("I looked at the files."), ("none", ""))
    self.assertEqual(auditor.parse("BLOCKING_DEFECTS"), ("none", ""))  # a heading with no defect

  def audited(self, audit_replies, left=3 * 3600, audits=2):
    """Runs the loop: the agent answers twice (exit check), the auditor replies `audit_replies`."""
    session = VerifySession(probe_output="file_sanity_flags: 0")
    session.left = left
    agent = serve.Agent(session)
    # an exit check, tools, an answer (audited), tools after any audit defects, another answer
    main = iter([reply("done"), reply("checking", tool="bash"), reply("done, checked"),
                 reply("fixing", tool="bash"), reply("done, fixed")])
    audit = iter(audit_replies)
    streamed = []

    async def complete(**kw):
      if kw.get("messages") is not None:  # the auditor goes through the real request path
        return await serve.Agent.complete(agent, **kw)
      return next(main)

    async def stream(messages, tool_choice, reserve, head=None):
      streamed.append((messages[0]["content"][:40], [t["function"]["name"] for t in agent.tools], tool_choice))
      return next(audit)

    async def report(r):
      return None

    async def none():
      return ""

    async def tool(name, args):
      return "tool output"

    agent.complete, agent.stream, agent.report, agent.connect_mcp, agent.run_tool = complete, stream, report, none, tool
    with mock.patch.multiple(serve, VERIFY=True, RECON=False, EXIT_CHECKS=3, AUDITS=audits):
      answer = asyncio.run(agent.run())
    return agent, answer, streamed

  def test_a_pass_accepts_the_answer(self):
    agent, answer, streamed = self.audited([reply("x", tool="bash"), reply("expected.md saved"), reply("AUDIT_PASS")])
    self.assertEqual(answer, "done, checked")
    self.assertTrue(streamed[0][0].startswith("You are an independent senior engineer"))
    self.assertEqual(streamed[0][1], ["bash", "read_file"])  # read-only tools only
    self.assertEqual(len(agent.tools), len(serve.TOOLS))     # restored
    self.assertTrue(any(l.startswith("audit n=1 verdict=pass turns=3") for l in agent.session.logs))

  def test_defects_go_back_to_the_agent_then_the_second_audit_can_pass(self):
    agent, answer, _ = self.audited([reply("phase A done"),
                                     reply("BLOCKING_DEFECTS\n1. a.xlsx!B4 | RFP 3.7 | observed 0 | expected 812"),
                                     reply("phase A done"), reply("AUDIT_PASS")])
    sent = [m["content"] for m in agent.messages if m["role"] == "user" and "independent reviewer" in m["content"]]
    self.assertEqual(len(sent), 1)
    self.assertIn("a.xlsx!B4", sent[0])
    self.assertEqual((answer, agent.audits), ("done, fixed", 2))

  def test_no_audit_without_time_or_when_off(self):
    _, answer, streamed = self.audited([], left=14 * 60)  # E5: the floor is 15 minutes (it was 45)
    self.assertEqual((answer, streamed), ("done, checked", []))
    _, answer, streamed = self.audited([], audits=0)
    self.assertEqual((answer, streamed), ("done, checked", []))

  def test_a_silent_auditor_is_asked_for_its_verdict_and_cannot_block(self):
    agent, answer, streamed = self.audited([reply("Looks fine to me.")] + [reply("still no verdict")] * 30)
    self.assertEqual(answer, "done, checked")
    self.assertEqual(streamed[-1][2], "none")  # the last turn forbids tools
    self.assertTrue(any(l.startswith(f"audit n=1 verdict=none turns={serve.AUDIT_TURNS}") for l in agent.session.logs))


class FinalMessageTest(unittest.TestCase):

  def test_narration_beside_tool_calls_never_becomes_the_final_message(self):
    session = VerifySession()
    agent = serve.Agent(session)
    script = iter([reply("Now let me write the deliverable builders.", tool="bash")])

    async def complete(**_):
      try:
        return next(script)
      except StopIteration:
        raise serve.OutOfTime("server down") from None

    async def none():
      return ""

    async def tool(name, args):
      return "ok"

    async def summary(*_, **__):
      raise serve.OutOfTime("still down")

    agent.complete, agent.connect_mcp, agent.run_tool = complete, none, tool
    session.bash_output = "memo.docx: the checked memo\nDeliverables saved under the working directory:\n/app/files/output/memo.docx"
    with mock.patch.multiple(serve, VERIFY=True, RECON=False, EXIT_CHECKS=3):
      answer = asyncio.run(agent.run())
    self.assertNotIn("deliverable builders", answer)
    self.assertIn("/app/files/output/memo.docx", answer)


if __name__ == "__main__":
  unittest.main()
