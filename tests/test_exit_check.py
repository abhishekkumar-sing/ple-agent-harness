"""Offline tests for the exit check in serve.Agent.run.

Run with: .venv/bin/python -m unittest discover -s tests
"""

import asyncio
import unittest
from unittest import mock

import harness as serve


class FakeSession:
  """The parts of taskbridge.Session that Agent.run uses."""

  def __init__(self, left: float | None = 3600.0):
    self.workdir = "/app/files"
    self.instruction = "Design the thing."
    self.final_message = ""
    self.left = left
    self.logs: list[str] = []

  async def log(self, text: str) -> None:
    self.logs.append(text)

  def time_left(self) -> float | None:
    return self.left


def reply(text: str = "", tool: str | None = None, cut: bool = False) -> serve.Reply:
  r = serve.Reply()
  r.text = text
  r.finish = "length" if cut else "tool_calls" if tool else "stop"
  if tool:
    r.calls = {"c1": {"id": "c1", "name": tool, "arguments": "{}",
                      "extra": {}, "function_extra": {}}}
  return r


def run(script: list[serve.Reply], checks: int, left_after_start: float | None = None):
  """Runs the agent loop on scripted replies.

  Returns:
    The final answer, the user messages the loop sent, how many replies the
    model was asked for, and the session's log lines.
  """
  session = FakeSession()
  agent = serve.Agent(session)
  replies = iter(script)
  asked = 0

  async def complete(**_):
    nonlocal asked
    asked += 1
    if left_after_start is not None:
      session.left = left_after_start
    return next(replies)

  async def no_mcp():
    return ""

  async def tool(name, args):
    return "ok"

  agent.complete = complete
  agent.connect_mcp = no_mcp
  agent.run_tool = tool
  with mock.patch.object(serve, "EXIT_CHECKS", checks):
    answer = asyncio.run(agent.run())
  sent = [m["content"] for m in agent.messages[2:]
          if m["role"] == "user" and m["content"] == serve.EXIT_CHECK]
  return answer, sent, asked, session.logs


class ExitCheckTest(unittest.TestCase):

  def test_disabled_ends_on_first_answer(self):
    answer, sent, asked, _ = run([reply("No response requested.")], checks=0)
    self.assertEqual(answer, "No response requested.")
    self.assertEqual(sent, [])
    self.assertEqual(asked, 1)

  def test_premature_answer_resumes_work(self):
    script = [
        reply("No response requested."),
        reply(tool="bash"),
        reply("Delivered submission/model.ifc; 17 of 17 checks pass."),
    ]
    answer, sent, asked, _ = run(script, checks=3)
    self.assertEqual(answer, "Delivered submission/model.ifc; 17 of 17 checks pass.")
    self.assertEqual(sent, [serve.EXIT_CHECK])
    self.assertEqual(asked, 3)

  def test_answer_without_verifying_is_checked_again_up_to_the_cap(self):
    script = [reply("done")] * 4
    answer, sent, asked, _ = run(script, checks=3)
    self.assertEqual(sent, [serve.EXIT_CHECK] * 3)
    self.assertEqual(asked, 4)
    self.assertEqual(answer, "done")

  def test_tools_after_the_cap_do_not_reopen_checks(self):
    script = [reply("a"), reply(tool="bash"), reply("b")]
    answer, sent, asked, _ = run(script, checks=1)
    self.assertEqual(sent, [serve.EXIT_CHECK])
    self.assertEqual(answer, "b")

  def test_no_check_near_the_deadline(self):
    # 300 s left: past the 6-minute check window, before the 3-minute wrap-up
    answer, sent, asked, _ = run([reply("summary")], checks=3, left_after_start=300.0)
    self.assertEqual(answer, "summary")
    self.assertEqual(sent, [])
    self.assertEqual(asked, 1)

  def test_cut_off_answer_does_not_leak_into_the_next_answer(self):
    script = [reply("Part one ", cut=True), reply("part two."), reply("Verified.")]
    answer, sent, asked, _ = run(script, checks=1)
    self.assertEqual(sent, [serve.EXIT_CHECK])
    self.assertEqual(answer, "Verified.")

  def test_restated_summary_can_still_arrive_in_two_parts(self):
    script = [
        reply("Draft "), reply(tool="bash"),
        reply("Summary A ", cut=True), reply("summary B."),
    ]
    answer, sent, asked, logs = run(script, checks=3)
    self.assertEqual(sent, [serve.EXIT_CHECK])
    self.assertEqual(answer, "Summary A summary B.")
    self.assertEqual(
        [line.split(" turn=")[0] for line in logs],
        ["exit_check sent=1", "exit_check outcome=resumed_tools",
         "exit_check outcome=accepted_final"],
    )


if __name__ == "__main__":
  unittest.main()
