"""D-RT-2: гонка teardown при stop().

Инвариант: после stop() ни один колбэк/продюсер не добавляет сэмплы в
закрывающийся жизненный цикл; остаток получает определённую атрибуцию
(discarded, никогда не played), а не unattributed.
"""
import os
import sys
import threading
import time
import types
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "app", "qtapp"))

import mic_bridge  # noqa: E402

SR = 48000


class FakeStream:
    def __init__(self, on_stop=None, close_error=False):
        self.on_stop = on_stop
        self.close_error = close_error
        self.active = True
        self.stop_calls = 0
        self.close_calls = 0

    def start(self):
        self.active = True

    def stop(self):
        self.stop_calls += 1
        if self.on_stop is not None:
            callback, self.on_stop = self.on_stop, None
            callback()
        self.active = False

    def close(self):
        self.close_calls += 1
        self.active = False
        if self.close_error:
            raise RuntimeError("close boom")


class FakeInputStream(FakeStream):
    pass


class FakeOutputStream(FakeStream):
    def __init__(self, callback=None, on_stop=None):
        super().__init__(on_stop=on_stop)
        self.callback = callback


class FakeSD(types.ModuleType):
    """Минимальный sounddevice для MicBridge.start/stop."""

    def __init__(self):
        super().__init__("sounddevice")
        self.streams = []
        self.InputStream = self._input_stream
        self.OutputStream = self._output_stream

    def _input_stream(self, samplerate=SR, channels=1, dtype="float32",
                      blocksize=0, callback=None, device=None):
        stream = FakeInputStream()
        self.streams.append(stream)
        return stream

    def _output_stream(self, samplerate=SR, channels=1, dtype="float32",
                       blocksize=0, callback=None, device=None):
        stream = FakeOutputStream(callback=callback)
        self.streams.append(stream)
        return stream


def _records(ledger):
    return ledger.snapshot(limit=100000)["requests"]


def assert_invariants(testcase, ledger):
    records = _records(ledger)
    pushed = sum(r["total_samples_pushed"] for r in records)
    consumed = sum(r["total_samples_consumed"] for r in records)
    dropped = sum(r["total_samples_dropped"] for r in records)
    discarded = sum(r["total_samples_discarded"] for r in records)
    buffered = sum(r["buffered_samples"] for r in records)
    testcase.assertEqual(pushed, consumed + dropped + discarded + buffered,
                         f"баланс {ledger.name} нарушен")
    testcase.assertEqual(ledger.unattributed_samples, 0,
                         f"unattributed в {ledger.name}")
    testcase.assertEqual(ledger.metadata_mismatches, 0)
    for rec in records:
        testcase.assertEqual(
            rec["total_samples_pushed"],
            rec["total_samples_consumed"] + rec["buffered_samples"]
            + rec["total_samples_dropped"] + rec["total_samples_discarded"],
            f"баланс записи {rec['request_id']}")
        if rec["sample_rate"]:
            testcase.assertAlmostEqual(
                rec["played_ms"],
                rec["total_samples_consumed"] * 1000.0 / rec["sample_rate"],
                places=2)
    return records


