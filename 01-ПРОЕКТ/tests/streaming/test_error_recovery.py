"""L2 error-recovery tests: injected failures leave no state behind.

Proves that a generation error ends the request with one terminal event,
keeps the delivered prefix intact, accounts the rest, and a restart produces
a clean healthy stream. No audio device, no model.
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

from fakes.fake_tts_backend import (  # noqa: E402
    EV_CANCEL,
    EV_DONE,
    EV_ERROR,
    DecodeError,
    FakeScenario,
    FakeTTSBackend,
    GenerationError,
    expected_pcm,
)
from fakes.stream_harness import drive  # noqa: E402


class ErrorPrefix(unittest.TestCase):
    def test_error_prefix_is_intact(self):
        """L2 | no data loss: chunks before the error are delivered unchanged."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=8).with_error_at(3))
        result = drive(backend)
        self.assertEqual(result.terminal, EV_ERROR)
        self.assertEqual(result.delivered_frames, 3 * 240)
        np.testing.assert_array_equal(result.assembled,
                                      expected_pcm(3 * 240))
        self.assertTrue(result.delivers_expected_content())
        self.assertEqual(result.accounted_frames(), result.script_frames)

    def test_error_records_single_terminal(self):
        """L2 | error: one error terminal, never also done."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=6).with_error_at(2))
        drive(backend)
        terminals = [e for e in backend.events if e.is_terminal]
        self.assertEqual([t.kind for t in terminals], [EV_ERROR])
        self.assertEqual(terminals[0].reason, "generation")
        self.assertNotIn(EV_DONE, [e.kind for e in backend.events])

    def test_error_lifecycle_is_failed_not_completed(self):
        """L2 | lifecycle: a failed request reports failed, never completed."""
        result = drive(FakeTTSBackend(
            FakeScenario.steady(rows=6).with_error_at(2)))
        self.assertEqual(result.lifecycle, "failed")
        self.assertNotEqual(result.lifecycle, "completed")
        self.assertIsInstance(result.error, GenerationError)


class Recovery(unittest.TestCase):
    def test_recovery_after_restart_is_clean(self):
        """L2 | recovery: restart after an error yields the full healthy script."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=5).with_error_at(3))
        first = drive(backend)
        self.assertEqual(first.lifecycle, "failed")
        backend.restart(FakeScenario.steady(rows=5))
        second = drive(backend)
        self.assertEqual(second.terminal, EV_DONE)
        self.assertEqual(second.lifecycle, "completed")
        self.assertEqual(second.delivered_frames, second.script_frames)
        np.testing.assert_array_equal(second.assembled,
                                      expected_pcm(second.script_frames))
        self.assertEqual(
            [e for e in backend.events_for(2) if e.kind == EV_ERROR], [])
        self.assertEqual(backend.generation, 2)

    def test_two_errors_then_success(self):
        """L2: repeated failures do not corrupt the third generation."""
        error_scenario = FakeScenario.steady(rows=4).with_error_at(2)
        backend = FakeTTSBackend(error_scenario)
        self.assertEqual(drive(backend).lifecycle, "failed")
        backend.restart(error_scenario)
        self.assertEqual(drive(backend).lifecycle, "failed")
        backend.restart(FakeScenario.steady(rows=4))
        third = drive(backend)
        self.assertEqual(third.terminal, EV_DONE)
        self.assertEqual(backend.generation, 3)
        self.assertEqual(
            len([e for e in backend.events if e.kind == EV_ERROR]), 2)

    def test_decode_error_recovers(self):
        """L2 | recovery: a decode failure is recoverable like any error."""
        backend = FakeTTSBackend(
            FakeScenario.steady(rows=4).with_error_at(2, error_kind="decode"))
        first = drive(backend)
        self.assertIsInstance(first.error, DecodeError)
        backend.restart(FakeScenario.steady(rows=4))
        second = drive(backend)
        self.assertEqual(second.lifecycle, "completed")

    def test_error_does_not_leak_cancel_flags(self):
        """L2 | recovery: no cancel/flush flag survives into the next request."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4).with_error_at(2))
        drive(backend)
        backend.restart()
        state = backend.snapshot()
        self.assertFalse(state["cancel_requested"])
        self.assertFalse(state["flush_requested"])
        self.assertEqual(state["delivered_frames"], 0)

    def test_error_after_cancel_is_not_reported(self):
        """L2 | cancellation: cancel before the error row wins, no error event."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=8).with_error_at(4))
        result = drive(backend, cancel_after=2)
        self.assertEqual(result.terminal, EV_CANCEL)
        self.assertIsNone(result.error)
        self.assertNotIn(EV_ERROR, [e.kind for e in backend.events])

    def test_no_hung_task_after_error(self):
        """L2 | no hung tasks: a raising stream ends its thread with one terminal."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4).with_error_at(2))
        errors: list[BaseException] = []

        def worker():
            try:
                for _ in backend.stream():
                    pass
            except BaseException as exc:  # noqa: BLE001 - reported below
                errors.append(exc)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        thread.join(5.0)
        self.assertFalse(thread.is_alive(), "producer thread hung")
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], GenerationError)
        self.assertEqual(len([e for e in backend.events if e.is_terminal]), 1)


if __name__ == "__main__":
    unittest.main()
