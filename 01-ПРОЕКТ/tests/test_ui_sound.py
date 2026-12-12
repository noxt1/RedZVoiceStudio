"""Звуки интерфейса: маршрут только в обычный выход, синтез и правила показа.

Ключевое требование: звук UI не должен попадать в VB-CABLE (игровой
микрофон) или в переведённый поток. Поэтому устройство выбирается явно,
а виртуальные кабели исключаются по имени.
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _devices():
    return [
        {"name": "CABLE Input (VB-Audio Virtual Cable)",
         "max_output_channels": 2, "hostapi": 0, "default_samplerate": 48000},
        {"name": "Динамики (Realtek High Definition Audio)",
         "max_output_channels": 2, "hostapi": 1, "default_samplerate": 44100},
        {"name": "Наушники (USB Audio)",
         "max_output_channels": 2, "hostapi": 2, "default_samplerate": 48000},
        {"name": "Микрофон (USB Audio)",
         "max_output_channels": 0, "hostapi": 2, "default_samplerate": 48000},
    ]


def _hostapis():
    return [
        {"name": "Windows WASAPI"},
        {"name": "Windows DirectSound"},
        {"name": "MME"},
    ]


class DeviceRoutingCase(unittest.TestCase):
    def setUp(self):
        from ui_sound import is_virtual_device, pick_output_device  # noqa: PLC0415
        self.is_virtual = is_virtual_device
        self.pick = pick_output_device

    def test_virtual_names_detected(self):
        for name in ("CABLE Input (VB-Audio Virtual Cable)",
                     "CABLE Output (VB-Audio Point)",
                     "VoiceMeeter Input (VB-Audio VoiceMeeter VAIO)",
                     "Virtual Desktop Audio"):
            self.assertTrue(self.is_virtual(name), name)
        for name in ("Динамики (Realtek)", "Наушники (USB Audio)",
                     "Speakers (2- USB Audio)"):
            self.assertFalse(self.is_virtual(name), name)

    def test_never_picks_virtual_cable(self):
        idx = self.pick(_devices(), _hostapis(), default_out=0)
        self.assertIsNotNone(idx)
        self.assertNotEqual(idx, 0)

    def test_prefers_system_default_when_allowed(self):
        idx = self.pick(_devices(), _hostapis(), default_out=2)
        self.assertEqual(idx, 2)

    def test_skips_input_only_devices(self):
        idx = self.pick([_devices()[3]], _hostapis())
        self.assertIsNone(idx)

    def test_none_when_only_virtual(self):
        idx = self.pick([_devices()[0]], _hostapis(), default_out=0)
        self.assertIsNone(idx)

    def test_blocked_index_skipped(self):
        idx = self.pick(_devices(), _hostapis(), default_out=1, blocked=[1])
        self.assertEqual(idx, 2)


class SynthesisCase(unittest.TestCase):
    def test_all_sounds_are_short_and_audible(self):
        from ui_sound import SOUND_SPECS, synth_sound  # noqa: PLC0415
        for kind in SOUND_SPECS:
            pcm = synth_sound(kind, 48000, 0.7)
            self.assertGreater(len(pcm), 0, kind)
            self.assertLessEqual(len(pcm), 48000 * 2, kind)  # короче 2 с
            peak = float(abs(pcm).max())
            self.assertGreater(peak, 0.0, kind)
            self.assertLessEqual(peak, 0.91, kind)

    def test_volume_scales_output(self):
        from ui_sound import synth_sound  # noqa: PLC0415
        quiet = float(abs(synth_sound("engineReady", 48000, 0.2)).max())
        loud = float(abs(synth_sound("engineReady", 48000, 0.8)).max())
        self.assertGreater(loud, quiet)

    def test_unknown_kind_falls_back(self):
        from ui_sound import synth_sound, SOUND_SPECS  # noqa: PLC0415
        self.assertEqual(len(synth_sound("nope", 48000)),
                         len(synth_sound("tick", 48000)))
        self.assertIn("tick", SOUND_SPECS)


class PlaybackGateCase(unittest.TestCase):
    def setUp(self):
        from ui_sound import UiSound  # noqa: PLC0415
        self.UiSound = UiSound

    def _sound(self):
        with mock.patch.object(self.UiSound, "refreshDevices"):
            snd = self.UiSound()
        snd._device = 3
        snd._rate = 48000
        return snd

    def test_disabled_state_does_not_play(self):
        snd = self._sound()
        state = mock.Mock()
        state.uiSoundActive = False
        snd._state = state
        with mock.patch("threading.Thread") as thread:
            snd.play("engineReady")
        thread.assert_not_called()
        self.assertEqual(snd.lastPlayed, "")

    def test_muted_still_respects_switch(self):
        snd = self._sound()
        state = mock.Mock()
        state.uiSoundActive = True
        state.uiSoundVolume = 40
        snd._state = state
        with mock.patch("threading.Thread") as thread:
            snd.play("engineReady")
        thread.assert_called_once()
        self.assertEqual(snd.lastPlayed, "engineReady")

    def test_unknown_kind_is_ignored(self):
        snd = self._sound()
        state = mock.Mock()
        state.uiSoundActive = True
        state.uiSoundVolume = 40
        snd._state = state
        with mock.patch("threading.Thread") as thread:
            snd.play("not-a-sound")
        thread.assert_not_called()


if __name__ == "__main__":
    unittest.main()
