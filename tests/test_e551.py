"""Offline regression tests for E5.5.1: defensive fixes from the independent audit of 7078f7d.

C01 retry after forced compaction; C04 crashed probe keeps flags; M08 serialized request size; M09 HTTP 413;
M10 StreamBadRequest at optional stages; M11 auditor parser; M12/M13 expected.md freshness, report order, rescue
logging; M14 rollback verified; C02 untouched starter file; C03 split counters.
"""

import asyncio
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import httpx
import openai

import auditor
import harness as serve
import taskbridge
from test_e5 import CLEAN, E5Session, HARD
from test_exit_check import reply
from test_verify import VerifySession

PROBE = os.path.join(os.path.dirname(__file__), "..", "task_scripts", "probe.py")


def status_error(code: int, text: str) -> openai.APIStatusError:
  response = httpx.Response(code, request=httpx.Request("POST", "http://proxy/v1/chat/completions"))
  cls = openai.BadRequestError if code == 400 else openai.APIStatusError
  return cls(text, response=response, body=None)


def image_message(raw_bytes: int, name: str = "/in/a.png") -> dict:
  url = "data:image/png;base64," + "A" * (raw_bytes * 4 // 3)
  return {"role": "user", "content": [{"type": "text", "text": f"Images loaded by read_file: {name}"},
                                      {"type": "image_url", "image_url": {"url": url}}]}


def conversation(n: int) -> list[dict]:
  return [{"role": "system", "content": "s"}] + [
      {"role": "user" if i % 2 else "assistant", "content": f"m{i}"} for i in range(1, n)]


class StaleRetryTest(unittest.TestCase):
  """C01: the retry after a forced compaction sends the compacted conversation, not the old list."""

  def test_the_retry_sends_the_nine_message_conversation(self):
    agent = serve.Agent(VerifySession())
    agent.messages = conversation(30)
    sizes = []

    async def stream(messages, tool_choice, reserve, head=None):
      sizes.append(len(messages))
      if len(sizes) == 1:
        raise status_error(400, "Error code: 400 - This model's maximum context length is exceeded")
      return reply("ok")

    async def compact(force=False):
      agent.messages = conversation(9)
      return True

    agent.stream, agent.compact, agent.record = stream, compact, mock.AsyncMock()
    self.assertEqual(asyncio.run(agent.complete()).text, "ok")
    self.assertEqual(sizes, [30, 9])

  def test_an_auditor_context_error_never_compacts_the_main_conversation(self):
    agent = serve.Agent(VerifySession())
    agent.messages = conversation(30)
    agent.compact = mock.AsyncMock(return_value=True)
    agent.stream = mock.AsyncMock(side_effect=status_error(400, "maximum context length is exceeded"))
    with self.assertRaises(openai.BadRequestError):
      asyncio.run(agent.complete(messages=conversation(5)))
    agent.compact.assert_not_awaited()
    self.assertEqual(len(agent.messages), 30)


class CrashedProbeTest(unittest.TestCase):
  """C04: a probe with no flag lines keeps the last measured counts and blocks clean gates."""

  def agent(self, output, exit_code=0):
    session = VerifySession()

    async def exec(command, timeout_sec=120):
      session.commands.append(command)
      return {"exit_code": exit_code, "output": output}

    session.exec = exec
    agent = serve.Agent(session)
    agent.start_epoch, agent.hard, agent.defects = 1700000000, 2, 4
    return agent

  def test_hard_and_defects_survive_a_crash(self):
    agent = self.agent("partial")  # exit=0 chars=7, no flag lines
    with mock.patch.multiple(serve, VERIFY=True):
      report = asyncio.run(agent.probe(agent.start_epoch))
    self.assertEqual((agent.hard, agent.defects), (2, 4))
    self.assertTrue(agent.probe_failed)
    self.assertIn("probe crashed: exit=0 chars=7", agent.session.logs)
    self.assertIn("probe split unknown (probe failed)", agent.session.logs)
    self.assertIn(serve.PROBE_CRASHED.format(code=0), report)

  def test_a_crash_cannot_converge_start_phase2_or_snapshot(self):
    agent = self.agent("")
    agent.hard = agent.defects = 0
    agent.best_saved, agent.audits = True, serve.AUDITS
    with mock.patch.multiple(serve, VERIFY=True):
      asyncio.run(agent.probe(agent.start_epoch))
      self.assertFalse(asyncio.run(agent.converged()))
      self.assertFalse(any(c.startswith("rm -rf " + serve.BEST) for c in agent.session.commands))
      agent.session.instruction = "Select the option with the lowest cost."
      self.assertFalse(asyncio.run(agent.phase2_step()))

  def test_a_task_error_marks_the_probe_failed_and_a_clean_full_probe_clears_it(self):
    agent = self.agent("probe_time=1700000100\nfile_sanity_flags: 0\nhard_flags: 0")

    async def broken(command, timeout_sec=120):
      raise taskbridge.TaskError("container gone")

    good, agent.session.exec = agent.session.exec, broken
    with mock.patch.multiple(serve, VERIFY=True):
      asyncio.run(agent.probe(agent.start_epoch))
      self.assertTrue(agent.probe_failed)
      self.assertEqual((agent.hard, agent.defects), (2, 4))
      agent.session.exec = good
      asyncio.run(agent.probe(agent.start_epoch))
    self.assertFalse(agent.probe_failed)
    self.assertEqual((agent.hard, agent.defects), (0, 0))

  def test_a_final_answer_after_a_crash_gets_a_recheck(self):
    session = E5Session([CLEAN, "Segmentation fault"])
    agent = serve.Agent(session)
    replies = iter([reply("done"), reply(tool="bash"), reply("Answer 1."), reply(tool="bash"), reply("Answer 2."),
                    reply("Answer 3.")])

    async def complete(**_):
      return next(replies)

    async def none():
      return ""

    async def tool(name, args):
      return "ok"

    agent.complete, agent.connect_mcp, agent.run_tool = complete, none, tool
    with mock.patch.multiple(serve, VERIFY=True, RECON=False, EXIT_CHECKS=3, AUDITS=0):
      asyncio.run(agent.run())
    checks = [m["content"] for m in agent.messages if m["role"] == "user"
              and isinstance(m["content"], str) and serve.EXIT_CHECK in m["content"]]
    self.assertEqual(len(checks), 3)  # a crash keeps asking, bounded by EXIT_CHECKS
    self.assertTrue(all(serve.DEFECT_CHECK in c for c in checks[1:]))


class RequestSizeTest(unittest.TestCase):
  """M08: the whole serialized request is kept under REQUEST_MAX_BYTES before it is sent."""

  def test_main_loop_evicts_older_images_before_sending(self):
    agent = serve.Agent(VerifySession())
    agent.messages = conversation(3) + [image_message(9_000_000, "/in/a.png"), image_message(6_000_000, "/in/b.png")]
    seen = []

    async def stream(messages, tool_choice, reserve, head=None):
      seen.append(serve.request_bytes(messages, agent.tools))
      return reply("ok")

    agent.stream, agent.record = stream, mock.AsyncMock()
    with mock.patch.object(serve, "REQUEST_MAX_BYTES", 18_500_000):
      asyncio.run(agent.complete())
    self.assertLessEqual(seen[0], 18_500_000)
    self.assertEqual(serve.image_count(agent.messages), 1)  # the newest image stays
    self.assertTrue(any("images evicted keep=1" in l for l in agent.session.logs))

  def test_main_loop_drops_the_last_image_and_clips_unread_results_when_still_over(self):
    agent = serve.Agent(VerifySession())
    agent.messages = conversation(3) + [image_message(15_000_000)]
    agent.cut_unread = mock.Mock(return_value=False)
    agent.stream, agent.record = mock.AsyncMock(return_value=reply("ok")), mock.AsyncMock()
    with mock.patch.object(serve, "REQUEST_MAX_BYTES", 1_000):
      asyncio.run(agent.complete())
    self.assertEqual(serve.image_count(agent.messages), 0)
    agent.cut_unread.assert_called_once()

  def test_auditor_request_is_trimmed_in_its_own_list(self):
    agent = serve.Agent(VerifySession())
    agent.messages = conversation(3) + [image_message(1_000)]
    audit = conversation(3) + [image_message(10_000_000), image_message(10_000_000)]
    agent.cut_unread = mock.Mock(return_value=True)
    agent.stream, agent.report = mock.AsyncMock(return_value=reply("ok")), mock.AsyncMock()
    asyncio.run(agent.complete(messages=audit))
    self.assertEqual(serve.image_count(audit), 1)
    self.assertEqual(serve.image_count(agent.messages), 1)  # the main conversation is untouched
    agent.cut_unread.assert_not_called()
    sent = agent.stream.await_args.args[0]
    self.assertIs(sent, audit)
    self.assertLessEqual(serve.request_bytes(sent, agent.tools), serve.REQUEST_MAX_BYTES)

  def test_a_small_request_is_left_alone(self):
    agent = serve.Agent(VerifySession())
    agent.messages = conversation(3) + [image_message(1_000)]
    agent.stream, agent.record = mock.AsyncMock(return_value=reply("ok")), mock.AsyncMock()
    asyncio.run(agent.complete())
    self.assertEqual(serve.image_count(agent.messages), 1)
    self.assertFalse(any("evicted" in l for l in agent.session.logs))


class PayloadTooLargeTest(unittest.TestCase):
  """M09: HTTP 413 takes the too-large image path, then forced compaction, and retries the updated list."""

  def test_413_drops_the_images_and_retries(self):
    agent = serve.Agent(VerifySession())
    agent.messages = conversation(3) + [image_message(3000, "/in/E-101.png")]
    counts = []

    async def stream(messages, tool_choice, reserve, head=None):
      counts.append(serve.image_count(messages))
      if len(counts) == 1:
        raise status_error(413, "Error code: 413")
      return reply("ok")

    agent.stream, agent.record = stream, mock.AsyncMock()
    self.assertEqual(asyncio.run(agent.complete()).text, "ok")
    self.assertEqual(counts, [1, 0])
    self.assertIn("refused the request as too large", agent.messages[-1]["content"])

  def test_413_without_images_compacts_and_retries_the_new_conversation(self):
    agent = serve.Agent(VerifySession())
    agent.messages = conversation(30)
    sizes = []

    async def stream(messages, tool_choice, reserve, head=None):
      sizes.append(len(messages))
      if len(sizes) == 1:
        raise status_error(413, "Error code: 413 - Request Entity Too Large")
      return reply("ok")

    async def compact(force=False):
      agent.messages = conversation(9)
      return True

    agent.stream, agent.compact, agent.record = stream, compact, mock.AsyncMock()
    self.assertEqual(asyncio.run(agent.complete()).text, "ok")
    self.assertEqual(sizes, [30, 9])

  def test_413_with_nothing_left_to_shrink_raises(self):
    agent = serve.Agent(VerifySession())
    agent.messages = conversation(3)
    agent.compact = mock.AsyncMock(return_value=False)
    agent.stream = mock.AsyncMock(side_effect=status_error(413, "Error code: 413"))
    with self.assertRaises(openai.APIStatusError):
      asyncio.run(agent.complete())


class StreamBadRequestBoundaryTest(unittest.TestCase):
  """M10: a StreamBadRequest at an optional stage is logged, never raised into the main loop."""

  def agent(self):
    agent = serve.Agent(VerifySession())
    agent.messages = conversation(6)
    return agent

  def test_the_audit_loop(self):
    agent = self.agent()
    agent.complete = mock.AsyncMock(side_effect=serve.StreamBadRequest("invalid_request_error: bad"))
    with mock.patch.multiple(serve, VERIFY=True):
      self.assertEqual(asyncio.run(agent.audit()), "")
    self.assertTrue(any(l.startswith("audit failed: invalid_request_error") for l in agent.session.logs))
    self.assertFalse(agent.auditing)

  def test_the_expected_list_rescue(self):
    agent = self.agent()
    agent.complete = mock.AsyncMock(side_effect=serve.StreamBadRequest("invalid_request_error: bad"))
    messages = [{"role": "user", "content": "task"}]
    self.assertEqual(asyncio.run(agent.audit_rescue(messages)), "")
    self.assertEqual(len(messages), 1)
    self.assertTrue(any(l.startswith("audit expected rescue failed") for l in agent.session.logs))

  def test_the_compaction_notes_call(self):
    agent = self.agent()
    agent.messages = conversation(40)
    agent.stream = mock.AsyncMock(side_effect=serve.StreamBadRequest("invalid_request_error: bad"))
    with mock.patch.multiple(serve, VERIFY=True):
      asyncio.run(agent.compact(force=True))
    self.assertEqual(len(agent.messages), 40)
    self.assertTrue(any("notes failed (invalid_request_error" in l for l in agent.session.logs))


class ParserEdgeTest(unittest.TestCase):
  """M11: the three reproduced auditor reply shapes."""

  def test_an_empty_blocking_defects_marker_keeps_the_item_defects(self):
    text = "ITEM 1 | VERIFIED | ok\nITEM 2 | BLOCKING_DEFECT | /app/files/out.xlsx C4 is 12, the brief says 14\nBLOCKING_DEFECTS"
    verdict, body = auditor.parse(text)
    self.assertEqual(verdict, "defects")
    self.assertIn("ITEM 2 | BLOCKING_DEFECT | /app/files/out.xlsx C4 is 12", body)
    agent = serve.Agent(VerifySession())
    self.assertEqual(agent.judge(text)[0], "defects")

  def test_item_lines_without_a_space_count_and_merge_with_the_marker_entries(self):
    text = ("ITEM1 | BLOCKING_DEFECT | /app/files/a.ifc has no IfcSpace\n"
            "BLOCKING_DEFECTS\n1. /app/files/b.xlsx row 3 | brief line 4 | observed 2 | expected 3 | witness: x")
    self.assertEqual(auditor.items(text)["BLOCKING_DEFECT"], 1)
    verdict, body, dropped = serve.Agent(VerifySession()).judge(text)
    self.assertEqual((verdict, dropped), ("defects", 0))
    self.assertEqual(auditor.split_defects(body), [
        "1. /app/files/b.xlsx row 3 | brief line 4 | observed 2 | expected 3 | witness: x",
        "ITEM1 | BLOCKING_DEFECT | /app/files/a.ifc has no IfcSpace"])

  def test_parenthesis_numbering_is_an_entry(self):
    text = ("BLOCKING_DEFECTS\n1) /app/files/b.xlsx row 3 | brief line 4 | observed 2 | expected 3\n"
            "2) /app/files/c.docx section 2 | spec 3.1 | observed none | expected the table")
    verdict, body, _ = serve.Agent(VerifySession()).judge(text)
    self.assertEqual(verdict, "defects")
    self.assertEqual(len(auditor.split_defects(body)), 2)
    self.assertTrue(auditor.checked("1) /app/files/b.xlsx | VERIFIED | ok"))

  def test_a_marker_body_that_repeats_the_item_is_not_doubled(self):
    verdict, body = auditor.parse("BLOCKING_DEFECTS\nITEM 3 | BLOCKING_DEFECT | z")
    self.assertEqual((verdict, body), ("defects", "ITEM 3 | BLOCKING_DEFECT | z"))


class ExpectedFreshnessTest(unittest.TestCase):
  """M12 and M13."""

  def test_expected_md_must_be_newer_than_this_audits_start(self):
    agent = serve.Agent(VerifySession())
    asyncio.run(agent.audit_expected())
    command = agent.session.commands[-1]
    self.assertTrue(command.startswith("[ /tmp/audit/expected.md -nt /tmp/audit/.start ] && head -c 8000"))

  def test_a_stale_list_does_not_suppress_the_rescue(self):
    session = VerifySession()

    async def exec(command, timeout_sec=120):
      session.commands.append(command)
      return {"exit_code": 1, "output": ""}  # the -nt test fails: an earlier audit's list

    session.exec = exec
    agent = serve.Agent(session)
    listed = "1. memo uses checklist rows 1-9 (brief line 12)"
    agent.complete = mock.AsyncMock(return_value=reply(listed))
    text = asyncio.run(agent.audit_phase_b("state", [{"role": "user", "content": "task"}]))
    self.assertIn(listed, text)
    self.assertEqual(session.written["/tmp/audit/expected.md"], listed + "\n")

  def test_saved_reports_are_read_in_name_order(self):
    agent = serve.Agent(VerifySession())
    asyncio.run(agent.audit_saved_report())
    command = agent.session.commands[-1]
    self.assertTrue(command.startswith("find /tmp/audit"))
    self.assertIn("-newer /tmp/audit/.start -print0", command)
    self.assertIn("| sort -z | xargs -0 -r cat", command)

  def test_reports_sort_deterministically_in_a_shell(self):
    with tempfile.TemporaryDirectory() as d:
      for name, text in (("b_report.md", "B"), ("a_report.md", "A"), ("c_report.md", "C")):
        with open(f"{d}/{name}", "w") as fh:
          fh.write(text)
      out = subprocess.run(f"find {d} -maxdepth 1 -type f -iname '*report*.md' -print0 | sort -z | xargs -0 -r cat",
                           shell=True, capture_output=True, text=True).stdout
    self.assertEqual(out, "ABC")

  def test_a_failed_save_is_logged_as_failed_and_the_list_stays_in_memory(self):
    session = VerifySession()

    async def write_file(path, content, append=False):
      raise taskbridge.TaskError("read-only /tmp")

    session.write_file = write_file
    agent = serve.Agent(session)
    listed = "1. memo uses checklist rows 1-9 (brief line 12)"
    agent.complete = mock.AsyncMock(return_value=reply(listed))
    self.assertEqual(asyncio.run(agent.audit_rescue([{"role": "user", "content": "task"}])), listed)
    self.assertTrue(any(l.startswith("audit expected rescue: save failed, list kept in memory only")
                        for l in session.logs))
    self.assertFalse(any(l.startswith("audit expected rescue saved") for l in session.logs))


class RollbackVerifiedTest(unittest.TestCase):
  """M14: phase 2 clears flags only after the restored copy is measured."""

  def agent(self, restored: str, probes):
    session = E5Session(probes, instruction="Select the option with the lowest life-cycle cost.")
    original = session.exec

    async def exec(command, timeout_sec=120):
      if command.startswith("cd " + serve.BEST):
        session.commands.append(command)
        return {"exit_code": 0, "output": restored}
      return await original(command, timeout_sec)

    session.exec = exec
    agent = serve.Agent(session)
    agent.messages = conversation(3)
    agent.start_epoch, agent.phase2_verify, agent.best_saved = 1700000000, True, True
    return agent

  def test_nothing_restored_keeps_the_flags(self):
    agent = self.agent("0\n0\n", [HARD])
    with mock.patch.multiple(serve, VERIFY=True):
      self.assertTrue(asyncio.run(agent.phase2_step()))
    self.assertEqual((agent.hard, agent.defects), (1, 1))
    self.assertEqual(sum(c.startswith("python3 - ") for c in agent.session.commands), 1)  # no re-probe

  def test_a_failed_restore_keeps_the_flags(self):
    agent = self.agent("not numbers", [HARD])
    with mock.patch.multiple(serve, VERIFY=True):
      asyncio.run(agent.phase2_step())
    self.assertEqual(agent.hard, 1)

  def test_a_restored_copy_is_re_probed_before_its_flags_count(self):
    agent = self.agent("0\n3\n", [HARD, HARD])
    with mock.patch.multiple(serve, VERIFY=True):
      asyncio.run(agent.phase2_step())
    self.assertEqual(agent.hard, 1)  # the restored copy still measures hard
    self.assertEqual(sum(c.startswith("python3 - ") for c in agent.session.commands), 2)
    self.assertIn("phase2 restored copy: defects=1 hard=1", agent.session.logs)


class StarterFileTest(unittest.TestCase):
  """C02: an untouched starter file at a required path is not a saved deliverable."""

  def run_probe(self, work, start, required):
    return subprocess.run([sys.executable, PROBE, str(start), work, "--strays", str(start), "--require", required],
                          capture_output=True, text=True, env={**os.environ, "HOME": work}).stdout

  def test_the_probe_flags_an_untouched_starter_and_accepts_a_written_file(self):
    with tempfile.TemporaryDirectory() as work:
      os.makedirs(f"{work}/output")
      path = f"{work}/output/report.csv"
      with open(path, "w") as fh:
        fh.write("starter,row\n")
      old = time.time() - 600
      os.utime(path, (old, old))
      start = int(time.time()) - 60
      out = self.run_probe(work, start, '["output/report.csv"]')
      self.assertIn("REQUIRED DELIVERABLE MISSING", out)
      self.assertIn("only the unchanged starter file is there", out)
      self.assertIn("hard_flags: 1", out)
      os.utime(path, None)
      out = self.run_probe(work, start, '["output/report.csv"]')
      self.assertNotIn("REQUIRED DELIVERABLE MISSING", out)

  def test_the_missing_nudge_counts_only_files_written_since_the_start(self):
    agent = serve.Agent(VerifySession())
    agent.required, agent.total_left, agent.start_epoch = ["output/submission.zip"], 6 * 3600, 1700000000
    with mock.patch.multiple(serve, VERIFY=True):
      asyncio.run(agent.missing_nudge(179 * 60))
    command = agent.session.commands[-1]
    self.assertIn("-size +0 -newermt @1700000000", command)


class SplitCountersTest(unittest.TestCase):
  """C03: the probe prints separate counters; the harness logs them and keeps them out of the model's report."""

  def test_the_probe_prints_file_defects_checklist_and_hard_apart(self):
    with tempfile.TemporaryDirectory() as work, mock.patch.dict(os.environ, {"HOME": work}):
      checklist = f"{work}/checklist.md"
      with open(checklist, "w") as fh:
        fh.write("- [ ] one\n- [ ] two\n- [x] three\n")
      code = (f"import sys, runpy; sys.argv = ['probe', '0', {work!r}, '--require', '[\"output/a.csv\"]'];"
              f" import builtins; m = runpy.run_path({PROBE!r}, run_name='probe');"
              f" m['CHECKLIST'] = {checklist!r}; m['main'].__globals__['CHECKLIST'] = {checklist!r}; m['main']()")
      out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout
    self.assertIn("defect_split: file_defects=1 checklist_unticked=2 hard=1", out)
    self.assertIn("file_sanity_flags: 3", out)  # exit behavior still counts the checklist
    self.assertTrue(out.rstrip().splitlines()[-1].startswith("hard_flags: 1"))

  def test_the_harness_logs_the_split_and_strips_it_from_the_report(self):
    session = VerifySession(probe_output="defect_split: file_defects=0 checklist_unticked=2 hard=0\n"
                                         "checklist /tmp/checklist.md: 1 ticked, 2 unticked\n"
                                         "file_sanity_flags: 2 (unticked checklist items: 2)\nhard_flags: 0")
    agent = serve.Agent(session)
    agent.start_epoch = 1700000000
    with mock.patch.multiple(serve, VERIFY=True):
      report = asyncio.run(agent.probe(agent.start_epoch))
    self.assertNotIn("defect_split", report)
    self.assertEqual(agent.defects, 2)
    self.assertIn("probe split file_defects=0 checklist_unticked=2 hard=0", session.logs)
    self.assertIn("probe chars=", next(l for l in session.logs if l.startswith("probe chars=")))


class CommentHygieneTest(unittest.TestCase):
  """N12 and the fair-play cleanup: the auditor rule is explicit; no dev-task names in harness comments."""

  def test_the_reply_rule_says_mandatory_and_best_effort(self):
    self.assertIn("in your reply itself: this is mandatory", auditor.SYSTEM)
    self.assertIn("best-effort", auditor.SYSTEM)

  def test_no_dev_task_names_in_code(self):
    names = ("device-takeoff", "cooling-water", "heat-rejection", "foundation-strategy", "mv-conveyance",
             "spillway", "site-model")
    root = os.path.join(os.path.dirname(__file__), "..")
    for rel in ("harness.py", "auditor.py", "task_scripts/probe.py"):
      with open(os.path.join(root, rel)) as fh:
        text = fh.read()
      for n in names:
        self.assertNotIn(n, text, f"{n} in {rel}")


if __name__ == "__main__":
  unittest.main()
