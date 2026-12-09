"""D-RT-4: rescale() must keep every counter in one consistent domain.

The incoming fallback pushes PCM at the source rate (24 kHz) until the output
stream is open, then resamples the queued chunks to the stream rate (48 kHz on
most devices).  ``SinkLedger.rescale`` restated the queued lengths and the
buffered samples but left ``total_samples_pushed`` and the sink ``totals`` at
the old rate, so the first incoming request per process broke
``pushed = consumed + buffered + dropped + discarded`` by exactly the
resampling delta (measured -6000 for 6000 source samples).

Contract implemented here (see also ``playback_metrics.SinkLedger.rescale``):
  * ``pushed`` is the number of samples accepted for the request, expressed in
    the sink's *current* output-rate domain.  A rescale restates it by the same
    delta as the pending lengths, so it can also decrease on a downward
    rescale; it is not a monotonic source-domain count.
  * ``consumed`` is never restated: it counts samples the device really took,
    and each take added ``take / rate_at_take`` to ``played_ms``.  Resampling
    preserves duration, so the played duration stays correct across a rescale.
  * ``totals['pushed']`` moves with the same delta as ``pending``.
"""
import os
import sys
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "app", "qtapp"))

import playback_metrics as pm  # noqa: E402

SRC = 24000
DST = 48000


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += float(seconds)


def _ledger(sr=SRC):
    return pm.SinkLedger("incoming_out", sr, FakeClock())


def _rec(ledger, rid):
    return ledger.request_snapshot(rid)


def _balance(rec) -> int:
    return (rec["total_samples_pushed"]
            - (rec["total_samples_consumed"] + rec["buffered_samples"]
               + rec["total_samples_dropped"]
               + rec["total_samples_discarded"]))


def _totals_balance(snap) -> int:
    t = snap["totals"]
    return t["pushed"] - (t["consumed"] + t["dropped"] + t["discarded"]
                          + snap["pending_samples"])


