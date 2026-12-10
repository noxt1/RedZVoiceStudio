"""MicBridge lifecycle: rollback on failure at every step, no leaks, restart.

Failure injection points: before backend, after input stream, after output
stream, after input start, after output start, during monitor open, right after
start. Each case checks that every created stream is stopped and closed, the
state is FAILED (never a false RUNNING), the original exception is preserved,
and a restart works.
"""

from __future__ import annotations

import os
import sys
import types
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))

import mic_bridge  # noqa: E402


class FakeStream:
    def __init__(self, name: str = "s", fail_start: bool = False) -> None:
        self.name = name
        self.fail_start = fail_start
        self.started = False
        self.stopped = False
        self.closed = False

    def start(self) -> None:
        if self.fail_start:
            raise RuntimeError(f"{self.name}: устройство занято")
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def close(self) -> None:
        self.closed = True


class FakeSD:
    def __init__(self, fail_input_ctor=False, fail_output_ctor=False,
                 fail_input_start=False, fail_output_start=False,
                 fail_monitor_ctor=False):
        self.fail_input_ctor = fail_input_ctor
        self.fail_output_ctor = fail_output_ctor
        self.fail_input_start = fail_input_start
        self.fail_output_start = fail_output_start
        self.fail_monitor_ctor = fail_monitor_ctor
        self.streams: list[FakeStream] = []

    def InputStream(self, **kwargs):
        if self.fail_input_ctor:
            raise RuntimeError("нет входного устройства")
        stream = FakeStream("in", self.fail_input_start)
        self.streams.append(stream)
        return stream

    def OutputStream(self, **kwargs):
        if kwargs.get("device") is not None and self.fail_monitor_ctor:
            raise RuntimeError("нет устройства наушников")
        if kwargs.get("device") is None and self.fail_output_ctor:
            raise RuntimeError("нет выходного устройства")
        name = "mon" if kwargs.get("device") is not None else "out"
        stream = FakeStream(name, self.fail_output_start)
        self.streams.append(stream)
        return stream

    def query_devices(self, device):
        return {"name": f"device-{device}"}


