"""FakeTTSBackend bound to B's I-01/I-02 contract - 22 required scenarios.

Every test names the scenario, the level it proves (L1/L2) and what it does
NOT prove. The Fake implements the real ``TTSBackend`` protocol; cancellation
is driven only through B's ``CancelToken``/``CancellationManager``. No GPU,
model or audio device is involved.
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

from auraloom_stream.core.backend import (  # noqa: E402
    BackendCapabilities,
    TTSBackend,
    has_capability,
)
from auraloom_stream.core.cancellation import (  # noqa: E402
    CancelReason,
    CancelToken,
    CancellationManager,
)
from auraloom_stream.core.conditioning import (  # noqa: E402
    ConditioningArtifact,
)
from auraloom_stream.core.types import (  # noqa: E402
    AudioChunk,
    ReferenceInput,
    SynthParams,
)
from fakes.fake_tts_backend import (  # noqa: E402
    EV_CANCEL,
    EV_CHUNK,
    EV_DONE,
    EV_ERROR,
    EV_FLUSH,
    EV_RESTART,
    EV_START,
    FakeScenario,
    FakeTTSBackend,
    GenerationError,
    ManualClock,
    expected_pcm,
)
from fakes.stream_harness import (  # noqa: E402
    ConsumerError,
    drive,
)


def _token() -> CancelToken:
    return CancelToken()


def _assert_ack_consistency(case, result) -> None:
    for ack in result.acks:
        case.assertTrue(ack["_accepted"], ack)
    # consumed is T6 (device took frames) and equals the playback fact source;
    # no T7 (audible) fact exists in L2.
    case.assertEqual(result.t6_frames, result.sink["played_frames"])
    case.assertEqual(result.t7_frames, 0)


class S01SessionCreation(unittest.TestCase):
    def test_session_creation(self):
        """L1 | S01: stream opens one session bound to a manager token."""
        manager = CancellationManager()
        token = manager.new_request("out-1", sink="playback_out")
        backend = FakeTTSBackend(FakeScenario.steady(rows=3))
        self.assertEqual(backend.generation, 0)
        stream = backend.stream(token=token)
        self.assertEqual(backend.generation, 1)
        first = next(stream)
        self.assertIsInstance(first, AudioChunk)
        list(stream)
        self.assertFalse(backend.is_active)
        manager.finish_request("out-1")


class S02StreamRequest(unittest.TestCase):
    def test_stream_request_fields_reach_the_backend(self):
        """L1 | S02: text/lang/params/token are the contract inputs."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=2))
        params = SynthParams.from_dict({"speed": 1.0, "seed": 3})
        token = _token()
        list(backend.stream("hola", "es", params, token))
        start = [e for e in backend.events if e.kind == EV_START][0]
        self.assertEqual(start.detail["lang"], "es")
        self.assertEqual(start.detail["text_chars"], 4)
        self.assertEqual(start.detail["params"], params.digest())
        self.assertEqual(start.detail["capabilities"], "incremental")


class S03AudioChunkSequence(unittest.TestCase):
    def test_audio_chunk_sequence_is_the_contract_type(self):
        """L1 | S03: every fragment is B's AudioChunk, never a bare array."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4))
        chunks = list(backend.stream())
        self.assertTrue(chunks)
        caps = backend.capabilities()
        for index, chunk in enumerate(chunks):
            with self.subTest(index=index):
                self.assertIsInstance(chunk, AudioChunk)
                self.assertEqual(chunk.pcm.ndim, 1)
                self.assertEqual(chunk.pcm.dtype, np.float32)
                self.assertEqual(chunk.sample_rate, caps.native_sample_rate)
        self.assertTrue(chunks[-1].final)
        self.assertFalse(any(c.final for c in chunks[:-1]))


class S04SequenceNumbers(unittest.TestCase):
    def test_sequence_numbers_strictly_increase(self):
        """L1 | S04: seq is 0-based and strictly increasing per request."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=5))
        seqs = [c.seq for c in backend.stream()]
        self.assertEqual(seqs, list(range(5)))
        events = [e.index for e in backend.events if e.kind == EV_CHUNK]
        self.assertEqual(seqs, events)