class RescaleAccounting(unittest.TestCase):
    def test_first_request_rescale_updates_pushed_and_totals(self):
        led = _ledger()
        led.note_push("in-1", 6000)
        led.set_sample_rate(DST)
        led.rescale([12000])
        rec = _rec(led, "in-1")
        self.assertEqual(rec["total_samples_pushed"], 12000)
        self.assertEqual(rec["buffered_samples"], 12000)
        self.assertEqual(rec["total_samples_consumed"], 0)
        self.assertEqual(led.totals["pushed"], 12000)
        self.assertEqual(led.snapshot(limit=0)["pending_samples"], 12000)
        self.assertEqual(_balance(rec), 0)
        self.assertEqual(_totals_balance(led.snapshot(limit=0)), 0)
        # 12000 samples at 48 kHz = 250 ms: the source duration is preserved.
        led.note_take(12000)
        rec = _rec(led, "in-1")
        self.assertEqual(rec["total_samples_consumed"], 12000)
        self.assertAlmostEqual(rec["played_ms"], 250.0, places=3)
        self.assertEqual(_balance(rec), 0)
        self.assertEqual(_totals_balance(led.snapshot(limit=0)), 0)

    def test_repeated_rescale_does_not_double_count(self):
        led = _ledger()
        led.note_push("in-1", 6000)
        led.set_sample_rate(DST)
        for _ in range(5):
            led.rescale([12000])
        rec = _rec(led, "in-1")
        self.assertEqual(rec["total_samples_pushed"], 12000)
        self.assertEqual(rec["buffered_samples"], 12000)
        self.assertEqual(led.totals["pushed"], 12000)
        self.assertEqual(_balance(rec), 0)

    def test_downward_rescale_restates_without_breaking_balance(self):
        led = _ledger(sr=48000)
        led.note_push("in-1", 4800)
        led.set_sample_rate(44100)
        led.rescale([4410])
        rec = _rec(led, "in-1")
        self.assertEqual(rec["total_samples_pushed"], 4410)
        self.assertEqual(rec["buffered_samples"], 4410)
        self.assertEqual(led.totals["pushed"], 4410)
        self.assertEqual(_balance(rec), 0)

    def test_rescale_with_partially_filled_queue(self):
        led = _ledger()
        led.note_push("in-1", 6000)
        led.note_take(2000)              # 83.333 ms at 24 kHz
        before = _rec(led, "in-1")
        self.assertAlmostEqual(before["played_ms"], 83.333, places=3)
        led.set_sample_rate(DST)
        led.rescale([8000])             # remaining 4000 source -> 8000 out
        rec = _rec(led, "in-1")
        self.assertEqual(rec["total_samples_pushed"], 10000)
        self.assertEqual(rec["total_samples_consumed"], 2000)
        self.assertEqual(rec["buffered_samples"], 8000)
        self.assertEqual(_balance(rec), 0)
        led.note_take(8000)             # 166.667 ms at 48 kHz
        rec = _rec(led, "in-1")
        self.assertAlmostEqual(rec["played_ms"], 250.0, places=3)

    def test_cancel_right_after_rescale(self):
        led = _ledger()
        led.note_push("in-1", 6000)
        led.set_sample_rate(DST)
        led.rescale([12000])
        led.cancel("clear_incoming", request_id="in-1")
        rec = _rec(led, "in-1")
        self.assertEqual(rec["terminal_state"], "cancelled")
        self.assertEqual(rec["total_samples_discarded"], 12000)
        self.assertEqual(rec["buffered_samples"], 0)
        self.assertEqual(_balance(rec), 0)
        self.assertEqual(_totals_balance(led.snapshot(limit=0)), 0)

    def test_drop_after_rescale(self):
        led = _ledger()
        led.note_push("in-1", 6000)
        led.set_sample_rate(DST)
        led.rescale([12000])
        led.note_drop(12000)
        rec = _rec(led, "in-1")
        self.assertEqual(rec["total_samples_dropped"], 12000)
        self.assertEqual(rec["buffered_samples"], 0)
        self.assertEqual(_balance(rec), 0)

    def test_completion_after_rescale(self):
        led = _ledger()
        led.note_push("in-1", 6000)
        led.set_sample_rate(DST)
        led.rescale([12000])
        led.finish("in-1")
        led.note_take(12000)
        rec = _rec(led, "in-1")
        self.assertEqual(rec["terminal_state"], "completed")
        self.assertEqual(_balance(rec), 0)
        self.assertAlmostEqual(rec["played_ms"], 250.0, places=3)

    def test_several_requests_before_and_after_rescale(self):
        led = _ledger()
        led.note_push("in-1", 1000)
        led.note_push("in-2", 500)
        led.set_sample_rate(DST)
        led.rescale([2000, 1000])
        # A later chunk of another request arrives already at the output rate.
        led.note_push("in-3", 300)
        self.assertEqual(_rec(led, "in-1")["total_samples_pushed"], 2000)
        self.assertEqual(_rec(led, "in-2")["total_samples_pushed"], 1000)
        self.assertEqual(_rec(led, "in-3")["total_samples_pushed"], 300)
        self.assertEqual(led.totals["pushed"], 3300)
        led.note_take(3300)
        self.assertEqual(_rec(led, "in-1")["total_samples_consumed"], 2000)
        self.assertEqual(_rec(led, "in-2")["total_samples_consumed"], 1000)
        self.assertEqual(_rec(led, "in-3")["total_samples_consumed"], 300)
        for rid in ("in-1", "in-2", "in-3"):
            self.assertEqual(_balance(_rec(led, rid)), 0)

    def test_empty_rescale_is_noop(self):
        led = _ledger()
        led.rescale([])
        snap = led.snapshot(limit=0)
        self.assertEqual(snap["metadata_mismatches"], 0)
        self.assertEqual(snap["totals"]["pushed"], 0)
        self.assertEqual(_totals_balance(snap), 0)

    def test_metadata_mismatch_is_flagged_and_balanced(self):
        led = _ledger()
        led.note_push("in-1", 1000)
        led.set_sample_rate(DST)
        led.rescale([])                 # metadata vanished: cannot play
        rec = _rec(led, "in-1")
        self.assertEqual(led.metadata_mismatches, 1)
        self.assertEqual(rec["total_samples_discarded"], 1000)
        self.assertEqual(rec["buffered_samples"], 0)
        self.assertEqual(_balance(rec), 0)
        self.assertEqual(_totals_balance(led.snapshot(limit=0)), 0)

    def test_minimal_chunk(self):
        led = _ledger()
        led.note_push("in-1", 1)
        led.set_sample_rate(DST)
        led.rescale([2])
        rec = _rec(led, "in-1")
        self.assertEqual(rec["total_samples_pushed"], 2)
        self.assertEqual(rec["buffered_samples"], 2)

    def test_large_chunk(self):
        led = _ledger()
        led.note_push("in-1", 720000)
        led.set_sample_rate(DST)
        led.rescale([1440000])
        rec = _rec(led, "in-1")
        self.assertEqual(rec["total_samples_pushed"], 1440000)
        self.assertEqual(led.snapshot(limit=0)["pending_samples"], 1440000)
        self.assertEqual(_balance(rec), 0)


