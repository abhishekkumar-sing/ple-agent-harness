"""Offline tests for E5.4d: over the image limit, older image data is batch-cleared, with no compaction."""

import asyncio
import json
import unittest
from unittest import mock

import harness as serve
from test_e42 import PNG
from test_exit_check import reply
from test_verify import VerifySession

NOTE = "[image data removed to save context; read the file again to see it]"


def run_turns(turns: list[list[str]]):
  """Runs the main loop where each turn reads the given image paths, then answers; returns (agent, compactions)."""
  session = VerifySession(probe_output="file_sanity_flags: 0")
  session.read_file = mock.AsyncMock(return_value=PNG)
  agent = serve.Agent(session)
  script = []
  for paths in turns:
    r = serve.Reply()
    r.finish = "tool_calls"
    r.calls = {f"c{len(script)}_{n}": {"id": f"c{len(script)}_{n}", "name": "read_file",
                                       "arguments": json.dumps({"path": p}), "extra": {}, "function_extra": {}}
               for n, p in enumerate(paths)}
    script.append(r)
  replies = iter(script + [reply("done")] * 5)

  async def complete(**_):
    return next(replies)

  async def none(*_):
    return ""

  compact = mock.AsyncMock(return_value=True)
  agent.complete, agent.report, agent.connect_mcp, agent.compact = complete, none, none, compact
  with mock.patch.multiple(serve, VISION_READ_FILE=True, RECON=False, EXIT_CHECKS=0):
    asyncio.run(agent.run())
  return agent, compact.await_count


class BatchClearTest(unittest.TestCase):
  """Dec 13 Hydrogen MEP run: a compaction at each image-limit crossing ran 60 times and lost the model's findings."""

  TURNS = [[f"/in/p{t}{n}.png" for n in range(3)] for t in range(3)]  # 3 + 3, then 3 more crosses 8

  def test_no_compaction_across_multi_turn_image_reads(self):
    _, compactions = run_turns(self.TURNS)
    self.assertEqual(compactions, 0)

  def test_only_the_current_turns_images_stay_and_every_user_message_has_text(self):
    agent, _ = run_turns(self.TURNS)
    self.assertEqual(serve.image_count(agent.messages), 3)
    shown = [m for m in agent.messages if isinstance(m.get("content"), list)]
    self.assertEqual(len(shown), 3)  # one attached-image message per turn, none removed
    self.assertEqual(serve.image_count(shown[-1:]), 3)  # the newest turn's images
    for m in shown:
      self.assertEqual(m["role"], "user")
      self.assertTrue(any(p.get("type") == "text" and p["text"] for p in m["content"]))
    for m in shown[:-1]:
      self.assertEqual(m["content"][-1], {"type": "text", "text": NOTE})
      self.assertTrue(m["content"][0]["text"].startswith("Images loaded by read_file: /in/p"))

  def test_text_and_tool_messages_stay_verbatim_and_the_clear_is_logged(self):
    agent, _ = run_turns(self.TURNS)
    tools = [m["content"] for m in agent.messages if m["role"] == "tool"]
    self.assertEqual(len(tools), 9)
    for path, content in zip([p for turn in self.TURNS for p in turn], tools):
      self.assertTrue(content.startswith(f"[Image loaded: {path} (640x480, "))
    self.assertEqual(sum(m["role"] == "assistant" for m in agent.messages), 4)  # 3 image turns and the answer
    self.assertEqual(agent.session.logs.count(
        "context: older image data batch-cleared to stay under the image limit"), 1)


class NoteHintTest(unittest.TestCase):

  def test_the_hint_asks_for_notes_on_each_image(self):
    self.assertIn("Write down what you read from each image (in your checklist or notes) before moving on; older"
                  " image data is cleared in batches to stay under the image limit.", serve.VISION_HINT)


if __name__ == "__main__":
  unittest.main()
