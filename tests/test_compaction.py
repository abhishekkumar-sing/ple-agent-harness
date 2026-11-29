"""Offline tests for the backoff after failed compaction notes."""

import asyncio
import unittest

import harness as serve
from test_exit_check import FakeSession


def agent_with_notes(texts: list[str]) -> tuple[serve.Agent, list[int]]:
  """Returns an agent whose notes calls return `texts` in order, and a call log."""
  agent = serve.Agent(FakeSession())
  agent.messages = [{"role": "system", "content": "s"}] + [
      {"role": "user" if n % 2 else "assistant", "content": f"m{n}"}
      for n in range(1, 30)
  ]
  calls: list[int] = []
  replies = iter(texts)

  async def stream(messages, tool_choice, reserve, head=None):
    calls.append(agent.turns)
    r = serve.Reply()
    r.text, r.finish = next(replies), "stop"
    return r

  async def report(reply):
    return None

  agent.stream, agent.report = stream, report
  return agent, calls


class NotesBackoffTest(unittest.TestCase):

  def compact_at(self, agent, turn, force=False):
    agent.turns = turn
    return asyncio.run(agent.compact(force=force))

  def test_empty_notes_wait_longer_each_time(self):
    agent, calls = agent_with_notes(["", "", "notes"])
    for turn in range(1, 20):
      self.compact_at(agent, turn)
    # fails at 1 (wait 5), fails at 6 (wait 10), succeeds at 16
    self.assertEqual(calls, [1, 6, 16])
    self.assertEqual(agent.notes_failures, 0)
    self.assertIn("Your notes on the work so far", agent.messages[2]["content"])
    self.assertIn("next notes call in 5 turns", agent.session.logs[0])

  def test_context_full_retries_despite_the_wait(self):
    agent, calls = agent_with_notes(["", "notes"])
    self.compact_at(agent, 1)
    self.compact_at(agent, 2, force=True)
    self.assertEqual(calls, [1, 2])



class OutageTest(unittest.TestCase):

  def test_a_15_minute_outage_is_waited_out(self):
    import openai
    from unittest import mock
    agent, _ = agent_with_notes([])
    calls, slept = [], []

    async def stream(messages, tool_choice, reserve, head=None):
      calls.append(1)
      if sum(slept) < 15 * 60:  # down for 15 minutes
        raise openai.APIConnectionError(request=mock.Mock())
      r = serve.Reply()
      r.text, r.finish = "ok", "stop"
      return r

    async def sleep(seconds):
      slept.append(seconds)

    async def record(reply):
      return None

    agent.stream, agent.record = stream, record
    with mock.patch.object(serve.asyncio, "sleep", sleep):
      reply = asyncio.run(agent.complete())
    self.assertEqual(reply.text, "ok")
    self.assertGreaterEqual(sum(slept), 15 * 60)


if __name__ == "__main__":
  unittest.main()
