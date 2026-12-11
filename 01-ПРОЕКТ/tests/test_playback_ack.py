"""P1-контракт ACK воспроизведения (Stage 3, M1).

Проверяется, что ACK несёт только подтверждённые потребителем факты:
``consumed`` растёт лишь от device callback, ``buffered`` - абсолютный gauge,
эпоха и номер ACK разделяют переоткрытия и дубликаты, а потеря/задержка ACK
не меняет ledger. Получатель - реальный ``_AckInbox`` движка.
"""

from __future__ import annotations

import io
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (ROOT, os.path.join(ROOT, "app"),
              os.path.join(ROOT, "app", "qtapp"), os.path.join(ROOT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import live_translate  # noqa: E402
import playback_ack as ack  # noqa: E402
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


def _tracker(name="cable_out", clock=None, **kw):
    return ack.AckTracker(name, clock or FakeClock(), **kw)


def _record(ledger, request_id="out-1"):
    return ledger.request_snapshot(request_id)


def _drain(tracker, record, limit=32):
    tracker.observe(record)
    return tracker.flush(limit)


def _inbox(events=()):
    box = live_translate._AckInbox()
    for event in events:
        box.apply(event)
    return box


def _consumed(events):
    return [int(e["frames"]) for e in events if e["kind"] == "consumed"]


def _kinds(events):
    return [e["kind"] for e in events]


class EventSemantics(unittest.TestCase):
    """accepted / buffered / consumed: что когда означает."""

    def test_registered_without_buffer_and_without_playback(self):
        led = _ledger()
        led.note_created("out-1")
        events = _drain(_tracker(), _record(led))
        self.assertEqual(_kinds(events), ["registered"])
        self.assertEqual(events[0]["frames"], 0)
        self.assertEqual(events[0]["seq"], 1)

    def test_accepted_without_buffered(self):
        """Созданный запрос известен, но PCM в буфер sink'а не попал."""
        led = _ledger()
        led.note_created("out-1")
        events = _drain(_tracker(), _record(led))
        self.assertEqual(_consumed(events), [])
        self.assertNotIn("buffered", _kinds(events))

    def test_buffered_without_consumed(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        events = _drain(_tracker(), _record(led))
        self.assertIn("buffered", _kinds(events))
        self.assertEqual(_consumed(events), [])
        gauge = [e["frames"] for e in events if e["kind"] == "buffered"]
        self.assertEqual(gauge, [1000])

    def test_consumed_after_buffered_and_range_is_identified(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        tracker = _tracker()
        first = _drain(tracker, _record(led))
        self.assertEqual(_consumed(first), [])
        led.note_take(400)
        second = _drain(tracker, _record(led))
        self.assertEqual(_consumed(second), [400])
        # Диапазон: (0, 400].
        self.assertEqual(second[-1]["frames"], 400)

    def test_several_consumed_events_are_cumulative_ranges(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        tracker = _tracker()
        ranges = []
        for take in (100, 250, 50):
            led.note_take(take)
            events = _drain(tracker, _record(led))
            ranges.extend(_consumed(events))
        self.assertEqual(ranges, [100, 350, 400])
        # Однозначные диапазоны: (0,100], (100,350], (350,400].
        starts = [0] + ranges[:-1]
        self.assertEqual(list(zip(starts, ranges)),
                         [(0, 100), (100, 350), (350, 400)])

    def test_terminal_seals_until_new_lifecycle(self):
        led = _ledger()
        led.note_push("out-1", 400)
        led.note_take(400)
        led.finish("out-1")
        tracker = _tracker()
        events = _drain(tracker, _record(led))
        self.assertEqual(_consumed(events), [400])
        self.assertEqual(_drain(tracker, _record(led)), [])
        # seq переиспользован: ledger открывает новый жизненный цикл.
        led.note_push("out-1", 200)
        events = _drain(tracker, _record(led))
        self.assertEqual(_kinds(events)[0], "registered")
        self.assertEqual(_consumed(events), [])

    def test_cancel_before_first_consumed(self):
        led = _ledger()
        led.note_push("out-1", 900)
        tracker = _tracker()
        _drain(tracker, _record(led))
        led.cancel("stop", request_id="out-1")
        events = _drain(tracker, _record(led))
        self.assertEqual(_consumed(events), [])
        gauges = [e["frames"] for e in events if e["kind"] == "buffered"]
        self.assertEqual(gauges, [0])

    def test_cancel_after_partial_consumed_keeps_played(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        led.note_take(300)
        tracker = _tracker()
        _drain(tracker, _record(led))
        played = _record(led)["played_ms"]
        led.cancel("stop", request_id="out-1")
        events = _drain(tracker, _record(led))
        self.assertEqual(_consumed(events), [])
        rec = _record(led)
        self.assertEqual(rec["total_samples_consumed"], 300)
        self.assertEqual(rec["played_ms"], played)
        self.assertEqual(rec["terminal_state"], "cancelled")

    def test_discarded_remainder_never_becomes_consumed(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        led.note_take(200)
        led.cancel("stop", request_id="out-1")
        tracker = _tracker()
        events = _drain(tracker, _record(led))
        self.assertEqual(_consumed(events), [200])
        self.assertEqual(_record(led)["total_samples_discarded"], 800)
        self.assertEqual(_record(led)["buffered_samples"], 0)

    def test_duplicate_ack_is_not_double_counted(self):
        led = _ledger()
        led.note_push("out-1", 500)
        led.note_take(200)
        tracker = _tracker()
        _drain(tracker, _record(led))
        self.assertEqual(_drain(tracker, _record(led)), [])
        box = _inbox()
        events = _drain(_tracker(), _record(led))
        self.assertTrue(box.apply(events[-1]))
        self.assertFalse(box.apply(events[-1]))   # тот же seq
        self.assertEqual(box.view("cable_out", "out-1")["consumed"], 200)

    def test_out_of_order_ack_is_rejected(self):
        led = _ledger()
        led.note_push("out-1", 500)
        tracker = _tracker()
        box = _inbox()
        for take in (100, 100):
            led.note_take(take)
            for event in _drain(tracker, _record(led)):
                box.apply(event)
        old = {"cmd": "ack", "request_id": "out-1", "epoch": 1,
               "sink_id": "cable_out", "seq": 2, "kind": "consumed",
               "frames": 50, "sample_rate": SR, "timestamp": 1.0}
        self.assertFalse(box.apply(old))
        self.assertEqual(box.view("cable_out", "out-1")["consumed"], 200)


class EpochAndSinks(unittest.TestCase):
    """Эпоха sink'а, переоткрытия, переиспользование id, граница движка."""

    def test_sink_reopen_bumps_epoch_and_reregisters(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        led.note_take(300)
        hub = ack.AckHub(clock=FakeClock())
        hub.note_snapshot("cable_out", led.ack_view())
        hub.flush(32)
        tracker = hub.tracker("cable_out")
        self.assertEqual(tracker.epoch, 1)
        # Поток переоткрылся на другой частоте: снимок sink'а уже 44,1 кГц.
        led.set_sample_rate(44100)
        led.note_push("out-1", 500)
        hub.note_snapshot("cable_out", led.ack_view())
        events = hub.flush(32)
        self.assertEqual(tracker.epoch, 2)
        self.assertEqual(events[0]["kind"], "registered")
        self.assertEqual(events[0]["epoch"], 2)
        self.assertTrue(all(e["epoch"] == 2 for e in events))

    def test_late_old_epoch_ack_never_changes_new_epoch(self):
        box = _inbox()
        new = {"cmd": "ack", "request_id": "out-1", "epoch": 2,
               "sink_id": "cable_out", "seq": 10, "kind": "consumed",
               "frames": 600, "sample_rate": 44100, "timestamp": 2.0}
        old = dict(new, epoch=1, seq=9, frames=5000, sample_rate=48000)
        self.assertTrue(box.apply(new))
        self.assertFalse(box.apply(old))
        self.assertEqual(box.view("cable_out", "out-1")["consumed"], 600)
        self.assertEqual(box.view("cable_out", "out-1")["epoch"], 2)

    def test_two_sinks_of_one_request_do_not_mix(self):
        cable = _ledger("cable_out")
        monitor = _ledger("monitor_out")
        for led in (cable, monitor):
            led.note_push("out-1", 1000)
        cable.note_take(400)
        monitor.note_take(100)
        t_cable = _tracker("cable_out")
        t_mon = _tracker("monitor_out")
        e_cable = _drain(t_cable, _record(cable))
        e_mon = _drain(t_mon, _record(monitor))
        self.assertEqual(_consumed(e_cable), [400])
        self.assertEqual(_consumed(e_mon), [100])
        box = _inbox(e_cable + e_mon)
        self.assertEqual(box.view("cable_out", "out-1")["consumed"], 400)
        self.assertEqual(box.view("monitor_out", "out-1")["consumed"], 100)

    def test_two_requests_of_one_sink_have_unambiguous_order(self):
        led = _ledger()
        led.note_push("out-1", 100)
        led.note_push("out-2", 200)
        tracker = _tracker()
        events = _drain(tracker, _record(led, "out-1")) \
            + _drain(tracker, _record(led, "out-2"))
        seqs = [e["seq"] for e in events]
        self.assertEqual(seqs, sorted(seqs))
        self.assertEqual(len(set(seqs)), len(seqs))

    def test_different_sample_rate_is_carried(self):
        led = _ledger(sr=44100)
        led.note_push("out-1", 100)
        events = _drain(_tracker(clock=FakeClock()), _record(led))
        self.assertTrue(events)
        self.assertEqual({e["sample_rate"] for e in events}, {44100})

    def test_request_id_reuse_resets_offsets(self):
        led = _ledger()
        tracker = _tracker()
        box = _inbox()
        led.note_push("out-1", 1000)
        led.note_take(1000)
        led.finish("out-1")
        for event in _drain(tracker, _record(led)):
            box.apply(event)
        self.assertEqual(box.view("cable_out", "out-1")["consumed"], 1000)
        # Тот же id, новый цикл: ledger-счётчики накопительные.
        led.note_push("out-1", 300)
        led.note_take(300)
        for event in _drain(tracker, _record(led)):
            box.apply(event)
        view = box.view("cable_out", "out-1")
        self.assertEqual(view["consumed"], 300)  # в пределах нового цикла
        self.assertEqual(view["epoch"], 1)

    def test_engine_reset_drops_pending_but_keeps_seq_unique(self):
        hub = ack.AckHub(clock=FakeClock())
        tracker = hub.tracker("cable_out")
        led = _ledger()
        led.note_push("out-1", 100)
        hub.note_snapshot("cable_out", led.ack_view())
        seq_before = tracker.seq
        hub.reset_engine()
        self.assertEqual(tracker.pending(), 0)
        led.note_take(100)
        hub.note_snapshot("cable_out", led.ack_view())
        events = hub.flush(32)
        self.assertTrue(events)
        self.assertGreater(events[0]["seq"], seq_before)


class Monotonicity(unittest.TestCase):
    def test_played_ms_monotonic_and_only_consumed_grows(self):
        led = _ledger()
        led.note_push("out-1", 2000)
        tracker = _tracker()
        box = _inbox()
        played = []
        for take in (100, 0, 900, 1000):
            if take:
                led.note_take(take)
            events = _drain(tracker, _record(led))
            for event in events:
                box.apply(event)
                if event["kind"] != "consumed":
                    # registered/buffered не несут подтверждённого played
                    self.assertNotIn("played_ms", event)
            played.append(_record(led)["played_ms"])
            self.assertEqual(box.view("cable_out", "out-1")["consumed"],
                             _record(led)["total_samples_consumed"])
        self.assertEqual(played, sorted(played))

    def test_no_double_frames_after_repeated_observations(self):
        led = _ledger()
        led.note_push("out-1", 900)
        led.note_take(400)
        tracker = _tracker()
        total = 0
        for _ in range(10):
            total += sum(_consumed(_drain(tracker, _record(led))))
        self.assertEqual(total, 400)
        self.assertEqual(_record(led)["total_samples_consumed"], 400)

    def test_no_negative_buffered(self):
        led = _ledger()
        led.note_push("out-1", 100)
        led.note_take(100)
        led.cancel("stop", request_id="out-1")
        tracker = _tracker()
        for event in _drain(tracker, _record(led)):
            self.assertGreaterEqual(event["frames"], 0)
        self.assertEqual(_record(led)["buffered_samples"], 0)

    def test_no_false_consumed_from_push_drop_cancel(self):
        led = _ledger()
        tracker = _tracker()
        led.note_push("out-1", 500)
        self.assertEqual(_consumed(_drain(tracker, _record(led))), [])
        led.note_drop(200)
        self.assertEqual(_consumed(_drain(tracker, _record(led))), [])
        led.cancel("stop", request_id="out-1")
        self.assertEqual(_consumed(_drain(tracker, _record(led))), [])

    def test_balance_pushed_consumed_buffered_dropped_discarded(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        led.note_take(300)
        led.note_push("out-2", 500)
        led.note_drop(100)
        led.cancel("stop", request_id="out-2")
        led.note_take(200)
        totals = led.snapshot()["totals"]
        pending = led.snapshot()["pending_samples"]
        self.assertEqual(
            totals["pushed"],
            totals["consumed"] + totals["dropped"] + totals["discarded"]
            + pending)
        for rid in ("out-1", "out-2"):
            rec = _record(led, rid)
            self.assertEqual(
                rec["total_samples_pushed"],
                rec["total_samples_consumed"] + rec["buffered_samples"]
                + rec["total_samples_dropped"] + rec["total_samples_discarded"])

    def test_sink_independence(self):
        cable = _ledger("cable_out")
        monitor = _ledger("monitor_out")
        cable.note_push("out-1", 1000)
        cable.note_take(1000)
        self.assertEqual(monitor.snapshot()["totals"]["consumed"], 0)
        self.assertEqual(cable.snapshot()["totals"]["consumed"], 1000)


class FaultInjection(unittest.TestCase):
    """Потеря/задержка/дубль/перестановка ACK не ломает учёт."""

    def _stream(self, takes=(100, 200, 300)):
        led = _ledger()
        led.note_push("out-1", sum(takes))
        tracker = _tracker()
        events = []
        for take in takes:
            led.note_take(take)
            events.extend(_drain(tracker, _record(led)))
        return led, events

    def test_lost_ack_next_cumulative_event_covers_range(self):
        led, events = self._stream()
        box = _inbox()
        consumed = [e for e in events if e["kind"] == "consumed"]
        box.apply(consumed[0])
        # consumed[1] потерян; следующий кумулятивный закрывает диапазон.
        box.apply(consumed[2])
        self.assertEqual(box.view("cable_out", "out-1")["consumed"], 600)
        self.assertEqual(_record(led)["total_samples_consumed"], 600)

    def test_delayed_ack_is_rejected_by_seq(self):
        _, events = self._stream()
        consumed = [e for e in events if e["kind"] == "consumed"]
        box = _inbox([consumed[-1]])
        self.assertFalse(box.apply(consumed[0]))
        self.assertEqual(box.view("cable_out", "out-1")["consumed"], 600)

    def test_duplicated_ack_is_idempotent(self):
        _, events = self._stream()
        box = _inbox()
        for event in events:
            box.apply(event)
        before = box.view("cable_out", "out-1")
        for event in events:
            box.apply(event)
        self.assertEqual(box.view("cable_out", "out-1"), before)

    def test_reordered_ack_only_keeps_highest_state(self):
        _, events = self._stream()
        box = _inbox()
        for event in reversed(events):
            box.apply(event)
        self.assertEqual(box.view("cable_out", "out-1")["consumed"], 600)
        self.assertEqual(box.view("cable_out", "out-1")["seq"],
                         max(e["seq"] for e in events))

    def test_telemetry_overflow_is_bounded(self):
        box = live_translate._AckInbox()
        for index in range(box.MAX_KEYS + 25):
            box.apply({"cmd": "ack", "request_id": f"out-{index}",
                       "epoch": 1, "sink_id": "cable_out",
                       "seq": index + 1, "kind": "registered", "frames": 0,
                       "sample_rate": SR, "timestamp": 1.0})
        self.assertLessEqual(len(box._state), box.MAX_KEYS)
        self.assertGreater(box.overflow, 0)

    def test_engine_exit_during_ack_keeps_ledger(self):
        led, events = self._stream()
        hub = ack.AckHub()
        hub.note_snapshot("cable_out", led.ack_view())
        hub.reset_engine()
        self.assertEqual(hub.pending(), 0)
        self.assertEqual(_record(led)["total_samples_consumed"], 600)
        # Новый движок начинает с пустого приёмника.
        box = _inbox()
        self.assertTrue(box.apply(events[-1]))

    def test_late_ack_cannot_reopen_terminal(self):
        led = _ledger()
        led.note_push("out-1", 400)
        led.note_take(400)
        led.finish("out-1")
        tracker = _tracker()
        events = _drain(tracker, _record(led))
        box = _inbox()
        for event in events:
            box.apply(event)
        box.note_terminal("cable_out", "out-1")
        late_buffered = dict(events[-1], kind="buffered", seq=99, frames=400)
        self.assertFalse(box.apply(late_buffered))
        late_final = dict(events[-1], kind="consumed", seq=100, frames=400)
        self.assertTrue(box.apply(late_final))   # финальный учёт разрешён
        self.assertTrue(box.view("cable_out", "out-1")["terminal"])
        after = dict(events[-1], kind="consumed", seq=101, frames=50)
        self.assertFalse(box.apply(after))       # состояние не «воскресло»


class LedgerAckView(unittest.TestCase):
    """ack_view - только чтение; поля совпадают со смыслом as_dict."""

    def test_ack_view_matches_request_snapshot(self):
        led = _ledger()
        led.note_push("out-1", 1000)
        led.note_take(400)
        view = led.ack_view()
        rec = led.request_snapshot("out-1")
        self.assertEqual(view["sink"], "cable_out")
        self.assertEqual(view["sample_rate"], rec["sample_rate"])
        row = view["requests"][0]
        self.assertEqual(row["request_id"], rec["request_id"])
        self.assertEqual(row["created_ts"], rec["created_ts"])
        self.assertEqual(row["terminal_state"], rec["terminal_state"])
        self.assertEqual(row["sample_rate"], rec["sample_rate"])
        self.assertEqual(row["total_samples_consumed"],
                         rec["total_samples_consumed"])
        self.assertEqual(row["buffered_samples"], rec["buffered_samples"])
        # Просмотр ничего не меняет.
        self.assertEqual(led.request_snapshot("out-1"), rec)

    def test_ack_views_cover_all_sinks(self):
        metrics = pm.PlaybackMetrics()
        metrics.ledger("cable_out", 48000)
        metrics.ledger("monitor_out", 44100)
        self.assertEqual([v["sink"] for v in metrics.ack_views()],
                         ["cable_out", "monitor_out"])


class Validation(unittest.TestCase):
    def test_valid_event(self):
        ok, reason = ack.validate_ack({
            "cmd": "ack", "request_id": "out-1", "epoch": 1,
            "sink_id": "cable_out", "seq": 1, "kind": "registered",
            "frames": 0, "sample_rate": SR, "timestamp": 1.5})
        self.assertTrue(ok, reason)

    def test_invalid_fields(self):
        base = {"cmd": "ack", "request_id": "out-1", "epoch": 1,
                "sink_id": "cable_out", "seq": 1, "kind": "consumed",
                "frames": 10, "sample_rate": SR, "timestamp": 1.5}
        for field, value in (("request_id", ""), ("sink_id", ""),
                             ("epoch", 0), ("seq", 0), ("frames", 0),
                             ("kind", "played"), ("sample_rate", -1),
                             ("timestamp", -1.0)):
            bad = dict(base)
            bad[field] = value
            ok, _ = ack.validate_ack(bad)
            self.assertFalse(ok, f"{field}={value!r} принят")


class IpcTransport(unittest.TestCase):
    """ACK идёт по существующему stdin/stdout, без нового транспорта."""

    def test_send_ack_requires_engine_capability(self):
        import live_client as lc
        tr = lc.LiveTranslator(None, "engine.py", "ref.wav")
        self.assertFalse(tr.send_ack({"request_id": "out-1"}))
        tr.ack_supported = True
        self.assertFalse(tr.send_ack({"request_id": "out-1"}))  # нет процесса
        tr.proc = types.SimpleNamespace(stdin=io.StringIO())
        self.assertTrue(tr.send_ack({"request_id": "out-1", "epoch": 1,
                                     "sink_id": "cable_out", "seq": 1,
                                     "kind": "registered", "frames": 0,
                                     "sample_rate": SR, "timestamp": 1.0}))
        line = tr.proc.stdin.getvalue()
        self.assertIn('"cmd": "ack"', line)

    def test_old_engine_boot_does_not_enable_ack(self):
        import live_client as lc
        tr = lc.LiveTranslator(None, "engine.py", "ref.wav")
        tr._lines.put((tr._proc_gen, '{"event":"boot","protocol":3}'))
        tr.poll()
        self.assertFalse(tr.ack_supported)

    def test_new_engine_boot_enables_ack(self):
        import live_client as lc
        tr = lc.LiveTranslator(None, "engine.py", "ref.wav")
        tr.on_event = lambda kind, data: None
        tr._lines.put((tr._proc_gen,
                       '{"event":"boot","protocol":3,"ack":1}'))
        tr.poll()
        self.assertTrue(tr.ack_supported)

    def test_ack_command_does_not_emit_cmd_lifecycle(self):
        events: list[dict] = []
        stdin = io.StringIO(
            '{"cmd":"ack","request_id":"out-1","epoch":1,'
            '"sink_id":"cable_out","seq":1,"kind":"registered",'
            '"frames":0,"sample_rate":48000,"timestamp":1.0}\n'
            '{"cmd":"ping","id":7}\n')
        with mock.patch.object(live_translate, "Engine",
                               return_value=mock.MagicMock()), \
                mock.patch.object(live_translate, "emit", events.append), \
                mock.patch.object(live_translate, "cleanup_stale_download_temps"), \
                mock.patch.object(sys, "stdin", stdin):
            live_translate.main()
        self.assertTrue(any(e.get("event") == "pong" for e in events))
        self.assertFalse([e for e in events if e.get("cmd") == "ack"])
        self.assertFalse([e for e in events if e.get("event") == "error"])


class GuiDrain(unittest.TestCase):
    """GUI-поток: отправка только подтверждённого и только когда не занято."""

    def setUp(self):
        try:
            import live_engine  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.le = live_engine
        self.engine = live_engine.LiveEngine()
        self.addCleanup(self.engine.shutdown)
        self.sent: list[dict] = []

        class FakeTranslator:
            ack_supported = True
            _proc_gen = 1

            def send_ack(inner, event):  # noqa: N805
                self.sent.append(dict(event))
                return True

        self.engine._translator = FakeTranslator()
        self.engine._ack_next_at = 0.0
        self.engine._busy = False
        self.engine._active_cmd = ""
        self.engine._loading = False

    def test_only_consumer_facts_are_sent(self):
        led = self.engine.metrics.ledger("playback_out", SR)
        led.note_push("out-1", 1000)
        led.note_take(250)
        self.engine._drain_acks()
        kinds = [e["kind"] for e in self.sent]
        self.assertIn("registered", kinds)
        self.assertIn("consumed", kinds)
        consumed = [e["frames"] for e in self.sent if e["kind"] == "consumed"]
        self.assertEqual(consumed, [250])
        # Отправка ACK не меняет ledger.
        self.assertEqual(led.request_snapshot("out-1")
                         ["total_samples_consumed"], 250)

    def test_ack_written_during_synthesis_but_deferred_during_load(self):
        led = self.engine.metrics.ledger("playback_out", SR)
        led.note_push("out-1", 500)
        led.note_take(100)
        # M3: синтез идёт в рабочем потоке, IPC свободен - ACK пишутся
        # (D-27 в этой части заменён решением D-31).
        self.engine._busy = True
        self.engine._active_cmd = "translate"
        self.engine._drain_acks()
        self.assertTrue(self.sent)
        # Загрузка держит ГЛАВНЫЙ цикл: ACK откладываются, не теряются.
        self.sent.clear()
        led.note_take(50)
        self.engine._ack_next_at = 0.0
        self.engine._active_cmd = "load"
        self.engine._loading = True
        self.engine._drain_acks()
        self.assertEqual(self.sent, [])
        self.assertGreater(self.engine._ack_hub.pending(), 0)
        self.engine._active_cmd = ""
        self.engine._loading = False
        self.engine._ack_next_at = 0.0
        self.engine._drain_acks()
        self.assertTrue(self.sent)

    def test_callback_never_touches_ack_transport(self):
        self.engine._play_queue.clear()
        self.engine._play_stream = None
        self.engine._play_sr = SR
        with mock.patch.object(self.engine._ack_hub, "note_snapshot",
                               side_effect=AssertionError("ACK в колбэке")):
            out = __import__("numpy").zeros((64, 1), dtype="float32")
            self.le.LiveEngine._play_callback(self.engine, out, 64, None, None)


if __name__ == "__main__":
    unittest.main()
