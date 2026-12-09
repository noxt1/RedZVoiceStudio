"""R-04: lock-order regression for ``MicBridge._open_monitor``.

The ``_closing`` branch used to hold ``MicBridge._lock`` while calling
``stream.stop()`` on the freshly started monitor stream. PortAudio's stop
waits for the device callback to return, and ``_mix_mon`` needs the same
lock: opener holds the lock and waits for the callback, callback waits for
the lock. The fake stream below joins its callback thread exactly like
PortAudio (with a bounded timeout, so a broken build fails instead of
hanging the suite) and records the stacks when the join times out.
"""

from __future__ import annotations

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

SR = 48000


def _format_stacks() -> str:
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


class FakeMonitorStream:
    """Fake PortAudio output stream for the monitor sink."""

    def __init__(self, device, rate, callback, frames, timeout=2.0):
        self.device = device
        self.rate = int(rate)
        self.callback = callback
        self.frames = int(frames)
        self.timeout = float(timeout)
        self.active = True
        self.fail_start = False
        self.stop_calls = 0
        self.close_calls = 0
        self.stop_joined = None
        self.stack_on_timeout = None
        self._started = False
        self._go = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name=f"fake-mon-callback-{self.rate}",
            daemon=True)

    def start(self):
        if self.fail_start:
            raise RuntimeError("start failed")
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
    def __init__(self):
        super().__init__("sounddevice")
        self.streams: list[FakeMonitorStream] = []
        self.frames = 128
        self.fail_start = False

    def query_devices(self, device=None, kind=None):
        return {"name": "fake monitor", "default_samplerate": SR}

    def OutputStream(self, **kwargs):
        stream = FakeMonitorStream(kwargs.get("device"),
                                    kwargs.get("samplerate"),
                                    kwargs.get("callback"), self.frames)
        stream.fail_start = self.fail_start
        self.streams.append(stream)
        return stream


class MonitorLockOrder(unittest.TestCase):
    def setUp(self):
        import mic_bridge
        self.mb = mic_bridge
        with mock.patch.object(mic_bridge, "pick_sample_rate",
                               return_value=SR):
            self.bridge = mic_bridge.MicBridge(
                None, None, mic_gain=0.0, monitor_device=1,
                monitor_gain=1.0)
        self.bridge._mon_tried = False

    def _install(self, fake):
        patcher = mock.patch.dict(sys.modules, {"sounddevice": fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def test_closing_branch_never_stops_stream_under_lock(self):
        """stop() во время открытия не должен ждать колбэк под замком."""
        fake = self._install(FakeSD())
        with self.bridge._lock:
            self.bridge._closing = True
        self.bridge._open_monitor()
        self.assertTrue(fake.streams, "поток монитора не создавался")
        stream = fake.streams[-1]
        self.assertTrue(
            stream.stop_joined,
            "stop() ждал колбэк, пока держался MicBridge._lock:\n"
            + str(stream.stack_on_timeout))
        self.assertIsNone(self.bridge._mon)

    def test_stop_during_callback_does_not_deadlock(self):
        fake = self._install(FakeSD())
        self.bridge._open_monitor()
        self.assertIsNotNone(self.bridge._mon)
        done = threading.Event()

        def stop():
            self.bridge.stop()
            done.set()

        thread = threading.Thread(target=stop, daemon=True)
        thread.start()
        self.assertTrue(done.wait(5.0), "stop() завис в колбэке")
        stream = fake.streams[-1]
        self.assertTrue(stream.stop_joined, stream.stack_on_timeout)
        self.assertFalse(self.bridge.running)

    def test_repeated_open_callback_stop_reopen_cycles(self):
        fake = self._install(FakeSD())
        for _ in range(10):
            self.bridge._closing = False
            self.bridge._open_monitor()
            self.bridge.stop()
        self.assertTrue(fake.streams)
        for stream in fake.streams:
            self.assertTrue(stream.stop_joined, stream.stack_on_timeout)

    def test_exception_at_new_stream_start_is_survived(self):
        fake = self._install(FakeSD())
        fake.fail_start = True
        self.bridge._open_monitor()
        self.assertIsNone(self.bridge._mon)
        self.assertTrue(self.bridge.monitor_error)
        self.assertTrue(self.bridge._mon_tried)

    def test_cancel_and_shutdown_keep_balance(self):
        fake = self._install(FakeSD())
        self.bridge._open_monitor()
        self.assertIsNotNone(self.bridge._mon)
        self.bridge.push_incoming_pcm(
            np.ones(500, dtype=np.float32), SR, request_id="in-1")
        self.bridge.stop()
        ledger = self.bridge.metrics.ledger("monitor_out")
        snap = ledger.snapshot()
        self.assertEqual(snap["unattributed_samples"], 0)
        self.assertEqual(
            snap["totals"]["pushed"],
            snap["totals"]["consumed"] + snap["totals"]["dropped"]
            + snap["totals"]["discarded"] + snap["pending_samples"])
        self.assertTrue(fake.streams)


if __name__ == "__main__":
    unittest.main()