class MicBridgeLifecycleTests(unittest.TestCase):
    def _bridge(self, fake_sd, monitor=None):
        patcher = mock.patch.dict(sys.modules, {"sounddevice": fake_sd})
        patcher.start()
        self.addCleanup(patcher.stop)
        rate = mock.patch.object(mic_bridge, "pick_sample_rate",
                                 return_value=48000)
        rate.start()
        self.addCleanup(rate.stop)
        return mic_bridge.MicBridge(
            mic_device=None, render_device=None, mic_gain=0.0,
            monitor_device=monitor, monitor_gain=1.0)

    def _assert_rolled_back(self, bridge, fake_sd):
        self.assertEqual(bridge.state, mic_bridge.STATE_FAILED)
        self.assertFalse(bridge.running)
        self.assertTrue(bridge.start_error)
        self.assertIsNone(bridge._in)
        self.assertIsNone(bridge._out)
        self.assertIsNone(bridge._mon)
        for stream in fake_sd.streams:
            self.assertTrue(stream.closed,
                            f"поток {stream.name} не закрыт после ошибки")
            if stream.started:
                self.assertTrue(stream.stopped,
                                f"запущенный поток {stream.name} не остановлен")

    def _assert_restart_works(self, bridge, fake_sd):
        # После отката повторный старт должен работать.
        fake_sd.fail_input_ctor = fake_sd.fail_output_ctor = False
        fake_sd.fail_input_start = fake_sd.fail_output_start = False
        bridge.start()
        self.assertEqual(bridge.state, mic_bridge.STATE_RUNNING)
        self.assertTrue(bridge.running)
        bridge.stop()
        self.assertEqual(bridge.state, mic_bridge.STATE_STOPPED)
        for stream in fake_sd.streams:
            self.assertTrue(stream.closed)

    def test_failure_before_backend(self):
        fake = FakeSD(fail_input_ctor=True)
        bridge = self._bridge(fake)
        with self.assertRaises(RuntimeError):
            bridge.start()
        self._assert_rolled_back(bridge, fake)
        self._assert_restart_works(bridge, fake)

    def test_failure_after_input_stream(self):
        fake = FakeSD(fail_output_ctor=True)
        bridge = self._bridge(fake)
        with self.assertRaises(RuntimeError):
            bridge.start()
        self._assert_rolled_back(bridge, fake)
        self._assert_restart_works(bridge, fake)

    def test_failure_after_input_start(self):
        fake = FakeSD(fail_output_start=True)
        bridge = self._bridge(fake)
        with self.assertRaises(RuntimeError):
            bridge.start()
        self._assert_rolled_back(bridge, fake)
        self._assert_restart_works(bridge, fake)

    def test_failure_input_start(self):
        fake = FakeSD(fail_input_start=True)
        bridge = self._bridge(fake)
        with self.assertRaises(RuntimeError):
            bridge.start()
        self._assert_rolled_back(bridge, fake)
        self._assert_restart_works(bridge, fake)

    def test_failure_during_monitor_open(self):
        fake = FakeSD(fail_monitor_ctor=True)
        bridge = self._bridge(fake, monitor=5)
        # _open_monitor сам не бросает: он пробует все частоты и пишет ошибку.
        bridge.start()
        self.assertEqual(bridge.state, mic_bridge.STATE_RUNNING)
        self.assertIsNone(bridge._mon)
        self.assertIn("наушники не открылись", bridge.monitor_error)
        bridge.stop()
        self.assertEqual(bridge.state, mic_bridge.STATE_STOPPED)

    def test_failure_right_after_start_rolls_back_monitor(self):
        fake = FakeSD()
        bridge = self._bridge(fake, monitor=5)
        created = {}

        def broken_open():
            stream = FakeStream("mon")
            fake.streams.append(stream)
            bridge._mon = stream
            created["mon"] = stream
            raise RuntimeError("сбой после открытия монитора")

        bridge._open_monitor = broken_open
        with self.assertRaises(RuntimeError):
            bridge.start()
        self._assert_rolled_back(bridge, fake)
        self.assertTrue(created["mon"].closed)
        self.assertEqual(bridge.state, mic_bridge.STATE_FAILED)

    def test_first_callback_error_is_contained(self):
        fake = FakeSD()
        bridge = self._bridge(fake)
        bridge.start()
        outdata = np.ones((64, 1), dtype=np.float32)

        def boom(out, frames):
            raise RuntimeError("ошибка микширования")

        with mock.patch.object(bridge, "_mix_out", boom):
            bridge._out_callback(outdata, 64, None, None)
        self.assertTrue(np.all(outdata == 0.0), "выход не заглушён")
        self.assertEqual(bridge.state, mic_bridge.STATE_RUNNING)
        bridge.stop()

    def test_ensure_alive_race_stops_fresh_stream_outside_lock(self):
        """R-04: stop() свежего потока не под _lock, даже в гонке с stop()."""
        fake = FakeSD()
        bridge = self._bridge(fake)
        bridge.start()
        locked_seen = []

        class Fresh(FakeStream):
            def stop(inner):
                locked_seen.append(bridge._lock.locked())
                super().stop()

        fake.OutputStream = lambda **kwargs: Fresh("fresh")
        bridge._closing = True      # stop() прошёл, пока поток открывался
        note = bridge.ensure_alive()
        self.assertEqual(note, "выход закрыт")
        self.assertEqual(locked_seen, [False],
                         "fresh.stop() вызван под _lock (R-04)")
        bridge.stop()

    def test_idempotent_start_and_stop(self):
        fake = FakeSD()
        bridge = self._bridge(fake)
        bridge.start()
        count = len(fake.streams)
        bridge.start()
        self.assertEqual(len(fake.streams), count, "start не идемпотентен")
        bridge.stop()
        bridge.stop()
        self.assertEqual(bridge.state, mic_bridge.STATE_STOPPED)
        for stream in fake.streams:
            self.assertTrue(stream.closed)

    def test_original_exception_preserved_and_cleanup_errors_separate(self):
        class BadClose(FakeStream):
            def close(self):
                raise OSError("close сломался")

        fake = FakeSD(fail_output_start=True)
        original = fake.InputStream

        def input_stream(**kwargs):
            stream = BadClose("in")
            fake.streams.append(stream)
            return stream

        fake.InputStream = input_stream
        bridge = self._bridge(fake)
        try:
            with self.assertRaises(RuntimeError) as ctx:
                bridge.start()
            self.assertIn("устройство занято", str(ctx.exception))
            self.assertTrue(any("close" in err
                                for err in bridge.cleanup_errors))
            self.assertIn("RuntimeError", bridge.start_error)
        finally:
            fake.InputStream = original


if __name__ == "__main__":
    unittest.main()
