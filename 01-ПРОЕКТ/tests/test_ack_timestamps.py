"""F-1: event_ts / ack_emit_ts / ack_receive_ts не подменяют друг друга."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "app")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import live_translate  # noqa: E402
import playback_ack  # noqa: E402


class FakeClock:
    def __init__(self, now=1000.0):
        self.now = float(now)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += float(seconds)


def record(request_id="r1", consumed=1000, buffered=0, state="active",
           created=10.0, started=11.0, last_take=12.5, updated=12.6):
    return {
        "request_id": request_id, "sample_rate": 48000,
        "total_samples_consumed": consumed, "buffered_samples": buffered,
        "terminal_state": state, "created_ts": created,
        "playback_started_ts": started, "last_consumed_ts": last_take,
        "last_update_ts": updated,
    }


def drain(tracker):
    out = []
    while True:
        batch = tracker.flush(64)
        if not batch:
            return out
        out.extend(batch)


class AckTimestampTests(unittest.TestCase):
    def test_emit_ts_is_not_event_ts(self):
        clock = FakeClock(1000.0)
        tracker = playback_ack.AckTracker("sink", clock=clock)
        tracker.observe(record())
        clock.advance(0.5)                   # задержка доставки/записи
        events = drain(tracker)
        consumed = [e for e in events if e["kind"] == "consumed"][0]
        self.assertEqual(consumed["event_ts"], 12.5)      # время факта
        self.assertEqual(consumed["last_take_ts"], 12.5)
        self.assertEqual(consumed["callback_ts"], 11.0)
        self.assertEqual(consumed["ack_emit_ts"], 1000.5)  # время отправки
        self.assertEqual(consumed["timestamp"], consumed["ack_emit_ts"])
        self.assertNotEqual(consumed["event_ts"], consumed["ack_emit_ts"])

    def test_registered_uses_created_and_buffered_uses_update(self):
        clock = FakeClock(500.0)
        tracker = playback_ack.AckTracker("sink", clock=clock)
        tracker.observe(record(consumed=0, buffered=300, created=10.0,
                               updated=12.6, started=None, last_take=None))
        events = drain(tracker)
        registered = [e for e in events if e["kind"] == "registered"][0]
        buffered = [e for e in events if e["kind"] == "buffered"][0]
        self.assertEqual(registered["event_ts"], 10.0)
        self.assertEqual(buffered["event_ts"], 12.6)
        self.assertEqual(buffered["ack_emit_ts"], 500.0)

    def test_validate_ack_backward_and_forward_compatible(self):
        old = {"cmd": "ack", "request_id": "r", "epoch": 1, "sink_id": "s",
               "seq": 1, "kind": "consumed", "frames": 10,
               "sample_rate": 48000, "timestamp": 123.0}
        self.assertEqual(playback_ack.validate_ack(old), (True, ""))
        new = dict(old, event_ts=120.0, ack_emit_ts=123.0,
                   callback_ts=119.0, last_take_ts=120.0)
        self.assertEqual(playback_ack.validate_ack(new), (True, ""))
        bad = dict(old, event_ts="not-a-number")
        ok, reason = playback_ack.validate_ack(bad)
        self.assertFalse(ok)
        self.assertEqual(reason, "event_ts")
        # timestamp остаётся обязательным для старых читателей.
        broken = dict(old)
        broken.pop("timestamp")
        self.assertFalse(playback_ack.validate_ack(broken)[0])

    def test_inbox_records_receive_ts_separately(self):
        inbox = live_translate._AckInbox()
        before = __import__("time").monotonic()
        msg = {"cmd": "ack", "request_id": "r", "epoch": 1, "sink_id": "s",
               "seq": 1, "kind": "consumed", "frames": 10,
               "sample_rate": 48000, "timestamp": before - 0.010,
               "ack_emit_ts": before - 0.010, "event_ts": before - 0.050}
        self.assertTrue(inbox.apply(msg))
        view = inbox.view("s", "r")
        self.assertGreaterEqual(view["ack_receive_ts"], before)
        self.assertNotEqual(view["ack_receive_ts"], msg["ack_emit_ts"])
        if live_translate.CROSS_PROCESS_CLOCKS_COMPARABLE:
            self.assertGreaterEqual(view["emit_to_receive_ms"], 0.0)
            self.assertGreaterEqual(view["event_to_receive_ms"],
                                    view["emit_to_receive_ms"] - 1.0)
        else:
            self.assertIsNone(view["emit_to_receive_ms"])
            self.assertIsNone(view["event_to_receive_ms"])

    def test_inbox_old_ack_still_accepted(self):
        inbox = live_translate._AckInbox()
        msg = {"cmd": "ack", "request_id": "old", "epoch": 1,
               "sink_id": "s", "seq": 1, "kind": "registered", "frames": 0,
               "sample_rate": 48000, "timestamp": 50.0}
        self.assertTrue(inbox.apply(msg))
        view = inbox.view("s", "old")
        self.assertGreater(view["ack_receive_ts"], 0.0)
        self.assertIsNone(view["event_to_receive_ms"])

    def test_incomparable_clocks_are_not_subtracted(self):
        inbox = live_translate._AckInbox()
        original = live_translate.CROSS_PROCESS_CLOCKS_COMPARABLE
        live_translate.CROSS_PROCESS_CLOCKS_COMPARABLE = False
        try:
            self.assertTrue(inbox.apply(
                {"cmd": "ack", "request_id": "r", "epoch": 1,
                 "sink_id": "s", "seq": 1, "kind": "consumed", "frames": 5,
                 "sample_rate": 48000, "timestamp": 1.0,
                 "ack_emit_ts": 1.0, "event_ts": 0.5}))
        finally:
            live_translate.CROSS_PROCESS_CLOCKS_COMPARABLE = original
        view = inbox.view("s", "r")
        self.assertIsNone(view["emit_to_receive_ms"])
        self.assertIsNone(view["event_to_receive_ms"])
        self.assertGreater(view["ack_receive_ts"], 0.0)


if __name__ == "__main__":
    unittest.main()
