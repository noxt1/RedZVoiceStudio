"""F-2: реестр курсоров ACK против SinkLedger - жизненный цикл и пределы.

Проверяется: активный курсор не вытесняется; завершённые вытесняются и
запоминаются, поэтому повторная регистрация невозможна; при полном реестре
активных - явный overflow, а не бесконечный churn; переиспользование
request_id после вытеснения начинает новый цикл; >= 1024 операций
register/finish/release не растят память.
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "app")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import playback_ack  # noqa: E402
import playback_metrics  # noqa: E402


def record(request_id, consumed=0, buffered=0, state="active",
           created=0.0, started=None, last_take=None, rate=48000):
    return {
        "request_id": request_id,
        "sample_rate": rate,
        "total_samples_consumed": int(consumed),
        "buffered_samples": int(buffered),
        "terminal_state": state,
        "created_ts": float(created),
        "playback_started_ts": started,
        "last_consumed_ts": last_take,
        "last_update_ts": last_take or created,
    }


def drain(tracker):
    events = []
    while True:
        batch = tracker.flush(64)
        if not batch:
            return events
        events.extend(batch)


class CursorRegistryTests(unittest.TestCase):
    def test_limits_aligned_with_ledger(self):
        self.assertEqual(playback_ack.MAX_CURSORS,
                         playback_metrics.MAX_TERMINAL_RECORDS)
        tracker = playback_ack.AckTracker("s")
        self.assertEqual(tracker._max_cursors,
                         playback_metrics.MAX_TERMINAL_RECORDS)

    def test_no_reregistration_after_eviction(self):
        tracker = playback_ack.AckTracker("s", max_cursors=8, max_seen=32)
        events = []
        for i in range(20):
            tracker.observe(record(f"r{i}", consumed=100 + i,
                                   state="completed", created=float(i)))
            events.extend(drain(tracker))
        registered = [e for e in events if e["kind"] == "registered"]
        self.assertEqual(len(registered), 20)
        self.assertEqual(len({e["request_id"] for e in registered}), 20)
        # Повторные опросы тех же записей не порождают новых событий.
        for _ in range(5):
            for i in range(20):
                tracker.observe(record(f"r{i}", consumed=100 + i,
                                       state="completed", created=float(i)))
            self.assertEqual(drain(tracker), [])
        self.assertEqual(tracker.re_registered, 0)

    def test_active_cursor_never_evicted(self):
        tracker = playback_ack.AckTracker("s", max_cursors=4, max_seen=16)
        for i in range(4):
            tracker.observe(record(f"a{i}", consumed=10, created=float(i)))
        drain(tracker)
        tracker.observe(record("a4", consumed=10, created=9.0))
        self.assertEqual(tracker.overflow, 1)
        self.assertEqual(len(tracker._cursors), 4)
        self.assertNotIn("a4", tracker._cursors)
        # Старые активные курсоры продолжают работать.
        tracker.observe(record("a0", consumed=20, created=0.0))
        events = drain(tracker)
        self.assertTrue(any(e["request_id"] == "a0" and e["kind"] == "consumed"
                            for e in events))

    def test_over_256_terminal_records(self):
        tracker = playback_ack.AckTracker("s")
        for i in range(300):
            tracker.observe(record(f"t{i}", consumed=50, state="completed",
                                   created=float(i)))
            drain(tracker)
        self.assertLessEqual(len(tracker._cursors), playback_ack.MAX_CURSORS)
        self.assertLessEqual(len(tracker._seen), playback_ack.MAX_SEEN)
        self.assertEqual(tracker.overflow, 0)
        # Недавние записи (в пределах ledger retention) не регистрируются заново.
        for i in range(250, 300):
            tracker.observe(record(f"t{i}", consumed=50, state="completed",
                                   created=float(i)))
        self.assertEqual(drain(tracker), [])

    def test_1024_register_finish_release(self):
        tracker = playback_ack.AckTracker("s")
        registered = 0
        for i in range(1024):
            tracker.observe(record(f"op{i}", consumed=10 * (i + 1),
                                   state="completed", created=float(i)))
            registered += sum(1 for e in drain(tracker)
                              if e["kind"] == "registered")
        self.assertEqual(registered, 1024)
        self.assertLessEqual(len(tracker._cursors), playback_ack.MAX_CURSORS)
        self.assertLessEqual(len(tracker._seen), playback_ack.MAX_SEEN)
        self.assertEqual(tracker.re_registered, 0)
        # Ближайшие к текущему моменту записи повторно не регистрируются.
        for i in range(1000, 1024):
            tracker.observe(record(f"op{i}", consumed=10 * (i + 1),
                                   state="completed", created=float(i)))
        self.assertEqual(drain(tracker), [])

    def test_finish_and_cancel_seal(self):
        tracker = playback_ack.AckTracker("s")
        tracker.observe(record("c", consumed=100, buffered=50,
                               state="active", created=1.0))
        drain(tracker)
        tracker.observe(record("c", consumed=100, buffered=0,
                               state="cancelled", created=1.0))
        events = drain(tracker)
        self.assertTrue(any(e["kind"] == "buffered" and e["frames"] == 0
                            for e in events))
        # После терминального состояния запись запечатана: новых событий нет.
        tracker.observe(record("c", consumed=100, buffered=0,
                               state="cancelled", created=1.0))
        self.assertEqual(drain(tracker), [])

    def test_reuse_released_id_starts_new_lifecycle(self):
        tracker = playback_ack.AckTracker("s", max_cursors=1, max_seen=8)
        tracker.observe(record("r", consumed=100, state="completed",
                               created=1.0))
        drain(tracker)
        # Вытесняем завершённый курсор новой записью.
        tracker.observe(record("other", consumed=1, state="completed",
                               created=2.0))
        drain(tracker)
        # Тот же request_id, но новый жизненный цикл (created_ts вырос).
        tracker.observe(record("r", consumed=250, state="active",
                               created=3.0, started=3.5, last_take=3.5))
        events = drain(tracker)
        kinds = [(e["kind"], e["frames"]) for e in events
                 if e["request_id"] == "r"]
        self.assertIn(("registered", 0), kinds)
        self.assertIn(("consumed", 150), kinds)   # 250 - baseline 100
        self.assertEqual(tracker.re_registered, 1)

    def test_same_id_same_created_is_idempotent(self):
        tracker = playback_ack.AckTracker("s", max_cursors=1)
        tracker.observe(record("r", consumed=100, state="completed",
                               created=1.0))
        drain(tracker)
        tracker.observe(record("x", consumed=1, state="completed", created=2.0))
        drain(tracker)
        for _ in range(10):
            tracker.observe(record("r", consumed=100, state="completed",
                                   created=1.0))
        self.assertEqual(drain(tracker), [])
        self.assertEqual(tracker.re_registered, 0)

    def test_stale_created_ts_does_not_reuse_old_baseline(self):
        tracker = playback_ack.AckTracker("s", max_cursors=1)
        tracker.observe(record("r", consumed=500, state="completed",
                               created=10.0))
        drain(tracker)
        tracker.observe(record("x", consumed=1, state="completed", created=11.0))
        drain(tracker)
        tracker.observe(record("r", consumed=20, state="active", created=1.0))
        events = drain(tracker)
        consumed = [e["frames"] for e in events
                    if e["request_id"] == "r" and e["kind"] == "consumed"]
        self.assertEqual(consumed, [20])

    def test_concurrent_active_at_limit_and_release(self):
        tracker = playback_ack.AckTracker("s", max_cursors=16, max_seen=64)
        for i in range(16):
            tracker.observe(record(f"a{i}", consumed=5, created=float(i)))
        drain(tracker)
        self.assertEqual(len(tracker._cursors), 16)
        tracker.observe(record("a16", consumed=5, created=20.0))
        self.assertEqual(tracker.overflow, 1)
        # Завершаем один - место освобождается для нового.
        tracker.observe(record("a0", consumed=5, buffered=0,
                               state="completed", created=0.0))
        drain(tracker)
        tracker.observe(record("a16", consumed=5, created=20.0))
        self.assertIn("a16", tracker._cursors)
        self.assertEqual(len(tracker._cursors), 16)


if __name__ == "__main__":
    unittest.main()
