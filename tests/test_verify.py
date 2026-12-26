"""Offline tests for E2 (VERIFY): probe in the exit check, wrap-up, notes telemetry."""

import asyncio
import json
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

  def __init__(self, probe_output="sheet 'Cost': 3 formulas, 3 with no cached value\nfile_sanity_flags: 0\nhard_flags: 0",
               checklist="", bash_output="", expected="1. saved item"):
    super().__init__()
    self.commands, self.probe_output = [], probe_output
    self.checklist, self.bash_output, self.written = checklist, bash_output, {}
    self.expected = expected  # E5.5: the auditor's saved /tmp/audit/expected.md when bash_output is empty
    self.limits = {}

  async def exec(self, command, timeout_sec=120):
    self.commands.append(command)
    if command.startswith("date"):
      return {"exit_code": 0, "output": "1700000000\n"}
    if command.startswith("python3 - "):
      return {"exit_code": 0, "output": "probe_time=1700000100\n" + self.probe_output}
    if command.startswith("cmp -s"):
      return {"exit_code": 0, "output": self.checklist}
    if "head -c 8000 /tmp/audit/expected.md" in command:
      return {"exit_code": 0, "output": self.bash_output or self.expected}
    if command.startswith("test -e"):
      return {"exit_code": 0, "output": ""}
    return {"exit_code": 0, "output": self.bash_output}

  async def write_file(self, path, content, append=False):
    self.written[path] = content
    return len(content)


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


