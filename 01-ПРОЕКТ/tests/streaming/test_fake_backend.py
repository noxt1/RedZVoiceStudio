"""FakeTTSBackend contract tests (L1).

Each test names the behaviour it proves and its level. Nothing here loads a
model, touches a GPU or opens an audio device.
"""
import json
import os
import subprocess
import sys
import threading
import unittest
from unittest import mock

import numpy as np

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (TESTS, PROJECT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import fakes.fake_tts_backend as fake_mod  # noqa: E402
from fakes.fake_tts_backend import (  # noqa: E402
    CLAUSE,
    EV_CANCEL,
    EV_CHUNK,
    EV_DONE,
    EV_ERROR,
    EV_FLUSH,
    EV_GAP,
    EV_RESTART,
    INCREMENTAL,
    ONESHOT,
    ChunkRow,
    DecodeError,
    FakeScenario,
    FakeTTSBackend,
    GenerationError,
    ManualClock,
    expected_pcm,
    pcm_for_range,
)


def _collect(backend):
    return list(backend.stream())


def _chunks(backend):
    return [e for e in backend.events if e.kind == EV_CHUNK]


def _terminals(backend, generation=None):
    return [e for e in backend.events_for(generation) if e.is_terminal]


class ScriptShape(unittest.TestCase):
    def test_first_chunk_delay_and_cadence(self):
        """L1 | cadence: first delay and inter-chunk delays come from the scenario."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=5),
                                 clock=ManualClock())
        _collect(backend)
        chunks = _chunks(backend)
        self.assertEqual([c.detail["delay_ms"] for c in chunks],
                         [20.0, 10.0, 10.0, 10.0, 10.0])
        self.assertEqual([c.t_ms for c in chunks],
                         [20.0, 30.0, 40.0, 50.0, 60.0])

    def test_chunk_sizes_and_sample_offsets(self):
        """L1 | chunk sizes: different sizes are honoured and offsets are contiguous."""
        backend = FakeTTSBackend(
            FakeScenario(chunk_frames=(100, 250, 370), cadence_ms=5.0))
        pcm = _collect(backend)
        self.assertEqual([p.frames for p in pcm], [100, 250, 370])
        self.assertEqual([p.seq for p in pcm], [0, 1, 2])
        self.assertEqual([c.sample_offset for c in _chunks(backend)],
                         [0, 100, 350])
        np.testing.assert_array_equal(
            np.concatenate([p.pcm for p in pcm]), expected_pcm(720))

    def test_capabilities_switch_chunking(self):
        """L1 | capabilities: INCREMENTAL / CLAUSE / ONESHOT change chunking."""
        cases = {
            INCREMENTAL: [240] * 6,
            CLAUSE: [720, 720],
            ONESHOT: [1440],
        }
        for capability, expected_sizes in cases.items():
            with self.subTest(capability=capability):
                backend = FakeTTSBackend(FakeScenario(
                    chunk_frames=(240,) * 6, capabilities=capability,
                    clause_rows=3))
                pcm = _collect(backend)
                self.assertEqual([p.frames for p in pcm], expected_sizes)
                caps = backend.capabilities()
                self.assertEqual(caps.streaming.value, capability)
                self.assertEqual(sum(p.frames for p in pcm), 1440)

    def test_sample_rate_and_codebooks_are_configurable(self):
        """L1 | config: sample rate / codebooks surface without any device."""
        backend = FakeTTSBackend(FakeScenario(sample_rate=16_000,
                                              codebooks=2))
        pcm = _collect(backend)
        self.assertEqual(pcm[0].pcm.dtype, np.float32)
        self.assertEqual(pcm[0].sample_rate, 16_000)
        self.assertEqual(backend.capabilities().native_sample_rate, 16_000)
        self.assertEqual(backend.scenario.codebooks, 2)
        self.assertEqual(backend.stats().engine, "fake")

    def test_pcm_is_position_addressable(self):
        """L1 | ordering: content encodes the global frame, so order is provable."""
        full = expected_pcm(480)
        np.testing.assert_array_equal(pcm_for_range(240, 240), full[240:])
        self.assertFalse(np.array_equal(pcm_for_range(0, 240),
                                        pcm_for_range(240, 240)))
        self.assertTrue(bool(np.all((full >= 0.0) & (full < 1.0))))


class Determinism(unittest.TestCase):
    def _digest(self, scenario):
        backend = FakeTTSBackend(scenario, clock=ManualClock())
        _collect(backend)
        return backend.digest(), backend.event_dicts()

    def test_same_seed_same_script_and_events(self):
        """L1 | reproducibility: same seed -> identical script and event digests."""
        first = self._digest(FakeScenario.jittery(seed=11))
        second = self._digest(FakeScenario.jittery(seed=11))
        self.assertEqual(first[0], second[0])
        self.assertEqual(first[1], second[1])

    def test_different_seed_differs(self):
        """L1 | reproducibility: the seed actually drives the jitter."""
        first = self._digest(FakeScenario.jittery(seed=11))
        other = self._digest(FakeScenario.jittery(seed=12))
        self.assertNotEqual(first[0]["scenario"], other[0]["scenario"])
        self.assertNotEqual(first[0]["events"], other[0]["events"])

    def test_jitter_stays_within_bounds(self):
        """L1 | cadence: seeded jitter never leaves cadence +/- jitter_ms."""
        backend = FakeTTSBackend(FakeScenario.jittery(seed=3, rows=12,
                                                      jitter_ms=4.0))
        _collect(backend)
        delays = [c.detail["delay_ms"] for c in _chunks(backend)][1:]
        self.assertTrue(all(6.0 <= d <= 14.0 for d in delays), delays)
        self.assertGreater(len(set(delays)), 1)

    def test_manual_clock_never_sleeps_on_wall_clock(self):
        """L1 | determinism: with ManualClock no wall-clock sleep is used."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=3))
        boom = mock.Mock(side_effect=AssertionError("wall-clock sleep in L1"))
        with mock.patch.object(fake_mod.time, "sleep", boom):
            _collect(backend)
        boom.assert_not_called()


class Faults(unittest.TestCase):
    def test_error_at_row_records_one_terminal(self):
        """L1 | error: injected failure raises and leaves exactly one terminal."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=6).with_error_at(3))
        received = []
        with self.assertRaises(GenerationError):
            for chunk in backend.stream():
                received.append(chunk)
        self.assertEqual(len(received), 3)
        terminals = _terminals(backend)
        self.assertEqual(len(terminals), 1)
        self.assertEqual(terminals[0].kind, EV_ERROR)
        self.assertEqual(terminals[0].reason, "generation")
        self.assertEqual(terminals[0].discarded_frames, 3 * 240)

    def test_decode_error_is_distinct(self):
        """L1 | error: decode faults raise DecodeError, not a generic error."""
        backend = FakeTTSBackend(
            FakeScenario.steady(rows=4).with_error_at(2, error_kind="decode"))
        with self.assertRaises(DecodeError):
            _collect(backend)
        terminal = backend.terminal_event()
        self.assertEqual(terminal.kind, EV_ERROR)
        self.assertEqual(terminal.detail["error"], "DecodeError")

    def test_gap_is_recorded_and_advances_clock(self):
        """L1 | underrun driver: an artificial gap is logged and costs time."""
        clock = ManualClock()
        backend = FakeTTSBackend(
            FakeScenario(rows=(ChunkRow(frames=240, delay_ms=5.0,
                                        gap_ms=100.0),)), clock=clock)
        _collect(backend)
        self.assertEqual(clock.now_ms(), 105.0)
        gaps = [e for e in backend.events if e.kind == EV_GAP]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0].detail["gap_ms"], 100.0)

    def test_cancel_before_start(self):
        """L1 | cancellation: cancel before the first pull yields no chunk."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4))
        stream = backend.stream()
        self.assertTrue(backend.cancel())
        self.assertEqual(list(stream), [])
        terminal = backend.terminal_event()
        self.assertEqual(terminal.kind, EV_CANCEL)
        self.assertEqual(terminal.checkpoint, "pre_row:0")
        self.assertEqual(terminal.discarded_frames, 4 * 240)

    def test_cancel_is_idempotent(self):
        """L1 | cancellation: a second cancel adds no second terminal."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4))
        stream = backend.stream()
        next(stream)
        self.assertTrue(backend.cancel())
        self.assertTrue(backend.cancel())
        list(stream)
        self.assertEqual(len(_terminals(backend)), 1)
        self.assertEqual(backend.stats().as_dict()["cancels_requested"], 1)

    def test_flush_records_discarded_frames(self):
        """L1 | flush: flush ends the request and accounts the discarded tail."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=6))
        stream = backend.stream()
        next(stream)
        next(stream)
        self.assertTrue(backend.flush())
        self.assertEqual(list(stream), [])
        terminal = backend.terminal_event()
        self.assertEqual(terminal.kind, EV_FLUSH)
        self.assertEqual(terminal.discarded_frames, 6 * 240 - 2 * 240)

    def test_generator_close_records_terminal(self):
        """L1 | cancellation: closing a started stream leaves one terminal."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4))
        stream = backend.stream()
        next(stream)
        stream.close()
        terminal = backend.terminal_event()
        self.assertEqual(terminal.kind, EV_CANCEL)
        self.assertEqual(terminal.reason, "generator_closed")
        self.assertEqual(len(_terminals(backend)), 1)
        with self.assertRaises(StopIteration):
            next(stream)

    def test_close_before_start_releases_generation(self):
        """L1 | restart: closing an unstarted stream releases it, no state leak."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=3))
        stream = backend.stream()
        stream.close()
        terminal = backend.terminal_event()
        self.assertEqual(terminal.kind, EV_CANCEL)
        self.assertEqual(terminal.reason, "closed_before_start")
        self.assertEqual(terminal.discarded_frames, 3 * 240)
        self.assertFalse(backend.is_active)
        backend.restart()  # would raise if the generation leaked

    def test_gate_timeout_is_an_error(self):
        """L1 | fault guard: a gate that never opens fails, it does not hang."""
        backend = FakeTTSBackend(
            FakeScenario(rows=(ChunkRow(frames=240,
                                        gate=threading.Event()),)),
            gate_timeout_s=0.01)
        with self.assertRaises(GenerationError):
            _collect(backend)
        terminal = backend.terminal_event()
        self.assertEqual(terminal.kind, EV_ERROR)
        self.assertEqual(terminal.reason, "gate_timeout")


class CompletionAndRestart(unittest.TestCase):
    def test_completion_has_exactly_one_terminal(self):
        """L1 | completion: a full run ends with exactly one done event."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4))
        _collect(backend)
        terminals = _terminals(backend)
        self.assertEqual([t.kind for t in terminals], [EV_DONE])
        self.assertEqual(terminals[0].detail["frames"], 4 * 240)
        self.assertEqual(backend.terminal_kind(), EV_DONE)

    def test_restart_starts_new_generation(self):
        """L1 | restart: restart opens generation 2 with a boundary event."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4))
        _collect(backend)
        backend.restart()
        _collect(backend)
        self.assertEqual(backend.generation, 2)
        restarts = [e for e in backend.events if e.kind == EV_RESTART]
        self.assertEqual(len(restarts), 1)
        self.assertEqual(restarts[0].detail["previous_terminal"], EV_DONE)
        self.assertEqual(backend.terminal_kind(1), EV_DONE)
        self.assertEqual(backend.terminal_kind(2), EV_DONE)
        self.assertEqual(len(_terminals(backend, 1)), 1)
        self.assertEqual(len(_terminals(backend, 2)), 1)

    def test_no_state_leak_after_restart(self):
        """L1 | restart: cancel flags and frame counters reset per generation."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4))
        stream = backend.stream()
        next(stream)
        backend.cancel()
        list(stream)
        backend.restart()
        state = backend.snapshot()
        self.assertFalse(state["cancel_requested"])
        self.assertFalse(state["flush_requested"])
        self.assertEqual(state["delivered_frames"], 0)
        backend.stream().close()
        self.assertEqual(backend.terminal_kind(2), EV_CANCEL)

    def test_second_stream_while_active_raises(self):
        """L1 | lifecycle: only one active request per backend."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=3))
        first = backend.stream()
        with self.assertRaises(RuntimeError):
            backend.stream()
        first.close()
        self.assertEqual(backend.terminal_kind(), EV_CANCEL)

    def test_repeated_pull_after_terminal_is_stable(self):
        """L1 | completion: pulling an exhausted stream adds no event."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=3))
        stream = backend.stream()
        list(stream)
        count = len(backend.events)
        with self.assertRaises(StopIteration):
            next(stream)
        self.assertEqual(len(backend.events), count)

    def test_event_log_is_json_serializable(self):
        """L1 | schema: every event is plain JSON (no arrays, no objects)."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=3))
        _collect(backend)
        payload = json.dumps(backend.event_dicts())
        self.assertIn('"kind": "done"', payload)


class NoHeavyDependencies(unittest.TestCase):
    def test_no_torch_import_in_fresh_process(self):
        """L1 | isolation: importing the Fake never imports torch."""
        env = dict(os.environ, FAKES_PATH=TESTS, PROJECT_PATH=PROJECT)
        code = (
            "import os, sys; "
            "sys.path.insert(0, os.environ['FAKES_PATH']); "
            "sys.path.insert(0, os.environ['PROJECT_PATH']); "
            "import fakes.fake_tts_backend; "
            "assert 'torch' not in sys.modules, 'torch was imported'; "
            "print('ok')"
        )
        proc = subprocess.run([sys.executable, "-c", code], cwd=PROJECT,
                              env=env, capture_output=True, text=True,
                              timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("ok", proc.stdout)

    def test_stats_are_synthetic_and_gpu_free(self):
        """L1 | honesty: stats declare the fake engine and zero VRAM."""
        backend = FakeTTSBackend()
        stats = backend.stats().as_dict()
        self.assertEqual(stats["engine"], "fake")
        self.assertEqual(stats["kind"], "fake")
        self.assertEqual(stats["vram_mb"], 0.0)
        self.assertIsNone(stats["model"])
        self.assertFalse(stats["loaded"])
        # warmup() must produce audio before it can return True (I-01 B-6).
        self.assertTrue(backend.warmup("ru"))
        self.assertGreater(backend._warmup_pcm.size, 0)


if __name__ == "__main__":
    unittest.main()