class TeardownTests(unittest.TestCase):
    def _bridge(self, monitor=None):
        with mock.patch.object(mic_bridge, "pick_sample_rate",
                               return_value=SR):
            bridge = mic_bridge.MicBridge(
                None, None, mic_gain=0.0, monitor_device=monitor)
        bridge.running = True
        bridge._mon_tried = True
        if monitor is not None:
            bridge._mon_sr = SR
        return bridge

    def _attach(self, bridge, out_cb=None, mon_cb=None, close_error=False):
        bridge._in = FakeStream()
        bridge._out = FakeStream(on_stop=out_cb,
                                 close_error=close_error)
        if bridge.monitor_device is not None:
            bridge._mon = FakeStream(on_stop=mon_cb,
                                     close_error=close_error)

    def test_stop_waits_for_callback_then_discards_rest(self):
        bridge = self._bridge()
        out = np.zeros((1024, 1), dtype=np.float32)

        def in_flight_callback():
            bridge._mix_out(out, 1024)

        self._attach(bridge, out_cb=in_flight_callback)
        bridge.push_pcm(np.ones(2000, dtype=np.float32), SR,
                        request_id="out-1")
        bridge.stop()
        rec = bridge.metrics.ledger("cable_out").request_snapshot("out-1")
        self.assertEqual(rec["total_samples_consumed"], 1024)
        self.assertEqual(rec["total_samples_discarded"], 976)
        self.assertEqual(rec["buffered_samples"], 0)
        self.assertEqual(rec["terminal_state"], "cancelled")
        self.assertEqual(rec["cancel_reason"], "bridge_stop")
        assert_invariants(self, bridge.metrics.ledger("cable_out"))

    def test_stop_with_empty_queue(self):
        bridge = self._bridge()
        self._attach(bridge)
        bridge.stop()
        self.assertFalse(bridge.running)
        assert_invariants(self, bridge.metrics.ledger("cable_out"))

    def test_stop_several_sinks(self):
        bridge = self._bridge(monitor=7)
        cable_out = np.zeros((1024, 1), dtype=np.float32)
        mon_out = np.zeros((1024, 1), dtype=np.float32)
        self._attach(
            bridge,
            out_cb=lambda: bridge._mix_out(cable_out, 1024),
            mon_cb=lambda: bridge._mix_mon(mon_out))
        bridge.push_pcm(np.ones(2000, dtype=np.float32), SR,
                        request_id="out-1")
        bridge.push_incoming_pcm(np.ones(1500, dtype=np.float32), SR,
                                 request_id="in-1")
        bridge.stop()
        for name in ("cable_out", "monitor_out"):
            assert_invariants(self, bridge.metrics.ledger(name))

    def test_stop_during_active_callback(self):
        bridge = self._bridge()
        stop_called = threading.Event()
        callback_done = threading.Event()
        out = np.zeros((1024, 1), dtype=np.float32)

        def fake_portaudio_stop():
            # Как PortAudio: stop ждёт активный колбэк.
            stop_called.set()
            self.assertTrue(callback_done.wait(2.0))

        def callback_thread():
            self.assertTrue(stop_called.wait(2.0))
            bridge._mix_out(out, 1024)
            callback_done.set()

        self._attach(bridge, out_cb=fake_portaudio_stop)
        bridge.push_pcm(np.ones(2000, dtype=np.float32), SR,
                        request_id="out-1")
        thread = threading.Thread(target=callback_thread)
        thread.start()
        bridge.stop()
        thread.join(timeout=2)
        rec = bridge.metrics.ledger("cable_out").request_snapshot("out-1")
        self.assertEqual(rec["total_samples_consumed"], 1024)
        self.assertEqual(rec["terminal_state"], "cancelled")
        assert_invariants(self, bridge.metrics.ledger("cable_out"))

    def test_stop_concurrent_with_push(self):
        bridge = self._bridge()
        self._attach(bridge)
        accepted = []
        stop_push = threading.Event()

        def producer():
            for index in range(200):
                ok = bridge.push_pcm(
                    np.ones(100, dtype=np.float32), SR,
                    request_id=f"out-{index}")
                if ok:
                    accepted.append(index)
                else:
                    break
            stop_push.set()

        thread = threading.Thread(target=producer)
        thread.start()
        time.sleep(0.01)
        bridge.stop()
        thread.join(timeout=5)
        self.assertTrue(stop_push.is_set())
        ledger = bridge.metrics.ledger("cable_out")
        records = assert_invariants(self, ledger)
        total_pushed = sum(r["total_samples_pushed"] for r in records)
        self.assertEqual(total_pushed, len(accepted) * 100)

    def test_repeated_stop(self):
        bridge = self._bridge()
        self._attach(bridge)
        bridge.push_pcm(np.ones(500, dtype=np.float32), SR,
                        request_id="out-1")
        bridge.stop()
        before = bridge.metrics.ledger("cable_out").request_snapshot("out-1")
        bridge.stop()
        after = bridge.metrics.ledger("cable_out").request_snapshot("out-1")
        self.assertEqual(before["total_samples_discarded"],
                         after["total_samples_discarded"])
        assert_invariants(self, bridge.metrics.ledger("cable_out"))

    def test_close_exception_does_not_skip_cancel(self):
        bridge = self._bridge()
        self._attach(bridge, close_error=True)
        bridge.push_pcm(np.ones(1500, dtype=np.float32), SR,
                        request_id="out-1")
        bridge.stop()          # close() бросает, но stop() не падает
        rec = bridge.metrics.ledger("cable_out").request_snapshot("out-1")
        self.assertEqual(rec["terminal_state"], "cancelled")
        self.assertEqual(rec["total_samples_discarded"], 1500)
        assert_invariants(self, bridge.metrics.ledger("cable_out"))

    def test_cancel_concurrent_with_stop(self):
        bridge = self._bridge()
        self._attach(bridge)
        bridge.push_pcm(np.ones(3000, dtype=np.float32), SR,
                        request_id="out-1")

        def canceller():
            bridge.clear_stream()

        thread = threading.Thread(target=canceller)
        thread.start()
        bridge.stop()
        thread.join(timeout=2)
        rec = bridge.metrics.ledger("cable_out").request_snapshot("out-1")
        self.assertIn(rec["terminal_state"], ("cancelled",))
        assert_invariants(self, bridge.metrics.ledger("cable_out"))

    def test_start_stop_start_creates_fresh_lifecycle(self):
        fake = FakeSD()
        bridge = self._bridge()
        with mock.patch.dict(sys.modules, {"sounddevice": fake}):
            bridge.start()
            self.assertTrue(bridge.running)
            bridge.push_pcm(np.ones(800, dtype=np.float32), SR,
                            request_id="out-1")
            out = np.zeros((256, 1), dtype=np.float32)
            bridge._out_callback(out, 256, None, None)
            bridge.stop()
            self.assertFalse(bridge.running)
            bridge.start()
            self.assertTrue(bridge.running)
            bridge.push_pcm(np.ones(400, dtype=np.float32), SR,
                            request_id="out-2")
            bridge.stop()
        ledger = bridge.metrics.ledger("cable_out")
        rec1 = ledger.request_snapshot("out-1")
        rec2 = ledger.request_snapshot("out-2")
        self.assertEqual(rec1["terminal_state"], "cancelled")
        self.assertEqual(rec2["terminal_state"], "cancelled")
        self.assertEqual(rec1["total_samples_consumed"], 256)
        assert_invariants(self, ledger)

    def test_many_stop_cycles(self):
        for cycle in range(30):
            bridge = self._bridge(monitor=7)
            cable_out = np.zeros((512, 1), dtype=np.float32)
            mon_out = np.zeros((512, 1), dtype=np.float32)
            self._attach(
                bridge,
                out_cb=lambda b=bridge, o=cable_out: b._mix_out(o, 512),
                mon_cb=lambda b=bridge, o=mon_out: b._mix_mon(o))
            bridge.push_pcm(np.ones(700, dtype=np.float32), SR,
                            request_id=f"out-{cycle}")
            bridge.push_incoming_pcm(np.ones(600, dtype=np.float32), SR,
                                     request_id=f"in-{cycle}")
            bridge.stop()
            for name in ("cable_out", "monitor_out"):
                assert_invariants(self, bridge.metrics.ledger(name))


