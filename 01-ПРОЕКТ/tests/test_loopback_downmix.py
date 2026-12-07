"""Стерео WASAPI loopback приводится к моно до отправки в ASR.

Дефект: поток открывался с channels=maxInputChannels (обычно 2), а
потребитель читал int16-буфер как моно — длительность была вдвое меньше,
а каналы перемешаны.
"""

from __future__ import annotations

import os
import sys
import types
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)


class LoopbackDownmixCase(unittest.TestCase):
    def setUp(self):
        import wasapi_loopback as wl
        self.wl = wl
        self._saved_mod = wl._pyaudio_module
        wl._pyaudio_module = types.SimpleNamespace(
            paInt16=8, paContinue=0, paComplete=1)
        self._saved_forward = wl.LoopbackCapture._should_forward
        wl.LoopbackCapture._should_forward = lambda self: True

    def tearDown(self):
        self.wl._pyaudio_module = self._saved_mod
        self.wl.LoopbackCapture._should_forward = self._saved_forward

    def test_stereo_is_averaged_to_mono(self):
        cap = self.wl.LoopbackCapture()
        cap._running = True
        cap._channels = 2
        cap._sample_rate = 48000
        got = []
        cap._on_pcm = lambda pcm, sr: got.append((pcm, sr))
        frames = 100
        left = np.full(frames, 1000, dtype=np.int16)
        right = np.full(frames, 3000, dtype=np.int16)
        interleaved = np.empty(frames * 2, dtype=np.int16)
        interleaved[0::2] = left
        interleaved[1::2] = right

        cap._wasapi_callback(interleaved.tobytes(), frames, None, 0)

        self.assertEqual(len(got), 1)
        pcm, sr = got[0]
        mono = np.frombuffer(pcm, dtype=np.int16)
        self.assertEqual(mono.size, frames)
        self.assertEqual(sr, 48000)
        self.assertTrue(np.all(mono == 2000))

    def test_mono_is_passed_through(self):
        cap = self.wl.LoopbackCapture()
        cap._running = True
        cap._channels = 1
        got = []
        cap._on_pcm = lambda pcm, sr: got.append(pcm)
        data = np.array([5, -5, 7], dtype=np.int16)
        cap._wasapi_callback(data.tobytes(), 3, None, 0)
        self.assertEqual(np.frombuffer(got[0], dtype=np.int16).tolist(),
                         [5, -5, 7])


if __name__ == "__main__":
    unittest.main()
