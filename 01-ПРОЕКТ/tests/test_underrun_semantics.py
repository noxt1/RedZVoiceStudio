"""Underrun taxonomy: real underrun vs idle vs terminal tail vs partial.

The counters must never hide a real underrun, and a request tail that already
played out must not be reported as starvation.  The existing Step 1 contract
(``test_playback_metrics``) is kept: an insufficient callback while a request
is still active and unfinished is an underrun.  A tail is only recognised
when the request was finished (no more samples will come) and its last
samples were taken in the previous callback.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "app", "qtapp"))

import playback_metrics as pm  # noqa: E402

SR = 48000


def _ledger():
    return pm.SinkLedger("incoming_out", SR)


def _rec(ledger, rid):
    return ledger.request_snapshot(rid)


class UnderrunTaxonomy(unittest.TestCase):
    def test_real_underrun_partial_callback(self):
        led = _ledger()
        led.note_push("in-1", 1000)
        led.note_callback(1024, 500)
        snap = led.snapshot()
        self.assertEqual(snap["underruns"], 1)
        self.assertEqual(snap["partial_underruns"], 1)
        self.assertEqual(snap["starved_frames"], 524)
        self.assertEqual(snap["idle_callbacks"], 0)
        self.assertEqual(snap["tail_callbacks"], 0)
        self.assertEqual(_rec(led, "in-1")["underruns"], 1)

    def test_real_underrun_empty_queue_active_unfinished(self):
        """Pinned Step 1 contract: an active, unfinished request that runs
        dry is an underrun (never hidden as idle/tail)."""
        led = _ledger()
        led.note_push("in-1", 100)
        led.note_take(100)
        led.note_callback(1024, 0)
        self.assertEqual(led.underruns, 1)
        self.assertEqual(led.starved_frames, 1024)
        self.assertEqual(led.idle_callbacks, 0)
        self.assertEqual(led.tail_callbacks, 0)

    def test_idle_callback(self):
        led = _ledger()
        led.note_callback(1024, 0)
        self.assertEqual(led.idle_callbacks, 1)
        self.assertEqual(led.underruns, 0)
        self.assertEqual(led.tail_callbacks, 0)
        self.assertEqual(led.starved_frames, 0)

    def test_terminal_tail_is_not_underrun(self):
        led = _ledger()
        led.note_push("in-1", 100)
        led.finish("in-1")
        led.note_take(100)              # callback copies the samples first
        led.note_callback(1024, 100)     # ... then reports the shortfall
        snap = led.snapshot()
        self.assertEqual(snap["tail_callbacks"], 1)
        self.assertEqual(snap["tail_frames"], 924)
        self.assertEqual(snap["underruns"], 0)
        self.assertEqual(snap["starved_frames"], 0)
        rec = _rec(led, "in-1")
        self.assertEqual(rec["tail_callbacks"], 1)
        self.assertEqual(rec["tail_frames"], 924)
        self.assertEqual(rec["underruns"], 0)
        # The callback after the tail is idle, not a second tail.
        led.note_callback(1024, 0)
        self.assertEqual(led.idle_callbacks, 1)
        self.assertEqual(led.tail_callbacks, 1)

    def test_new_audio_after_tail_is_a_real_underrun(self):
        led = _ledger()
        led.note_push("in-1", 100)
        led.finish("in-1")
        led.note_take(100)
        led.note_callback(1024, 100)     # tail
        self.assertEqual(led.tail_callbacks, 1)
        led.note_push("in-1", 500)       # a new take of the same id
        led.note_callback(1024, 0)
        self.assertEqual(led.underruns, 1)
        self.assertEqual(led.starved_frames, 1024)

    def test_finished_request_played_in_full_blocks_has_no_tail(self):
        led = _ledger()
        led.note_push("in-1", 2048)
        led.finish("in-1")
        for _ in range(2):
            led.note_take(1024)
            led.note_callback(1024, 1024)  # the tail plays inside a full block
        self.assertEqual(led.underruns, 0)
        self.assertEqual(led.tail_callbacks, 0)
        led.note_callback(1024, 0)       # afterwards: idle
        self.assertEqual(led.idle_callbacks, 1)

    def test_several_requests_in_one_callback(self):
        led = _ledger()
        led.note_push("in-1", 500)
        led.note_push("in-2", 500)
        led.note_take(1000)
        led.note_callback(1024, 1000)
        self.assertEqual(led.underruns, 1)
        self.assertEqual(led.starved_frames, 24)
        # With the queue drained the heuristic attributes the underrun to the
        # most recent active request only - it is never split or duplicated.
        self.assertEqual(_rec(led, "in-1")["underruns"], 0)
        self.assertEqual(_rec(led, "in-2")["underruns"], 1)

    def test_last_callback_after_stream_drain(self):
        led = _ledger()
        led.note_push("in-1", 4800)
        for _ in range(4):
            led.note_take(1200)
            led.note_callback(1200, 1200)
        led.note_callback(1200, 0)       # drained but not finished
        self.assertEqual(led.underruns, 1)
        led.finish("in-1")
        led.note_callback(1200, 0)       # nothing active any more
        self.assertEqual(led.idle_callbacks, 1)

    def test_starvation_frames_only_for_real_underruns(self):
        led = _ledger()
        led.note_push("in-1", 1000)
        led.note_take(500)
        led.note_callback(1024, 500)     # real: 524
        led.finish("in-1")
        led.note_take(500)
        led.note_callback(1024, 500)     # takes the rest, tail: 524 not starved
        self.assertEqual(led.starved_frames, 524)
        self.assertEqual(led.tail_frames, 524)
        self.assertEqual(led.underruns, 1)


if __name__ == "__main__":
    unittest.main()
