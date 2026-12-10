"""R-05: fallback playback must publish the queue/rate BEFORE stream start.

``LiveEngine._ensure_playback`` used to call ``stream.start()`` before the
resampled queue and ``_play_sr`` were published under ``_play_lock``. A
device callback that runs immediately after start then consumed source-rate
samples and accounted them at the source rate: ``played_ms`` was wrong
(e.g. 100 ms instead of 50 ms for 2400 samples at 48 kHz).

The fake stream calls the callback synchronously from ``start()`` - the
worst case PortAudio allows - and the open runs under a watchdog so a fix
that holds the lock during ``start()`` fails instead of hanging.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import types
import traceback
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (ROOT, os.path.join(ROOT, "app"),
              os.path.join(ROOT, "app", "qtapp")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SR_TTS = 24000
SR_DEV = 48000


def _format_stacks() -> str:
    names = {t.ident: t.name for t in threading.enumerate()}
    frames = dict(sys._current_frames())
    lines = []
    for ident, frame in frames.items():
        lines.append(f"--- thread {ident} ({names.get(ident, '?')})")
        try:
            lines.extend(traceback.format_stack(frame))
        except Exception:  # noqa: BLE001
            pass
    return "".join(lines)


class SyncStartStream:
    """Fake OutputStream: callback runs synchronously inside start()."""

    def __init__(self, rate, callback, frames):
        self.rate = int(rate)
        self.callback = callback
        self.frames = int(frames)
        self.started = False
        self.stopped = False
        self.closed = False
        self.stack_on_start = None
        self.last_out = None

    @property
    def active(self):
        return self.started and not self.stopped

    def start(self):
        self.started = True
        out = np.zeros((self.frames, 1), dtype=np.float32)
        self.callback(out, self.frames, None, None)
        self.last_out = out.copy()

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


class FakeSD(types.ModuleType):
    def __init__(self, open_rates=None):
        super().__init__("sounddevice")
        self.open_rates = None if open_rates is None else set(open_rates)
        self.streams: list[SyncStartStream] = []
        self.fail_create = False

    def OutputStream(self, **kwargs):
        rate = int(kwargs.get("samplerate") or 0)
        if self.fail_create or (self.open_rates is not None
                                 and rate not in self.open_rates):
            raise ValueError(f"Invalid sample rate {rate}")
        stream = SyncStartStream(rate, kwargs.get("callback"),
                                 kwargs.get("blocksize") or 1024)
        self.streams.append(stream)
        return stream


class PlaybackPublication(unittest.TestCase):
    def setUp(self):
        try:
            import live_engine  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.le = live_engine
        self.engine = live_engine.LiveEngine()
        self.engine._drain_play = lambda: None   # не плодим фоновые потоки

    def _install(self, fake):
        patcher = mock.patch.dict(sys.modules, {"sounddevice": fake})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _push(self, samples=2400, request_id="out-1", rate=SR_TTS):
        self.engine._play_sr = rate
        ledger = self.engine.metrics.ledger("playback_out", rate)
        chunk = np.ones(samples, dtype=np.float32) * 0.25
        self.engine._play_queue.push(chunk, request_id)
        ledger.note_push(request_id, samples)
        return ledger

    def _open_with_watchdog(self, timeout=5.0):
        box = {}

        def run():
            try:
                self.engine._ensure_playback()
                box["ok"] = True
            except Exception as exc:  # noqa: BLE001
                box["error"] = exc

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            self.fail("_ensure_playback завис (вероятно, start() под "
                      "замком):\n" + _format_stacks())
        if "error" in box:
            raise box["error"]

    def test_callback_right_after_start_counts_at_stream_rate(self):
        fake = FakeSD(open_rates={SR_DEV})
        self._install(fake)
        ledger = self._push(2400)
        self._open_with_watchdog()
        rec = ledger.request_snapshot("out-1")
        self.assertEqual(rec["total_samples_consumed"], 2400)
        # 2400 кадров на 48 кГц - это 50 мс, а не 100 мс (24 кГц).
        self.assertAlmostEqual(rec["played_ms"], 50.0, places=3)
        self.assertEqual(self.engine._play_sr, SR_DEV)

    def test_primary_choice_starts_and_records(self):
        fake = FakeSD(open_rates={SR_TTS})
        self._install(fake)
        ledger = self._push(1200)
        self._open_with_watchdog()
        self.assertEqual(self.engine._play_sr, SR_TTS)
        self.assertEqual(len(fake.streams), 1)
        self.assertTrue(fake.streams[0].started)
        self.assertEqual(ledger.request_snapshot("out-1")
                         ["total_samples_consumed"], 1200)

    def test_primary_fails_fallback_starts(self):
        fake = FakeSD(open_rates={SR_DEV})
        self._install(fake)
        ledger = self._push(2400)
        self._open_with_watchdog()
        self.assertEqual(self.engine._play_sr, SR_DEV)
        self.assertEqual(ledger.request_snapshot("out-1")
                         ["total_samples_consumed"], 2400)
        self.assertAlmostEqual(
            ledger.request_snapshot("out-1")["played_ms"], 50.0, places=3)

    def test_all_rates_fail_is_accounted_not_lost(self):
        fake = FakeSD(open_rates=set())
        self._install(fake)
        ledger = self._push(2400)
        self._open_with_watchdog()
        self.assertIsNone(self.engine._play_stream)
        self.assertFalse(self.engine._playing)
        self.assertTrue(self.engine._play_note)
        snap = ledger.snapshot()
        self.assertEqual(
            snap["totals"]["pushed"],
            snap["totals"]["consumed"] + snap["totals"]["dropped"]
            + snap["totals"]["discarded"] + snap["pending_samples"])

    def test_start_error_rolls_back_publication(self):
        fake = FakeSD(open_rates={SR_DEV})

        def bad_start():
            raise RuntimeError("device lost")

        original = fake.OutputStream

        def broken(**kwargs):
            stream = original(**kwargs)
            stream.start = bad_start
            return stream

        fake.OutputStream = broken
        self._install(fake)
        self._push(2400)
        self._open_with_watchdog()
        self.assertIsNone(self.engine._play_stream)
        self.assertFalse(self.engine._playing)

    def test_repeated_fallback_reopen_keeps_balance(self):
        fake = FakeSD(open_rates={SR_DEV})
        self._install(fake)
        for index in range(5):
            request_id = f"out-{index + 1}"
            ledger = self._push(2400, request_id=request_id)
            self._open_with_watchdog()
            rec = ledger.request_snapshot(request_id)
            self.assertEqual(rec["total_samples_consumed"], 2400)
            self.assertAlmostEqual(rec["played_ms"], 50.0, places=3)
            self.engine._clear_play()

    def test_chunk_set_and_order_unchanged(self):
        """PCM не меняется: та же последовательность, тот же порядок."""
        fake = FakeSD(open_rates={SR_DEV})
        self._install(fake)
        self.engine._play_sr = SR_TTS
        ledger = self.engine.metrics.ledger("playback_out", SR_TTS)
        first = np.full(100, 0.1, dtype=np.float32)
        second = np.full(100, 0.2, dtype=np.float32)
        self.engine._play_queue.clear()
        self.engine._play_queue.push(first, "out-1")
        self.engine._play_queue.push(second, "out-1")
        ledger.note_push("out-1", len(first))
        ledger.note_push("out-1", len(second))
        self._open_with_watchdog()
        out = fake.streams[0].last_out[:, 0]
        expected = np.concatenate([
            self.engine._resample(first, SR_TTS, SR_DEV),
            self.engine._resample(second, SR_TTS, SR_DEV)])
        np.testing.assert_allclose(out[:len(expected)], expected, atol=1e-6)
        np.testing.assert_allclose(out[len(expected):], 0.0, atol=1e-7)
        self.assertEqual(ledger.request_snapshot("out-1")
                         ["total_samples_consumed"], len(expected))

    def test_stop_during_open_does_not_hang(self):
        fake = FakeSD(open_rates={SR_DEV})
        self._install(fake)
        self._push(2400)
        opened = threading.Event()

        original = fake.OutputStream

        def slow(**kwargs):
            opened.set()
            time.sleep(0.05)
            return original(**kwargs)

        fake.OutputStream = slow
        closer = threading.Thread(target=self.engine._clear_play,
                                  daemon=True)
        opener = threading.Thread(target=self._open_with_watchdog,
                                  daemon=True)
        opener.start()
        opened.wait(2.0)
        closer.start()
        opener.join(5.0)
        closer.join(5.0)
        self.assertFalse(opener.is_alive(), "открытие зависло")
        self.assertFalse(closer.is_alive(), "очистка зависла")


if __name__ == "__main__":
    unittest.main()
