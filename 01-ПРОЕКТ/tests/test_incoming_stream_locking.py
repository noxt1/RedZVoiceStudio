"""P0-1: lock-order regression for the incoming fallback stream.

``_open_incoming_stream`` used to hold ``_incoming_lock`` while calling
``stream.stop()``.  PortAudio's stop waits for the device callback to return,
and ``_incoming_callback`` needs the same lock: opener holds the lock and
waits for the callback, callback waits for the lock.

The fake stream below models that contract deterministically: its callback
runs on its own thread and ``stop()`` joins that thread (with a bounded
timeout so a broken build fails the test instead of hanging the suite).  On
the old code ``stop_joined`` is False and the captured stacks show the
inversion; with the fix the stop happens outside the lock and the callback
finishes normally.
"""

import os
import sys
import threading
import time
import traceback
import types
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "app", "qtapp"))

SR = 48000


def _format_stacks() -> str:
    # Snapshot both maps first: threads can start/finish while we format.
    names = {t.ident: t.name for t in threading.enumerate()}
    frames = dict(sys._current_frames())
    lines = []
    for ident, frame in frames.items():
        lines.append(f"--- thread {ident} ({names.get(ident, '?')})")
        try:
            lines.extend(traceback.format_stack(frame))
        except Exception as exc:  # noqa: BLE001 - diagnostics must not raise
            lines.append(f"    <no stack: {type(exc).__name__}: {exc}>\n")
    return "".join(lines)


class InFlightStream:
    """Fake PortAudio output stream.

    The callback runs once on its own thread as soon as ``stop()`` asks for it
    (that is the callback that is in flight when the stream is stopped) and
    ``stop()`` joins it exactly like ``Pa_StopStream``.  A join timeout is
    recorded instead of hanging the test process.
    """

    def __init__(self, device, rate, callback, frames, timeout=2.0):
        self.device = device
        self.rate = int(rate)
        self.callback = callback
        self.frames = int(frames)
        self.timeout = float(timeout)
        self.active = True
        self.stop_calls = 0
        self.close_calls = 0
        self.stop_joined = None
        self.stack_on_timeout = None
        self._started = False
        self._go = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name=f"fake-callback-{self.rate}", daemon=True)

    def start(self):
        self.active = True
        self._started = True
        self._thread.start()

    def _run(self):
        self._go.wait(10.0)
        out = np.zeros((self.frames, 1), dtype=np.float32)
        try:
            self.callback(out, self.frames, None, None)
        except Exception:  # noqa: BLE001 - the real callback swallows its own
            pass

    def stop(self):
        self.stop_calls += 1
        if not self._started:
            self.active = False
            return
        self._go.set()
        self._thread.join(self.timeout)
        self.stop_joined = not self._thread.is_alive()
        if not self.stop_joined:
            self.stack_on_timeout = _format_stacks()
        self.active = False

    def close(self):
        self.close_calls += 1
        self.active = False


class FakeSD(types.ModuleType):
    def __init__(self, open_rates=None, default_rate=SR):
        super().__init__("sounddevice")
        self.default_rate = int(default_rate)
        self.open_rates = None if open_rates is None else set(open_rates)
        self.streams = []
        self.on_open = None
        self.fail_open = False

    def query_devices(self, device=None, kind=None):
        return {"name": "fake", "default_samplerate": self.default_rate}

    def check_output_settings(self, device=None, channels=1,
                              dtype="float32", samplerate=48000):
        if self.open_rates is not None and int(samplerate) not in \
                self.open_rates:
            raise ValueError(f"Invalid sample rate {samplerate}")

    def OutputStream(self, device=None, channels=1, samplerate=48000,
                     dtype="float32", blocksize=0, callback=None):
        if self.fail_open:
            raise RuntimeError("Invalid device")
        if self.on_open is not None:
            self.on_open()
        stream = InFlightStream(device, samplerate, callback,
                                frames=max(1, int(blocksize)))
        self.streams.append(stream)
        return stream


