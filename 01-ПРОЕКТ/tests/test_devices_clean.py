"""Устройства: без дублей host API, без «Object ... Reference Object»,
и перебор частот для PTT вместо жёстких 44,1 кГц.
"""

from __future__ import annotations

import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp"),
             os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def fake_sd():
    module = types.ModuleType("sounddevice")
    module.query_hostapis = lambda: [
        {"name": "MME"}, {"name": "Windows WASAPI"}, {"name": "WDM-KS"}]
    module.query_devices = lambda idx=None: [
        {"name": "Микрофон (fifine)", "hostapi": 0,
         "max_input_channels": 2, "max_output_channels": 0,
         "default_samplerate": 44100.0},
        {"name": "Микрофон (fifine)", "hostapi": 1,
         "max_input_channels": 1, "max_output_channels": 0,
         "default_samplerate": 48000.0},
        {"name": object(), "hostapi": 2,
         "max_input_channels": 1, "max_output_channels": 0,
         "default_samplerate": 48000.0},
        {"name": "Колонки", "hostapi": 1,
         "max_input_channels": 0, "max_output_channels": 2,
         "default_samplerate": 48000.0},
    ][idx] if idx is not None else [
        {"name": "Микрофон (fifine)", "hostapi": 0,
         "max_input_channels": 2, "max_output_channels": 0,
         "default_samplerate": 44100.0},
        {"name": "Микрофон (fifine)", "hostapi": 1,
         "max_input_channels": 1, "max_output_channels": 0,
         "default_samplerate": 48000.0},
        {"name": object(), "hostapi": 2,
         "max_input_channels": 1, "max_output_channels": 0,
         "default_samplerate": 48000.0},
        {"name": "Колонки", "hostapi": 1,
         "max_input_channels": 0, "max_output_channels": 2,
         "default_samplerate": 48000.0},
    ]
    return module


class DeviceList(unittest.TestCase):
    def test_duplicates_and_bad_names_are_cleaned(self):
        import hotkeys
        with mock.patch.dict(sys.modules, {"sounddevice": fake_sd()}):
            inputs, outputs = hotkeys.list_devices()
        names = [name for _, name in inputs]
        self.assertEqual(names.count("Микрофон (fifine)"), 1)
        self.assertTrue(all(isinstance(n, str) and n for n in names))
        self.assertFalse(any("Object" in n for n in names))
        self.assertEqual([n for _, n in outputs], ["Колонки"])


class CaptureRates(unittest.TestCase):
    def test_rates_start_with_44k_then_native(self):
        try:
            import live_engine
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        engine = live_engine.LiveEngine()
        self.addCleanup(engine.deleteLater)
        engine._mic_idx = 2
        sd = fake_sd()
        with mock.patch.dict(sys.modules, {"sounddevice": sd}), \
                mock.patch.object(live_engine.audiodev, "best_rate",
                                  return_value=48000):
            rates = engine._capture_rates()
        self.assertEqual(rates[0], live_engine.SR_REC)
        self.assertIn(48000, rates)
        self.assertIn(16000, rates)
        self.assertEqual(len(rates), len(set(rates)))


if __name__ == "__main__":
    unittest.main()
