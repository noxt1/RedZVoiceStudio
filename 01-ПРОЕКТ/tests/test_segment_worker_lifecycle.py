"""R-03 regression: the segment worker must not outlive its LiveEngine.

The 0xC0000005 crash was reproduced in the full suite while
``auraloom-segment`` threads accumulated - one per LiveEngine instance - each
keeping its QObject alive past the QCoreApplication. These tests pin the
lifecycle contract: shutdown joins the worker, and dropping the engine lets
the worker exit instead of leaking.
"""

from __future__ import annotations

import gc
import os
import sys
import threading
import time
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp"),
             os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)


def _segment_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name == "auraloom-segment"]


class SegmentWorkerLifecycleTests(unittest.TestCase):
    def setUp(self):
        from PySide6.QtCore import QCoreApplication
        self.app = QCoreApplication.instance() or QCoreApplication([])
        from live_engine import LiveEngine
        self.LiveEngine = LiveEngine

    def _feed_peer_audio(self, live) -> None:
        sr, block_len = 48000, 4800
        for i in range(15):
            level = 0.03 if i % 3 == 0 else 0.3
            data = (np.full(block_len, level, dtype=np.float32) * 32767)
            live._on_loopback_pcm(data.astype(np.int16).tobytes(), sr)
            self.app.processEvents()
        live._on_loopback_pcm(b"\x00\x00" * int(sr * 1.4), sr)
        live._seg_queue.join()

    def _live(self):
        live = self.LiveEngine()
        translator = mock.Mock()
        translator.ready = True
        translator.send_peer_pcm = lambda *a, **k: True
        translator.last_send_error = ""
        live._translator = translator
        return live

    def test_shutdown_joins_segment_worker(self):
        before = len(_segment_threads())
        live = self._live()
        self._feed_peer_audio(live)
        self.assertIsNotNone(live._seg_worker)
        live.shutdown()
        self.assertIsNone(live._seg_worker)
        self.assertLessEqual(len(_segment_threads()), before)
        live.shutdown()  # idempotent
        live.shutdown()

    def test_worker_exits_when_engine_is_dropped(self):
        before = len(_segment_threads())
        live = self._live()
        self._feed_peer_audio(live)
        worker = live._seg_worker
        del live
        gc.collect()
        deadline = time.monotonic() + 5.0
        while worker.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(worker.is_alive(), "segment worker leaked after engine drop")
        self.assertLessEqual(len(_segment_threads()), before)

    def test_incoming_drain_exits_on_shutdown_and_drop(self):
        def drain_threads():
            return [t for t in threading.enumerate()
                    if t.name == "auraloom-incoming-drain"]

        before = len(drain_threads())
        live = self._live()
        live._start_incoming_drain()
        thread = live._incoming_drain_thread
        self.assertTrue(thread.is_alive())
        live._start_incoming_drain()  # single thread, not a second one
        self.assertIs(live._incoming_drain_thread, thread)
        live.shutdown()
        self.assertFalse(thread.is_alive(), "drain thread survived shutdown")

        live = self._live()
        live._start_incoming_drain()
        thread = live._incoming_drain_thread
        del live
        gc.collect()
        deadline = time.monotonic() + 5.0
        while thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(thread.is_alive(), "drain thread leaked after engine drop")
        self.assertLessEqual(len(drain_threads()), before)