class E21Test(unittest.TestCase):

  def test_defects_make_a_final_answer_get_another_check(self):
    # defects never go away here, so checks repeat up to EXIT_CHECKS, then one soft check (E5.3: a second needs
    # a falling count), then the answer stands
    session = VerifySession(probe_output="file_sanity_flags: 2 (formulas with no cached value: 2)")
    agent = run(session, [reply("done"), reply(tool="bash"), reply("done again"), reply(tool="bash"),
                          reply("still done"), reply(tool="bash"), reply("once more"), reply(tool="bash"),
                          reply("Final summary.")])
    checks = [m["content"] for m in agent.messages if m["role"] == "user" and serve.EXIT_CHECK in m["content"]]
    self.assertEqual(len(checks), 4)
    self.assertTrue(checks[3].startswith(serve.DEFECT_CHECK))
    self.assertTrue(checks[1].startswith(serve.DEFECT_CHECK))
    self.assertTrue(checks[2].startswith(serve.DEFECT_CHECK))
    self.assertIn("formulas with no cached value: 2", checks[1])

  def test_defects_do_not_hold_an_answer_in_the_last_15_minutes(self):
    session = VerifySession(probe_output="file_sanity_flags: 5")
    # 14 minutes left after the first reply: the usual check still fires, the defect re-check does not
    agent = run(session, [reply("done"), reply(tool="bash"), reply("Final summary.")], left_after=840.0)
    checks = [m for m in agent.messages if m["role"] == "user" and serve.EXIT_CHECK in m["content"]]
    self.assertEqual(len(checks), 1)

  def test_no_defects_accepts_the_answer(self):
    session = VerifySession(probe_output="file_sanity_flags: 0")
    agent = run(session, [reply("done"), reply(tool="bash"), reply("Final summary.")])
    checks = [m for m in agent.messages if m["role"] == "user" and serve.EXIT_CHECK in m["content"]]
    self.assertEqual(len(checks), 1)

  def test_probe_runs_every_15_turns_on_changed_files(self):
    session = VerifySession(probe_output="/app/output/model.ifc (10 bytes)\nfile_sanity_flags: 0")
    agent = run(session, [reply(tool="bash")] * 16 + [reply("Final summary."), reply(tool="bash"),
                                                       reply("Final summary.")])
    tool_results = [m["content"] for m in agent.messages if m["role"] == "tool"]
    self.assertIn("measured the saved files", tool_results[14])
    self.assertNotIn("measured the saved files", tool_results[13])
    periodic = [c for c in session.commands if c.startswith("python3 - 1700000000 ")]
    self.assertTrue(periodic)  # the first periodic probe looks back to the task start

  def test_unchanged_periodic_probe_adds_nothing(self):
    session = VerifySession(probe_output="no deliverable-format files changed since the last probe\nfile_sanity_flags: 0")
    agent = run(session, [reply(tool="bash")] * 16 + [reply("Final summary."), reply(tool="bash"),
                                                       reply("Final summary.")])
    self.assertNotIn("measured the saved files", [m["content"] for m in agent.messages if m["role"] == "tool"][14])

  def test_checklist_is_seeded_and_reminded_once(self):
    session = VerifySession(probe_output="file_sanity_flags: 0", checklist="untouched")
    agent = run(session, [reply(tool="bash")] * 20 + [reply("Final summary."), reply(tool="bash"),
                                                       reply("Final summary.")])
    self.assertTrue(any("cat > /tmp/checklist.md" in c for c in session.commands))
    tool_results = [m["content"] for m in agent.messages if m["role"] == "tool"]
    self.assertEqual(sum(serve.CHECKLIST_REMINDER in t for t in tool_results), 1)
    self.assertIn(serve.CHECKLIST_REMINDER, tool_results[17])

  def notes_agent(self, texts, extra_body=None):
    """An agent with 24 turns whose notes calls return `texts`; records each call's settings."""
    agent = serve.Agent(VerifySession(bash_output="## /tmp/checklist.md\n- [x] memo saved"))
    agent.extra_body = extra_body or {"thinking_token_budget": 8000}
    agent.messages = [{"role": "system", "content": "s"}] + [
        # 12 tool results: none is older than the 12 kept, so the notes call happens
        {"role": "tool" if n % 2 else "assistant", "tool_call_id": str(n), "content": "z" * 2000}
        for n in range(1, 25)]
    sent, replies = [], iter(texts)

    async def stream(messages, tool_choice, reserve, head=None):
      sent.append((dict(agent.extra_body), dict(agent.effort)))
      r = serve.Reply()
      r.text, r.finish = next(replies), "stop"
      return r

    async def report(r):
      return None

    agent.stream, agent.report = stream, report
    return agent, sent

  def test_empty_notes_are_asked_once_more_then_written_from_the_saved_state(self):
    agent, sent = self.notes_agent(["", "\n\n"])
    with mock.patch.object(serve, "VERIFY", True):
      self.assertTrue(asyncio.run(agent.compact()))
    self.assertEqual([b.get("thinking_token_budget") for b, _ in sent], [serve.NOTES_THINKING_BUDGET] * 2)
    self.assertEqual(agent.extra_body["thinking_token_budget"], 8000)  # restored
    notes = agent.messages[2]["content"]
    self.assertIn("the harness wrote these from the saved state", notes)
    self.assertIn("- [x] memo saved", notes)
    self.assertTrue(any("find /app/files /tmp -newermt" in c for c in agent.session.commands))
    self.assertIn("context: replaced", agent.session.logs[-1])

  def test_a_retry_that_answers_is_used(self):
    agent, sent = self.notes_agent(["", "Notes: the memo is saved at output/memo.docx; checklist 3 of 4 ticked; the register remains to do."])
    with mock.patch.object(serve, "VERIFY", True):
      asyncio.run(agent.compact())
    self.assertEqual(len(sent), 2)
    self.assertIn("output/memo.docx", agent.messages[2]["content"])
    self.assertNotIn("saved state", agent.messages[2]["content"])

  def test_notes_extra_body_replaces_the_thinking_settings_for_notes_only(self):
    off = {"chat_template_kwargs": {"enable_thinking": False}}
    agent, sent = self.notes_agent(["Notes long enough to count as notes for the next turns: the memo is saved and the register is next."])
    with mock.patch.multiple(serve, VERIFY=True, NOTES_EXTRA_BODY=off):
      asyncio.run(agent.compact())
    self.assertEqual(sent, [(off, {})])  # no thinking budget, no reasoning_effort
    self.assertEqual(agent.extra_body, {"thinking_token_budget": 8000})
    self.assertEqual(agent.effort, {"reasoning_effort": serve.EFFORT})

  def test_first_deliverable_save_is_probed_at_once(self):
    session = VerifySession(probe_output="/app/output/book.xlsx (10 bytes)\nfile_sanity_flags: 0")
    save = serve.Reply()
    save.calls = {"c1": {"id": "c1", "name": "write_file", "extra": {}, "function_extra": {},
                         "arguments": '{"path": "/app/output/book.xlsx", "content": "x"}'}}
    save.finish = "tool_calls"
    agent = run(session, [reply(tool="bash"), save, reply(tool="bash"), reply("Final summary."),
                          reply(tool="bash"), reply("Final summary.")])
    tool_results = [m["content"] for m in agent.messages if m["role"] == "tool"]
    self.assertNotIn("measured the saved files", tool_results[0])
    self.assertIn("measured the saved files", tool_results[1])
    self.assertNotIn("measured the saved files", tool_results[2])  # later saves wait for the cadence

  def test_probe_is_skipped_without_time_to_finish(self):
    session = VerifySession()
    session.left = 150.0  # under the finish margin plus the 20 s the probe needs
    agent = serve.Agent(session)
    agent.finish_margin = 180
    self.assertEqual(asyncio.run(agent.probe(1700000000)), "")
    self.assertFalse(any(c.startswith("python3 - ") for c in session.commands))

  def test_mcp_tasks_get_the_mcp_hint(self):
    session = VerifySession()
    session.exec_output = "## Files"
    agent = serve.Agent(session)
    agent.mcp = {"mail__read": (None, {})}
    agent.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    async def exec(command, timeout_sec=120):
      return {"exit_code": 0, "output": "## Files\n./a.pdf"}
    session.exec = exec
    with mock.patch.object(serve, "VERIFY", True):
      asyncio.run(agent.recon())
    self.assertIn(serve.MCP_HINT, agent.messages[1]["content"])


