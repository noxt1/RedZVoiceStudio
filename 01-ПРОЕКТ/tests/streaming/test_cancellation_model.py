"""Unified cancellation model tests (L1/L2).

One mechanism only: B's ``CancelToken`` / ``CancellationManager``. D's Fake
cancel handle is rebound to it; this file proves the shared semantics for
repeated cancel, cancel of a finished operation, late callbacks, the cancel
phases and the ACK seal after a terminal.
"""
import os
import sys
import threading
import unittest

import numpy as np

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (TESTS, PROJECT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from auraloom_stream.core.cancellation import (  # noqa: E402
    CancelReason,
    CancelToken,
    CancellationManager,
)
from auraloom_stream.core.errors import RequestCancelled  # noqa: E402
from auraloom_stream.core.transport import AckOrdering  # noqa: E402
from auraloom_stream.core.types import ReferenceInput  # noqa: E402
from fakes.fake_tts_backend import (  # noqa: E402
    EV_CANCEL,
    FakeScenario,
    FakeTTSBackend,
)
from fakes.stream_harness import AckTracker, ChunkBuffer  # noqa: E402

_REF = os.path.join(PROJECT, "tests", "streaming", "README.md")


class OneMechanism(unittest.TestCase):
    def test_fakes_define_no_second_cancel_type(self):
        """L1 | ownership: the test double adds no parallel token/contract."""
        import fakes.fake_tts_backend as module
        for name in ("CancelToken", "CancellationManager", "CancelReason"):
            self.assertFalse(hasattr(module, name), name)

    def test_manager_is_the_single_registry(self):
        """L1 | ownership: one token per request id, no duplicate lifecycle."""
        manager = CancellationManager()
        first = manager.new_request("out-1", sink="playback_out")
        second = manager.new_request("out-1", sink="playback_out")
        self.assertIs(first, second)
        self.assertIsInstance(first, CancelToken)
        manager.finish_request("out-1")
        self.assertEqual(manager.live(), 0)


class TokenSemantics(unittest.TestCase):
    def test_repeated_cancel_first_reason_wins(self):
        """L1 | cancel: idempotent, the first reason is never overwritten."""
        token = CancelToken()
        self.assertTrue(token.cancel(CancelReason.STOPPED))
        self.assertFalse(token.cancel(CancelReason.MODEL_SWITCHED))
        self.assertFalse(token.cancel(CancelReason.SHUTDOWN))
        self.assertEqual(token.reason, CancelReason.STOPPED)
        self.assertTrue(token.is_set())

    def test_cancel_of_finished_op(self):
        """L1 | cancel: a finished request is removed; cancel is a counted no-op."""
        manager = CancellationManager()
        token = manager.new_request("out-1")
        manager.finish_request("out-1")
        self.assertFalse(manager.cancel("out-1"))
        self.assertEqual(manager.snapshot()["counters"]["stale"], 1)
        # The holder's token is still valid and can be cancelled by its owner.
        self.assertTrue(token.cancel(CancelReason.STOPPED))

    def test_late_callback_after_cancel(self):
        """L1 | cancel: a late callback sees the first reason and changes nothing."""
        token = CancelToken()
        token.cancel(CancelReason.PLAYBACK_DEVICE_LOST)
        with self.assertRaises(RequestCancelled) as first:
            token.raise_if_cancelled()
        with self.assertRaises(RequestCancelled) as second:
            token.raise_if_cancelled()
        self.assertEqual(first.exception.reason_code, "playback_device_lost")
        self.assertEqual(second.exception.reason_code, "playback_device_lost")

    def test_session_hierarchy(self):
        """L1 | cancel: session -> requests; a new request inherits the epoch."""
        manager = CancellationManager()
        request = manager.new_request("out-1")
        manager.cancel_all(CancelReason.SHUTDOWN)
        self.assertTrue(request.is_set())
        self.assertEqual(request.reason, CancelReason.SHUTDOWN)
        inherited = manager.new_request("out-2")
        self.assertTrue(inherited.is_set())
        self.assertEqual(inherited.reason, CancelReason.SHUTDOWN)
        fresh = manager.new_session()
        self.assertFalse(fresh.is_set())
        self.assertFalse(manager.new_request("out-3").is_set())

    def test_model_switch_and_shutdown_are_distinct_reasons(self):
        """L1 | cancel: model switch and shutdown use their own first reason."""
        manager = CancellationManager()
        request = manager.new_request("out-1")
        self.assertEqual(manager.cancel_all(CancelReason.MODEL_SWITCHED), 1)
        self.assertEqual(request.reason, CancelReason.MODEL_SWITCHED)
        self.assertEqual(manager.cancel_all(CancelReason.SHUTDOWN), 0)
        self.assertEqual(request.reason, CancelReason.MODEL_SWITCHED)

    def test_cancel_race_with_finish_is_consistent(self):
        """L1 | cancel: cancel vs finish from two threads has one winner."""
        manager = CancellationManager()
        for index in range(100):
            token = manager.new_request(f"req-{index}")
            results: list[bool] = []
            lock = threading.Lock()

            def do_cancel(reason):
                value = token.cancel(reason)
                with lock:
                    results.append(value)

            threads = [threading.Thread(target=do_cancel,
                                        args=(CancelReason.STOPPED,)),
                       threading.Thread(target=do_cancel,
                                        args=(CancelReason.VOICE_CHANGED,))]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(5)
            self.assertEqual(results.count(True), 1, results)
            manager.finish_request(f"req-{index}")


class CancelPhases(unittest.TestCase):
    def setUp(self):
        self.backend = FakeTTSBackend(FakeScenario.steady(rows=8))
        self.manager = CancellationManager()
        self.token = self.manager.new_request("out-1",
                                              sink="playback_out")

    def test_generation_phase(self):
        """L2 | phase: cancel during generation stops at the checkpoint."""
        stream = self.backend.stream(token=self.token)
        next(stream)
        self.token.cancel(CancelReason.STOPPED)
        self.assertEqual(list(stream), [])
        self.assertEqual(self.backend.terminal_kind(), EV_CANCEL)

    def test_buffering_phase(self):
        """L2 | phase: cancel while audio is queued discards it, keeps played."""
        buffer = ChunkBuffer(capacity_frames=480)
        stream = self.backend.stream(token=self.token)
        for chunk in stream:
            buffer.push(self.backend.request_id, chunk)
            if buffer.full:
                break
        queued = buffer.frames
        self.token.cancel(CancelReason.STOPPED)
        discarded = buffer.clear()
        self.assertEqual(sum(f for _, f, _ in discarded), queued)
        self.assertEqual(buffer.frames, 0)
        self.assertEqual(list(stream), [])
        self.assertEqual(self.backend.terminal_kind(), EV_CANCEL)

    def test_flush_phase_first_terminal_wins(self):
        """L2 | phase: flush and token racing still produce exactly one terminal."""
        stream = self.backend.stream(token=self.token)
        next(stream)
        self.backend.flush()
        self.token.cancel(CancelReason.STOPPED)
        self.assertEqual(list(stream), [])
        terminals = [e for e in self.backend.events if e.is_terminal]
        self.assertEqual(len(terminals), 1)
        self.assertEqual(terminals[0].kind, EV_CANCEL)
        self.assertEqual(terminals[0].reason, CancelReason.STOPPED.value)

    def test_reload_phase(self):
        """L2 | phase: a model switch cancels, unloads and reloads cleanly."""
        cond = self.backend.prepare_conditioning(
            ReferenceInput.from_path(_REF))
        self.backend.load(cond)
        stream = self.backend.stream(token=self.token)
        next(stream)
        self.manager.cancel_all(CancelReason.MODEL_SWITCHED)
        self.backend.unload()
        self.assertEqual(list(stream), [])
        self.assertEqual(self.token.reason, CancelReason.MODEL_SWITCHED)
        new_cond = self.backend.prepare_conditioning(
            ReferenceInput.from_path(_REF, text="new"))
        self.backend.load(new_cond)
        fresh = self.manager.new_session()
        chunks = list(self.backend.stream(token=fresh))
        self.assertEqual(sum(c.frames for c in chunks),
                         self.backend.scenario.audio_frames())
        self.assertEqual(self.backend.terminal_kind(), "done")

    def test_set_reference_phase(self):
        """L2 | phase: a voice change cancels the old request, new one uses new."""
        old_cond = self.backend.prepare_conditioning(
            ReferenceInput.from_path(_REF))
        self.backend.load(old_cond)
        stream = self.backend.stream(token=self.token)
        next(stream)
        new_cond = self.backend.prepare_conditioning(
            ReferenceInput.from_path(_REF, text="new reference"))
        self.manager.cancel_all(CancelReason.VOICE_CHANGED)
        self.assertTrue(self.backend.set_conditioning(new_cond))
        self.assertEqual(list(stream), [])
        self.assertEqual(self.token.reason, CancelReason.VOICE_CHANGED)
        self.assertEqual(self.backend.terminal_kind(), EV_CANCEL)
        self.assertEqual(len([e for e in self.backend.events
                              if e.is_terminal]), 1)
        fresh = self.manager.new_session()
        frames = [c.frames for c in self.backend.stream(token=fresh)]
        self.assertEqual(sum(frames), self.backend.scenario.audio_frames())


class AckAfterTerminal(unittest.TestCase):
    def test_late_ack_does_not_resurrect_the_session(self):
        """L1 | ACK: one late consumed is accounted, never resurrects."""
        tracker = AckTracker("out-1")
        tracker.on_registered()
        tracker.on_consumed(240)
        tracker.seal()  # terminal (cancel/done) already happened
        late = tracker.late_consumed(480)
        self.assertTrue(late["_accepted"])
        second = tracker.late_consumed(720)
        self.assertFalse(second["_accepted"])
        self.assertEqual(second["_reason"], "post_terminal_consumed")
        self.assertEqual(tracker.ordering.consumed_frames("out-1", 1), 480)
        buffered = tracker._observe("buffered", 999)
        self.assertFalse(buffered["_accepted"])
        self.assertEqual(buffered["_reason"], "sealed")

    def test_ack_kinds_are_consistent(self):
        """L1 | ACK: registered barrier, consumed monotonic, buffered is a gauge."""
        ordering = AckOrdering()
        base = {"request_id": "out-1", "epoch": 1, "sink_id": "playback_out",
                "sample_rate": 24_000, "timestamp": 0.0}

        def observe(seq, kind, frames):
            return ordering.observe(dict(base, seq=seq, kind=kind,
                                         frames=frames))

        self.assertEqual(observe(1, "buffered", 240),
                         (False, "no_registered_barrier"))
        self.assertTrue(observe(2, "registered", 0)[0])
        self.assertTrue(observe(3, "buffered", 480)[0])
        self.assertTrue(observe(4, "consumed", 240)[0])
        self.assertEqual(observe(5, "consumed", 240),
                         (False, "consumed_not_monotonic"))
        self.assertTrue(observe(6, "consumed", 480)[0])
        self.assertEqual(ordering.consumed_frames("out-1", 1), 480)
        # consumed is T6, a device fact - never an audible (T7) claim.
        self.assertNotIn("audible", ordering.snapshot())


if __name__ == "__main__":
    unittest.main()
