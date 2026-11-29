"""Offline tests for the E1 workspace inventory."""

import asyncio
import unittest
from unittest import mock

import harness as serve
import taskbridge
from test_exit_check import FakeSession, reply


class ReconSession(FakeSession):

  def __init__(self, output=None, error=None):
    super().__init__()
    self.commands, self.output, self.error = [], output, error

  async def exec(self, command, timeout_sec=120):
    self.commands.append(command)
    if self.error:
      raise taskbridge.TaskError(self.error)
    return {"exit_code": 0, "output": self.output, "truncated": False, "timed_out": False}


def run(session: ReconSession, recon: bool) -> serve.Agent:
  agent = serve.Agent(session)

  async def complete(**_):
    return reply("Delivered.")

  async def no_mcp():
    return ""

  agent.complete, agent.connect_mcp = complete, no_mcp
  with mock.patch.object(serve, "RECON", recon), mock.patch.object(serve, "EXIT_CHECKS", 0):
    asyncio.run(agent.run())
  return agent


class ReconTest(unittest.TestCase):

  def test_inventory_follows_the_task(self):
    session = ReconSession(output="## Files\n4005\t./docs/example.ifc")
    agent = run(session, recon=True)
    self.assertEqual(session.commands, [serve.RECON_COMMAND])
    self.assertIn(serve.RECON_RULES, agent.messages[0]["content"])
    self.assertTrue(agent.messages[1]["content"].startswith(session.instruction))
    self.assertIn("./docs/example.ifc", agent.messages[1]["content"])
    self.assertIn("recon ok chars=", session.logs[0])

  def test_off_by_default(self):
    session = ReconSession(output="unused")
    agent = run(session, recon=False)
    self.assertEqual(session.commands, [])
    self.assertNotIn(serve.RECON_RULES, agent.messages[0]["content"])
    self.assertEqual(agent.messages[1]["content"], session.instruction)

  def test_failed_inventory_does_not_stop_the_task(self):
    session = ReconSession(error="exec refused")
    agent = run(session, recon=True)
    self.assertEqual(agent.messages[1]["content"], session.instruction)
    self.assertIn("recon failed: exec refused", session.logs)

  def test_empty_inventory_is_skipped_and_logged(self):
    session = ReconSession(output="  \n")
    agent = run(session, recon=True)
    self.assertEqual(agent.messages[1]["content"], session.instruction)
    self.assertTrue(session.logs[0].startswith("recon failed: exit=0"))

  def test_inventory_survives_compaction(self):
    session = ReconSession(output="./docs/example.ifc")
    agent = run(session, recon=True)
    agent.messages += [{"role": "user" if n % 2 else "assistant", "content": f"m{n}"}
                       for n in range(30)]

    async def stream(messages, tool_choice, reserve, head=None):
      r = serve.Reply()
      r.text, r.finish = "notes", "stop"
      return r

    async def report(reply):
      return None

    agent.stream, agent.report = stream, report
    self.assertTrue(asyncio.run(agent.compact()))
    self.assertIn("./docs/example.ifc", agent.messages[1]["content"])

  def test_long_file_list_is_what_gets_clipped(self):
    # the summary sections print before the file list
    order = [serve.RECON_COMMAND.index(h) for h in (
        "## Python modules", "## Command-line", "## Example", "## Revision", "## Files")]
    self.assertEqual(order, sorted(order))
    head = ("## Python modules\navailable: openpyxl\n## Command-line tools\n\n"
            "## Example, template, schema and contract files\n./docs/example.ifc\n"
            "## Revision markers in file names\n./S-101_rev3.pdf\n")
    files = "## Files (bytes, path)\n" + "".join(
        f"1000\t./project/drawings/{'x' * 120}/{n:03d}.pdf\n" for n in range(150))
    kept = serve.clip(head + files, 12_000)
    for text in ("./docs/example.ifc", "./S-101_rev3.pdf", "available: openpyxl"):
      self.assertIn(text, kept)


  def test_inventory_scans_project_roots_but_not_tool_servers(self):
    import os, subprocess, sys, tempfile
    script = os.path.join(os.path.dirname(__file__), "..", "task_scripts", "inventory.py")
    with tempfile.TemporaryDirectory() as d:
      for path in ("app/tools/mcp.json", "app/tools/mcp_servers/srv.py", "app/output/.keep",
                   "filesystem/project/drawings/S-101_rev3.pdf", "filesystem/project/spec_template.xlsx"):
        os.makedirs(os.path.dirname(os.path.join(d, path)), exist_ok=True)
        open(os.path.join(d, path), "w").close()
      out = subprocess.run([sys.executable, script, "9000", f"{d}/app", f"{d}/filesystem",
                            f"{d}/app/output", f"{d}/missing"], capture_output=True, text=True,
                           check=True).stdout
    self.assertIn("S-101_rev3.pdf", out.split("## Revision")[1])
    self.assertIn("spec_template.xlsx", out.split("## Example")[1])
    self.assertNotIn("srv.py", out)
    self.assertNotIn("mcp.json", out)
    self.assertEqual(out.count("app/output/.keep"), 1)  # nested root listed once


if __name__ == "__main__":
  unittest.main()