class OffloadTest(unittest.TestCase):
  """E3.0 (OFFLOAD_OBS): long bash output in files, stubs for unchanged reads."""

  def test_long_bash_output_is_kept_in_a_file(self):
    session = VerifySession(bash_output="x" * 10_000)
    agent = serve.Agent(session)
    with mock.patch.object(serve, "OFFLOAD_OBS", True):
      out = asyncio.run(agent.bash("ls"))
    path = next(iter(session.written))
    self.assertEqual(len(session.written[path]), 10_000)
    self.assertIn(path, out)
    self.assertLess(len(out), 3_300)

  def test_short_or_unflagged_output_is_unchanged(self):
    agent = serve.Agent(VerifySession(bash_output="x" * 10_000))
    self.assertIn("x" * 10_000, asyncio.run(agent.bash("ls")))  # flag off

  def test_repeated_read_stub_needs_identical_content(self):
    import hashlib
    agent = serve.Agent(VerifySession())
    text = "".join(f"line {n}\n" for n in range(200))
    shown = {"role": "tool", "tool_call_id": "1",
             "content": text + "\n[42 minutes left]\n\nThe harness measured the saved files: ..."}
    agent.messages = [shown]
    agent.reads["/a.txt"] = (hashlib.sha256(text.encode()).hexdigest(), shown)
    digest = lambda t: hashlib.sha256(t.encode()).hexdigest()
    self.assertTrue(agent.read_still_shown("/a.txt", digest(text), text))  # unchanged, footers after
    edited = "".join(f"line {n}\n" for n in range(150))  # last lines deleted
    self.assertFalse(agent.read_still_shown("/a.txt", digest(edited), edited))
    shown["content"] = text[:300] + "[... trimmed ...]"  # the earlier copy was trimmed
    self.assertFalse(agent.read_still_shown("/a.txt", digest(text), text))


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
        ["docker", "run", "--rm", "--network", "none", "--security-opt", "label=disable", "-v", f"{os.path.dirname(PROBE)}:/s:ro",
         "-v", f"{here}/fixtures:/d:ro", "plebench-warm/data-hall-mep-routing:latest",
         "python3", "/s/probe.py", "0", "/d"], capture_output=True, text=True, check=True).stdout
    # a 27 m x 21 m slab: written in mm it measures 27 x 21, written in metres 0.027 x 0.021
    self.assertIn("overall extent in metres (ifcopenshell.geom, SI): 0.027 x 0.021", out)
    self.assertIn("overall extent in metres (ifcopenshell.geom, SI): 27.000 x 21.000", out)
    # a pipe pierces a beam; a cable tray beside them touches nothing
    # E4.1: overlaps are measured in the declared units and count as flags again
    self.assertIn("clashes over 2 mm in the declared units (flow segments and fittings against all solids, only"
                  " against what this file models): 1", out)
    self.assertIn("IFC clashes over 2 mm: 1", out)
    self.assertIn("IfcPipeSegment 'CHW-1' x IfcBeam 'B-1'", out)
    self.assertIn("unit reading: every length, placements included, in the file's declared project unit", out)
    self.assertIn("product classes: IfcBeam=1, IfcCableCarrierSegment=1, IfcPipeSegment=1", out)
    self.assertIn("file_sanity_flags: 2 (IFC clashes over 2 mm: 1; missing checklist: 1)", out)


if __name__ == "__main__":
  unittest.main()