class S05FirstChunkTTFA(unittest.TestCase):
    def test_first_chunk_delay_is_observed_on_the_clock(self):
        """L1 | S05: first chunk at the scripted delay (TTFA input T3-T2)."""
        clock = ManualClock()
        backend = FakeTTSBackend(
            FakeScenario.steady(rows=3, first_chunk_delay_ms=35.0),
            clock=clock)
        chunks = list(backend.stream())
        first_event = [e for e in backend.events if e.kind == EV_CHUNK][0]
        self.assertEqual(first_event.t_ms, 35.0)
        self.assertEqual(len(chunks), 3)


class S06Cadence(unittest.TestCase):
    def test_cadence_between_chunks(self):
        """L1 | S06: inter-chunk delays follow cadence (seeded jitter bounded)."""
        backend = FakeTTSBackend(
            FakeScenario.steady(rows=4, cadence_ms=12.0))
        list(backend.stream())
        times = [e.t_ms for e in backend.events if e.kind == EV_CHUNK]
        deltas = [b - a for a, b in zip(times, times[1:])]
        self.assertEqual(deltas, [12.0, 12.0, 12.0])


class S07PreRoll(unittest.TestCase):
    def test_pre_roll_defers_playback_start(self):
        """L2 | S07: playback starts only after the pre-roll threshold."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=8))
        result = drive(backend, pre_roll_frames=720)
        self.assertGreaterEqual(result.started_at_frames, 720)
        self.assertEqual(result.terminal, EV_DONE)
        _assert_ack_consistency(self, result)


class S08HoldBackRamp(unittest.TestCase):
    def test_hold_back_ramp_is_declared_and_honoured(self):
        """L1 | S08: hold-back is a declared capability and delays first audio."""
        backend = FakeTTSBackend(
            FakeScenario.steady(rows=3, first_chunk_delay_ms=10.0,
                                hold_back_ramp_ms=30))
        caps = backend.capabilities()
        self.assertEqual(caps.hold_back_ramp_ms, 30)
        self.assertTrue(has_capability(caps, "hold_back_ramp_ms"))
        self.assertEqual(caps.first_chunk_policy, "after_preroll")
        list(backend.stream())
        first = [e for e in backend.events if e.kind == EV_CHUNK][0]
        self.assertEqual(first.t_ms, 40.0)


class S09Backpressure(unittest.TestCase):
    def test_backpressure_without_loss(self):
        """L2: bounded buffer makes the producer wait, never drops audio."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=12,
                                                     chunk_frames=480))
        result = drive(backend, buffer_frames=480, callback_frames=240)
        self.assertGreater(result.blocked_ticks, 0)
        self.assertGreater(result.buffer["backpressure_events"], 0)
        self.assertEqual(result.buffer["dropped_frames"], 0)
        self.assertEqual(result.delivered_frames, result.script_frames)
        self.assertEqual(result.terminal, EV_DONE)
        _assert_ack_consistency(self, result)


class S10Underrun(unittest.TestCase):
    def test_underrun_taxonomy(self):
        """L2 | S10: a gap starves the callback; the finished tail is not an underrun."""
        backend = FakeTTSBackend(FakeScenario.burst_then_silence(
            burst_rows=6, silence_ms=500.0))
        result = drive(backend)
        self.assertGreater(result.sink["underruns"], 0)
        self.assertGreater(result.sink["starved_frames"], 0)
        self.assertEqual(result.terminal, EV_DONE)
        self.assertEqual(result.lifecycle, "completed")
        _assert_ack_consistency(self, result)


class S11DuplicateChunks(unittest.TestCase):
    def test_duplicate_chunk_is_detected(self):
        """L2 | S11: an injected duplicate is detected, never silently assembled."""
        backend = FakeTTSBackend(
            FakeScenario.steady(rows=5).with_fault_at(2, "duplicate"))
        result = drive(backend, buffer_frames=10_000)
        kinds = [a.kind for a in result.anomalies]
        self.assertIn("duplicate", kinds)
        self.assertGreater(result.buffer["pushed_items"], 5)


class S12LostChunks(unittest.TestCase):
    def test_lost_chunk_is_detected(self):
        """L2 | S12: an injected loss is detected as a seq/offset gap."""
        backend = FakeTTSBackend(
            FakeScenario.steady(rows=5).with_fault_at(2, "drop"))
        result = drive(backend, buffer_frames=10_000)
        kinds = [a.kind for a in result.anomalies]
        self.assertIn("lost", kinds)
        self.assertLess(result.delivered_frames, result.script_frames)


