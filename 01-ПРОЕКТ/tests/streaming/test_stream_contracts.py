"""Stream event-contract tests (L1).

Proves the invariants the engine may rely on: ordered sequence numbers,
contiguous sample offsets (ack monotonicity), exactly one terminal event per
generation, and the cancel/flush distinction. No audio device, no model.
"""
import contextlib
import io
import json
import os
import sys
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
    EV_ERROR,
    EV_FLUSH,
    EV_RESTART,
    EV_START,
    TERMINAL_EVENTS,
    FakeScenario,
    FakeTTSBackend,
    GenerationError,
)
from streaming.l3_l5_entrypoints import LEVEL_STATUS, main, status  # noqa: E402


def _exercise(scenario, action="complete"):
    backend = FakeTTSBackend(scenario)
    stream = backend.stream()
    if action == "cancel":
        next(stream, None)
        backend.cancel()
        list(stream)
    elif action == "flush":
        next(stream, None)
        backend.flush()
        list(stream)
    else:
        try:
            list(stream)
        except GenerationError:
            pass
    return backend


class EventSequence(unittest.TestCase):
    def test_completed_run_is_start_chunks_done(self):
        """L1 | event sequence: start -> chunk* -> done, one terminal."""
        backend = _exercise(FakeScenario.steady(rows=5))
        kinds = [e.kind for e in backend.events]
        self.assertEqual(kinds[0], EV_START)
        self.assertEqual(kinds[-1], EV_DONE)
        self.assertEqual(kinds.count(EV_CHUNK), 5)
        self.assertEqual(kinds.count(EV_DONE), 1)
        self.assertEqual([e.kind for e in backend.events
                          if e.is_terminal], [EV_DONE])

    def test_sequence_numbers_strictly_increase(self):
        """L1 | event schema: seq is strictly increasing across generations."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=3))
        list(backend.stream())
        backend.restart()
        list(backend.stream())
        seqs = [e.seq for e in backend.events]
        self.assertEqual(seqs, sorted(set(seqs)))
        self.assertEqual(len(seqs), len(set(seqs)))

    def test_request_id_is_stable_within_a_generation(self):
        """L1 | event schema: one request id per generation, a new one on restart."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=3))
        list(backend.stream())
        first_id = backend.request_id
        backend.restart()
        list(backend.stream())
        second_id = backend.request_id
        self.assertNotEqual(first_id, second_id)
        for generation in (1, 2):
            ids = {e.request_id for e in backend.events_for(generation)}
            self.assertEqual(len(ids), 1)

    def test_sample_offsets_are_contiguous_and_monotonic(self):
        """L1 | ack monotonicity: chunk offsets never overlap or go back."""
        backend = _exercise(FakeScenario.steady(rows=6))
        chunks = [e for e in backend.events if e.kind == EV_CHUNK]
        offsets = [c.sample_offset for c in chunks]
        self.assertEqual(offsets, sorted(offsets))
        expected = 0
        for chunk in chunks:
            self.assertEqual(chunk.sample_offset, expected)
            expected += chunk.frames
        self.assertEqual(expected, 6 * 240)

    def test_cancel_is_terminal_and_stops_chunks(self):
        """L1 | cancellation: cancel -> terminal, no done, no later chunk."""
        backend = _exercise(FakeScenario.steady(rows=8), action="cancel")
        events = list(backend.events)
        terminal = backend.terminal_event()
        self.assertEqual(terminal.kind, EV_CANCEL)
        self.assertNotIn(EV_DONE, [e.kind for e in events])
        self.assertTrue(all(e.kind != EV_CHUNK
                            for e in events if e.seq > terminal.seq))

    def test_flush_is_terminal_and_distinct_from_cancel(self):
        """L1 | flush: flush is its own terminal kind, not a disguised cancel."""
        backend = _exercise(FakeScenario.steady(rows=6), action="flush")
        terminal = backend.terminal_event()
        self.assertEqual(terminal.kind, EV_FLUSH)
        self.assertNotEqual(terminal.kind, EV_CANCEL)
        self.assertGreater(terminal.discarded_frames, 0)

    def test_exactly_one_terminal_per_generation_matrix(self):
        """L1 | lifecycle: done/cancel/flush/error each end with one terminal."""
        scenarios = {
            "steady": FakeScenario.steady(rows=5),
            "jittery": FakeScenario.jittery(seed=5, rows=6),
            "burst": FakeScenario.burst_then_silence(),
            "error": FakeScenario.steady(rows=5).with_error_at(2),
        }
        for name, scenario in scenarios.items():
            for action in ("complete", "cancel", "flush"):
                with self.subTest(scenario=name, action=action):
                    backend = _exercise(scenario, action)
                    terminals = [e for e in backend.events if e.is_terminal]
                    self.assertEqual(len(terminals), 1, terminals)
                    self.assertIn(terminals[0].kind, TERMINAL_EVENTS)

    def test_restart_event_is_a_boundary_not_a_terminal(self):
        """L1 | restart: the restart marker never counts as a terminal."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=2))
        list(backend.stream())
        backend.restart()
        list(backend.stream())
        restart = [e for e in backend.events if e.kind == EV_RESTART]
        self.assertEqual(len(restart), 1)
        self.assertNotIn(restart[0].kind, TERMINAL_EVENTS)
        self.assertEqual(
            [e.kind for e in backend.events_for(1) if e.is_terminal],
            [EV_DONE])
        self.assertEqual(
            [e.kind for e in backend.events_for(2) if e.is_terminal],
            [EV_DONE])

    def test_terminal_is_not_repeated_by_later_pulls(self):
        """L1 | lifecycle: an exhausted stream cannot emit a second terminal."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=2))
        stream = backend.stream()
        list(stream)
        with self.assertRaises(StopIteration):
            next(stream)
        self.assertEqual(
            len([e for e in backend.events if e.is_terminal]), 1)

    def test_error_is_a_terminal_not_a_done(self):
        """L1 | error: a failed request never also reports done."""
        backend = _exercise(FakeScenario.steady(rows=5).with_error_at(2))
        kinds = [e.kind for e in backend.events]
        self.assertIn(EV_ERROR, kinds)
        self.assertNotIn(EV_DONE, kinds)
        self.assertEqual(len([e for e in backend.events
                              if e.is_terminal]), 1)


class LevelHonesty(unittest.TestCase):
    def test_l3_l5_entrypoints_report_not_run(self):
        """L1 | honesty: L3-L5 are registered as NOT RUN, never claimed."""
        data = status()
        self.assertEqual(sorted(data), ["L3", "L4", "L5"])
        for level, entry in data.items():
            with self.subTest(level=level):
                self.assertEqual(entry["status"], "NOT RUN")
        self.assertEqual(LEVEL_STATUS["L4"]["owner"],
                         "coordinator + owner")

    def test_run_request_is_refused(self):
        """L1 | honesty: asking to run L3-L5 here exits non-zero without audio."""
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            code = main(["--run", "L4"])
        self.assertEqual(code, 2)
        self.assertIn("NOT RUN", buffer.getvalue())

    def test_status_is_json_and_isolated(self):
        """L1 | honesty: status() is a copy; callers cannot mutate the registry."""
        first = status()
        first["L3"]["status"] = "PASS"
        self.assertEqual(LEVEL_STATUS["L3"]["status"], "NOT RUN")
        json.dumps(status())


if __name__ == "__main__":
    unittest.main()
