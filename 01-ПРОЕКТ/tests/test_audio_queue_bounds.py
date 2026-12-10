"""R-06: ограниченная PCM-очередь - пределы, политики, watermark, отмена."""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "app")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import audio_queue as aq  # noqa: E402


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self._lock = threading.Lock()

    def __call__(self) -> float:
        with self._lock:
            return self.now

    def advance(self, seconds: float) -> None:
        with self._lock:
            self.now += float(seconds)


class BoundedPcmQueueTests(unittest.TestCase):
    def test_duration_bound_in_frames_and_bytes(self):
        q = aq.BoundedPcmQueue("q", 1000.0, 1000)   # 1 с при 1 кГц
        self.assertEqual(q.capacity_frames, 1000)
        self.assertEqual(q.max_bytes, 4000)
        # CAPTURED никогда не блокирует: вытесняет старое и сообщает объём.
        res = q.push(np.ones(800, dtype=np.float32), "r1", policy=aq.CAPTURED)
        self.assertTrue(res.accepted)
        res = q.push(np.ones(800, dtype=np.float32), "r2", policy=aq.CAPTURED)
        self.assertTrue(res.accepted)
        self.assertEqual(res.reason, aq.OVERFLOW_DROPPED)
        self.assertEqual(res.dropped, (("r1", 800),))
        self.assertEqual(q.frames, 800)
        stats = q.snapshot()
        self.assertEqual(stats["dropped_frames"], 800)
        self.assertEqual(stats["overflow_events"], 1)

    def test_item_count_bound(self):
        q = aq.BoundedPcmQueue("q", 100000.0, 1000, max_items=4)
        for i in range(4):
            self.assertTrue(q.push(np.ones(10, dtype=np.float32),
                                   f"r{i}", policy=aq.CONTROL).accepted)
        res = q.push(np.ones(10, dtype=np.float32), "r5", policy=aq.CONTROL)
        self.assertFalse(res.accepted)
        self.assertEqual(res.reason, aq.BUSY)
        # TTS при полном item-лимите не теряет чанк, а получает отказ.
        res = q.push(np.ones(10, dtype=np.float32), "r6", policy=aq.TTS,
                     wait_sec=0.01)
        self.assertFalse(res.accepted)
        self.assertEqual(res.reason, aq.BACKPRESSURE_TIMEOUT)
        self.assertEqual(q.frames, 40)

    def test_tts_never_silently_dropped_and_backpressure_recovers(self):
        q = aq.BoundedPcmQueue("q", 100.0, 1000)    # 100 кадров
        self.assertTrue(q.push(np.ones(100, dtype=np.float32), "r1",
                               policy=aq.TTS).accepted)
        res = q.push(np.ones(50, dtype=np.float32), "r2", policy=aq.TTS,
                     wait_sec=0.01)
        self.assertFalse(res.accepted)
        self.assertEqual(res.reason, aq.BACKPRESSURE_TIMEOUT)
        self.assertEqual(q.frames, 100)   # ничего не потеряно
        out = np.zeros(100, dtype=np.float32)
        q.take_into(out)
        self.assertEqual(q.frames, 0)
        self.assertTrue(q.push(np.ones(50, dtype=np.float32), "r2",
                               policy=aq.TTS).accepted)

    def test_tts_waits_for_space_and_wakes_on_low_watermark(self):
        q = aq.BoundedPcmQueue("q", 100.0, 1000, high_watermark=0.5,
                               low_watermark=0.25)
        q.push(np.ones(80, dtype=np.float32), "r1", policy=aq.TTS)
        result = {}

        def producer():
            result["res"] = q.push(np.ones(30, dtype=np.float32), "r2",
                                   policy=aq.TTS, wait_sec=2.0)

        thread = threading.Thread(target=producer, daemon=True)
        thread.start()
        time.sleep(0.05)
        self.assertTrue(thread.is_alive(), "продюсер должен ждать место")
        out = np.zeros(60, dtype=np.float32)
        q.take_into(out)                 # 60 осталось -> ниже low (25)
        thread.join(2.0)
        self.assertFalse(thread.is_alive())
        self.assertTrue(result["res"].accepted)
        self.assertEqual(q.frames, 50)

    def test_cancel_releases_waiting_producer(self):
        q = aq.BoundedPcmQueue("q", 100.0, 1000, high_watermark=0.5,
                               low_watermark=0.25)
        q.push(np.ones(90, dtype=np.float32), "r1", policy=aq.TTS)
        cancel = threading.Event()
        result = {}

        def producer():
            result["res"] = q.push(np.ones(30, dtype=np.float32), "r2",
                                   policy=aq.TTS, wait_sec=5.0,
                                   cancel_event=cancel)

        thread = threading.Thread(target=producer, daemon=True)
        thread.start()
        time.sleep(0.05)
        cancel.set()
        thread.join(2.0)
        self.assertFalse(thread.is_alive(), "отмена не освободила продюсера")
        self.assertFalse(result["res"].accepted)
        self.assertEqual(result["res"].reason, aq.CANCELLED)
        self.assertEqual(q.frames, 90)

    def test_max_age_drops_stale_at_take(self):
        clock = FakeClock()
        q = aq.BoundedPcmQueue("q", 1000.0, 1000, max_age_sec=1.0, clock=clock)
        q.push(np.ones(100, dtype=np.float32), "old", policy=aq.TTS)
        clock.advance(2.0)
        q.push(np.ones(100, dtype=np.float32), "new", policy=aq.TTS)
        out = np.zeros(200, dtype=np.float32)
        consumed, stale = q.take_into(out)
        self.assertEqual(stale, 100)
        self.assertEqual(consumed, [("new", 100)])
        self.assertEqual(q.snapshot()["stale_frames"], 100)

    def test_take_attributes_per_request_and_partial_chunks(self):
        q = aq.BoundedPcmQueue("q", 1000.0, 1000)
        q.push(np.full(10, 0.1, dtype=np.float32), "a", policy=aq.TTS)
        q.push(np.full(10, 0.2, dtype=np.float32), "b", policy=aq.TTS)
        out = np.zeros(15, dtype=np.float32)
        consumed, stale = q.take_into(out)
        self.assertEqual(stale, 0)
        self.assertEqual(consumed, [("a", 10), ("b", 5)])
        self.assertAlmostEqual(float(out[:10].sum()), 1.0, places=5)
        self.assertAlmostEqual(float(out[10:].sum()), 1.0, places=5)
        self.assertEqual(len(q), 1)

    def test_sample_rate_change_keeps_duration_capacity(self):
        q = aq.BoundedPcmQueue("q", 1000.0, 8000)   # 8 кГц: 8000 кадров
        self.assertEqual(q.capacity_frames, 8000)
        q.set_sample_rate(48000)
        self.assertEqual(q.capacity_frames, 48000)
        self.assertAlmostEqual(q.max_duration_ms, 1000.0)

    def test_rescale_preserves_metadata(self):
        q = aq.BoundedPcmQueue("q", 10000.0, 1000)
        q.push(np.ones(100, dtype=np.float32), "r1", policy=aq.TTS)
        q.push(np.ones(50, dtype=np.float32), "r2", policy=aq.TTS)
        lengths = q.rescale(lambda chunk: np.repeat(chunk, 2))
        self.assertEqual(lengths, [200, 100])
        out = np.zeros(250, dtype=np.float32)
        consumed, _ = q.take_into(out)
        self.assertEqual(consumed, [("r1", 200), ("r2", 50)])

    def test_clear_and_drop_request_accounting(self):
        q = aq.BoundedPcmQueue("q", 10000.0, 1000)
        q.push(np.ones(30, dtype=np.float32), "r1", policy=aq.TTS)
        q.push(np.ones(20, dtype=np.float32), "r2", policy=aq.TTS)
        self.assertEqual(q.drop_request("r1"), 30)
        self.assertEqual(q.frames, 20)
        left = q.clear()
        self.assertEqual(left, [("r2", 20)])
        self.assertEqual(q.frames, 0)
        self.assertFalse(q)

    def test_control_policy_rejects_instead_of_waiting(self):
        q = aq.BoundedPcmQueue("q", 100.0, 1000)
        q.push(np.ones(100, dtype=np.float32), "r1", policy=aq.CONTROL)
        t0 = time.monotonic()
        res = q.push(np.ones(1, dtype=np.float32), "c", policy=aq.CONTROL)
        self.assertFalse(res.accepted)
        self.assertEqual(res.reason, aq.BUSY)
        self.assertLess(time.monotonic() - t0, 0.05)

    def test_too_large_is_explicit_not_truncated(self):
        q = aq.BoundedPcmQueue("q", 100.0, 1000)   # 100 кадров
        res = q.push(np.ones(101, dtype=np.float32), "big", policy=aq.TTS)
        self.assertFalse(res.accepted)
        self.assertEqual(res.reason, aq.TOO_LARGE)
        self.assertEqual(q.frames, 0)

    def test_limits_are_reported(self):
        q = aq.BoundedPcmQueue("q", 60000.0, 48000)
        limits = q.limits()
        self.assertEqual(limits["max_frames"], 48000 * 60)
        self.assertEqual(limits["max_bytes"], 48000 * 60 * 4)
        self.assertEqual(limits["max_items"], 4096)
        self.assertEqual(limits["max_age_sec"], 120.0)
        self.assertEqual(limits["high_watermark_frames"], int(48000 * 60 * 0.75))
        self.assertEqual(limits["low_watermark_frames"], int(48000 * 60 * 0.5))


if __name__ == "__main__":
    unittest.main()