class S13ReorderedChunks(unittest.TestCase):
    def test_reordered_chunks_are_detected(self):
        """L2 | S13: an injected reorder is detected by seq regression."""
        backend = FakeTTSBackend(
            FakeScenario.steady(rows=5).with_fault_at(1, "reorder"))
        result = drive(backend, buffer_frames=10_000)
        kinds = [a.kind for a in result.anomalies]
        self.assertIn("reordered", kinds)
        self.assertIn("lost", kinds)


class S14Cancellation(unittest.TestCase):
    def test_token_cancellation_is_terminal_and_stops_chunks(self):
        """L2 | S14: B's token cancels; one terminal, no chunk after it."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=8))
        result = drive(backend, cancel_after=3)
        self.assertEqual(result.terminal, EV_CANCEL)
        terminal = result.terminal_event
        self.assertEqual(terminal.detail["mechanism"], "token")
        self.assertEqual(terminal.reason, CancelReason.STOPPED.value)
        after = [e for e in backend.events
                 if e.kind == EV_CHUNK and e.seq > terminal.seq]
        self.assertEqual(after, [])
        self.assertEqual(len([e for e in backend.events if e.is_terminal]), 1)

    def test_repeated_cancel_first_reason_wins(self):
        """L1 | S14: a second cancel never overwrites the first reason."""
        token = CancelToken()
        self.assertTrue(token.cancel(CancelReason.STOPPED))
        self.assertFalse(token.cancel(CancelReason.MODEL_SWITCHED))
        self.assertEqual(token.reason, CancelReason.STOPPED)


class S15Flush(unittest.TestCase):
    def test_flush_discards_unplayed_and_is_its_own_terminal(self):
        """L2 | S15: flush drops queued audio, accounts it, never fakes done."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=8))
        result = drive(backend, flush_after=2)
        self.assertEqual(result.terminal, EV_FLUSH)
        self.assertNotEqual(result.terminal, EV_DONE)
        self.assertEqual(result.lifecycle, "cancelled")
        self.assertGreater(len(result.residual), 0)
        self.assertGreater(result.terminal_event.discarded_frames, 0)
        self.assertEqual(result.accounted_frames(), result.script_frames)


class S16SessionEnd(unittest.TestCase):
    def test_session_end_is_one_done_and_exhaustion(self):
        """L1 | S16: a completed request ends once, is exhausted, inactive."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=4))
        stream = backend.stream()
        list(stream)
        self.assertEqual(backend.terminal_kind(), EV_DONE)
        self.assertEqual(len([e for e in backend.events if e.is_terminal]), 1)
        with self.assertRaises(StopIteration):
            next(stream)
        self.assertFalse(backend.is_active)


class S17BackendErrors(unittest.TestCase):
    def test_backend_error_is_terminal_and_recoverable(self):
        """L2 | S17: a backend fault ends the request once and does not poison."""
        backend = FakeTTSBackend(
            FakeScenario.steady(rows=5).with_error_at(2))
        result = drive(backend)
        self.assertIsInstance(result.error, GenerationError)
        self.assertEqual(result.terminal, EV_ERROR)
        self.assertEqual(result.lifecycle, "failed")
        self.assertNotIn(EV_DONE, [e.kind for e in backend.events])
        self.assertEqual(len([e for e in backend.events if e.is_terminal]), 1)
        backend.restart(scenario=FakeScenario.steady(rows=5))
        second = drive(backend)
        self.assertEqual(second.terminal, EV_DONE)


class S18ConsumerErrors(unittest.TestCase):
    def test_consumer_error_releases_the_generation(self):
        """L2 | S18: a raising callback closes the producer and leaves one terminal."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=8))
        result = drive(backend, consumer_error_after=2)
        self.assertIsInstance(result.error, ConsumerError)
        self.assertEqual(result.lifecycle, "failed")
        self.assertEqual(len([e for e in backend.events if e.is_terminal]), 1)
        self.assertFalse(backend.is_active)
        backend.restart()
        second = drive(backend)
        self.assertEqual(second.terminal, EV_DONE)


