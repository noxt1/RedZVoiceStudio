"""L2 cancellation and flush tests: every checkpoint, residual accounting.

Proves that cancel/flush end a request with exactly one terminal event, never
roll back delivered audio, account every undelivered frame, clean the buffer
and never leave a hung task. No audio device, no model.
"""
import os
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (TESTS, PROJECT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from fakes.fake_tts_backend import (  # noqa: E402
    EV_CANCEL,
    EV_CHUNK,
    EV_DONE,
    EV_FLUSH,
    ChunkRow,
    FakeScenario,
    FakeTTSBackend,
)
from fakes.stream_harness import drive  # noqa: E402


class CancelAtEveryCheckpoint(unittest.TestCase):
    def test_cancel_at_every_checkpoint(self):
        """L2 | cancellation: cancel after 0..N chunks - one terminal, no loss."""
        checkpoints = set()
        for cancel_after in range(0, 9):
            with self.subTest(cancel_after=cancel_after):
                backend = FakeTTSBackend(FakeScenario.steady(rows=8))
                result = drive(backend, cancel_after=cancel_after)
                self.assertEqual(result.terminal, EV_CANCEL)
                self.assertEqual(result.lifecycle, "cancelled")
                terminals = [e for e in backend.events if e.is_terminal]
                self.assertEqual(len(terminals), 1)
                terminal = terminals[0]
                checkpoints.add(terminal.checkpoint.split(":")[0])
                self.assertTrue(all(e.kind != EV_CHUNK
                                    for e in backend.events
                                    if e.seq > terminal.seq))
                self.assertEqual(result.accounted_frames(),
                                 result.script_frames)
                self.assertTrue(result.delivers_expected_content())
        # Single-threaded cancel lands at pre_row/post_yield; the mid-delay
        # checkpoint is covered by the clock-driven test below.
        self.assertGreaterEqual(len(checkpoints), 2, checkpoints)

    def test_cancel_during_generation_delay_is_observed(self):
        """L2 | cancellation: cancel while the generator sleeps is seen at post_delay."""
        from fakes.fake_tts_backend import ManualClock

        holder = {}

        class _CancellingClock(ManualClock):
            fired = False

            def sleep(self, ms):
                super().sleep(ms)
                if not self.fired and self.now_ms() >= 25.0:
                    self.fired = True
                    holder["backend"].cancel()

        backend = FakeTTSBackend(FakeScenario.steady(rows=6),
                                 clock=_CancellingClock())
        holder["backend"] = backend
        result = drive(backend)
        self.assertEqual(result.terminal, EV_CANCEL)
        self.assertEqual(result.terminal_event.checkpoint, "post_delay:1")
        self.assertEqual(result.delivered_frames, 240)

    def test_cancel_after_last_chunk_is_not_done(self):
        """L2 | cancellation: cancel at hand-off of the last chunk beats done."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=8))
        result = drive(backend, cancel_after=8)
        self.assertEqual(result.terminal, EV_CANCEL)
        self.assertNotEqual(result.terminal, EV_DONE)
        self.assertEqual(result.terminal_event.discarded_frames, 0)
        self.assertEqual(result.accounted_frames(), result.script_frames)

    def test_cancel_before_first_chunk_leaves_no_audio(self):
        """L2 | cancellation: cancel before start delivers nothing, one terminal."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=8))
        result = drive(backend, cancel_after=0)
        self.assertEqual(len(result.assembled), 0)
        self.assertEqual(result.residual, [])
        self.assertEqual(result.lifecycle, "cancelled")
        self.assertEqual(len([e for e in backend.events if e.is_terminal]), 1)

    def test_double_cancel_keeps_one_terminal(self):
        """L2 | cancellation: a repeated cancel request is idempotent."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4))
        stream = backend.stream()
        next(stream)
        backend.cancel()
        backend.cancel()
        list(stream)
        self.assertEqual(len([e for e in backend.events if e.is_terminal]), 1)


class Flush(unittest.TestCase):
    def test_flush_with_queued_and_in_flight(self):
        """L2 | flush: queued chunks are cleared and the tail is discarded."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=8))
        result = drive(backend, flush_after=2)
        self.assertEqual(result.terminal, EV_FLUSH)
        self.assertEqual(result.lifecycle, "cancelled")
        self.assertGreater(len(result.residual), 0)
        self.assertGreater(result.terminal_event.discarded_frames, 0)
        self.assertEqual(result.accounted_frames(), result.script_frames)
        self.assertEqual(result.buffer["frames"], 0)
        self.assertEqual(sum(f for _, f, _ in result.residual),
                         result.buffer["cleared_frames"])

    def test_cancel_takes_precedence_over_flush(self):
        """L2 | control priority: with both requested exactly one terminal wins."""
        for order in ("cancel-first", "flush-first"):
            with self.subTest(order=order):
                backend = FakeTTSBackend(FakeScenario.steady(rows=6))
                stream = backend.stream()
                next(stream)
                if order == "cancel-first":
                    backend.cancel()
                    backend.flush()
                else:
                    backend.flush()
                    backend.cancel()
                list(stream)
                terminals = [e for e in backend.events if e.is_terminal]
                self.assertEqual(len(terminals), 1)
                self.assertEqual(terminals[0].kind, EV_CANCEL)

    def test_generator_close_mid_stream_accounts(self):
        """L2 | buffer cleanup: closing a stream accounts the undelivered tail."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=6))
        stream = backend.stream()
        next(stream)
        next(stream)
        stream.close()
        terminal = backend.terminal_event()
        self.assertEqual(terminal.kind, EV_CANCEL)
        self.assertEqual(terminal.reason, "generator_closed")
        self.assertEqual(terminal.discarded_frames, 6 * 240 - 2 * 240)


class RecoveryAfterCancel(unittest.TestCase):
    def test_restart_after_cancel_delivers_full_stream(self):
        """L2 | restart: a cancelled request does not poison the next one."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=6))
        first = drive(backend, cancel_after=2)
        self.assertEqual(first.lifecycle, "cancelled")
        backend.restart()
        second = drive(backend)
        self.assertEqual(second.terminal, EV_DONE)
        self.assertEqual(second.lifecycle, "completed")
        self.assertEqual(second.delivered_frames, second.script_frames)
        self.assertEqual(backend.generation, 2)


class NoHungTasks(unittest.TestCase):
    def test_cancel_from_another_thread_does_not_hang(self):
        """L2 | no hung tasks: a blocked producer observes cancel and exits."""
        gate = threading.Event()
        rows = (ChunkRow(frames=240, delay_ms=0.0),
                ChunkRow(frames=240, delay_ms=0.0, gate=gate),
                ChunkRow(frames=240, delay_ms=0.0))
        backend = FakeTTSBackend(FakeScenario(rows=rows))
        seen: list[int] = []
        errors: list[BaseException] = []

        def worker():
            try:
                for chunk in backend.stream():
                    seen.append(chunk.frames)
            except BaseException as exc:  # noqa: BLE001 - reported below
                errors.append(exc)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        self.assertTrue(backend.wait_checkpoint("pre_row:1", timeout=2.0))
        backend.cancel()
        gate.set()
        thread.join(5.0)
        self.assertFalse(thread.is_alive(), "producer thread hung")
        self.assertEqual(errors, [])
        self.assertEqual(seen, [240])
        terminals = [e for e in backend.events if e.is_terminal]
        self.assertEqual([t.kind for t in terminals], [EV_CANCEL])

    def test_full_stream_in_thread_terminates(self):
        """L2 | no hung tasks: the whole script terminates within a bound."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=50))
        chunks: list[int] = []

        def worker():
            chunks.extend(c.frames for c in backend.stream())

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        thread.join(5.0)
        self.assertFalse(thread.is_alive(), "producer thread hung")
        self.assertEqual(len(chunks), 50)
        self.assertEqual(backend.terminal_kind(), EV_DONE)


if __name__ == "__main__":
    unittest.main()
