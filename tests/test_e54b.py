"""Offline tests for E5.4b: read_file says it shows images, a recon hint names them, phase B goes to the files."""

import asyncio
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

import auditor
import harness as serve
from test_verify import VerifySession

ROOT = os.path.join(os.path.dirname(__file__), "..")
INVENTORY = "## Drawings and images\n./input/A-101.png\n./input/M-101.PNG\n## Files\ninput/brief.md\n"


def read_file_description(vision: str) -> str:
  code = ("import json, harness; print(json.dumps(next(t['function']['description'] for t in harness.TOOLS"
          " if t['function']['name'] == 'read_file')))")
  out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, "VISION_READ_FILE": vision},
                       capture_output=True, text=True, check=True)
  return json.loads(out.stdout)


class VisionToolTest(unittest.TestCase):
  """Dec 13 Hydrogen MEP run: told only "Read a text file", it decoded the drawing PNGs into braille text."""

  def test_the_description_names_images_only_with_vision(self):
    on, off = read_file_description("1"), read_file_description("0")
    self.assertIn("PNG, JPEG, GIF and WebP images", on)
    self.assertIn("2 MB", on)
    self.assertEqual(off, "Read a text file from the task container.")


class VisionReconTest(unittest.TestCase):

  def recon(self, vision: bool, inventory: str = INVENTORY) -> str:
    agent = serve.Agent(VerifySession(bash_output=inventory))
    agent.messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "Route the ducts."}]
    with mock.patch.object(serve, "VISION_READ_FILE", vision):
      asyncio.run(agent.recon())
    return agent.messages[1]["content"]

  def test_a_hint_follows_listed_images_with_vision(self):
    task = self.recon(True)
    self.assertIn("./input/A-101.png", task)
    self.assertTrue(task.endswith(serve.VISION_HINT))

  def test_no_hint_without_vision_or_without_images(self):
    self.assertNotIn(serve.VISION_HINT, self.recon(False))
    self.assertNotIn(serve.VISION_HINT, self.recon(True, "## Files\ninput/brief.md\ninput/sheet.pngx\n"))


class PhaseBTest(unittest.TestCase):

  def test_phase_b_sends_the_auditor_to_the_deliverables(self):
    text = auditor.PHASE_B.format(expected="1. velocity", state="output/flush_plan.csv")
    self.assertIn("Do not read the standards or source documents again", text)
    self.assertIn("Open the deliverables in your first phase B call", text)
    self.assertTrue(text.endswith("output/flush_plan.csv"))


if __name__ == "__main__":
  unittest.main()
