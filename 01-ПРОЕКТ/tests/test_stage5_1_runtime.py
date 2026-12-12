"""Stage 5.1 regressions: R-03 timer lifecycle and NA-01..NA-04.

Each test pins a defect that existed at Stage 5 tip 58b8193:

* R-03 - ``_duck_timer`` was started in ``LiveEngine.__init__`` and never
  stopped; leaked engines kept posting QTimerEvents into freed QObjects.
* NA-01 - ``synth_scheduler.py`` was missing from the packaging allowlist and
  its import silently degraded to inline synthesis.
* NA-02 - ``incoming_speak`` was rejected as busy during outgoing synthesis
  and the GUI dropped the busy event.
* NA-03 - stop-path used a non-existent ``engine._incoming_seq`` and never
  cleared ``_incoming_jobs``.
* NA-04 - ``_TtsGate.acquire`` could return without the gate while
  ``_TtsHold`` always released.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp"),
             os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)


class TimerLifecycleTests(unittest.TestCase):
    """R-03: no Qt timer is active unless the engine is running."""

    def setUp(self):
        from PySide6.QtCore import QCoreApplication
        self.app = QCoreApplication.instance() or QCoreApplication([])
        from live_engine import LiveEngine
        self.LiveEngine = LiveEngine

    def test_construction_does_not_start_timers(self):
        live = self.LiveEngine()
        try:
            self.assertFalse(live._duck_timer.isActive(),
                             "duck timer active after construction")
            self.assertFalse(live._watchdog.isActive(),
                             "watchdog active after construction")
        finally:
            live.shutdown()

    def test_shutdown_stops_timers(self):
        live = self.LiveEngine()
        live._duck_timer.start()
        live._watchdog.start()
        live.shutdown()
        self.assertFalse(live._duck_timer.isActive())
        self.assertFalse(live._watchdog.isActive())

    def test_dropped_engines_do_not_keep_posting_timer_events(self):
        before = len([t for t in threading.enumerate()
                      if t.name == "auraloom-segment"])
        for _ in range(20):
            live = self.LiveEngine()
            self.app.processEvents()
            del live
        import gc
        gc.collect()
        self.app.processEvents()
        after = len([t for t in threading.enumerate()
                     if t.name == "auraloom-segment"])
        self.assertLessEqual(after, before,
                             "segment workers leaked from dropped engines")


class PackagingSchedulerTests(unittest.TestCase):
    """NA-01: the M3 scheduler is mandatory in sources and packaged."""

    def test_scheduler_is_in_app_tool_allowlist(self):
        import packaging_rules
        self.assertIn("synth_scheduler.py", packaging_rules.APP_TOOL_FILES)
        self.assertEqual(packaging_rules.app_tool_missing(ROOT), [])

    def test_engine_has_no_inline_fallback(self):
        import live_translate
        self.assertIsNotNone(live_translate.synth_scheduler)

    def test_missing_scheduler_is_a_build_error(self):
        import packaging_rules
        with mock.patch.object(packaging_rules, "APP_TOOL_FILES",
                               ("synth_scheduler.py",)), \
                mock.patch.object(packaging_rules, "APP_TOOL_PACKAGES", ()):
            self.assertEqual(
                packaging_rules.app_tool_missing(os.path.join(ROOT, "nope")),
                ["synth_scheduler.py"])


class IncomingQueueTests(unittest.TestCase):
    """NA-02/NA-03: incoming jobs are queued, cancelled by exact seq."""

    def setUp(self):
        import live_translate
        self.lt = live_translate
        self.engine = live_translate.Engine()
        # Очередь проверяем без реального воркера: он бы сразу забирал
        # задания и гонка делала бы проверки недетерминированными.
        self.engine._incoming_worker = mock.Mock()
        self.events = []
        self._orig_emit = live_translate.emit
        live_translate.emit = self.events.append

    def tearDown(self):
        self.lt.emit = self._orig_emit

    def test_incoming_is_queued_while_engine_lock_is_held(self):
        # Исходящий синтез держит engine_lock: постановка входящей в очередь
        # не должна из-за этого отклоняться как busy (NA-02).
        held = threading.Event()
        release = threading.Event()

        def holder():
            with self.engine.engine_lock:
                held.set()
                release.wait(5)

        thread = threading.Thread(target=holder, daemon=True)
        thread.start()
        self.assertTrue(held.wait(5))
        try:
            t0 = time.monotonic()
            ok = self.engine.speak_incoming("фраза", 11)
            elapsed = time.monotonic() - t0
        finally:
            release.set()
            thread.join(5)
        self.assertTrue(ok)
        self.assertLess(elapsed, 0.5, "incoming_speak blocked on engine_lock")
        self.assertIn(11, [int(job[1]) for job in self.engine._incoming_jobs])
        self.engine.cancel_incoming(all_pending=True)
        self.assertEqual(self.engine._incoming_jobs, [])

    def test_cancel_clears_queued_jobs_and_emits_done(self):
        self.engine.speak_incoming("первая", 21)
        self.engine.speak_incoming("вторая", 22)
        # воркер мог забрать первую - отменяем по точным seq
        cancelled = self.engine.cancel_incoming(seqs=[21, 22])
        self.assertTrue(set(cancelled) <= {21, 22})
        self.assertEqual(self.engine._incoming_jobs, [])
        done = [e for e in self.events if e.get("event") == "incoming_done"]
        self.assertTrue(done)

    def test_stale_seq_does_not_cancel_new_job(self):
        self.engine.cancel_incoming(seqs=[30])
        self.engine.speak_incoming("новая", 31)
        cancelled = self.engine.cancel_incoming(seqs=[30])
        self.assertEqual(cancelled, [])
        self.assertIn(31, [int(job[1]) for job in self.engine._incoming_jobs])
        self.engine.cancel_incoming(all_pending=True)

    def test_cancel_registry_is_bounded(self):
        for seq in range(1, 200):
            self.engine.note_incoming_cancel(seq)
        self.assertLessEqual(len(self.engine._incoming_cancel), 65)


class TtsGateOwnershipTests(unittest.TestCase):
    """NA-04: acquire either raises or owns; release only when owned."""

    def setUp(self):
        import live_translate
        self.lt = live_translate
        self.gate = live_translate._TtsGate()

    def test_cancel_raises_without_owning(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(self.lt.TtsCancelled):
            self.gate.acquire(cancel=cancel)
        self.assertFalse(self.gate._busy)
        # защёлка свободна: следующий acquire проходит
        self.gate.acquire()
        self.gate.release()

    def test_hold_does_not_release_without_ownership(self):
        cancel = threading.Event()
        cancel.set()
        hold = self.gate.hold(cancel=cancel)
        with self.assertRaises(self.lt.TtsCancelled):
            hold.__enter__()
        self.assertFalse(self.gate._busy)
        hold.__exit__(None, None, None)  # не должен отпускать чужое

    def test_release_without_ownership_raises(self):
        with self.assertRaises(RuntimeError):
            self.gate.release()
        self.gate.acquire()
        errors = []

        def foreign_release():
            try:
                self.gate.release()
            except RuntimeError as exc:
                errors.append(exc)

        thread = threading.Thread(target=foreign_release)
        thread.start()
        thread.join(5)
        self.assertTrue(errors, "чужой поток отпустил защёлку")
        self.assertTrue(self.gate._busy, "чужой release снял захват")
        self.gate.release()
        self.assertFalse(self.gate._busy)

    def test_hold_releases_exactly_once(self):
        with self.gate.hold():
            self.assertTrue(self.gate._busy)
        self.assertFalse(self.gate._busy)
        with self.assertRaises(RuntimeError):
            self.gate.release()


class GuiBusyEventTests(unittest.TestCase):
    """NA-02: the GUI no longer ignores engine busy."""

    def setUp(self):
        from PySide6.QtCore import QCoreApplication
        self.app = QCoreApplication.instance() or QCoreApplication([])
        from live_engine import LiveEngine
        self.live = LiveEngine()
        self.live._translator = mock.Mock(ready=True)

    def tearDown(self):
        self.live.shutdown()

    def test_busy_for_incoming_finishes_request(self):
        self.live._incoming_pending = 1
        self.live._set_incoming_active(True)
        with mock.patch.object(self.live, "_reject_playback_request") as reject:
            self.live._on_event("busy", {"cmd": "incoming_speak", "seq": 7,
                                        "reason": "synthesis_queue_full"})
        reject.assert_called_once_with("in-7", "engine_busy")
        self.assertEqual(self.live._incoming_pending, 0)
        self.assertFalse(self.live._incoming_active)

    def test_busy_for_translate_clears_busy(self):
        self.live._set_busy(True)
        self.live._on_event("busy", {"cmd": "translate", "reason": "full"})
        self.assertFalse(self.live._busy)

    def test_incoming_done_keeps_capture_until_last_phrase(self):
        self.live._incoming_pending = 2
        self.live._set_incoming_active(True)
        with mock.patch.object(self.live,
                               "_finish_playback_request"):
            self.live._on_event("incoming_done", {"seq": 1})
        self.assertTrue(self.live._incoming_active)
        self.assertEqual(self.live._incoming_pending, 1)
        with mock.patch.object(self.live,
                               "_finish_playback_request"):
            self.live._on_event("incoming_done", {"seq": 2})
        self.assertFalse(self.live._incoming_active)


if __name__ == "__main__":
    unittest.main()
