"""Мягкий лимитер выхода в кабель (spec 004, FR-008).

В handoff было записано «hard clipping в `_emit_chunk`». Проверка кода:
такого метода больше нет, а микшер `MicBridge` с 28.11 пропускает смесь
через `_soft_limit`. Тесты фиксируют контракт лимитера: ниже порога сигнал
не меняется, выше — пик не превышает 1.0, а в int16 нет клипованных отсчётов.
"""
from __future__ import annotations

import os
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "app") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "app"))

from mic_bridge import LIMIT_CEILING, LIMIT_THRESHOLD, _soft_limit  # noqa: E402


class SoftLimitTest(unittest.TestCase):
    def test_signal_below_threshold_is_untouched(self) -> None:
        x = (0.4 * np.sin(np.linspace(0, 40, 4800))).astype(np.float32)
        out = _soft_limit(x)
        np.testing.assert_array_equal(out, x)

    def test_hot_sine_never_exceeds_full_scale(self) -> None:
        x = (2.0 * np.sin(np.linspace(0, 80, 48000))).astype(np.float32)
        out = _soft_limit(x)
        self.assertLessEqual(float(np.abs(out).max()), LIMIT_CEILING)
        self.assertEqual(int(np.sum(np.abs(out) >= 0.9999)), 0)
        self.assertGreater(float(np.abs(out).max()), LIMIT_THRESHOLD)

    def test_int16_conversion_has_no_clipped_samples(self) -> None:
        x = (6.0 * np.sin(np.linspace(0, 200, 96000))).astype(np.float32)
        out = _soft_limit(x)
        pcm = (out * 32767).astype(np.int16)
        self.assertEqual(int(np.sum(np.abs(pcm.astype(np.int32)) >= 32767)), 0)

    def test_quiet_part_is_not_pumped(self) -> None:
        # Тихая часть перед громким пиком остаётся ровно такой, как была:
        # лимитер не нормализует всю реплику по пику.
        x = np.concatenate([
            np.full(1600, 0.12, dtype=np.float32),
            np.full(1600, 3.0, dtype=np.float32),
        ])
        out = _soft_limit(x)
        np.testing.assert_array_equal(out[:1600], x[:1600])
        self.assertLessEqual(float(np.abs(out).max()), LIMIT_CEILING)

    def test_sign_and_zero_crossings_kept(self) -> None:
        x = (1.5 * np.sin(np.linspace(0, 12, 4000))).astype(np.float32)
        out = _soft_limit(x)
        self.assertTrue(np.array_equal(np.sign(x), np.sign(out)))


if __name__ == "__main__":
    unittest.main()
