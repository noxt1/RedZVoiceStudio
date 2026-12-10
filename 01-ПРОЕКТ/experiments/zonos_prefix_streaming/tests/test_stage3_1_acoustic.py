"""Unit tests for the Stage 3.1 acoustic measurement helpers.

Research only. Run with the engine python from the experiment directory:
  python -m unittest tests.test_stage3_1_acoustic -v
Everything here is synthetic ground truth - no audio hardware is needed.
"""

from __future__ import annotations

import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(EXP, "stage3"))

import stage3_1_acoustic as A  # noqa: E402


def tone(sr: int, seconds: float, freq: float = 1000.0, amp: float = 0.3) -> np.ndarray:
    t = np.arange(int(sr * seconds)) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


class FirstAudibleTests(unittest.TestCase):
    def test_finds_onset_after_silence(self):
        sr = 48_000
        x = np.concatenate([np.zeros(sr, np.float32), tone(sr, 0.5)])
        off = A.first_audible(x, sr)
        self.assertAlmostEqual(off / sr, 1.0, delta=0.06)

    def test_silence_returns_zero(self):
        self.assertEqual(A.first_audible(np.zeros(1000, np.float32), 48_000), 0)

    def test_short_blip_is_not_sustained(self):
        sr = 48_000
        x = np.zeros(sr, np.float32)
        x[1000:1100] = 0.5  # 2 ms blip
        x[sr - 4800:] = tone(sr, 0.1)
        off = A.first_audible(x, sr)
        self.assertGreater(off, sr - 6000)  # not the 2 ms blip at 1000


class DetectTests(unittest.TestCase):
    def _capture(self, played: np.ndarray, played_sr: int, delay_s: float,
                 noise: float = 0.0005, seed: int = 7) -> np.ndarray:
        rng = np.random.default_rng(seed)
        t = np.arange(played.size)
        rs = np.interp(np.linspace(0, played.size - 1,
                                  int(round(played.size * A.SR / played_sr))),
                       t, played)
        pad = int(delay_s * A.SR)
        rec = np.concatenate([np.zeros(pad, np.float32), rs,
                              np.zeros(A.SR, np.float32)])
        rec += rng.normal(0, noise, rec.size).astype(np.float32)
        return rec

    def test_detects_known_delay_44k_source(self):
        played = np.concatenate([np.zeros(8820, np.float32),
                                 tone(44_100, 2.0, 440), tone(44_100, 1.0, 880)])
        rec = self._capture(played, 44_100, delay_s=0.5)
        det = A.detect(rec, played, tpl_s=2.5, played_sr=44_100, taken_s=3.0)
        # lag is the first audible sample: delay + leading silence
        self.assertTrue(det["detected"], det)
        self.assertAlmostEqual(det["lag_s"], 0.5 + 0.2, delta=0.08)

    def test_noise_only_is_not_detected(self):
        played = tone(44_100, 2.0, 440)
        rng = np.random.default_rng(3)
        rec = rng.normal(0, 0.002, A.SR * 4).astype(np.float32)
        det = A.detect(rec, played, tpl_s=1.5, played_sr=44_100)
        self.assertFalse(det["detected"], det)

    def test_lag_window_rejects_outside_peak(self):
        played = tone(44_100, 2.0, 440)
        rec = self._capture(played, 44_100, delay_s=1.0)
        det = A.detect(rec, played, tpl_s=1.5, played_sr=44_100,
                       lag_window_s=(0.0, 0.5))
        self.assertFalse(det["detected"], det)
        self.assertFalse(det["in_window"], det)

    def test_failed_detection_has_no_t7(self):
        played = tone(44_100, 2.0, 440)
        rng = np.random.default_rng(5)
        rec = rng.normal(0, 0.002, A.SR * 4).astype(np.float32)
        clock = {"ok": True, "t0": 100.0, "s_per_sample": 1 / A.SR}
        det = A.detect(rec, played, tpl_s=1.5, played_sr=44_100, clock=clock)
        self.assertFalse(det["detected"], det)
        self.assertNotIn("t7", det)


class ClockTests(unittest.TestCase):
    def test_fit_recovers_linear_mapping(self):
        sr = 48_000
        stamps = []
        for i in range(50):
            idx = i * 480
            # device runs 0.1 % fast, first sample at t=10 s
            stamps.append((idx, 10.0 + idx / (sr * 1.001)))
        fit = A.fit_clock(stamps)
        self.assertTrue(fit["ok"])
        self.assertAlmostEqual(fit["t0"], 10.0, places=6)
        self.assertAlmostEqual(fit["drift_ppm"], 1000.0, delta=5.0)
        self.assertLess(fit["resid_ms_max"], 0.01)

    def test_too_few_callbacks(self):
        self.assertFalse(A.fit_clock([(0, 1.0)])["ok"])


if __name__ == "__main__":
    unittest.main()