class PlaybackTrimAccounting(unittest.TestCase):
    """Открытие fallback-выхода не удалось: обрезка очереди учитывается."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            import live_engine  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет PySide6: {exc}")
        cls.le = live_engine

    def test_trim_after_open_failure_is_dropped_in_ledger(self):
        import playback_metrics as pm
        fake = types.ModuleType("sounddevice")

        def fail(**kwargs):
            raise RuntimeError("no output device")

        fake.OutputStream = fail
        dummy = types.SimpleNamespace()
        dummy._play_lock = threading.Lock()
        dummy._play_queue = self.le.audio_queue.BoundedPcmQueue(
            "playback_out", 60000.0, SR)
        for _ in range(30):                              # 30 с
            dummy._play_queue.push(np.ones(SR, dtype=np.float32), "out-1")
        dummy._play_sr = SR
        dummy._playing = False
        dummy._out_idx = None
        dummy._play_note = ""
        dummy._playback_op = ""
        dummy.metrics = pm.PlaybackMetrics()
        ledger = dummy.metrics.ledger("playback_out", SR)
        for chunk in dummy._play_queue:
            ledger.note_push("out-1", len(chunk))
        dummy._log_play = lambda text: None
        dummy._diag_audio_ok = lambda *args, **kwargs: None
        dummy._resample = lambda data, src, dst: data
        dummy.PLAYBACK_RATES = self.le.LiveEngine.PLAYBACK_RATES
        with mock.patch.dict(sys.modules, {"sounddevice": fake}):
            self.le.LiveEngine._ensure_playback(dummy)
        queued = sum(len(chunk) for chunk in dummy._play_queue)
        self.assertLessEqual(queued, self.le.lc.SR_TTS * 20)
        rec = ledger.request_snapshot("out-1")
        self.assertEqual(rec["total_samples_dropped"], 30 * SR - queued)
        self.assertEqual(rec["buffered_samples"], queued)
        self.assertEqual(ledger.snapshot()["pending_samples"], queued)
        assert_invariants(self, ledger)


if __name__ == "__main__":
    unittest.main()
