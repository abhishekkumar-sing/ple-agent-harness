"""Offline tests for scripts/apply-profile.py."""

import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "apply_profile", Path(__file__).parent.parent / "scripts" / "apply-profile.py")
apply_profile = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apply_profile)


class ProfileTest(unittest.TestCase):

  def base(self):
    return {"model_api": "openai-compatible/a", "env": {"REASONING_EFFORT": "xhigh",
                                                        "THINKING_TOKEN_BUDGET": "8000"}}

  def test_profile_sets_model_and_overrides(self):
    out = apply_profile.apply(self.base(), {
        "PLE_MODEL_API": "openai-compatible/b",
        "PLE_SET_REASONING_EFFORT": "high",
        "PLE_SET_THINKING_TOKEN_BUDGET": "",
        "MODEL_API_KEY": "secret",
    })
    self.assertEqual(out["model_api"], "openai-compatible/b")
    self.assertEqual(out["env"], {"REASONING_EFFORT": "high"})

  def test_a_google_cloud_model_drops_model_base_url(self):
    base = {**self.base(), "model_base_url": "https://llm.example.org/v1"}
    out = apply_profile.apply(base, {"PLE_MODEL_API": "google-cloud/gemini-4-neon"})
    self.assertNotIn("model_base_url", out)
    kept = apply_profile.apply({**self.base(), "model_base_url": "u"}, {"PLE_MODEL_API": "openai-compatible/b"})
    self.assertEqual(kept["model_base_url"], "u")

  def test_empty_profile_keeps_the_committed_entry(self):
    self.assertEqual(apply_profile.apply(self.base(), {}), self.base())


if __name__ == "__main__":
  unittest.main()
