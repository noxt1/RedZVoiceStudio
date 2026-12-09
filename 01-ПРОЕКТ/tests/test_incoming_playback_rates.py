"""D-RT-1: входящий выход договаривается о частоте с устройством.

Источник PCM всегда 24 кГц (lc.SR_TTS); поток открывается на реально
поддерживаемой устройством частоте, очередь ресемплится туда без потери
длительности, порядка и атрибуции. Здесь всё проверяется на фейковом
аудиостеке: настоящий device-прогон делается отдельно на железе.
"""
import os
import sys
import threading
import types
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "app", "qtapp"))


class FakePortAudioError(Exception):
    pass


class FakeStream:
    def __init__(self, device, rate, callback):
        self.device = device
        self.rate = rate
        self.callback = callback
        self.active = False
        self.stopped = 0
        self.closed = 0

    def start(self):
        self.active = True

    def stop(self):
        self.stopped += 1
        self.active = False

    def close(self):
        self.closed += 1
        self.active = False


class FakeSD(types.ModuleType):
    """Минимальный sounddevice: какие частоты устройство принимает."""

    def __init__(self, default_rate=48000, open_rates=None,
                 check_rates=None):
        super().__init__("sounddevice")
        self.default_rate = int(default_rate)
        self.open_rates = None if open_rates is None else set(open_rates)
        self.check_rates = None if check_rates is None else set(check_rates)
        self.attempts = []
        self.streams = []
        self.OutputStream = self._output_stream

    def query_devices(self, device=None, kind=None):
        return {"name": "fake", "default_samplerate": self.default_rate}

    def check_output_settings(self, device=None, channels=1,
                              dtype="float32", samplerate=48000):
        if self.check_rates is not None and int(samplerate) not in \
                self.check_rates:
            raise FakePortAudioError(f"Invalid sample rate {samplerate}")

    def _output_stream(self, device=None, channels=1, samplerate=48000,
                       dtype="float32", blocksize=0, callback=None):
        rate = int(samplerate)
        self.attempts.append((device, rate))
        if self.open_rates is not None and rate not in self.open_rates:
            raise FakePortAudioError(f"Invalid sample rate {rate}")
        stream = FakeStream(device, rate, callback)
        self.streams.append(stream)
        return stream