class S19Recovery(unittest.TestCase):
    def test_recovery_after_cancel_delivers_the_full_next_stream(self):
        """L2 | S19: cancel then restart -> full, correct next delivery."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=6))
        first = drive(backend, cancel_after=2)
        self.assertEqual(first.lifecycle, "cancelled")
        backend.restart()
        second = drive(backend)
        self.assertEqual(second.terminal, EV_DONE)
        self.assertEqual(second.delivered_frames, second.script_frames)
        self.assertTrue(second.delivers_expected_content())


class S20NoHungTasks(unittest.TestCase):
    def test_cross_thread_cancel_does_not_hang(self):
        """L2 | S20: a gated producer exits after a token cancel from another thread."""
        gate = threading.Event()
        rows = (FakeScenario.steady(rows=1).script_rows()[0],
                FakeScenario.steady(rows=1).script_rows()[0])
        scenario = FakeScenario(rows=rows)
        scenario, gate = scenario.with_gate_at(1, gate)
        backend = FakeTTSBackend(scenario)
        token = _token()
        seen: list[int] = []
        errors: list[BaseException] = []

        def worker():
            try:
                for chunk in backend.stream(token=token):
                    seen.append(chunk.frames)
            except BaseException as exc:  # noqa: BLE001 - reported below
                errors.append(exc)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        self.assertTrue(backend.wait_checkpoint("pre_row:1", timeout=2.0))
        token.cancel(CancelReason.STOPPED)
        gate.set()
        thread.join(5.0)
        self.assertFalse(thread.is_alive(), "producer thread hung")
        self.assertEqual(errors, [])
        self.assertEqual(seen, [240])
        self.assertEqual(backend.terminal_kind(), EV_CANCEL)

    def test_full_stream_in_thread_terminates(self):
        """L2 | S20: a 50-chunk script finishes within the bound."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=50))
        frames: list[int] = []

        def worker():
            frames.extend(c.frames for c in backend.stream())

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        thread.join(5.0)
        self.assertFalse(thread.is_alive(), "producer thread hung")
        self.assertEqual(len(frames), 50)
        self.assertEqual(backend.terminal_kind(), EV_DONE)


class S21ResourceRelease(unittest.TestCase):
    def test_unload_cancels_and_releases(self):
        """L2 | S21: unload stops the request, releases the artifact once."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=8))
        ref = ReferenceInput.from_path(__file__)
        artifact = backend.prepare_conditioning(ref)
        self.assertIsInstance(artifact, ConditioningArtifact)
        backend.load(artifact)
        stream = backend.stream()
        next(stream)
        backend.unload()
        self.assertEqual(list(stream), [])
        self.assertEqual(backend.terminal_kind(), EV_CANCEL)
        artifact.release()
        artifact.release()  # idempotent
        self.assertTrue(artifact.released)
        self.assertIsNone(artifact.payload)
        snapshot = backend.snapshot()
        self.assertFalse(snapshot["loaded"])
        self.assertEqual(backend._warmup_pcm.size, 0)


class S22RestartAfterSession(unittest.TestCase):
    def test_restart_after_session_keeps_generations_isolated(self):
        """L1 | S22: the next stream starts clean, each generation one terminal."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=3))
        list(backend.stream())
        first_frames = backend.snapshot()["delivered_frames"]
        self.assertEqual(first_frames, 3 * 240)
        list(backend.stream())  # implicit new generation
        self.assertEqual(backend.generation, 2)
        self.assertEqual(len([e for e in backend.events
                              if e.kind == EV_RESTART]), 1)
        for generation in (1, 2):
            terminals = [e for e in backend.events_for(generation)
                         if e.is_terminal]
            self.assertEqual(len(terminals), 1)
            self.assertEqual(terminals[0].kind, EV_DONE)


class ProtocolConformance(unittest.TestCase):
    def test_fake_is_a_structural_tts_backend(self):
        """L1 | I-01: the Fake satisfies the real runtime-checkable protocol."""
        backend = FakeTTSBackend()
        self.assertIsInstance(backend, TTSBackend)
        self.assertIsInstance(backend.capabilities(), BackendCapabilities)
        self.assertEqual(backend.backend_id, "fake")

    def test_planning_uses_the_fake_capabilities(self):
        """L1 | I-01: plan_text is the only planner, driven by capabilities."""
        from auraloom_stream.core.backend import plan_text
        incremental = FakeTTSBackend(
            FakeScenario(capabilities="incremental"))
        clause = FakeTTSBackend(FakeScenario(capabilities="clause"))
        text = "Uno. Dos, tres. Cuatro."
        self.assertEqual(plan_text(incremental.capabilities(), text), (text,))
        self.assertGreater(len(plan_text(clause.capabilities(), text)), 1)


if __name__ == "__main__":
    unittest.main()
