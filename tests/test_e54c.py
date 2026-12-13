"""Offline tests for E5.4c: read_file refuses undecodable images, a 400 that refuses an image is recovered from."""

import asyncio
import struct
import unittest
import zlib
from unittest import mock

import httpx
import openai

import harness as serve
from test_exit_check import reply
from test_verify import VerifySession


def chunk(kind: bytes, body: bytes) -> bytes:
  return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(width=3, height=2, rows=None, idat=None, crc_fix=True) -> bytes:
  rows = rows if rows is not None else b"".join(b"\0" + b"\x10\x20\x30" * width for _ in range(height))
  data = idat if idat is not None else zlib.compress(rows)
  return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
          + chunk(b"IDAT", data) + chunk(b"IEND", b""))


class PngCheckTest(unittest.TestCase):

  def test_a_standard_rgb_png_passes(self):
    self.assertEqual(serve.png_problem(png()), "")

  def test_a_wrong_crc_is_refused(self):
    data = bytearray(png())
    data[-20] ^= 0xFF  # inside the IDAT body, so its CRC no longer matches
    self.assertIn("wrong CRC", serve.png_problem(bytes(data)))

  def test_a_truncated_file_or_idat_is_refused(self):
    self.assertIn("IEND", serve.png_problem(png()[:-12]))
    rows = b"".join(b"\0" + b"\x10\x20\x30" * 3 for _ in range(2))
    self.assertIn("pixel data is", serve.png_problem(png(idat=zlib.compress(rows)[:-12])))  # cut mid-stream
    self.assertIn("truncated (no zlib end)", serve.png_problem(png(idat=zlib.compress(rows)[:-4])))  # no checksum
    self.assertIn("does not decompress", serve.png_problem(png(idat=b"not zlib at all")))

  def test_wrong_scanline_length_and_bad_filter_bytes_are_refused(self):
    short = b"".join(b"\0" + b"\x10\x20\x30" * 3 for _ in range(1))  # 1 row for a 2-row header
    self.assertIn("pixel data is 10 bytes where 3x2 needs 20", serve.png_problem(png(rows=short)))
    self.assertIn("pixel data", serve.png_problem(png(rows=b"\0" * 21)))  # 4 bytes per pixel written as RGB
    bad = b"\0" + b"\x10" * 9 + b"\x07" + b"\x10" * 9
    self.assertIn("row 1 has filter byte 7", serve.png_problem(png(rows=bad)))

  def test_other_formats_need_their_start_and_end(self):
    self.assertEqual(serve.image_problem(b"\xff\xd8\xff\xe0" + b"x" * 10 + b"\xff\xd9", "image/jpeg"), "")
    self.assertIn("JPEG", serve.image_problem(b"\xff\xd8\xff\xe0" + b"x" * 10, "image/jpeg"))
    self.assertEqual(serve.image_problem(b"GIF89a" + b"x" * 10 + b";", "image/gif"), "")
    self.assertIn("GIF", serve.image_problem(b"GIF89a" + b"x" * 10, "image/gif"))
    webp = b"RIFF" + (14).to_bytes(4, "little") + b"WEBPVP8 " + b"x" * 6
    self.assertEqual(serve.image_problem(webp, "image/webp"), "")
    self.assertIn("WebP", serve.image_problem(webp[:-3], "image/webp"))


class ReadFileRefusalTest(unittest.TestCase):

  def read(self, data: bytes) -> tuple[str, serve.Agent]:
    session = VerifySession()
    session.read_file = mock.AsyncMock(return_value=data)
    agent = serve.Agent(session)
    with mock.patch.object(serve, "VISION_READ_FILE", True):
      return asyncio.run(agent.read_file("/tmp/crops/a.png")), agent

  def test_a_corrupt_png_is_never_attached(self):
    out, agent = self.read(png()[:-12])
    self.assertIn("/tmp/crops/a.png was not loaded: it has no IEND chunk", out)
    self.assertIn("8-bit RGB PNG", out)
    self.assertEqual(agent.images, [])
    self.assertIn("image refused /tmp/crops/a.png: it has no IEND chunk (truncated)", agent.session.logs)

  def test_a_valid_png_is_attached(self):
    out, agent = self.read(png())
    self.assertTrue(out.startswith("[Image loaded: /tmp/crops/a.png (3x2, "))
    self.assertEqual(len(agent.images), 1)


def refused() -> openai.BadRequestError:
  response = httpx.Response(400, request=httpx.Request("POST", "http://proxy/v1/chat/completions"))
  return openai.BadRequestError("Error code: 400 - The provided file is malformed or corrupted and could not be"
                                " decoded.", response=response, body=None)


class ImageRefusedRecoveryTest(unittest.TestCase):
  """Dec 13 Hydrogen MEP rerun: one hand-written crop got this 400 and the harness gave up."""

  def agent(self, failures: int):
    agent = serve.Agent(VerifySession())
    agent.messages = [
        {"role": "system", "content": "s"}, {"role": "user", "content": "Route the ducts."},
        {"role": "user", "content": [{"type": "text", "text": "Images loaded by read_file: /tmp/c/a.png, /tmp/c/b.png"},
                                     {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}]
    calls = []

    async def stream(messages, tool_choice, reserve, head=None):
      calls.append(sum(1 for m in messages if isinstance(m.get("content"), list)
                       for p in m["content"] if p.get("type") == "image_url"))
      if len(calls) <= failures:
        raise refused()
      return reply("ok")

    agent.stream, agent.record = stream, mock.AsyncMock()
    return agent, calls

  def test_the_images_leave_the_conversation_and_the_call_is_retried(self):
    agent, calls = self.agent(failures=1)
    self.assertEqual(asyncio.run(agent.complete()).text, "ok")
    self.assertEqual(calls, [1, 0])  # the retry carries no image data
    note = agent.messages[-1]["content"]
    self.assertIn("/tmp/c/a.png, /tmp/c/b.png", note)
    self.assertIn("8-bit RGB PNG", note)
    self.assertTrue(any(l.startswith("image 400 n=1: dropped images of /tmp/c/a.png") for l in agent.session.logs))

  def test_the_recovery_is_capped(self):
    agent, _ = self.agent(failures=99)
    agent.image_retries = serve.IMAGE_RETRIES
    with self.assertRaises(openai.BadRequestError):
      asyncio.run(agent.complete())


class VisionHintE54cTest(unittest.TestCase):

  def test_the_hint_asks_for_few_crops_and_standard_pngs(self):
    for words in ("a few targeted crops", "not dozens of small tiles", "matplotlib.image.imsave",
                  "color type 2", "8-bit RGB PNG"):
      self.assertIn(words, serve.VISION_HINT)


if __name__ == "__main__":
  unittest.main()
