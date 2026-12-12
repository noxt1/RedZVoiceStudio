"""Stage 6.1 P1-3: hardware profiles come from the real catalog and are
only 'active' after every step really applied."""

from __future__ import annotations

import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
TOOLS = os.path.join(ROOT, "tools")
for path in (ROOT, APP, TOOLS):
    if path not in sys.path:
        sys.path.insert(0, path)


def _fake_torch(vram_gb: int = 16):
    return types.SimpleNamespace(cuda=types.SimpleNamespace(
        is_available=lambda: True,
        get_device_name=lambda index=0: "Fake RTX",
        get_device_properties=lambda index=0: types.SimpleNamespace(
            total_memory=vram_gb * 1024 ** 3)))


class EngineProfiles(unittest.TestCase):
    def setUp(self):
        import live_translate as lt
        self.lt = lt
        self.eng = lt.Engine()

    def test_catalog_is_the_real_five_and_auto_resolves(self):
        with mock.patch.dict(sys.modules, {"torch": _fake_torch()}):
            info = self.eng.hardware_profiles()
        self.assertEqual([p["profile_id"] for p in info["profiles"]],
                         ["auto", "light", "balanced", "quality", "custom"])
        self.assertEqual(info["resolved"]["profile_id"], "balanced")
        self.assertIn("balanced", info["available"])
        self.assertFalse(info.get("error"))

    def test_profile_is_active_only_after_all_steps(self):
        self.eng.switch_tts = mock.Mock(return_value=True)
        self.eng.set_mode = mock.Mock(return_value={})
        self.eng.set_asr = mock.Mock(return_value="fake/turbo")
        self.eng.tts_backend = None
        self.eng.loaded = True
        with mock.patch.dict(sys.modules, {"torch": _fake_torch()}), \
                mock.patch.object(self.lt, "_asr_candidates",
                                  return_value=["fake/faster-whisper-large-v3-turbo"]), \
                mock.patch.object(self.lt, "log"), \
                mock.patch.object(self.lt, "emit"):
            out = self.eng.apply_hardware_profile("balanced")
        self.assertTrue(out["ok"])
        self.assertEqual(self.eng.hardware_profile_active, "balanced")
        self.assertEqual([s["name"] for s in out["steps"]],
                         ["tts", "mode", "asr"])

    def test_missing_asr_model_keeps_profile_inactive(self):
        self.eng.switch_tts = mock.Mock(return_value=True)
        self.eng.set_mode = mock.Mock(return_value={})
        self.eng.set_asr = mock.Mock(return_value="")
        self.eng.tts_backend = None
        self.eng.loaded = True
        with mock.patch.dict(sys.modules, {"torch": _fake_torch()}), \
                mock.patch.object(self.lt, "_asr_candidates",
                                  return_value=["other/model"]), \
                mock.patch.object(self.lt, "log"), \
                mock.patch.object(self.lt, "emit"):
            out = self.eng.apply_hardware_profile("balanced")
        self.assertFalse(out["ok"])
        self.assertEqual(self.eng.hardware_profile_active, "")
        asr_step = next(s for s in out["steps"] if s["name"] == "asr")
        self.assertEqual(asr_step["status"], "FAIL")
        self.eng.set_asr.assert_not_called()


if __name__ == "__main__":
    unittest.main()
