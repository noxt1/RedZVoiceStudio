"""Стенд шумоподавления: bypass обязан работать без внешних пакетов."""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import denoise_bench  # noqa: E402


class BenchBypass(unittest.TestCase):
    def test_bypass_runs_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "clean.wav")
            samples = [0.3 * math.sin(2 * math.pi * 220 * i / 48000)
                       for i in range(4800)]
            denoise_bench._write_wav(src, samples, 48000)
            out = os.path.join(tmp, "out")
            code = denoise_bench.main(["--in", src, "--out", out,
                                       "--engines", "bypass"])
            self.assertEqual(code, 0)
            report = json.load(open(os.path.join(out, "report.json"),
                                    encoding="utf-8"))
            self.assertEqual(len(report), 1)
            row = report[0]
            self.assertEqual(row["engine"], "bypass")
            self.assertEqual(row["status"], "OK")
            self.assertEqual(row["added_latency_ms"], 0.0)
            self.assertTrue(os.path.exists(row["out"]))
            # bypass возвращает тот же сигнал
            self.assertGreater(row["diff_db"], 30)

    def test_unknown_engine_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "a.wav")
            denoise_bench._write_wav(src, [0.0] * 480, 48000)
            out = os.path.join(tmp, "out")
            denoise_bench.main(["--in", src, "--out", out,
                                "--engines", "nope"])
            report = json.load(open(os.path.join(out, "report.json"),
                                    encoding="utf-8"))
            self.assertEqual(report, [])  # неизвестный движок не попал в отчёт


if __name__ == "__main__":
    unittest.main()