class IncomingPlaybackRateTests(unittest.TestCase):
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
        self.fake = FakeSD()
        self._sd_patch = mock.patch.dict(
            sys.modules, {"sounddevice": self.fake})
        self._sd_patch.start()
        self.addCleanup(self._sd_patch.stop)
        self.engine = self.le.LiveEngine()
        self.engine._monitor_idx = 28
        self.diag = mock.Mock()
        self._diag_patch = mock.patch.object(
            self.le.app_diag, "get", return_value=self.diag)
        self._diag_patch.start()
        self.addCleanup(self._diag_patch.stop)
        self.addCleanup(self._shutdown)

    def _shutdown(self):
        try:
            self.engine._clear_incoming()
        except Exception:
            pass
        for timer in (self.engine._duck_timer, self.engine._watchdog):
            try:
                timer.stop()
            except Exception:
                pass

    def _emit(self, samples=2400, rid="in-1", sr=24000):
        pcm = np.full(samples, 0.1, dtype=np.float32)
        self.engine._emit_incoming_audio(pcm, request_id=rid)

    def _emit_array(self, data, rid="in-1"):
        self.engine._emit_incoming_audio(
            np.asarray(data, dtype=np.float32), request_id=rid)

    def _ledger(self):
        return self.engine.metrics.ledger("incoming_out")

    def test_accepts_source_rate_24k(self):
        self.fake.open_rates = {24000}
        self._emit(2400)
        self.assertEqual(self.fake.attempts, [(28, 24000)])
        self.assertEqual(self.engine._incoming_sr, 24000)
        self.assertEqual(self.engine._incoming_dev, 28)
        self.assertEqual(self._ledger().snapshot()["pending_samples"], 2400)
        self.assertEqual(self._ledger().sample_rate, 24000)

    def test_rejects_24k_accepts_48k(self):
        self.fake.default_rate = 48000
        self.fake.open_rates = {48000}
        self._emit(2400)
        self.assertEqual(self.fake.attempts[:2], [(28, 24000), (28, 48000)])
        self.assertEqual(self.engine._incoming_sr, 48000)
        # 2400 @ 24k = 4800 @ 48k: та же длительность 100 мс.
        self.assertEqual(len(self.engine._incoming_q[0]), 4800)
        snap = self._ledger().snapshot()
        self.assertEqual(snap["sample_rate"], 48000)
        self.assertEqual(snap["pending_samples"], 4800)

    def test_accepts_44_1k(self):
        self.fake.default_rate = 48000
        self.fake.open_rates = {44100}
        self._emit(2400)
        self.assertEqual(self.engine._incoming_sr, 44100)
        chunk = self.engine._incoming_q[0]
        self.assertEqual(len(chunk), 4410)
        self.assertAlmostEqual(len(chunk) / 44100.0,
                               2400 / 24000.0, places=2)

    def test_rejects_all_candidates_keeps_queue(self):
        self.fake.open_rates = set()
        self.fake.check_rates = set()
        self._emit(2400)
        self.assertIsNone(self.engine._incoming_stream)
        self.assertFalse(self.engine._incoming_playing)
        self.assertEqual(len(self.engine._incoming_q), 1)
        self.assertEqual(len(self.engine._incoming_q[0]), 2400)
        self.assertIn("не открылся", self.engine._incoming_note)
        self.assertGreater(self.engine._incoming_retry_at, 0.0)
        self.assertTrue(self.diag.record_stage.called)
        kwargs = self.diag.record_stage.call_args.kwargs
        self.assertEqual(kwargs["reason_code"], "incoming_open_failed")

    def test_open_error_after_format_check_falls_through(self):
        self.fake.default_rate = 48000
        self.fake.check_rates = {24000, 48000, 44100}
        self.fake.open_rates = {44100}
        self._emit(2400)
        self.assertEqual(self.fake.attempts[:3],
                         [(28, 24000), (28, 48000), (28, 44100)])
        self.assertEqual(self.engine._incoming_sr, 44100)

    def test_reopen_after_endpoint_change(self):
        self.fake.open_rates = {48000}
        self._emit(2400)
        old = self.fake.streams[-1]
        self.assertEqual(self.engine._incoming_dev, 28)
        self.engine._monitor_idx = 29
        self.engine._ensure_incoming_playback()
        self.assertGreater(old.stopped, 0)
        self.assertGreater(old.closed, 0)
        self.assertEqual(self.fake.streams[-1].device, 29)
        self.assertEqual(self.engine._incoming_dev, 29)
        # Очередь не потеряна при переоткрытии.
        self.assertEqual(self._ledger().snapshot()["pending_samples"], 4800)

    def test_no_reopen_per_chunk(self):
        self.fake.open_rates = {48000}
        for _ in range(5):
            self._emit(240)
        self.assertEqual(len(self.fake.streams), 1)

    def test_resampling_duration_and_sample_count(self):
        data = np.linspace(0.0, 1.0, 2400, dtype=np.float32)
        out, carry = self.le.LiveEngine._resample_continuous(
            data, 24000, 48000, 0.0)
        self.assertEqual(len(out), 4800)
        self.assertAlmostEqual(len(out) / 48000.0,
                               len(data) / 24000.0, places=6)
        self.assertTrue(np.all(np.diff(out) >= -1e-6))
        out2, _ = self.le.LiveEngine._resample_continuous(
            data, 24000, 44100, 0.0)
        self.assertEqual(len(out2), 4410)
        self.assertAlmostEqual(len(out2) / 44100.0,
                               len(data) / 24000.0, places=2)

    def test_sequential_chunks_continuous_at_boundaries(self):
        self.fake.open_rates = {48000}
        chunks = [np.arange(100, dtype=np.float32),
                  np.arange(100, 200, dtype=np.float32),
                  np.arange(200, 250, dtype=np.float32)]
        for chunk in chunks:
            self._emit_array(chunk)
        out = np.concatenate(self.engine._incoming_q)
        self.assertEqual(len(out), 500)
        for boundary in (200, 400):
            diff = float(out[boundary] - out[boundary - 1])
            self.assertGreater(diff, 0.0)      # не дубль
            self.assertLessEqual(diff, 1.0)    # не разрыв
        self.assertTrue(np.all(np.diff(out) >= -1e-6))

    def test_metrics_use_actual_output_rate(self):
        self.fake.open_rates = {48000}
        self._emit(2400)
        out = np.zeros((4800, 1), dtype=np.float32)
        self.engine._incoming_callback(out, 4800, None, None)
        rec = self._ledger().request_snapshot("in-1")
        self.assertEqual(rec["sample_rate"], 48000)
        self.assertEqual(rec["total_samples_consumed"], 4800)
        self.assertAlmostEqual(rec["played_ms"], 100.0, places=3)


if __name__ == "__main__":
    unittest.main()
