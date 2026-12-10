"""R-06: входящая и fallback-очереди LiveEngine ограничены и явны.

Проверяется: продюсер быстрее потребителя не растит память; переполнение TTS
не теряется молча (сегмент завершается ошибкой, floor отсекает остаток,
следующая фраза начинается заново); потребитель может быть на паузе и затем
восстановиться; отмена освобождает ждущего продюсера; stop с полной очередью
не зависает; аудио-колбэк не ждёт.
"""

import os
import sys
import threading
import time
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "app", "qtapp"))

SR_TTS = 24000


class IncomingQueueBoundsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            import live_engine  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет PySide6: {exc}")
        cls.le = live_engine

    def setUp(self):
        from PySide6.QtCore import QCoreApplication
        self.app = QCoreApplication.instance() or QCoreApplication([])
        self.engine = self.le.LiveEngine()
        # Выход не открываем: тест про очередь, а не про устройство.
        self.engine._ensure_incoming_playback = lambda: None
        self.engine._ensure_playback = lambda: None
        diag = mock.Mock()
        patcher = mock.patch.object(self.le.app_diag, "get", return_value=diag)
        patcher.start()
        self.addCleanup(patcher.stop)
        # Короткое ожидание backpressure в тестах: политика та же, время меньше.
        wait = mock.patch.object(self.le, "PCM_PUSH_WAIT_SEC", 0.005)
        wait.start()
        self.addCleanup(wait.stop)

    def tearDown(self):
        # Как в test_incoming_stream_locking: не оставляем живые таймеры и
        # потоки, иначе поздний колбэк может упасть уже после теста.
        for call in (self.engine._clear_incoming, self.engine._clear_play):
            try:
                call()
            except Exception:
                pass
        for timer in (self.engine._duck_timer, self.engine._watchdog):
            try:
                timer.stop()
            except Exception:
                pass

    def _capacity(self):
        return self.engine._incoming_q.capacity_frames

    def test_limits_are_documented_and_duration_based(self):
        limits = self.engine._incoming_q.limits()
        self.assertGreaterEqual(limits["max_duration_ms"], 60000.0)
        self.assertEqual(limits["max_frames"], int(60000 * SR_TTS / 1000))
        self.assertEqual(limits["max_items"], 4096)
        self.assertGreater(limits["high_watermark_frames"],
                           limits["low_watermark_frames"])

    def test_producer_faster_than_consumer_never_unbounded(self):
        capacity = self._capacity()
        block = 8192
        pushed = 0
        for _ in range(capacity // block + 50):
            self.engine._emit_incoming_audio(
                np.full(block, 0.01, dtype=np.float32), request_id="in-1")
            pushed += block
        self.assertLessEqual(self.engine._incoming_q.frames, capacity)
        self.assertGreater(pushed, capacity)
        # Потеря не молчаливая: либо счётчик переполнения, либо drop в ledger.
        snapshot = self.engine.metrics.ledger("incoming_out").snapshot()
        self.assertGreater(self.engine._incoming_overflow
                           + snapshot["totals"]["dropped"]
                           + snapshot["totals"]["discarded"], 0)

    def test_overflow_fails_segment_and_recovers_next_boundary(self):
        capacity = self._capacity()
        # Заполняем почти полностью сегментом in-5.
        self.engine._emit_incoming_audio(
            np.full(capacity - 100, 0.01, dtype=np.float32),
            request_id="in-5")
        self.assertEqual(self.engine._incoming_overflow, 0)
        # Ещё один чанк того же сегмента не помещается: явная ошибка.
        self.engine._emit_incoming_audio(
            np.full(1000, 0.01, dtype=np.float32), request_id="in-5")
        self.assertEqual(self.engine._incoming_overflow, 1)
        self.assertGreaterEqual(self.engine._incoming_floor, 6)
        rec = self.engine.metrics.ledger("incoming_out").request_snapshot(
            "in-5")
        self.assertEqual(rec["terminal_state"], "failed")
        self.assertEqual(rec["cancel_reason"], "incoming_queue_overflow")
        # Следующая фраза (in-6) начинается с чистого барьера.
        self.engine._emit_incoming_audio(
            np.full(480, 0.01, dtype=np.float32), request_id="in-6")
        self.assertEqual(
            self.engine.metrics.ledger("incoming_out").request_snapshot(
                "in-6")["terminal_state"], "active")

    def test_consumer_paused_then_resumes(self):
        capacity = self._capacity()
        self.engine._emit_incoming_audio(
            np.full(capacity // 2, 0.01, dtype=np.float32),
            request_id="in-1")
        # Потребитель «на паузе»: очередь не растёт сверх предела.
        for _ in range(10):
            self.engine._emit_incoming_audio(
                np.full(capacity // 4, 0.01, dtype=np.float32),
                request_id="in-2")
        self.assertLessEqual(self.engine._incoming_q.frames, capacity)
        # Возобновление: колбэк забирает, место снова доступно.
        out = np.zeros((4096, 1), dtype=np.float32)
        before = self.engine._incoming_q.frames
        self.engine._incoming_callback(out, 4096, None, None)
        after = self.engine._incoming_q.frames
        self.assertEqual(before - after, 4096)
        self.assertTrue(np.any(out != 0.0))

    def test_cancel_releases_waiting_producer(self):
        capacity = self._capacity()
        self.engine._emit_incoming_audio(
            np.full(capacity, 0.01, dtype=np.float32), request_id="in-1")
        result = {}

        def producer():
            t0 = time.monotonic()
            self.engine._emit_incoming_audio(
                np.full(480, 0.01, dtype=np.float32), request_id="in-2")
            result["elapsed"] = time.monotonic() - t0

        # Длинное ожидание: проверяем именно освобождение по отмене.
        with mock.patch.object(self.le, "PCM_PUSH_WAIT_SEC", 2.0):
            thread = threading.Thread(target=producer, daemon=True)
            thread.start()
            time.sleep(0.05)
            self.assertTrue(thread.is_alive(), "продюсер должен ждать место")
            self.engine._incoming_cancel.set()
            thread.join(2.0)
        self.assertFalse(thread.is_alive(), "отмена не освободила продюсера")
        self.assertLess(result["elapsed"], 1.0)

    def test_stop_with_full_queue_does_not_hang(self):
        capacity = self._capacity()
        self.engine._emit_incoming_audio(
            np.full(capacity, 0.01, dtype=np.float32), request_id="in-1")
        thread = threading.Thread(target=self.engine._clear_incoming,
                                  daemon=True)
        thread.start()
        thread.join(5.0)
        self.assertFalse(thread.is_alive(), "_clear_incoming завис")
        self.assertEqual(self.engine._incoming_q.frames, 0)

    def test_callback_never_blocks_on_full_queue(self):
        capacity = self._capacity()
        self.engine._emit_incoming_audio(
            np.full(capacity, 0.01, dtype=np.float32), request_id="in-1")
        out = np.zeros((1024, 1), dtype=np.float32)
        t0 = time.monotonic()
        for _ in range(50):
            self.engine._incoming_callback(out, 1024, None, None)
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 0.5, "колбэк ждал на полной очереди")

    def test_play_queue_bounded_and_explicit(self):
        self.engine._play_sr = SR_TTS
        self.engine._play_queue.set_sample_rate(SR_TTS)
        capacity = self.engine._play_queue.capacity_frames
        self.engine._emit_audio(np.full(capacity - 10, 0.01, dtype=np.float32),
                               "op-1", request_id="out-1")
        self.engine._emit_audio(np.full(1000, 0.01, dtype=np.float32),
                               "op-1", request_id="out-1")
        self.assertLessEqual(self.engine._play_queue.frames, capacity)
        self.assertGreaterEqual(self.engine._play_overflow, 1)
        rec = self.engine.metrics.ledger("playback_out").request_snapshot(
            "out-1")
        self.assertEqual(rec["terminal_state"], "failed")


if __name__ == "__main__":
    unittest.main()
