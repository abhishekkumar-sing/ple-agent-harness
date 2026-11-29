"""Offline tests for E2 (VERIFY): probe in the exit check, wrap-up, notes telemetry."""

import asyncio
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import harness as serve
from test_exit_check import FakeSession, reply

PROBE = os.path.join(os.path.dirname(__file__), "..", "task_scripts", "probe.py")


class VerifySession(FakeSession):

  def __init__(self, probe_output="sheet 'Cost': 3 formulas, 3 with no cached value"):
    super().__init__()
    self.commands, self.probe_output = [], probe_output

  async def exec(self, command, timeout_sec=120):
    self.commands.append(command)
    if command.startswith("date"):
      return {"exit_code": 0, "output": "1700000000\n"}
    return {"exit_code": 0, "output": self.probe_output}


def run(session, script, left_after=None):
  agent = serve.Agent(session)
  replies = iter(script)

  async def complete(**_):
    if left_after is not None:
      session.left = left_after
    return next(replies)

  async def no_mcp():
    return ""

  async def tool(name, args):
    return "ok"

  agent.complete, agent.connect_mcp, agent.run_tool = complete, no_mcp, tool
  with mock.patch.multiple(serve, VERIFY=True, RECON=False, EXIT_CHECKS=3):
    asyncio.run(agent.run())
  return agent


class VerifyTest(unittest.TestCase):

  def test_exit_check_carries_the_probe_report(self):
    session = VerifySession()
    agent = run(session, [reply("done"), reply(tool="bash"), reply("Final summary.")])
    check = next(m["content"] for m in agent.messages if m["role"] == "user"
                 and m["content"].startswith(serve.EXIT_CHECK))
    self.assertIn("3 with no cached value", check)
    self.assertIn("read-only", check)
    probe_cmd = next(c for c in session.commands if c.startswith("python3 -"))
    self.assertIn("1700000000", probe_cmd)  # files changed since the task started
    self.assertIn(serve.VERIFY_RULES, agent.messages[0]["content"])

  def test_wrap_up_is_sent_once_near_the_deadline(self):
    session = VerifySession()
    # 10 minutes left: inside the wrap-up window, outside the exit check's skip window
    agent = run(session, [reply(tool="bash"), reply(tool="bash"), reply("Final summary."),
                          reply(tool="bash"), reply("Final summary.")], left_after=600.0)
    tool_results = [m["content"] for m in agent.messages if m["role"] == "tool"]
    self.assertEqual(sum(serve.WRAP_UP in t for t in tool_results), 1)
    self.assertIn("wrap_up sent", session.logs)

  def test_pending_exit_check_survives_a_forced_compaction(self):
    agent = serve.Agent(VerifySession())
    agent.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}] + [
        {"role": "user" if n % 2 else "assistant", "content": f"m{n}"} for n in range(30)
    ] + [{"role": "user", "content": serve.EXIT_CHECK}]

    async def stream(messages, tool_choice, reserve, head=None):
      r = serve.Reply()
      r.text, r.finish = "notes", "stop"
      return r

    async def report(r):
      return None

    agent.stream, agent.report = stream, report
    asyncio.run(agent.compact(force=True))
    self.assertEqual(agent.messages[-1]["content"], serve.EXIT_CHECK)

  def test_empty_notes_log_their_finish_and_size(self):
    agent = serve.Agent(VerifySession())
    agent.messages = [{"role": "system", "content": "s"}] + [
        {"role": "user" if n % 2 else "assistant", "content": f"m{n}"} for n in range(1, 30)]

    async def stream(messages, tool_choice, reserve, head=None):
      r = serve.Reply()
      r.text, r.reasoning, r.finish = "", "x" * 120, "stop"
      return r

    async def report(r):
      return None

    agent.stream, agent.report = stream, report
    asyncio.run(agent.compact())
    self.assertIn("finish=stop", agent.session.logs[-1])
    self.assertIn("120 reasoning chars", agent.session.logs[-1])


class ProbeScriptTest(unittest.TestCase):
  """Runs task_scripts/probe.py on files written here, with only the standard library."""

  def test_reports_uncached_formulas_and_zip_members(self):
    with tempfile.TemporaryDirectory() as d:
      book = os.path.join(d, "book.xlsx")
      with zipfile.ZipFile(book, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheets><sheet name="Cost" sheetId="1"/></sheets></workbook>')
        z.writestr("xl/worksheets/sheet1.xml",
                   '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                   '<row r="1"><c r="A1"><f>SUM(B1:B2)</f></c><c r="C1"><f>XLOOKUP(1,B1:B2,B1:B2)</f><v>4</v></c>'
                   '<c r="D1" t="e"><v>#REF!</v></c></row></sheetData></worksheet>')
      with zipfile.ZipFile(os.path.join(d, "submission.zip"), "w") as z:
        z.write(book, "inner.xlsx")
        z.writestr("empty.csv", "")
      out = subprocess.run([sys.executable, PROBE, "0", d], capture_output=True, text=True, check=True).stdout
    self.assertIn("sheet 'Cost': 1 rows, 2 formulas, 1 with no cached value, 1 error cells", out)
    self.assertIn("modern functions without a prefix: XLOOKUP", out)
    self.assertIn("inner.xlsx", out)
    self.assertIn("EMPTY FILE", out)

  def test_ifc_units_without_ifcopenshell(self):
    with tempfile.TemporaryDirectory() as d:
      with open(os.path.join(d, "m.ifc"), "w") as fh:
        fh.write("ISO-10303-21;\nDATA;\n#2=IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.);\n#9=IFCSLAB('x',$,$);\nENDSEC;\n")
      out = subprocess.run([sys.executable, PROBE, "0", d], capture_output=True, text=True, check=True).stdout
    self.assertIn("length unit: MILLIMETRE", out)
    self.assertIn("IFCSLAB=1", out)


  @unittest.skipUnless(
      subprocess.run(["docker", "image", "inspect", "plebench-warm/data-hall-mep-routing:latest"],
                     capture_output=True).returncode == 0,
      "needs Docker and the cached MEP task image, which has ifcopenshell")
  def test_ifc_extents_expose_a_unit_error(self):
    here = os.path.dirname(os.path.abspath(__file__))
    out = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "-v", f"{os.path.dirname(PROBE)}:/s:ro",
         "-v", f"{here}/fixtures:/d:ro", "plebench-warm/data-hall-mep-routing:latest",
         "python3", "/s/probe.py", "0", "/d"], capture_output=True, text=True, check=True).stdout
    # a 27 m x 21 m slab: written in mm it measures 27 x 21, written in metres 0.027 x 0.021
    self.assertIn("overall extent in metres (ifcopenshell.geom, SI): 0.027 x 0.021", out)
    self.assertIn("overall extent in metres (ifcopenshell.geom, SI): 27.000 x 21.000", out)


if __name__ == "__main__":
  unittest.main()
