"""D-RT-3: терминальные записи не накапливаются без границы.

Проверяется, что запись с выброшенным хвостом становится terminal, что
частичный drop не закрывает запись раньше времени, что активные записи и
записи с остатком в очереди никогда не вытесняются, а агрегаты и свежие
снимки сохраняются после очистки.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))

import playback_metrics as pm  # noqa: E402

SR = 48000


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += float(seconds)


def _ledger(max_terminal=32, max_age=300.0, clock=None):
    return pm.SinkLedger("cable_out", SR, clock or FakeClock(),
                         max_terminal=max_terminal,
                         max_terminal_age=max_age)


def _assert_balance(testcase, ledger):
    snap = ledger.snapshot(limit=100000)
    totals = snap["totals"]
    buffered = sum(r["buffered_samples"] for r in snap["requests"])
    testcase.assertEqual(
        totals["pushed"],
        totals["consumed"] + totals["dropped"] + totals["discarded"]
        + buffered, "агрегированный баланс")
    testcase.assertEqual(ledger.unattributed_samples, 0)
    testcase.assertEqual(ledger.metadata_mismatches, 0)
    return snap


class TerminalOutcomes(unittest.TestCase):
    def test_finished_tail_drop_completes(self):
        ledger = _ledger()
        ledger.note_push("out-1", 100)
        ledger.finish("out-1")
        ledger.note_drop(100)
        rec = ledger.request_snapshot("out-1")
        self.assertEqual(rec["terminal_state"], "completed")
        self.assertEqual(rec["buffered_samples"], 0)
        self.assertEqual(rec["total_samples_dropped"], 100)
        _assert_balance(self, ledger)

    def test_partial_drop_does_not_close_early(self):
        ledger = _ledger()
        ledger.note_push("out-1", 1000)
        ledger.finish("out-1")
        ledger.note_drop(400)
        rec = ledger.request_snapshot("out-1")
        self.assertEqual(rec["terminal_state"], "active")
        self.assertEqual(rec["buffered_samples"], 600)
        ledger.note_take(600)
        rec = ledger.request_snapshot("out-1")
        self.assertEqual(rec["terminal_state"], "completed")
        self.assertEqual(rec["total_samples_consumed"], 600)
        self.assertEqual(rec["total_samples_dropped"], 400)
        _assert_balance(self, ledger)

    def test_drop_before_finish_then_finish(self):
        ledger = _ledger()
        ledger.note_push("out-1", 100)
        ledger.note_drop(100)
        self.assertEqual(
            ledger.request_snapshot("out-1")["terminal_state"], "active")
        ledger.finish("out-1")
        self.assertEqual(
            ledger.request_snapshot("out-1")["terminal_state"], "completed")
        _assert_balance(self, ledger)

    def test_cancel_before_first_push(self):
        ledger = _ledger()
        ledger.cancel("never_started", request_id="out-9")
        rec = ledger.request_snapshot("out-9")
        self.assertEqual(rec["terminal_state"], "cancelled")
        self.assertEqual(ledger.totals["cancelled"], 1)
        _assert_balance(self, ledger)

    def test_cancel_after_partial_consumption(self):
        ledger = _ledger()
        ledger.note_push("out-1", 1000)
        ledger.note_take(400)
        ledger.cancel("stop", request_id="out-1")
        rec = ledger.request_snapshot("out-1")
        self.assertEqual(rec["total_samples_consumed"], 400)
        self.assertEqual(rec["total_samples_discarded"], 600)
        self.assertEqual(rec["terminal_state"], "cancelled")
        _assert_balance(self, ledger)


class BoundedRetention(unittest.TestCase):
    def test_thousands_completed_bounded(self):
        ledger = _ledger(max_terminal=32)
        for index in range(2000):
            rid = f"out-{index}"
            ledger.note_push(rid, 100)
            ledger.finish(rid)
            ledger.note_take(100)
        snap = _assert_balance(self, ledger)
        self.assertLessEqual(snap["records_total"], 32)
        self.assertEqual(snap["active_records"], 0)
        self.assertEqual(snap["totals"]["consumed"], 200000)
        self.assertGreaterEqual(snap["totals"]["records_removed"], 1968)

    def test_thousands_fully_dropped_bounded(self):
        ledger = _ledger(max_terminal=32)
        for index in range(2000):
            rid = f"out-{index}"
            ledger.note_push(rid, 100)
            ledger.finish(rid)
            ledger.note_drop(100)
        snap = _assert_balance(self, ledger)
        self.assertLessEqual(snap["records_total"], 32)
        self.assertEqual(snap["totals"]["dropped"], 200000)
        self.assertEqual(snap["totals"]["completed"], 2000)

    def test_mixed_active_and_terminal_never_removes_active(self):
        ledger = _ledger(max_terminal=8)
        for index in range(500):
            rid = f"out-{index}"
            ledger.note_push(rid, 50)
            ledger.finish(rid)
            ledger.note_take(50)
        ledger.note_push("long", 5000)
        snap = ledger.snapshot()
        self.assertEqual(snap["active_records"], 1)
        self.assertLessEqual(snap["terminal_records"], 8)
        long = ledger.request_snapshot("long")
        self.assertIsNotNone(long)
        self.assertEqual(long["buffered_samples"], 5000)
        _assert_balance(self, ledger)

    def test_retention_limit_with_active_callback(self):
        ledger = _ledger(max_terminal=0)
        for index in range(100):
            rid = f"out-{index}"
            ledger.note_push(rid, 10)
            ledger.finish(rid)
            ledger.note_take(10)
        ledger.note_push("long", 10000)
        snap = ledger.snapshot()
        self.assertEqual(snap["active_records"], 1)
        self.assertEqual(snap["terminal_records"], 0)
        self.assertIsNotNone(ledger.request_snapshot("long"))
        # Активная запись продолжает потребляться, атрибуция не потеряна.
        ledger.note_take(1000)
        self.assertEqual(
            ledger.request_snapshot("long")["total_samples_consumed"], 1000)
        _assert_balance(self, ledger)

    def test_snapshot_after_cleanup(self):
        ledger = _ledger(max_terminal=10)
        for index in range(100):
            rid = f"out-{index}"
            ledger.note_push(rid, 10)
            ledger.finish(rid)
            ledger.note_take(10)
        snap = ledger.snapshot(limit=5)
        self.assertEqual(len(snap["requests"]), 5)
        self.assertEqual(snap["requests"][-1]["request_id"], "out-99")
        self.assertLessEqual(snap["records_total"], 10)
        self.assertEqual(snap["totals"]["pushed"], 1000)
        # limit=0 — только статистика, без списка запросов.
        self.assertEqual(ledger.snapshot(limit=0)["requests"], [])

    def test_age_retention_keeps_active(self):
        clock = FakeClock()
        ledger = _ledger(max_terminal=1000, max_age=10.0, clock=clock)
        ledger.note_push("old", 100)
        ledger.finish("old")
        ledger.note_take(100)
        ledger.note_push("active", 100)
        clock.advance(11.0)
        snap = ledger.snapshot()
        self.assertIsNone(ledger.request_snapshot("old"))
        self.assertIsNotNone(ledger.request_snapshot("active"))
        self.assertEqual(snap["totals"]["completed"], 1)

    def test_metadata_mismatch_is_not_pruned(self):
        """Запись с остатком pending не удаляется, даже если terminal."""
        ledger = _ledger(max_terminal=0)
        ledger.note_push("out-1", 100)
        ledger.finish("out-1")
        # Хвост ещё в pending: удаление записи сделало бы take unattributed.
        ledger._records["out-1"].terminal_state = pm.COMPLETED
        ledger._records["out-1"].completed_ts = ledger._clock()
        ledger._prune()
        self.assertIsNotNone(ledger.request_snapshot("out-1"))
        ledger.note_take(100)
        self.assertEqual(ledger.unattributed_samples, 0)

    def test_several_soak_cycles(self):
        ledger = _ledger(max_terminal=16)
        for cycle in range(20):
            for index in range(100):
                rid = f"c{cycle}-{index}"
                ledger.note_push(rid, 200)
                if index % 3 == 0:
                    ledger.finish(rid)
                    ledger.note_drop(50)
                    ledger.note_take(100)
                    ledger.note_drop(50)
                elif index % 3 == 1:
                    ledger.note_take(200)
                    ledger.finish(rid)
                else:
                    ledger.finish(rid)
                    ledger.note_take(120)
                    ledger.cancel("cycle_stop", request_id=rid)
            snap = _assert_balance(self, ledger)
            self.assertLessEqual(snap["terminal_records"], 16)

    def test_totals_survive_pruning(self):
        ledger = _ledger(max_terminal=2)
        for index in range(50):
            rid = f"out-{index}"
            ledger.note_push(rid, 10)
            ledger.finish(rid)
            ledger.note_take(10)
        snap = ledger.snapshot()
        self.assertEqual(snap["totals"]["pushed"], 500)
        self.assertEqual(snap["totals"]["consumed"], 500)
        self.assertEqual(snap["totals"]["records_created"], 50)
        self.assertGreaterEqual(snap["totals"]["records_removed"], 48)


class SeqReuseLifecycle(unittest.TestCase):
    """Переиспользованный seq не должен навсегда остаться terminal."""

    def test_new_push_reopens_terminal_record(self):
        ledger = _ledger(max_terminal=8)
        ledger.note_push("out-1", 1000)
        ledger.finish("out-1")
        ledger.note_take(1000)
        self.assertEqual(
            ledger.request_snapshot("out-1")["terminal_state"], "completed")
        ledger.note_push("out-1", 1000)
        rec = ledger.request_snapshot("out-1")
        self.assertEqual(rec["terminal_state"], "active")
        self.assertEqual(rec["buffered_samples"], 1000)
        ledger.finish("out-1")
        ledger.note_take(1000)
        rec = ledger.request_snapshot("out-1")
        self.assertEqual(rec["terminal_state"], "completed")
        self.assertEqual(rec["total_samples_pushed"], 2000)
        self.assertEqual(rec["total_samples_consumed"], 2000)
        self.assertEqual(rec["buffered_samples"], 0)


if __name__ == "__main__":
    unittest.main()
