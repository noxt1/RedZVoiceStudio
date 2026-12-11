"""Уровни сигнала: линейность в дБ, клиппинг, шум/SNR, сравнение записей.

Чистая математика, без аудиоустройств. Проверяет, что измерение можно
использовать как доказательство «тихо» против «громко» и что оно не
меняет сам звук (функции только читают массив).
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from audio_levels import analyze_pcm, compare_levels  # noqa: E402
import level_report  # noqa: E402


def _tone(amplitude: float, seconds: float = 1.0, rate: int = 16000,
          freq: float = 220.0) -> np.ndarray:
    t = np.arange(int(rate * seconds)) / float(rate)
    return (amplitude * np.sin(2 * np.pi * freq * t)).astype(np.float32)


class LevelMath(unittest.TestCase):
    def test_peak_and_rms_of_a_sine(self):
        report = analyze_pcm(_tone(0.1), 16000)
        self.assertAlmostEqual(report["peak_dbfs"], -20.0, delta=0.2)
        # RMS синуса = пик / sqrt(2) = -3 дБ от пика.
        self.assertAlmostEqual(report["rms_dbfs"], -23.0, delta=0.2)

    def test_ten_times_louder_is_plus_twenty_db(self):
        quiet = analyze_pcm(_tone(0.02), 16000)
        loud = analyze_pcm(_tone(0.2), 16000)
        delta = compare_levels(quiet, loud)
        self.assertAlmostEqual(delta["peak_delta_db"], 20.0, delta=0.2)
        self.assertAlmostEqual(delta["rms_delta_db"], 20.0, delta=0.2)

    def test_clipping_is_counted(self):
        clipped = np.clip(_tone(2.0), -1.0, 1.0)
        report = analyze_pcm(clipped, 16000)
        self.assertGreater(report["clipping_ratio"], 0.1)
        clean = analyze_pcm(_tone(0.2), 16000)
        self.assertEqual(clean["clipping_ratio"], 0.0)

    def test_noise_floor_and_snr(self):
        rate = 16000
        rng = np.random.default_rng(3)
        noise = 0.001 * rng.standard_normal(rate)
        speech = np.concatenate([_tone(0.3, 0.5), noise[: rate // 2]])
        mixed = speech + noise[: speech.size]
        report = analyze_pcm(mixed, rate)
        self.assertGreater(report["snr_db"], 10.0)
        self.assertGreater(report["active_ratio"], 0.2)

    def test_stereo_is_averaged_and_input_not_mutated(self):
        left = _tone(0.2)
        right = _tone(0.2)
        stereo = np.stack([left, right], axis=1)
        before = stereo.copy()
        report = analyze_pcm(stereo, 16000)
        np.testing.assert_array_equal(stereo, before)
        mono = analyze_pcm(left, 16000)
        self.assertAlmostEqual(report["rms_dbfs"], mono["rms_dbfs"], delta=0.1)

    def test_empty_signal_never_raises(self):
        report = analyze_pcm(np.zeros(0, dtype=np.float32), 16000)
        self.assertEqual(report["duration_s"], 0.0)
        self.assertEqual(report["peak_dbfs"], -120.0)


class LevelReportCli(unittest.TestCase):
    def _write_wav(self, path: str, data: np.ndarray, rate: int = 16000):
        with wave.open(path, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(rate)
            wav.writeframes((np.clip(data, -1, 1) * 32767).astype("<i2").tobytes())

    def test_two_recordings_are_compared_without_modifying_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            quiet = os.path.join(tmp, "quiet.wav")
            normal = os.path.join(tmp, "normal.wav")
            self._write_wav(quiet, _tone(0.02))
            self._write_wav(normal, _tone(0.2))
            before = [os.path.getsize(p) for p in (quiet, normal)]
            proc = subprocess.run(
                [sys.executable, os.path.join(ROOT, "tools", "level_report.py"),
                 "--json", quiet, normal],
                capture_output=True, text=True, encoding="utf-8",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn('"comparison"', proc.stdout)
            self.assertIn('"rms_delta_db": 20.0', proc.stdout)
            self.assertEqual(before,
                             [os.path.getsize(p) for p in (quiet, normal)])

    def test_read_wav_downmixes_stereo(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "stereo.wav")
            data = np.stack([_tone(0.2), _tone(0.2)], axis=1)
            with wave.open(path, "wb") as wav:
                wav.setnchannels(2)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes((data * 32767).astype("<i2").tobytes())
            pcm, rate = level_report.read_wav(path)
            self.assertEqual(rate, 16000)
            self.assertEqual(pcm.ndim, 1)
            self.assertGreater(float(np.abs(pcm).max()), 0.1)


if __name__ == "__main__":
    unittest.main()
