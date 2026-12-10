"""Тесты аддитивной инструментации воспроизведения (Stage 3, шаг 1).

Проверяется главное правило: played offsets берутся ТОЛЬКО из аудио-колбэка
устройства, постановка в очередь ничего не «проигрывает», атрибуция идёт по
диапазонам сэмплов, отмена не откатывает уже сыгранное.
"""
import os
import sys
import threading
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "app", "qtapp"))

import playback_metrics as pm  # noqa: E402

SR = 48000


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += float(seconds)


def _ledger(name="cable_out", sr=SR, clock=None):
    return pm.SinkLedger(name, sr, clock or FakeClock())


def _rec(ledger, request_id):
    return ledger.request_snapshot(request_id)


class PlayedOffsets(unittest.TestCase):
    def test_enqueue_does_not_increase_played(self):
        led = _ledger()
        led.note_push("out-1", 4800)
        rec = _rec(led, "out-1")
        self.assertEqual(rec["played_ms"], 0.0)
        self.assertEqual(rec["total_samples_consumed"], 0)
        self.assertEqual(rec["last_played_offset"], 0)
        self.assertEqual(rec["buffered_ms"], 100.0)

    def test_played_grows_only_on_real_consumption(self):
        clock = FakeClock()
        led = _ledger(clock=clock)
        led.note_push("out-1", 4800)
        clock.advance(0.01)
        led.note_take(2400)
        rec = _rec(led, "out-1")
        self.assertAlmostEqual(rec["played_ms"], 50.0, places=3)
        self.assertEqual(rec["total_samples_consumed"], 2400)
        self.assertEqual(rec["last_played_offset"], 2400)
        led.note_take(2400)
        rec = _rec(led, "out-1")
        self.assertAlmostEqual(rec["played_ms"], 100.0, places=3)
        self.assertEqual(rec["total_samples_consumed"], 4800)
        self.assertEqual(rec["buffered_ms"], 0.0)

    def test_buffered_equals_pushed_minus_consumed(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        led.note_push("out-1", 500)
        led.note_take(600)
        rec = _rec(led, "out-1")
        self.assertEqual(
            rec["buffered_samples"],
            rec["total_samples_pushed"] - rec["total_samples_consumed"])
        self.assertAlmostEqual(
            rec["buffered_ms"],
            rec["buffered_samples"] * 1000.0 / SR, places=3)

    def test_offsets_are_monotonic(self):
        led = _ledger()
        led.note_push("out-1", 10_000)
        seen = []
        for take in (1, 999, 2500, 6, 6494):
            led.note_take(take)
            seen.append(_rec(led, "out-1")["last_played_offset"])
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(seen[-1], 10_000)

    def test_multiple_requests_attributed_independently(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        led.note_push("out-2", 2000)
        # Один колбэк забрал 1500 сэмплов: 1000 из out-1 и 500 из out-2.
        led.note_take(1500)
        r1 = _rec(led, "out-1")
        r2 = _rec(led, "out-2")
        self.assertEqual(r1["total_samples_consumed"], 1000)
        self.assertEqual(r2["total_samples_consumed"], 500)
        self.assertAlmostEqual(r1["played_ms"], 1000 * 1000.0 / SR,
                               places=3)
        self.assertAlmostEqual(r2["played_ms"], 500 * 1000.0 / SR,
                               places=3)
        # Ни один не получил весь колбэк целиком.
        self.assertNotEqual(r1["total_samples_consumed"], 1500)
        self.assertNotEqual(r2["total_samples_consumed"], 1500)

    def test_consumed_sum_matches_actual_samples(self):
        led = _ledger()
        led.note_push("out-1", 700)
        led.note_push("out-2", 1300)
        takes = [1024, 512, 464]
        for take in takes:
            led.note_take(take)
        total = sum(_rec(led, rid)["total_samples_consumed"]
                    for rid in ("out-1", "out-2"))
        self.assertEqual(total, sum(takes))
        self.assertEqual(led.unattributed_samples, 0)

    def test_cancel_does_not_roll_back_played(self):
        led = _ledger()
        led.note_push("out-1", 3000)
        led.note_take(1200)
        before = _rec(led, "out-1")
        led.cancel("stop", request_id="out-1")
        after = _rec(led, "out-1")
        self.assertEqual(after["total_samples_consumed"],
                         before["total_samples_consumed"])
        self.assertEqual(after["played_ms"], before["played_ms"])
        self.assertEqual(after["terminal_state"], "cancelled")
        self.assertEqual(after["total_samples_discarded"], 1800)

    def test_rescale_keeps_attribution_after_resample(self):
        led = _ledger(sr=24000)
        led.note_push("out-1", 1000)
        led.note_push("out-2", 500)
        # Устройство открылось на 48 кГц: очередь ресемплирована 1:2.
        led.rescale([2000, 1000])
        led.note_take(2500)
        self.assertEqual(_rec(led, "out-1")["total_samples_consumed"], 2000)
        self.assertEqual(_rec(led, "out-2")["total_samples_consumed"], 500)
        self.assertEqual(led.metadata_mismatches, 0)


class UnderrunAccounting(unittest.TestCase):
    def test_no_underrun_when_idle(self):
        led = _ledger()
        led.note_callback(1024, 0)
        self.assertEqual(led.underruns, 0)
        self.assertEqual(led.idle_callbacks, 1)

    def test_single_underrun(self):
        led = _ledger()
        led.note_push("out-1", 100)
        led.note_callback(1024, 100)
        self.assertEqual(led.underruns, 1)
        self.assertEqual(led.starved_frames, 924)
        self.assertEqual(led.max_consecutive_underruns, 1)
        self.assertEqual(_rec(led, "out-1")["underruns"], 1)

    def test_consecutive_underruns(self):
        led = _ledger()
        led.note_push("out-1", 100)
        led.note_callback(1024, 100)
        led.note_callback(1024, 0)
        led.note_callback(1024, 0)
        self.assertEqual(led.underruns, 3)
        self.assertEqual(led.max_consecutive_underruns, 3)
        self.assertEqual(led.starved_frames, 924 + 1024 + 1024)

    def test_underrun_run_resets_after_success(self):
        led = _ledger()
        led.note_push("out-1", 100)
        led.note_callback(1024, 100)
        led.note_callback(1024, 1024)
        led.note_callback(1024, 0)
        self.assertEqual(led.underruns, 2)
        self.assertEqual(led.max_consecutive_underruns, 1)

    def test_multiple_sinks_are_independent(self):
        cable = _ledger("cable_out")
        monitor = _ledger("monitor_out")
        cable.note_push("out-1", 100)
        cable.note_callback(512, 0)
        self.assertEqual(cable.underruns, 1)
        self.assertEqual(monitor.underruns, 0)
        self.assertEqual(monitor.callbacks, 0)

    def test_counters_and_starvation_time(self):
        led = _ledger()
        led.note_push("out-1", 2048)
        led.note_callback(1024, 1024)
        led.note_callback(1024, 512)
        self.assertEqual(led.callbacks, 2)
        self.assertEqual(led.insufficient_callbacks, 1)
        self.assertEqual(led.frames_needed, 2048)
        self.assertEqual(led.frames_filled, 1536)
        snap = led.snapshot()
        self.assertEqual(snap["starved_frames"], 512)
        self.assertAlmostEqual(snap["starved_ms"],
                               512 * 1000.0 / SR, places=3)

    def test_callback_does_no_io_and_is_not_blocked(self):
        """Колбэк не должен трогать файлы/сеть: только счётчики."""
        led = _ledger()
        led.note_push("out-1", 4096)
        boom = mock.Mock(side_effect=AssertionError("I/O из аудио-колбэка"))
        with mock.patch("builtins.open", boom), \
                mock.patch("socket.socket", boom):
            led.note_take(1024)
            led.note_callback(1024, 1024)
        self.assertEqual(led.frames_filled, 1024)

    def test_no_large_pcm_copies_in_callback(self):
        """API колбэка принимает только длины, а не PCM-массивы."""
        import inspect
        params = list(inspect.signature(pm.SinkLedger.note_take).parameters)
        self.assertEqual(params, ["self", "samples"])
        params = list(inspect.signature(pm.SinkLedger.note_callback).parameters)
        self.assertEqual(params, ["self", "frames_needed", "frames_filled"])


class QueueTimeline(unittest.TestCase):
    def test_timestamps_and_derived_intervals(self):
        clock = FakeClock()
        led = _ledger(clock=clock)
        led.note_push("out-1", 2000)
        clock.advance(0.25)              # ждали в очереди 250 мс
        led.note_take(1000)
        clock.advance(1.0)              # играли 1000 мс
        led.note_take(1000)
        led.finish("out-1")
        rec = _rec(led, "out-1")
        self.assertEqual(rec["terminal_state"], "completed")
        self.assertAlmostEqual(rec["queue_wait_ms"], 250.0, places=3)
        self.assertAlmostEqual(rec["enqueue_to_first_consumed_ms"],
                               250.0, places=3)
        self.assertAlmostEqual(rec["playback_duration_ms"],
                               1000.0, places=3)
        self.assertAlmostEqual(rec["request_lifetime_ms"],
                               1250.0, places=3)
        self.assertIsNotNone(rec["completed_ts"])

    def test_enqueue_is_not_playback_start(self):
        clock = FakeClock()
        led = _ledger(clock=clock)
        led.note_push("out-1", 1000)
        rec = _rec(led, "out-1")
        self.assertIsNotNone(rec["enqueued_ts"])
        self.assertIsNone(rec["dequeued_ts"])
        self.assertIsNone(rec["playback_started_ts"])
        self.assertIsNone(rec["queue_wait_ms"])

    def test_cancellation_latency_two_phase(self):
        clock = FakeClock()
        led = _ledger(clock=clock)
        led.note_push("out-1", 1000)
        led.request_cancel("out-1")
        clock.advance(0.05)
        led.cancel("stop", request_id="out-1")
        rec = _rec(led, "out-1")
        self.assertAlmostEqual(rec["cancellation_latency_ms"], 50.0,
                               places=3)


class Cancellation(unittest.TestCase):
    def test_cancel_before_enqueue_accounted(self):
        led = _ledger()
        led.cancel("never_started", request_id="out-9")
        rec = _rec(led, "out-9")
        self.assertIsNotNone(rec)
        self.assertEqual(rec["terminal_state"], "cancelled")
        self.assertEqual(rec["total_samples_pushed"], 0)
        self.assertEqual(rec["total_samples_consumed"], 0)
        self.assertEqual(rec["cancel_reason"], "never_started")

    def test_cancel_after_enqueue(self):
        led = _ledger()
        led.note_push("out-1", 900)
        led.cancel("stop", request_id="out-1")
        rec = _rec(led, "out-1")
        self.assertEqual(rec["total_samples_discarded"], 900)
        self.assertEqual(rec["buffered_samples"], 0)

    def test_cancel_during_playback(self):
        led = _ledger()
        led.note_push("out-1", 2000)
        led.note_take(500)
        led.cancel("stop", request_id="out-1")
        rec = _rec(led, "out-1")
        self.assertEqual(rec["total_samples_consumed"], 500)
        self.assertEqual(rec["total_samples_discarded"], 1500)
        self.assertEqual(rec["terminal_state"], "cancelled")

    def test_cancel_after_partial_playback_keeps_offsets(self):
        led = _ledger()
        led.note_push("out-1", 4000)
        led.note_take(1024)
        offset = _rec(led, "out-1")["last_played_offset"]
        led.cancel("flush", request_id="out-1")
        self.assertEqual(_rec(led, "out-1")["last_played_offset"], offset)

    def test_cancel_with_several_unfinished_chunks(self):
        led = _ledger()
        for _ in range(3):
            led.note_push("out-1", 1000)
        led.note_take(500)
        led.cancel("stop", request_id="out-1")
        rec = _rec(led, "out-1")
        self.assertEqual(rec["unfinished_chunks"], 3)
        self.assertEqual(rec["total_samples_discarded"], 2500)
        self.assertEqual(rec["buffered_samples"], 0)

    def test_cancel_one_request_keeps_other(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        led.note_push("out-2", 1000)
        led.cancel("stop", request_id="out-1")
        self.assertEqual(_rec(led, "out-1")["terminal_state"], "cancelled")
        self.assertEqual(_rec(led, "out-2")["terminal_state"], "active")
        self.assertEqual(led.snapshot()["pending_samples"], 1000)


class MicBridgeIntegration(unittest.TestCase):
    def _bridge(self, monitor=1):
        import mic_bridge
        with mock.patch.object(mic_bridge, "pick_sample_rate",
                               return_value=SR):
            bridge = mic_bridge.MicBridge(
                None, None, mic_gain=0.0, monitor_device=monitor,
                monitor_gain=1.0)
        bridge.ducked = True
        if monitor is not None:
            bridge._mon = object()      # поток «открыт» без PortAudio
            bridge._mon_sr = SR
            bridge._mon_tried = True
        return bridge

    def test_output_pcm_unchanged_by_instrumentation(self):
        bridge = self._bridge(monitor=None)
        chunk = (np.arange(256, dtype=np.float32) / 1000.0)
        self.assertTrue(bridge.push_pcm(chunk, SR, request_id="out-1"))
        out = np.zeros((256, 1), dtype=np.float32)
        bridge._mix_out(out, 256)
        np.testing.assert_array_equal(out[:, 0], chunk)
        self.assertEqual(bridge.played_frames, 256)

    def test_mix_out_attributes_and_counts(self):
        bridge = self._bridge(monitor=None)
        bridge.push_pcm(np.ones(100, dtype=np.float32), SR,
                        request_id="out-1")
        bridge.push_pcm(np.ones(300, dtype=np.float32), SR,
                        request_id="out-2")
        out = np.zeros((256, 1), dtype=np.float32)
        bridge._mix_out(out, 256)
        cable = bridge.metrics.ledger("cable_out")
        self.assertEqual(_rec(cable, "out-1")["total_samples_consumed"], 100)
        self.assertEqual(_rec(cable, "out-2")["total_samples_consumed"], 156)
        self.assertEqual(cable.underruns, 0)
        # Второй колбэк: out-2 исчерпан, запрос ещё активен -> underrun.
        out2 = np.zeros((256, 1), dtype=np.float32)
        bridge._mix_out(out2, 256)
        self.assertEqual(_rec(cable, "out-2")["total_samples_consumed"], 300)
        self.assertEqual(cable.underruns, 1)

    def test_mix_monitor_attributes(self):
        bridge = self._bridge(monitor=1)
        bridge.push_incoming_pcm(np.ones(120, dtype=np.float32), SR,
                                 request_id="in-1")
        out = np.zeros((50, 1), dtype=np.float32)
        bridge._mix_mon(out)
        monitor = bridge.metrics.ledger("monitor_out")
        self.assertEqual(_rec(monitor, "in-1")["total_samples_consumed"], 50)
        self.assertEqual(monitor.callbacks, 1)

    def test_clear_stream_cancels_without_rollback(self):
        bridge = self._bridge(monitor=1)
        bridge.push_pcm(np.ones(500, dtype=np.float32), SR,
                        request_id="out-1")
        out = np.zeros((100, 1), dtype=np.float32)
        bridge._mix_out(out, 100)
        played = _rec(bridge.metrics.ledger("cable_out"),
                      "out-1")["total_samples_consumed"]
        bridge.clear_stream()
        rec = _rec(bridge.metrics.ledger("cable_out"), "out-1")
        self.assertEqual(rec["total_samples_consumed"], played)
        self.assertEqual(rec["terminal_state"], "cancelled")
        self.assertEqual(rec["cancel_reason"], "clear_stream")

    def test_callback_does_no_file_io(self):
        bridge = self._bridge(monitor=1)
        bridge.push_pcm(np.ones(64, dtype=np.float32), SR,
                        request_id="out-1")
        boom = mock.Mock(side_effect=AssertionError("I/O в колбэке"))
        with mock.patch("builtins.open", boom):
            out = np.zeros((32, 1), dtype=np.float32)
            bridge._mix_out(out, 32)
            out = np.zeros((32, 1), dtype=np.float32)
            bridge._mix_mon(out)


class LiveEngineCallbacks(unittest.TestCase):
    """Реальные колбэки fallback-пути LiveEngine, без устройства."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            import live_engine  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет PySide6: {exc}")
        cls.le = live_engine

    def _dummy(self):
        class Dummy:
            pass
        dummy = Dummy()
        dummy.metrics = pm.PlaybackMetrics()
        dummy._play_lock = threading.Lock()
        dummy._play_queue = self.le.audio_queue.BoundedPcmQueue(
            "playback_out", 60000.0, SR)
        dummy._play_sr = SR
        dummy._play_stale = 0
        dummy._incoming_lock = threading.Lock()
        dummy._incoming_q = self.le.audio_queue.BoundedPcmQueue(
            "incoming_out", 60000.0, SR)
        dummy._incoming_stale = 0
        return dummy

    def test_play_callback_consumes_and_attributes(self):
        dummy = self._dummy()
        dummy._play_queue.append(np.ones(400, dtype=np.float32))
        dummy.metrics.ledger("playback_out", SR).note_push("out-1", 400)
        out = np.zeros((256, 1), dtype=np.float32)
        self.le.LiveEngine._play_callback(dummy, out, 256, None, None)
        rec = dummy.metrics.ledger("playback_out").request_snapshot("out-1")
        self.assertEqual(rec["total_samples_consumed"], 256)
        self.assertEqual(float(out[:, 0].sum()), 256.0)

    def test_incoming_callback_consumes_and_attributes(self):
        dummy = self._dummy()
        dummy._incoming_q.append(np.ones(100, dtype=np.float32))
        dummy.metrics.ledger("incoming_out", SR).note_push("in-1", 100)
        out = np.zeros((64, 1), dtype=np.float32)
        self.le.LiveEngine._incoming_callback(dummy, out, 64, None, None)
        rec = dummy.metrics.ledger("incoming_out").request_snapshot("in-1")
        self.assertEqual(rec["total_samples_consumed"], 64)

    def test_terminal_record_reaches_existing_diagnostics(self):
        """Событие уходит в существующую диагностику, без текста и аудио."""
        dummy = self._dummy()
        dummy._request_seq = lambda rid: 7
        record = {
            "request_id": "out-7", "sink": "cable_out", "op_id": "out-7",
            "sample_rate": SR, "total_samples_pushed": 1000,
            "total_samples_consumed": 1000, "buffered_samples": 0,
            "total_samples_discarded": 0, "played_ms": 20.833,
            "starved_frames": 0, "terminal_state": "completed",
        }
        fake = mock.Mock()
        with mock.patch.object(self.le.app_diag, "get", return_value=fake):
            self.le.LiveEngine._playback_diag_records(
                dummy, [record], "complete")
        fake.record_stage.assert_called_once()
        args, kwargs = fake.record_stage.call_args
        self.assertEqual(args, ("AUDIO_OUTPUT", "SUCCESS"))
        self.assertEqual(kwargs["route"], "bridge")
        self.assertEqual(kwargs["frames"], 1000)
        self.assertEqual(kwargs["reason_code"], "complete")
        # Никакого содержимого речи: только числа и короткие id.
        self.assertNotIn("text", kwargs)
        self.assertNotIn("pcm", kwargs)
        self.assertNotIn("error", kwargs)


if __name__ == "__main__":
    unittest.main()
