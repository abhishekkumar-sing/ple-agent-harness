"""Offline tests for E4.2: audit save nudge and notes-only filter, provider fields, compaction mode, images,
the partial final message guard and stub notes."""

import asyncio
import functools
import json
import os
import types
import unittest
from unittest import mock

from openai.types.chat import ChatCompletionChunk

import auditor
import harness as serve
import test_e4
import test_verify
from test_exit_check import reply
from test_verify import VerifySession

SIGNATURE = {"google": {"thought_signature": "c2lnLTE="}}


def chunk(delta, finish=None):
  return ChatCompletionChunk.model_validate({
      "id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m",
      "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]})


class FakeClient:
  """`client` with a chat stream of `chunks`; raises `then` (an exception) after them when given."""

  def __init__(self, chunks, then=None):
    self.sent, self.chunks, self.then = [], chunks, then
    self.chat = types.SimpleNamespace(completions=types.SimpleNamespace(create=self.create))

  async def create(self, **kw):
    self.sent.append(kw)

    async def gen():
      for c in self.chunks:
        yield c
      if self.then:
        raise self.then
    return gen()


def streamed(client, head=None, tool_choice="auto", final=""):
  session = VerifySession()
  session.final_message = final
  agent = serve.Agent(session)
  with mock.patch.object(serve, "client", client):
    return agent, asyncio.run(agent.stream([{"role": "user", "content": "go"}], tool_choice, 0, head))


class ProviderFieldsTest(unittest.TestCase):

  def test_a_streamed_thought_signature_goes_back_on_the_first_call_only(self):
    calls = [
        chunk({"role": "assistant", "tool_calls": [{"index": 0, "id": "a", "type": "function",
                                                    "function": {"name": "bash", "arguments": "{}"},
                                                    "extra_content": SIGNATURE}]}),
        chunk({"tool_calls": [{"index": 1, "id": "b", "type": "function",
                               "function": {"name": "read_file", "arguments": "{}"}}]}, "tool_calls"),
    ]
    _, r = streamed(FakeClient(calls))
    sent = r.message()["tool_calls"]
    self.assertEqual(sent[0]["extra_content"], SIGNATURE)
    self.assertNotIn("extra_content", sent[1])

  def test_strip_reasoning_content_keeps_extra_content(self):
    history = [{"role": "user", "content": "go"},
               {"role": "assistant", "content": None, "reasoning_content": "thought",
                "tool_calls": [{"id": "a", "type": "function", "extra_content": SIGNATURE,
                                "function": {"name": "bash", "arguments": "{}"}}]}]
    with mock.patch.object(serve, "STRIP_REASONING_CONTENT", True):
      out = serve.outbound(history)
    self.assertNotIn("reasoning_content", out[1])
    self.assertEqual(out[1]["tool_calls"][0]["extra_content"], SIGNATURE)
    self.assertEqual(history[1]["reasoning_content"], "thought")  # the stored conversation is unchanged
    self.assertIn("reasoning_content", serve.outbound(history)[1])  # off by default


class PartialAnswerTest(unittest.TestCase):

  def test_narration_cut_by_a_cancel_never_replaces_a_saved_fallback(self):
    narration = [chunk({"role": "assistant", "content": "Now let me check the busway"})]
    with self.assertRaises(asyncio.CancelledError):
      streamed(FakeClient(narration, asyncio.CancelledError()), head="", final="saved summary and paths")
    agent = serve.Agent(VerifySession())
    agent.session.final_message = "saved summary and paths"
    with mock.patch.object(serve, "client", FakeClient(narration, asyncio.CancelledError())):
      with self.assertRaises(asyncio.CancelledError):
        asyncio.run(agent.stream([{"role": "user", "content": "go"}], "auto", 0, ""))
    self.assertEqual(agent.session.final_message, "saved summary and paths")
    # the wrap-up call (no tools) still takes its partial answer
    with mock.patch.object(serve, "client", FakeClient(narration, asyncio.CancelledError())):
      with self.assertRaises(asyncio.CancelledError):
        asyncio.run(agent.stream([{"role": "user", "content": "go"}], "none", 0, ""))
    self.assertEqual(agent.session.final_message, "Now let me check the busway")


class CompactModeTest(unittest.TestCase):

  def agent(self):
    agent, _ = test_verify.E21Test.notes_agent(
        self, ["Notes long enough to count as notes for the next turns: the memo is saved and the register is next."])
    # 16 more old results, older than the 12 kept
    agent.messages[1:1] = [{"role": "tool" if n % 2 else "assistant", "tool_call_id": f"o{n}", "content": "y" * 2000}
                           for n in range(1, 33)]
    return agent

  def test_trim_mode_cuts_old_results_in_place(self):
    agent = self.agent()
    with mock.patch.object(serve, "VERIFY", True):
      self.assertTrue(asyncio.run(agent.compact()))
    self.assertTrue(any("cut 16 old tool results" in l for l in agent.session.logs))

  def test_summarize_mode_never_trims_and_writes_notes(self):
    agent = self.agent()
    tail = [m["content"] for m in agent.messages[-6:]]
    with mock.patch.multiple(serve, VERIFY=True, COMPACT_MODE="summarize"):
      self.assertTrue(asyncio.run(agent.compact()))
    self.assertFalse(any("old tool results" in l for l in agent.session.logs))
    self.assertTrue(agent.messages[2]["content"].startswith("Your notes on the work so far"))
    self.assertEqual([m["content"] for m in agent.messages[-6:]], tail)


class StubNotesTest(unittest.TestCase):

  def test_a_reply_of_just_notes_falls_back_to_the_saved_state(self):
    agent, sent = test_verify.E21Test.notes_agent(self, ["notes", "## Notes"])
    with mock.patch.object(serve, "VERIFY", True):
      self.assertTrue(asyncio.run(agent.compact()))
    self.assertEqual(len(sent), 2)
    self.assertIn("[Your notes came back empty", agent.messages[2]["content"])


def _chunk(kind: bytes, body: bytes) -> bytes:
  import zlib
  return len(body).to_bytes(4, "big") + kind + body + zlib.crc32(kind + body).to_bytes(4, "big")


# a real 640x480 grayscale PNG: E5.4c refuses files that do not decode
PNG = (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", (640).to_bytes(4, "big") + (480).to_bytes(4, "big") + bytes([8, 0, 0, 0, 0]))
       + _chunk(b"IDAT", __import__("zlib").compress(b"\0" * (480 * 641))) + _chunk(b"IEND", b""))


class ImageTest(unittest.TestCase):

  def agent(self, data):
    session = VerifySession()

    async def read_file(path):
      return data
    session.read_file = read_file
    return serve.Agent(session)

  def test_an_image_goes_in_a_user_message_never_a_tool_message(self):
    agent = self.agent(PNG)
    with mock.patch.object(serve, "VISION_READ_FILE", True):
      note = asyncio.run(agent.read_file("plan.png"))
    self.assertEqual(note, "[Image loaded: plan.png (640x480, 0 KB); attached in the next user message]")
    agent.messages = [{"role": "tool", "tool_call_id": "a", "content": note}]
    agent.attach_images(agent.messages)
    image = agent.messages[-1]
    self.assertEqual(image["role"], "user")
    self.assertTrue(image["content"][1]["image_url"]["url"].startswith("data:image/png;base64,iVBOR"))
    self.assertEqual(agent.images, [])
    # an image costs a fixed estimate, not its base64 length
    self.assertLess(agent.estimate_prompt_tokens(), serve.IMAGE_TOKENS + 100)
    # compaction keeps only the newest image's data
    agent.messages.append(dict(image))
    serve.drop_old_images(agent.messages)
    self.assertNotIn("image_url", str(agent.messages[1]["content"]))
    self.assertIn("image_url", str(agent.messages[2]["content"]))

  def test_off_by_default_and_capped(self):
    self.assertTrue(asyncio.run(self.agent(PNG).read_file("plan.png")).startswith("plan.png is a binary file"))
    with mock.patch.object(serve, "VISION_READ_FILE", True):
      big = asyncio.run(self.agent(PNG + b"\0" * serve.IMAGE_MAX_BYTES).read_file("plan.png"))
    self.assertIn("2 MB limit for viewing and could not be downscaled", big)  # E5.5: no PIL in the fake


class ImageTurnTest(unittest.TestCase):

  def run_turns(self, turns):
    """Runs the main loop on `turns` (each a list of (tool, path) calls), then a final answer."""
    session = VerifySession(probe_output="file_sanity_flags: 0")

    async def read_file(path):
      return PNG
    session.read_file = read_file
    agent = serve.Agent(session)
    script = []
    for calls in turns:
      r = serve.Reply()
      r.finish = "tool_calls"
      r.calls = {f"c{n}": {"id": f"c{len(script)}_{n}", "name": tool, "arguments": json.dumps({"path": path} if tool == "read_file"
                                                                       else {"command": "ls"}), "extra": {}, "function_extra": {}}
                 for n, (tool, path) in enumerate(calls)}
      script.append(r)
    script += [reply("done")] * 5
    replies = iter(script)

    async def complete(**kw):
      return next(replies)

    async def none(*_):
      return ""
    agent.complete, agent.report, agent.connect_mcp = complete, none, none
    with mock.patch.multiple(serve, VISION_READ_FILE=True, RECON=False, EXIT_CHECKS=0):
      asyncio.run(agent.run())
    return agent

  def test_the_image_message_follows_every_tool_reply_of_its_turn(self):
    agent = self.run_turns([[("read_file", "a.png"), ("bash", "")]])
    roles = [m["role"] for m in agent.messages[2:6]]
    self.assertEqual(roles, ["assistant", "tool", "tool", "user"])
    self.assertEqual(serve.image_count(agent.messages), 1)

  def test_the_conversation_never_carries_more_than_the_image_limit(self):
    agent = self.run_turns([[("read_file", f"p{t}{n}.png") for n in range(3)] for t in range(4)])
    self.assertLessEqual(serve.image_count(agent.messages), serve.IMAGE_LIMIT)
    self.assertEqual(serve.image_count(agent.messages[-4:]), 3)  # the newest turn's images are kept
    with mock.patch.object(serve, "VISION_READ_FILE", True):
      agent.images = [("x", "u")] * serve.IMAGE_LIMIT
      self.assertIn("at most 8 images per turn", asyncio.run(agent.read_file("more.png")))


class ProbeCrashTest(unittest.TestCase):

  def test_a_probe_that_dies_before_its_total_is_reported_as_unchecked(self):
    session = VerifySession(probe_output="/app/files/model.ifc (100 bytes)\n  length unit: MILLIMETRE")
    agent = serve.Agent(session)
    report = asyncio.run(agent.probe(1700000000))
    self.assertIn("PROBE ERROR", report)
    self.assertIn("length unit: MILLIMETRE", report)
    self.assertTrue(any(l.startswith("probe crashed:") for l in session.logs))
    self.assertNotIn("the task text governs):", report)

  def test_notes_keep_a_side_constraints_section(self):
    self.assertIn("## Hard Side Constraints & Negative Rules", serve.SUMMARY_PROMPT)
    self.assertIn("verbatim", serve.SUMMARY_PROMPT)


class AuditE42Test(unittest.TestCase):

  def audited(self, replies, expected=""):
    with mock.patch.object(test_e4, "VerifySession", functools.partial(VerifySession, bash_output=expected, expected=expected)):
      return test_e4.AuditTest.audited(self, replies)

  def test_the_last_phase_a_turn_asks_to_save_and_phase_b_requires_it_first(self):
    a = serve.AUDIT_PHASE_A_TURNS  # E5.2: 8; SAVE_NOW follows it, never a fixed turn
    # E5.5: still nothing saved, so one tool-less turn asks for the list; a reply with no list leaves NOT_SAVED
    _, _, sent = self.audited([reply("x", tool="bash")] * a + [reply("I will check later."), reply("AUDIT_PASS")])
    self.assertEqual([m[-1] == auditor.SAVE_NOW for m in sent[:a]], [False] * (a - 1) + [True])
    self.assertEqual(sent[a][-1], auditor.LIST_NOW)
    self.assertTrue(sent[a + 1][-1].startswith("Phase A is over"))
    self.assertIn(auditor.NOT_SAVED, sent[a + 1][-1])

  def test_a_defect_in_the_designers_notes_alone_is_dropped_and_counted(self):
    text = ("ITEM 1 | VERIFIED | totals match\nITEM 2 | UNCHECKED | no time\n"
            "BLOCKING_DEFECTS\n1. /tmp/checklist.md item 4 | provenance | observed unticked | expected ticked"
            " | witness: grep")
    agent, answer, _ = self.audited([reply("expected.md saved"), reply(text)], expected="1. rule")
    line = next(l for l in agent.session.logs if l.startswith("audit n=1 verdict="))
    self.assertIn("verdict=pass", line)
    self.assertIn("items verified=1 defect=0 unchecked=1 notes_only_dropped=1", line)
    self.assertFalse(any("independent reviewer" in str(m["content"]) for m in agent.messages))
    self.assertEqual(answer, "done, checked")

  def test_deliverables_missing_files_and_the_final_message_stay_blocking(self):
    w = "/app/files"
    self.assertTrue(auditor.notes_only("1. /tmp/summary.md | x | y", w))
    self.assertTrue(auditor.notes_only("ITEM 3 | BLOCKING_DEFECT | /tmp/checklist.md claims 12 rows", w))
    self.assertFalse(auditor.notes_only("1. /app/files/out/register.xlsx row 7 | x | witness: /tmp/audit/c.py", w))
    self.assertFalse(auditor.notes_only("1. register.xlsx is missing | task line 9 | witness: ls", w))
    self.assertFalse(auditor.notes_only("1. FINAL_MESSAGE (copied from /tmp/summary.md) | x", w))
    self.assertFalse(auditor.notes_only("ITEM 2 | BLOCKING_DEFECT | memo s6 advances; witness /tmp/audit/a.py", w))
    body = "1. /tmp/checklist.md | a\n2. /app/files/memo.docx s6 | b\nITEM 4 | BLOCKING_DEFECT | c"
    self.assertEqual(len(auditor.split_defects(body)), 3)
    # E4.1: the heading over prose with no numbered entry is not a defect
    self.assertEqual(auditor.split_defects("(no entries - 0 blocking defects confirmed; 31 items UNCHECKED)"), [])

  def test_a_defects_heading_with_no_entries_does_not_send_the_designer_back(self):
    text = "ITEM 1 | UNCHECKED | out of turns\nBLOCKING_DEFECTS\n(no entries - 0 blocking defects confirmed)"
    agent, answer, _ = self.audited([reply("expected.md saved")] + [reply(text)] * 15, expected="1. rule")
    self.assertTrue(any(l.startswith("audit n=1 verdict=none") for l in agent.session.logs))
    self.assertFalse(any("independent reviewer" in str(m["content"]) for m in agent.messages))


class VerdictLineTest(unittest.TestCase):
  """E4.2.1: the E4.2 civil auditor deliberated in its reply ("must I output BLOCKING_DEFECTS?") and ended
  with AUDIT_PASS alone on a line; the old parser read 5,630 characters of defects from the prose."""

  CIVIL = open(os.path.join(os.path.dirname(__file__), "fixtures", "e42_civil_audit.txt")).read()

  def test_the_civil_reply_is_its_closing_pass(self):
    self.assertIn("BLOCKING_DEFECTS", self.CIVIL)  # in the deliberation, never alone on a line
    self.assertEqual(auditor.parse(self.CIVIL), ("pass", ""))

  def test_verified_and_unchecked_lines_under_a_defects_marker_are_not_defects(self):
    text = ("BLOCKING_DEFECTS\n1. Setback 18 m — VERIFIED: computed from all building polygons\n"
            "2. **Noise 5.1** | UNCHECKED | no LOS script\nITEM 3 | VERIFIED | coverage 13.88 %")
    self.assertEqual(auditor.split_defects(auditor.parse(text)[1]), [])
    real = "BLOCKING_DEFECTS\n1. model.ifc RD_SPUR | 2.3 | observed crosses BRM | expected clear | witness: a.py"
    self.assertEqual(len(auditor.split_defects(auditor.parse(real)[1])), 1)

  def test_markers_count_only_alone_on_a_line_and_the_last_one_wins(self):
    self.assertEqual(auditor.parse("Must I output BLOCKING_DEFECTS? No.\n**AUDIT_PASS**"), ("pass", ""))
    self.assertEqual(auditor.parse("If any item fails I write AUDIT_PASS? no"), ("none", ""))
    self.assertEqual(auditor.parse("AUDIT_PASS\nwait, recheck\nNO_VERDICT"), ("none", ""))
    self.assertEqual(auditor.parse("## BLOCKING_DEFECTS:\n1. a.xlsx C4 | s | o | e | w"),
                     ("defects", "1. a.xlsx C4 | s | o | e | w"))
    self.assertIn("NO_VERDICT", auditor.SYSTEM)

  def test_no_verdict_ends_the_audit_and_accepts_the_answer(self):
    agent, answer, sent = AuditE42Test.audited(
        self, [reply("expected.md saved"), reply("ITEM 1 | UNCHECKED | no time\nNO_VERDICT")], expected="1. rule")
    self.assertTrue(any(l.startswith("audit n=1 verdict=none turns=2") for l in agent.session.logs))
    self.assertEqual(answer, "done, checked")


if __name__ == "__main__":
  unittest.main()
