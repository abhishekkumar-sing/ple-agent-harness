"""Offline tests for E5.4: no offload in audits, output-limit empty turns, cached-input spend prices."""

import asyncio
import os
import subprocess
import sys
import types
import unittest
from unittest import mock

import harness as serve
from test_exit_check import reply, run
from test_verify import VerifySession


def bash_call(command: str) -> serve.Reply:
  r = serve.Reply()
  r.finish = "tool_calls"
  r.calls = {"c1": {"id": "c1", "name": "bash", "arguments": f'{{"command": "{command}"}}',
                    "extra": {}, "function_extra": {}}}
  return r


class AuditOffloadTest(unittest.TestCase):
  """Dec 12 GLM-5.3 cooling-water audit: every long output went to one /tmp/obs file and was cut to 3,000 chars."""

  def test_audit_outputs_stay_inline_and_offload_resumes_after(self):
    session = VerifySession(bash_output="".join(f"line {n:05d}\n" for n in range(1000)))  # 11,000 chars
    agent = serve.Agent(session)
    agent.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "Design the thing."}]
    script = iter([bash_call("cat a"), bash_call("cat b"), reply("ITEM 1 | VERIFIED | ok\nAUDIT_PASS")] * 10)
    seen = []

    async def stream(messages, tool_choice, reserve, head=None):
      seen.append([m["content"] for m in messages if m["role"] == "tool"])
      return next(script)

    async def report(r):
      return None

    agent.stream, agent.report = stream, report
    with mock.patch.multiple(serve, OFFLOAD_OBS=True, VERIFY=True):
      asyncio.run(agent.audit())
      self.assertFalse(agent.auditing)
      self.assertEqual([p for p in session.written if p.startswith("/tmp/obs_")], [])
      tools = seen[-1]
      self.assertGreaterEqual(len(tools), 2)
      for out in tools:
        self.assertIn("line 00000", out)
        self.assertIn("line 00300", out)  # past the 1,500-char head an offload would keep
        self.assertNotIn("characters omitted", out)
      out = asyncio.run(agent.bash("cat c"))  # the main loop offloads again
    self.assertIn("characters omitted", out)
    self.assertEqual(len([p for p in session.written if p.startswith("/tmp/obs_")]), 1)


class LengthEmptyTest(unittest.TestCase):
  """Dec 12 GLM-5.3 site model: 3 replies that spent the output limit on reasoning ended the run with no file."""

  def test_output_limit_empty_turns_get_a_tool_nudge_and_the_run_goes_on(self):
    script = [reply(cut=True)] * 3 + [reply(tool="bash"), reply(cut=True), reply("Done: model.ifc saved.")]
    answer, _, asked, logs = run(script, checks=0)
    self.assertEqual((answer, asked), ("Done: model.ifc saved.", 6))
    self.assertEqual([l for l in logs if l.startswith("length_empty")],
                     ["length_empty n=1 turn=1", "length_empty n=2 turn=2", "length_empty n=3 turn=3",
                      "length_empty n=1 turn=5"])  # a tool call resets the count

  def test_a_stuck_model_wraps_up_after_the_cap(self):
    script = [reply(cut=True)] * (serve.LENGTH_EMPTY_MAX + 1) + [reply("Summary of the saved files.")]
    answer, _, asked, logs = run(script, checks=0)
    self.assertEqual(answer, "Summary of the saved files.")  # finish() asked for it without tools
    self.assertEqual(asked, serve.LENGTH_EMPTY_MAX + 2)
    self.assertIn(f"length_empty n={serve.LENGTH_EMPTY_MAX + 1} turn={serve.LENGTH_EMPTY_MAX + 1}", logs)

  def test_plain_empty_turns_still_end_the_run_after_three(self):
    answer, _, asked, _ = run([reply(), reply(), reply(), reply("never asked")], checks=0)
    self.assertEqual((answer, asked), ("", 3))


class SpendPricesTest(unittest.TestCase):

  def spent(self, prices, prompt, cached, out):
    session = VerifySession()
    session.usage = mock.AsyncMock()
    agent = serve.Agent(session)
    usage = types.SimpleNamespace(prompt_tokens=prompt, completion_tokens=out,
                                  prompt_tokens_details=types.SimpleNamespace(cached_tokens=cached))
    with mock.patch.multiple(serve, SPEND_CAP_USD=0, SPEND_PRICES=prices):
      asyncio.run(agent.report(types.SimpleNamespace(usage=usage)))
    return agent.spent

  def test_cached_input_has_its_own_rate(self):
    # Vertex gemini-4-neon: $3.00 in, $0.15 cached in, $15.00 out per 1M tokens
    self.assertAlmostEqual(self.spent([3.0, 0.15, 15.0], 1_000_000, 900_000, 10_000), 0.3 + 0.135 + 0.15)
    self.assertAlmostEqual(self.spent([0.6, 0.6, 3.0], 1_000_000, 900_000, 10_000), 0.6 + 0.03)

  def test_two_values_price_cached_input_at_the_input_rate(self):
    root = os.path.join(os.path.dirname(__file__), "..")
    for value, want in (("0.6,3.0", "[0.6, 0.6, 3.0]"), ("3.00,0.15,15.00", "[3.0, 0.15, 15.0]"),
                        ("", "[0.0, 0.0, 0.0]")):
      out = subprocess.run([sys.executable, "-c", "import harness; print(harness.SPEND_PRICES)"], cwd=root,
                           env={**os.environ, "SPEND_PRICES": value}, capture_output=True, text=True, check=True)
      self.assertEqual(out.stdout.strip(), want)


if __name__ == "__main__":
  unittest.main()
