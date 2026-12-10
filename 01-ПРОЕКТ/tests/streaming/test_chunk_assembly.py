"""L2 chunk-assembly tests driven by FakeTTSBackend + in-memory harness.

Proves cadence, pre-roll, backpressure, artificial underrun, dropped-frame
accounting, buffer cleanup and playback lifecycle completion. No audio device,
no model, no GPU.
"""
import os
import sys
import unittest

import numpy as np

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (TESTS, PROJECT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from fakes.fake_tts_backend import (  # noqa: E402
    EV_CHUNK,
    EV_DONE,
    EV_GAP,
    FakeScenario,
    FakeTTSBackend,
    expected_pcm,
    pcm_for_range,
)
from fakes.stream_harness import (  # noqa: E402
    BACKPRESSURE,
    BUSY,
    CAPTURED,
    CONTROL,
    OVERFLOW_DROPPED,
    TTS,
    ChunkBuffer,
    PlaybackSink,
    drive,
)


class Assembly(unittest.TestCase):
    def test_complete_stream_assembles_exactly(self):
        """L2 | no data loss: completed run assembles to the exact script PCM."""
        result = drive(FakeTTSBackend(FakeScenario.steady(rows=8)))
        self.assertEqual(result.terminal, EV_DONE)
        self.assertEqual(result.lifecycle, "completed")
        np.testing.assert_array_equal(result.assembled, expected_pcm(1920))
        self.assertTrue(result.delivers_expected_content())
        self.assertEqual(result.accounted_frames(), result.script_frames)

    def test_no_duplication_no_loss_by_offsets(self):
        """L2 | no duplication: consumed offsets are contiguous 0..N exactly once."""
        result = drive(FakeTTSBackend(FakeScenario.jittery(seed=4, rows=10)))
        position = 0
        for _, frames, offset in result.consumed:
            self.assertEqual(offset, position)
            position += frames
        self.assertEqual(position, result.script_frames)
        self.assertEqual(result.sink["played_frames"], result.script_frames)

    def test_cadence_follows_the_virtual_clock(self):
        """L2 | cadence: chunk emit times honour first delay then cadence."""
        backend = FakeTTSBackend(FakeScenario.steady(rows=6))
        result = drive(backend)
        chunks = [e for e in backend.events if e.kind == EV_CHUNK]
        times = [c.t_ms for c in chunks]
        self.assertEqual(times, [20.0, 30.0, 40.0, 50.0, 60.0, 70.0])
        self.assertEqual(result.sink["underruns"], 0)


class PreRollAndUnderrun(unittest.TestCase):
    def test_pre_roll_defers_playback_start(self):
        """L2 | pre-roll: playback starts only when the pre-roll is buffered."""
        result = drive(FakeTTSBackend(FakeScenario.steady(rows=8)),
                       pre_roll_frames=480)
        self.assertGreaterEqual(result.started_at_frames, 480)
        self.assertEqual(result.lifecycle, "completed")

    def test_burst_then_silence_causes_artificial_underruns(self):
        """L2 | underrun: a long gap starves the sink - counted, never hidden."""
        backend = FakeTTSBackend(FakeScenario.burst_then_silence())
        result = drive(backend)
        self.assertGreater(result.sink["underruns"], 0)
        self.assertGreater(result.sink["starved_frames"], 0)
        self.assertTrue(any(e.kind == EV_GAP for e in backend.events))
        self.assertEqual(result.terminal, EV_DONE)
        np.testing.assert_array_equal(result.assembled,
                                      expected_pcm(result.script_frames))

    def test_steady_stream_has_no_underrun(self):
        """L2 | underrun: matched cadence/callback rate does not starve."""
        result = drive(FakeTTSBackend(FakeScenario.steady(rows=8)))
        self.assertEqual(result.sink["underruns"], 0)
        self.assertEqual(result.sink["starved_frames"], 0)

    def test_tail_callback_is_not_an_underrun(self):
        """L2 | underrun taxonomy: a post-completion short callback is a tail."""
        result = drive(FakeTTSBackend(FakeScenario.steady(rows=8)),
                       callback_frames=1000)
        self.assertEqual(result.sink["underruns"], 0)
        self.assertGreater(result.sink["tail_callbacks"], 0)


class Backpressure(unittest.TestCase):
    def test_backpressure_blocks_producer_without_dropping(self):
        """L2 | backpressure: full TTS buffer stalls the producer, drops nothing."""
        result = drive(FakeTTSBackend(FakeScenario.burst_then_silence()),
                       buffer_frames=480)
        self.assertGreater(result.blocked_ticks, 0)
        self.assertEqual(result.buffer["dropped_frames"], 0)
        np.testing.assert_array_equal(result.assembled,
                                      expected_pcm(result.script_frames))
        self.assertEqual(result.lifecycle, "completed")

    def test_tts_buffer_rejects_instead_of_dropping(self):
        """L2 | backpressure: TTS policy returns a rejection, never silent loss."""
        buffer = ChunkBuffer("tts", capacity_frames=480, policy=TTS)
        self.assertTrue(buffer.push("r", pcm_for_range(0, 240)).accepted)
        self.assertTrue(buffer.push("r", pcm_for_range(240, 240)).accepted)
        outcome = buffer.push("r", pcm_for_range(480, 240))
        self.assertFalse(outcome.accepted)
        self.assertEqual(outcome.reason, BACKPRESSURE)
        self.assertEqual(buffer.frames, 480)
        self.assertEqual(buffer.stats["dropped_frames"], 0)

    def test_captured_buffer_drops_oldest_and_accounts(self):
        """L2 | dropped frames: callback policy evicts oldest and reports it."""
        buffer = ChunkBuffer("capture", capacity_frames=480, policy=CAPTURED)
        buffer.push("r", pcm_for_range(0, 240), offset=0)
        buffer.push("r", pcm_for_range(240, 240), offset=240)
        outcome = buffer.push("r", pcm_for_range(480, 240), offset=480)
        self.assertTrue(outcome.accepted)
        self.assertEqual(outcome.reason, OVERFLOW_DROPPED)
        self.assertEqual(outcome.dropped_frames, 240)
        self.assertEqual(buffer.stats["dropped_frames"], 240)
        out = np.zeros(480, dtype=np.float32)
        consumed = buffer.take_into(out)
        self.assertEqual(len(consumed), 1)
        _, frames, offset = consumed[0]
        self.assertEqual((frames, offset), (480, 240))
        np.testing.assert_array_equal(
            out, expected_pcm(720)[240:720])

    def test_control_buffer_rejects_when_full(self):
        """L2 | backpressure: control data is rejected with busy, not queued."""
        buffer = ChunkBuffer("control", capacity_frames=480, policy=CONTROL)
        self.assertTrue(buffer.push("c", pcm_for_range(0, 240)).accepted)
        self.assertTrue(buffer.push("c", pcm_for_range(240, 240)).accepted)
        outcome = buffer.push("c", pcm_for_range(480, 240))
        self.assertFalse(outcome.accepted)
        self.assertEqual(outcome.reason, BUSY)


class CleanupAndLifecycle(unittest.TestCase):
    def test_buffer_cleanup_after_cancel(self):
        """L2 | buffer cleanup: cancellation leaves an empty, accounted buffer."""
        result = drive(FakeTTSBackend(FakeScenario.steady(rows=8)),
                       cancel_after=3)
        self.assertEqual(result.buffer["frames"], 0)
        self.assertEqual(result.buffer["items"], 0)
        residual = sum(frames for _, frames, _ in result.residual)
        self.assertEqual(residual, result.buffer["cleared_frames"])
        self.assertGreater(residual, 0)

    def test_drop_request_removes_only_that_request(self):
        """L2 | buffer cleanup: per-request cleanup keeps other requests."""
        buffer = ChunkBuffer(capacity_frames=4800)
        buffer.push("a", pcm_for_range(0, 240))
        buffer.push("b", pcm_for_range(240, 240))
        buffer.push("a", pcm_for_range(480, 240))
        removed = buffer.drop_request("a")
        self.assertEqual(removed, 480)
        self.assertEqual(buffer.frames, 240)
        out = np.zeros(240, dtype=np.float32)
        consumed = buffer.take_into(out)
        self.assertEqual([rid for rid, _, _ in consumed], ["b"])

    def test_playback_lifecycle_completes_exactly_once(self):
        """L2 | lifecycle: completed is reached once and cannot be replaced."""
        result = drive(FakeTTSBackend(FakeScenario.steady(rows=4)))
        self.assertEqual(result.lifecycle, "completed")
        sink = PlaybackSink()
        sink.start()
        sink.complete()
        with self.assertRaises(AssertionError):
            sink.cancel("late")

    def test_cancel_lifecycle_is_cancelled_not_completed(self):
        """L2 | lifecycle: a cancelled request never reports completion."""
        result = drive(FakeTTSBackend(FakeScenario.steady(rows=8)),
                       cancel_after=2)
        self.assertEqual(result.lifecycle, "cancelled")
        self.assertNotEqual(result.lifecycle, "completed")
        self.assertEqual(result.terminal, "cancel")


if __name__ == "__main__":
    unittest.main()
