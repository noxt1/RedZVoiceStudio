"""Обработка сегмента микрофона не выполняется в аудио-колбэке.

Дефект: _cont_callback (поток PortAudio) делал обрезку, шумоподавление,
запись диагностики, base64 и блокирующую запись в stdin движка. Это
останавливало захват звука. Теперь колбэк только копит и ставит в очередь,
а тяжёлую часть делает отдельный поток.
"""

from __future__ import annotations

import os
import sys
import threading
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class CallbackOffloadCase(unittest.TestCase):
    def setUp(self):
        try:
            from live_engine import LiveEngine  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.engine = LiveEngine()
        self.addCleanup(self.engine.shutdown)
        self.engine._cont_on = False
        self.engine._hold_on = True

    def test_heavy_part_runs_in_worker_thread(self):
        seen: list[int] = []
        done = threading.Event()

        def fake_queue(pcm, sr, **kw):
            seen.append(threading.get_ident())
            done.set()

        self.engine._queue_translate = fake_queue  # type: ignore[method-assign]
        # DSP здесь ни при чём: проверяем именно вынос из колбэка.
        self.engine._trim_silence = lambda a: a
        self.engine._has_speech_structure = lambda a: True
        self.engine._denoise = lambda a: a
        self.engine._diag_stage = lambda *a, **k: None
        self.engine._cont_buf = [np.ones(16000, dtype=np.float32) * 0.1]
        self.engine._cont_has_speech = True
        self.engine._strong_blocks = 2
        self.engine._flush_segment()
        self.engine._seg_queue.join()
        self.assertTrue(done.is_set(), "сегмент не дошёл до очереди")
        self.assertNotEqual(seen[0], threading.get_ident(),
                            "тяжёлая часть выполнилась в вызывающем потоке")


if __name__ == "__main__":
    unittest.main()