class IncomingLockOrderTests(unittest.TestCase):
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
        # The real headphone endpoint accepts 48 kHz in shared mode only.
        self.fake = FakeSD(open_rates={SR})
        patcher = mock.patch.dict(sys.modules, {"sounddevice": self.fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.engine = self._new_engine()
        diag = mock.Mock()
        dpatcher = mock.patch.object(self.le.app_diag, "get", return_value=diag)
        dpatcher.start()
        self.addCleanup(dpatcher.stop)

    def _new_engine(self):
        engine = self.le.LiveEngine()
        engine._monitor_idx = 28
        return engine

    def _cleanup_streams(self):
        for stream in self.fake.streams:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def _assert_no_lock_wait(self):
        bad = [s for s in self.fake.streams if s.stop_joined is False]
        if bad:
            self.fail("stream.stop() waited for a callback that needed "
                      "_incoming_lock (lock-order inversion).\n"
                      + (bad[0].stack_on_timeout or ""))

    # ---- 1. deterministic reproduction of the inversion -------------------
    def test_open_with_empty_queue_never_waits_under_lock(self):
        """The exact branch: queue empty between open and publishing."""
        for _ in range(100):
            self.engine._open_incoming_stream(28)
            self._assert_no_lock_wait()
            stream = self.fake.streams[-1]
            # The stream is never started if there is nothing to play, so no
            # stop() can ever wait for a callback under the lock.
            self.assertEqual(stream.stop_calls, 0)
            self.assertEqual(stream.close_calls, 1)
        self.assertIsNone(self.engine._incoming_stream)
        self.assertFalse(self.engine._incoming_playing)

    def test_queue_cleared_while_opening_production_path(self):
        """A concurrent clear empties the queue during the open."""
        for i in range(100):
            self.fake.on_open = self.engine._clear_incoming
            self.engine._emit_incoming_audio(
                np.full(2400, 0.1, dtype=np.float32), request_id=f"in-{i}")
            self.fake.on_open = None
            stream = self.fake.streams[-1]
            self.assertEqual(stream.stop_calls, 0)
            self.assertEqual(stream.close_calls, 1)
        self._assert_no_lock_wait()

    # ---- 2. normal lifecycle ---------------------------------------------
    def test_normal_stop(self):
        for i in range(20):
            self.engine._emit_incoming_audio(
                np.full(2400, 0.1, dtype=np.float32), request_id=f"in-{i}")
            self.assertTrue(self.engine._incoming_playing)
            stream = self.fake.streams[-1]
            self.engine._clear_incoming()
            self.assertTrue(stream.stop_joined, stream.stack_on_timeout)
            self.assertIsNone(self.engine._incoming_stream)
            self.assertFalse(self.engine._incoming_playing)

    # ---- 3. reopen with a full queue --------------------------------------
    def test_reopen_with_full_queue(self):
        for i in range(20):
            self.engine._emit_incoming_audio(
                np.full(2400, 0.1, dtype=np.float32), request_id=f"in-{i}")
            old = self.fake.streams[-1]
            self.engine._monitor_idx = 29 + (i % 2)
            self.engine._ensure_incoming_playback()
            self.assertTrue(old.stop_joined, old.stack_on_timeout)
            self.assertIsNotNone(self.engine._incoming_stream)
            self.assertEqual(self.engine._incoming_sr, SR)

    # ---- 4. reopen while a callback holds the lock ------------------------
    def test_reopen_while_callback_holds_lock(self):
        self.engine._emit_incoming_audio(
            np.full(2400, 0.1, dtype=np.float32), request_id="in-1")
        old = self.fake.streams[-1]
        for i in range(20):
            holding = threading.Event()
            release = threading.Event()

            def holder():
                with self.engine._incoming_lock:
                    holding.set()
                    release.wait(5.0)

            thread = threading.Thread(target=holder, daemon=True)
            thread.start()
            self.assertTrue(holding.wait(2.0))
            self.engine._monitor_idx = 30 + (i % 2)
            opener = threading.Thread(
                target=self.engine._ensure_incoming_playback, daemon=True)
            opener.start()
            time.sleep(0.005)
            release.set()
            opener.join(5.0)
            thread.join(5.0)
            self.assertFalse(opener.is_alive(),
                             "reopen hung while callback held lock")
        self.assertTrue(old.stop_joined, old.stack_on_timeout)

    # ---- 5. repeated reopen (stress >= 100) ------------------------------
    def test_repeated_reopen_100(self):
        for i in range(100):
            self.engine._monitor_idx = 28 + (i % 2)
            self.engine._emit_incoming_audio(
                np.full(2400, 0.1, dtype=np.float32), request_id=f"in-{i}")
            self.engine._ensure_incoming_playback()
        self._assert_no_lock_wait()

    # ---- 6. stop concurrent with push/cancel -----------------------------
    def test_stop_concurrent_with_push_and_cancel(self):
        errors = []

        def producer():
            try:
                for i in range(200):
                    self.engine._emit_incoming_audio(
                        np.full(240, 0.1, dtype=np.float32),
                        request_id=f"in-p-{i % 5}")
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        def canceller():
            try:
                for _ in range(100):
                    self.engine._clear_incoming()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=producer, daemon=True),
                   threading.Thread(target=canceller, daemon=True)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(20.0)
            self.assertFalse(thread.is_alive(), "thread hung")
        self.assertEqual(errors, [])
        self._assert_no_lock_wait()

    # ---- 7. new device open error ----------------------------------------
    def test_new_device_open_error_keeps_queue_and_recovers(self):
        for i in range(20):
            self.engine._emit_incoming_audio(
                np.full(2400, 0.1, dtype=np.float32), request_id=f"in-{i}")
            self.fake.fail_open = True
            self.engine._monitor_idx = 29 + (i % 2)
            self.engine._ensure_incoming_playback()
            self.assertIsNone(self.engine._incoming_stream)
            self.assertGreater(self.engine._incoming_retry_at, 0.0)
            self.assertTrue(self.engine._incoming_q)
            self.fake.fail_open = False
            self.engine._incoming_retry_at = 0.0
            self.engine._ensure_incoming_playback()
            self.assertIsNotNone(self.engine._incoming_stream)

    # ---- 8. endpoint loss recovery ---------------------------------------
    def test_endpoint_loss_recovery(self):
        for _ in range(20):
            self.engine._emit_incoming_audio(
                np.full(2400, 0.1, dtype=np.float32), request_id="in-1")
            old = self.fake.streams[-1]
            old.active = False
            self.engine._ensure_incoming_playback()
            self.assertTrue(old.stop_joined, old.stack_on_timeout)
            self.assertIsNotNone(self.engine._incoming_stream)
            self.assertIsNot(self.engine._incoming_stream, old)

    # ---- 9. restart after error ------------------------------------------
    def test_restart_after_error(self):
        for i in range(20):
            self.engine._clear_incoming()
            self.fake.open_rates = set()
            self.engine._emit_incoming_audio(
                np.full(2400, 0.1, dtype=np.float32), request_id=f"in-{i}")
            self.assertIsNone(self.engine._incoming_stream)
            self.fake.open_rates = {SR}
            self.engine._incoming_retry_at = 0.0
            self.engine._ensure_incoming_playback()
            self.assertIsNotNone(self.engine._incoming_stream)

    # ---- 10. fast start-stop-reopen (stress >= 100) ----------------------
    def test_fast_start_stop_reopen_100(self):
        for i in range(100):
            self.engine._emit_incoming_audio(
                np.full(480, 0.1, dtype=np.float32), request_id=f"in-f-{i}")
            self.engine._clear_incoming()
        self._assert_no_lock_wait()
        self.assertIsNone(self.engine._incoming_stream)

    # ---- 11. multi-thread contention -------------------------------------
    def test_multithread_contention(self):
        errors = []

        def emitter(k):
            try:
                for i in range(60):
                    self.engine._monitor_idx = 28 + (i % 3)
                    self.engine._emit_incoming_audio(
                        np.full(240, 0.1, dtype=np.float32),
                        request_id=f"in-t{k}-{i % 4}")
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=emitter, args=(k,), daemon=True)
                   for k in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30.0)
            self.assertFalse(thread.is_alive(), "thread hung")
        self.assertEqual(errors, [])
        self._assert_no_lock_wait()

    # ---- 12. callback already waiting when stop is requested -------------
    def test_callback_waiting_when_stop_requested(self):
        """The callback is blocked on the lock while stop() is requested."""
        self.engine._incoming_q.clear()
        self.engine._incoming_q.append(np.ones(4800, dtype=np.float32))
        self.engine.metrics.ledger(
            "incoming_out", SR).note_push("in-1", 4800)
        # Pre-take the lock so the fake callback is guaranteed to be waiting.
        self.engine._incoming_lock.acquire()
        result = {}

        def opener():
            self.engine._open_incoming_stream(28)
            result["done"] = True

        thread = threading.Thread(target=opener, daemon=True)
        # Release the lock right after the opener thread starts: the stream's
        # callback thread is already waiting for it inside callback().
        thread.start()
        time.sleep(0.1)
        self.engine._incoming_lock.release()
        thread.join(10.0)
        self.assertFalse(thread.is_alive(), "open hung")
        self.assertTrue(result.get("done"))
        self._assert_no_lock_wait()

    def tearDown(self):
        try:
            self.engine._clear_incoming()
        except Exception:
            pass
        for timer in (self.engine._duck_timer, self.engine._watchdog):
            try:
                timer.stop()
            except Exception:
                pass
        self._cleanup_streams()


if __name__ == "__main__":
    unittest.main()