class FakeStream:
    def __init__(self, device, rate, callback):
        self.device = device
        self.rate = rate
        self.callback = callback
        self.active = False

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def close(self):
        self.active = False


class FakeSD:
    """sounddevice stub: only 48 kHz opens."""

    def __init__(self):
        self.default_rate = DST
        self.streams = []

    def query_devices(self, device=None, kind=None):
        return {"name": "fake", "default_samplerate": self.default_rate}

    def check_output_settings(self, device=None, channels=1,
                              dtype="float32", samplerate=48000):
        if int(samplerate) != DST:
            raise ValueError(f"Invalid sample rate {samplerate}")

    def OutputStream(self, device=None, channels=1, samplerate=48000,
                     dtype="float32", blocksize=0, callback=None):
        stream = FakeStream(device, int(samplerate), callback)
        self.streams.append(stream)
        return stream


class ProductionIncomingPath(unittest.TestCase):
    """The real _emit_incoming_audio -> _ensure_incoming_playback path."""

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
        patcher = mock.patch.dict(sys.modules, {"sounddevice": self.fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.engine = self.le.LiveEngine()
        self.engine._monitor_idx = 28
        diag = mock.Mock()
        dpatcher = mock.patch.object(self.le.app_diag, "get", return_value=diag)
        dpatcher.start()
        self.addCleanup(dpatcher.stop)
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

    def test_first_incoming_request_after_start(self):
        source = np.linspace(-0.5, 0.5, 6000, dtype=np.float32)
        self.engine._emit_incoming_audio(source, request_id="in-1")
        ledger = self.engine.metrics.ledger("incoming_out")
        self.assertEqual(self.engine._incoming_sr, DST)
        rec = ledger.request_snapshot("in-1")
        self.assertEqual(rec["total_samples_pushed"], 12000)
        self.assertEqual(rec["buffered_samples"], 12000)
        self.assertEqual(ledger.totals["pushed"], 12000)
        self.assertEqual(ledger.snapshot(limit=0)["pending_samples"], 12000)
        self.assertEqual(_balance(rec), 0)
        # The device callback really takes all of it.
        out = np.zeros((12000, 1), dtype=np.float32)
        self.engine._incoming_callback(out, 12000, None, None)
        rec = ledger.request_snapshot("in-1")
        self.assertEqual(rec["total_samples_consumed"], 12000)
        self.assertAlmostEqual(rec["played_ms"], 250.0, places=3)
        self.assertEqual(_balance(rec), 0)
        self.assertEqual(_totals_balance(ledger.snapshot(limit=0)), 0)

    def test_sequential_chunks_keep_phase_and_attribution(self):
        data = np.arange(6000, dtype=np.float32) / 6000.0
        first, second = data[:3000], data[3000:]
        self.engine._emit_incoming_audio(first, request_id="in-1")
        self.engine._emit_incoming_audio(second, request_id="in-1")
        queued = np.concatenate(self.engine._incoming_q)
        ideal, _ = self.le.LiveEngine._resample_continuous(
            data, SRC, DST, 0.0)
        n = min(len(queued), len(ideal))
        self.assertLessEqual(abs(n - len(ideal)), 1)
        # Phase continuity: the boundary is not a restart.
        self.assertGreater(float(queued[n // 2]), float(queued[n // 2 - 1]))
        rec = self.engine.metrics.ledger(
            "incoming_out").request_snapshot("in-1")
        self.assertEqual(rec["total_samples_pushed"], len(queued))
        self.assertEqual(_balance(rec), 0)


if __name__ == "__main__":
    unittest.main()
