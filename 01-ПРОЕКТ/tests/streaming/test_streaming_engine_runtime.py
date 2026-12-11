"""L2 runtime tests of the two-session Streaming Engine prototype.

Proves the properties the owner acceptance depends on, without a model,
GPU or audio device:

* both directions have independent ids, queues, states, segment sequences,
  cancellation, MT context and audio destinations;
* a slow outgoing synthesis cannot block the incoming direction;
* incoming audio can never reach the game cable and the raw Russian mic is
  muted at the cable while the outgoing translation is active;
* ASR/MT/TTS are swappable behind the adapter set;
* the bounded buffer keeps its invariants (drop-oldest, backpressure,
  underrun accounting, per-request played offsets);
* metrics stay privacy-bounded.

Run: ``python -m unittest tests.streaming.test_streaming_engine_runtime -v``
"""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest

import numpy as np

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (PROJECT, os.path.join(PROJECT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from auraloom_stream.core import buffer as buffer_mod  # noqa: E402
from auraloom_stream.core import runtime, session  # noqa: E402
from auraloom_stream.core.adapters import (  # noqa: E402
    AdapterSet, AsrResult)
from auraloom_stream.core.cancellation import CancelReason  # noqa: E402
from auraloom_stream.core.types import (  # noqa: E402
    AudioChunk, Sink, SynthParams)

SR = 48000


def _pcm(seconds: float = 0.2, value: float = 0.1) -> np.ndarray:
    return np.full(int(SR * seconds), value, dtype=np.float32)


class FakeAsr:
    """Configurable ASR: records calls, can gate or fail per language."""

    def __init__(self, texts: dict[str, str] | None = None,
                 delay: float = 0.0) -> None:
        self.texts = texts or {}
        self.delay = delay
        self.calls: list[dict] = []
        self.fail_lang: str | None = None

    def transcribe(self, pcm, sample_rate, language, partial, token):
        self.calls.append({"frames": int(pcm.size),
                           "sample_rate": int(sample_rate),
                           "language": language, "partial": bool(partial)})
        if self.fail_lang and language == self.fail_lang:
            raise RuntimeError("asr boom")
        if self.delay:
            time.sleep(self.delay)
        token.raise_if_cancelled()
        text = self.texts.get(language or "", f"hecho {len(self.calls)}")
        return AsrResult(text=text, lang=language or "es", duration_ms=1)


class FakeMt:
    """Records (text, src, dst, context) and prefixes the translation."""

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.calls: list[dict] = []

    def translate(self, text, src, dst, context, token):
        self.calls.append({"text": text, "src": src, "dst": dst,
                           "context": tuple(context)})
        if self.delay:
            time.sleep(self.delay)
        token.raise_if_cancelled()
        return f"[{src}->{dst}] {text}"


class FakeTts:
    """Yields float32 chunks; optional gate blocks after the first chunk.

    ``gate_lang`` limits the blocking to one target language, so a test can
    hold the outgoing (es) stream while the incoming (ru) stream stays fast.
    """

    def __init__(self, chunks: int = 3, frames: int = 2400,
                 rate: int = 24000, gate: threading.Event | None = None,
                 started: threading.Event | None = None,
                 delay: float = 0.0,
                 gate_lang: str | None = None) -> None:
        self.chunks = chunks
        self.frames = frames
        self.rate = rate
        self.gate = gate
        self.started = started
        self.delay = delay
        self.gate_lang = gate_lang
        self.calls: list[str] = []

    def stream(self, text, lang, params, token):
        self.calls.append(text)
        gated = (self.gate is not None
                 and (self.gate_lang is None or lang == self.gate_lang))
        for index in range(self.chunks):
            if token.is_set():
                return
            if self.delay:
                time.sleep(self.delay)
            yield AudioChunk(pcm=np.full(self.frames, 0.05, dtype=np.float32),
                             sample_rate=self.rate, seq=index,
                             final=index == self.chunks - 1)
            if index == 0:
                if self.started is not None:
                    self.started.set()
                if gated:
                    # A real backend checks the token while it waits.
                    while not self.gate.wait(0.02):
                        if token.is_set():
                            return


class FakeEcho:
    def __init__(self, own: tuple[str, ...] = ()) -> None:
        self.own = own

    def is_own_voice(self, text):
        return text in self.own


def _adapters(asr=None, mt=None, tts=None, echo=None) -> AdapterSet:
    return AdapterSet(asr=asr or FakeAsr(), mt=mt or FakeMt(),
                      tts=tts or FakeTts(), echo=echo)


def _engine(adapters=None, **kwargs) -> runtime.StreamingEngineCore:
    return runtime.StreamingEngineCore(adapters or _adapters(), **kwargs)


def _wait(predicate, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class SessionIsolation(unittest.TestCase):
    def test_streaming_engine_flag_is_opt_in(self):
        # The product default stays the old engine; the new one is reachable
        # only through the environment flag of a test/experiment process.
        self.assertFalse(runtime.streaming_engine_enabled({}))
        self.assertTrue(runtime.streaming_engine_enabled(
            {"AURALOOM_STREAMING_ENGINE": "1"}))
        self.assertTrue(runtime.streaming_engine_enabled(
            {"AURALOOM_STREAMING_ENGINE": "true"}))
        self.assertFalse(runtime.streaming_engine_enabled(
            {"AURALOOM_STREAMING_ENGINE": "0"}))

    def test_two_sessions_have_independent_identity_and_queues(self):
        engine = _engine()
        out = engine.sessions[runtime.Direction.OUTGOING]
        inc = engine.sessions[runtime.Direction.INCOMING]
        self.assertEqual((out.session_id, inc.session_id), ("out-1", "in-1"))
        self.assertIsNot(out.cancellation, inc.cancellation)
        for _i in range(3):
            self.assertIsNotNone(engine.submit(runtime.Direction.OUTGOING,
                                              _pcm(), SR))
        self.assertIsNotNone(engine.submit(runtime.Direction.INCOMING,
                                          _pcm(), SR))
        self.assertEqual(out.queue_depth, 3)
        self.assertEqual(inc.queue_depth, 1)
        # Independent segment sequences.
        self.assertEqual(out.next_seq(), 4)
        self.assertEqual(inc.next_seq(), 2)
        # Cancelling incoming leaves outgoing intact.
        self.assertEqual(engine.cancel(runtime.Direction.INCOMING), 1)
        self.assertEqual(inc.queue_depth, 0)
        self.assertEqual(out.queue_depth, 3)
        self.assertTrue(inc.cancellation.session.is_set())
        self.assertFalse(out.cancellation.session.is_set())

    def test_incoming_can_never_reach_the_game_cable(self):
        engine = _engine()
        with self.assertRaises(runtime.RoutingViolation):
            engine.assert_route(runtime.Direction.INCOMING, Sink.CABLE)
        with self.assertRaises(ValueError):
            runtime.EngineConfig(incoming_sinks=(Sink.CABLE,))
        # Outgoing may use the cable; incoming may use the monitor.
        engine.assert_route(runtime.Direction.OUTGOING, Sink.CABLE)
        engine.assert_route(runtime.Direction.INCOMING, Sink.MONITOR)

    def test_context_is_per_direction(self):
        mt = FakeMt()
        engine = _engine(_adapters(mt=mt))
        for _i in range(2):
            engine.submit(runtime.Direction.OUTGOING, _pcm(), SR)
            engine.process_one(runtime.Direction.OUTGOING)
            engine.submit(runtime.Direction.INCOMING, _pcm(), SR)
            engine.process_one(runtime.Direction.INCOMING)
        outgoing = [c for c in mt.calls if c["src"] == "ru"]
        incoming = [c for c in mt.calls if c["src"] == "es"]
        self.assertEqual(len(outgoing), 2)
        self.assertEqual(len(incoming), 2)
        # Second call sees only its own direction's first phrase.
        self.assertEqual(outgoing[1]["context"], ("hecho 1",))
        self.assertEqual(incoming[1]["context"], ("hecho 2",))
        self.assertEqual(incoming[1]["dst"], "ru")

    def test_cancel_one_direction_keeps_the_other_running(self):
        gate_out = threading.Event()
        gate_in = threading.Event()
        started_out = threading.Event()
        started_in = threading.Event()
        engine = _engine(_adapters(tts=FakeTts(gate=gate_out, gate_lang="es",
                                              started=started_out)))
        engine.start()
        try:
            engine.submit(runtime.Direction.OUTGOING, _pcm(), SR)
            self.assertTrue(started_out.wait(3.0))
            engine.cancel(runtime.Direction.INCOMING)
            out_token = engine.sessions[runtime.Direction.OUTGOING
                                        ].cancellation.session
            in_token = engine.sessions[runtime.Direction.INCOMING
                                       ].cancellation.session
            self.assertFalse(out_token.is_set())
            self.assertTrue(in_token.is_set())
        finally:
            gate_out.set()
            engine.stop()

    def test_slow_outgoing_does_not_block_incoming(self):
        gate = threading.Event()
        started = threading.Event()
        tts_out = FakeTts(chunks=4, gate=gate, started=started,
                          gate_lang="es")
        engine = runtime.StreamingEngineCore(
            AdapterSet(asr=FakeAsr(), mt=FakeMt(), tts=tts_out))
        engine.start()
        try:
            engine.submit(runtime.Direction.OUTGOING, _pcm(), SR)
            self.assertTrue(started.wait(3.0), "outgoing TTS did not start")
            engine.submit(runtime.Direction.INCOMING, _pcm(), SR)
            self.assertTrue(_wait(lambda: engine.sessions[
                runtime.Direction.INCOMING].stats.completed == 1, 3.0),
                "incoming was blocked by outgoing synthesis")
            self.assertLess(engine.sessions[runtime.Direction.INCOMING
                                            ].stats.tts_ms_last, 2000)
            # The outgoing request is still held by the gate.
            self.assertGreater(engine.sessions[runtime.Direction.OUTGOING
                                               ].active_requests, 0)
        finally:
            gate.set()
            engine.stop()

    def test_mic_gate_closes_during_translation_and_opens_after_drain(self):
        gate = threading.Event()
        started = threading.Event()
        engine = _engine(_adapters(tts=FakeTts(gate=gate, started=started,
                                              gate_lang="es")))
        self.assertTrue(engine.mic_to_cable_allowed())
        engine.start()
        try:
            engine.submit(runtime.Direction.OUTGOING, _pcm(), SR)
            self.assertTrue(started.wait(3.0))
            self.assertFalse(engine.mic_to_cable_allowed())
            with self.assertRaises(runtime.RoutingViolation):
                engine.assert_capture_route(runtime.Direction.OUTGOING,
                                            Sink.CABLE)
            gate.set()
            self.assertTrue(_wait(lambda: not engine.sessions[
                runtime.Direction.OUTGOING].busy, 3.0))
            # Translated audio is still queued: the mic stays muted until
            # the cable actually played it.
            self.assertFalse(engine.mic_to_cable_allowed())
            while engine.playback.buffer(Sink.CABLE).pending_ms() > 0:
                engine.pump(4800)
            self.assertTrue(engine.mic_to_cable_allowed())
        finally:
            gate.set()
            engine.stop()

    def test_incoming_busy_does_not_close_the_mic_gate(self):
        gate = threading.Event()
        started = threading.Event()
        engine = _engine(_adapters(tts=FakeTts(gate=gate, started=started,
                                              gate_lang="ru")))
        engine.start()
        try:
            engine.submit(runtime.Direction.INCOMING, _pcm(), SR)
            self.assertTrue(started.wait(3.0))
            self.assertTrue(engine.mic_to_cable_allowed())
        finally:
            gate.set()
            engine.stop()

    def test_adapters_are_swappable_without_touching_the_core(self):
        first, second = FakeTts(), FakeTts()
        engine = _engine(_adapters(tts=first))
        engine.submit(runtime.Direction.OUTGOING, _pcm(), SR)
        engine.process_one(runtime.Direction.OUTGOING)
        self.assertEqual(len(first.calls), 1)
        epoch = engine.set_adapters(_adapters(tts=second))
        self.assertEqual(epoch, 2)
        engine.submit(runtime.Direction.OUTGOING, _pcm(), SR)
        engine.process_one(runtime.Direction.OUTGOING)
        self.assertEqual(len(first.calls), 1)
        self.assertEqual(len(second.calls), 1)


class BufferInvariants(unittest.TestCase):
    def _chunk(self, frames: int = 48000, rate: int = 48000) -> AudioChunk:
        return AudioChunk(pcm=np.full(frames, 0.1, dtype=np.float32),
                          sample_rate=rate)

    def test_captured_overflow_drops_oldest_and_is_counted(self):
        limits = buffer_mod.BufferLimits(max_seconds=1.0)
        buf = runtime.MemoryPcmBuffer(Sink.CABLE, limits, SR)
        for i in range(3):
            outcome = buf.push(self._chunk(SR // 2), f"r{i}",
                               policy=buffer_mod.OverflowPolicy.CAPTURED)
            self.assertTrue(outcome.accepted)
        snap = buf.snapshot()
        self.assertEqual(snap["pending_frames"], SR)
        self.assertEqual(snap["dropped_items"], 1)
        self.assertEqual(buf.request_ids(), ("r1", "r2"))

    def test_tts_overflow_times_out_explicitly(self):
        limits = buffer_mod.BufferLimits(max_seconds=0.5)
        buf = runtime.MemoryPcmBuffer(Sink.CABLE, limits, SR)
        self.assertTrue(buf.push(self._chunk(SR // 2), "r1").accepted)
        outcome = buf.push(self._chunk(SR // 2), "r1", wait_sec=0.05)
        self.assertFalse(outcome.accepted)
        self.assertIs(outcome.reason, buffer_mod.PushReason.BACKPRESSURE_TIMEOUT)

    def test_control_overflow_rejects_immediately(self):
        limits = buffer_mod.BufferLimits(max_seconds=0.5)
        buf = runtime.MemoryPcmBuffer(Sink.CABLE, limits, SR)
        buf.push(self._chunk(SR // 2), "r1")
        outcome = buf.push(self._chunk(SR // 2), "r2",
                           policy=buffer_mod.OverflowPolicy.CONTROL)
        self.assertIs(outcome.reason, buffer_mod.PushReason.FULL)

    def test_read_attributes_spans_and_counts_underrun(self):
        buf = runtime.MemoryPcmBuffer(Sink.CABLE, None, SR)
        buf.push(self._chunk(1000), "a")
        buf.push(self._chunk(500), "b")
        out = np.zeros(2000, dtype=np.float32)
        result = buf.read(2000, out)
        self.assertEqual(result.frames, 1500)
        self.assertEqual(result.silence_frames, 500)
        self.assertTrue(result.underrun)
        self.assertEqual(dict(result.spans), {"a": 1000, "b": 500})
        self.assertEqual(buf.played_ms(), 31)
        self.assertEqual(buf.underruns(), 1)
        # An idle callback after the requests ended is not an underrun.
        buf.end_of_request("a")
        buf.end_of_request("b")
        result = buf.read(1000, out)
        self.assertFalse(result.underrun)

    def test_cancel_discards_only_unplayed_and_later_push_is_stale(self):
        buf = runtime.MemoryPcmBuffer(Sink.CABLE, None, SR)
        buf.push(self._chunk(1000), "a")
        out = np.zeros(400, dtype=np.float32)
        buf.read(400, out)
        removed = buf.cancel_request("a")
        self.assertEqual(removed, 600)
        self.assertEqual(buf.played_ms(), 8)
        stale = buf.push(self._chunk(100), "a")
        self.assertIs(stale.reason, buffer_mod.PushReason.STALE)

    def test_buffer_is_bounded_by_time_not_items(self):
        limits = buffer_mod.BufferLimits(max_seconds=2.0, max_items=1)
        buf = runtime.MemoryPcmBuffer(Sink.CABLE, limits, SR)
        for _i in range(3):
            buf.push(self._chunk(SR), "r")
        # Items bound is not the only bound: time cap (2 s) wins.
        self.assertLessEqual(buf.snapshot()["pending_frames"], 2 * SR)

    def test_per_request_pending_is_decremented_once_per_taken_frame(self):
        # Regression: read() used to decrement the request remainder twice,
        # so a request looked finished after half its audio played.
        buf = runtime.MemoryPcmBuffer(Sink.CABLE, None, SR)
        buf.push(self._chunk(1000), "a")
        out = np.zeros(1000, dtype=np.float32)
        self.assertEqual(buf.read(400, out).frames, 400)
        self.assertEqual(buf._pending_rid["a"], 600)
        self.assertEqual(buf.read(200, out).frames, 200)
        self.assertEqual(buf._pending_rid["a"], 400)

    def test_per_request_state_is_bounded_over_many_requests(self):
        buf = runtime.MemoryPcmBuffer(Sink.CABLE, None, SR)
        out = np.zeros(100, dtype=np.float32)
        for index in range(5000):
            rid = f"r{index}"
            self.assertTrue(buf.push(self._chunk(100), rid).accepted)
            self.assertEqual(buf.read(100, out).frames, 100)
            buf.end_of_request(rid)
        snap = buf.snapshot()
        self.assertLessEqual(snap["tracked_requests"], buf.max_retired)
        self.assertEqual(snap["played_frames"], 500000)
        # The most recent retired id is rejected, not resurrected.
        self.assertIs(buf.push(self._chunk(10), "r4999").reason,
                      buffer_mod.PushReason.STALE)

    def test_accounting_balances_after_cancel_and_clear(self):
        buf = runtime.MemoryPcmBuffer(Sink.CABLE, None, SR)
        buf.push(self._chunk(1000), "a")
        buf.push(self._chunk(500), "b")
        out = np.zeros(1000, dtype=np.float32)
        buf.read(300, out)
        self.assertEqual(buf.cancel_request("a"), 700)
        snap = buf.snapshot()
        self.assertEqual(snap["discarded_frames"], 700)
        self.assertEqual(
            snap["played_frames"] + snap["pending_frames"]
            + snap["dropped_frames"] + snap["discarded_frames"],
            snap["pushed_frames"])
        self.assertEqual(buf.clear("b"), 500)
        snap = buf.snapshot()
        self.assertEqual(snap["discarded_frames"], 1200)
        self.assertEqual(
            snap["played_frames"] + snap["pending_frames"]
            + snap["dropped_frames"] + snap["discarded_frames"],
            snap["pushed_frames"])


class TelemetryAndErrors(unittest.TestCase):
    def test_metrics_are_privacy_bounded(self):
        engine = _engine()
        engine.submit(runtime.Direction.INCOMING, _pcm(), SR)
        engine.process_one(runtime.Direction.INCOMING)
        snap = engine.metrics.snapshot()
        self.assertEqual(snap["finished"], 1)
        self.assertEqual(snap["privacy_violations"], 0)
        self.assertEqual(snap["records"][-1]["outcome"], "done")

    def test_metrics_mark_each_stage_once_for_multi_chunk_tts(self):
        # Regression: T5 was marked for every chunk, inflating violations;
        # T2/T3 were placed around MT instead of the TTS generation.
        engine = _engine(_adapters(tts=FakeTts(chunks=4)))
        engine.submit(runtime.Direction.OUTGOING, _pcm(), SR)
        engine.process_one(runtime.Direction.OUTGOING)
        record = engine.metrics.recent(seconds=3600)[0]
        self.assertEqual(record.violations, 0)
        marks = record.marks
        for stage in (0, 1, 2, 3, 4, 5, 8):
            self.assertIn(stage, marks)
        self.assertLessEqual(marks[2], marks[3])
        self.assertLessEqual(marks[3], marks[4])
        self.assertLessEqual(marks[4], marks[5])
        self.assertEqual(record.outcome, "done")

    def test_one_direction_error_does_not_kill_the_other(self):
        asr = FakeAsr()
        asr.fail_lang = "ru"
        engine = _engine(_adapters(asr=asr))
        engine.submit(runtime.Direction.OUTGOING, _pcm(), SR)
        engine.process_one(runtime.Direction.OUTGOING)
        engine.submit(runtime.Direction.INCOMING, _pcm(), SR)
        engine.process_one(runtime.Direction.INCOMING)
        out = engine.sessions[runtime.Direction.OUTGOING]
        inc = engine.sessions[runtime.Direction.INCOMING]
        self.assertEqual(out.stats.errors, 1)
        self.assertEqual(inc.stats.completed, 1)
        self.assertNotEqual(out.state, session.SessionState.CLOSED)
        self.assertNotEqual(inc.state, session.SessionState.CLOSED)

    def test_echo_guard_skips_own_voice_without_error(self):
        engine = _engine(_adapters(asr=FakeAsr({"es": "hola"}),
                                   echo=FakeEcho(("hola",))))
        engine.submit(runtime.Direction.INCOMING, _pcm(), SR)
        engine.process_one(runtime.Direction.INCOMING)
        stats = engine.sessions[runtime.Direction.INCOMING].stats
        self.assertEqual(stats.echo_skipped, 1)
        self.assertEqual(stats.errors, 0)

    def test_workers_stop_and_threads_terminate(self):
        engine = _engine()
        engine.start()
        names = [t.name for t in engine._threads.values()]
        self.assertEqual(sorted(names),
                         ["auraloom-stream-incoming",
                          "auraloom-stream-outgoing"])
        stuck = engine.stop()
        self.assertEqual(stuck, [])
        self.assertTrue(all(not t.is_alive() for t in threading.enumerate()
                            if t.name.startswith("auraloom-stream-")))
        self.assertEqual(engine.sessions[runtime.Direction.OUTGOING].state,
                         session.SessionState.CLOSED)

    def test_short_bidirectional_soak_has_no_queue_growth(self):
        engine = _engine(_adapters(tts=FakeTts(chunks=1, frames=480)))
        for _i in range(200):
            engine.submit(runtime.Direction.OUTGOING, _pcm(0.05), SR)
            engine.submit(runtime.Direction.INCOMING, _pcm(0.05), SR)
            engine.process_one(runtime.Direction.OUTGOING)
            engine.process_one(runtime.Direction.INCOMING)
            engine.pump(4800)
        out = engine.sessions[runtime.Direction.OUTGOING]
        inc = engine.sessions[runtime.Direction.INCOMING]
        self.assertEqual((out.queue_depth, inc.queue_depth), (0, 0))
        self.assertEqual(out.stats.processed, 200)
        self.assertEqual(inc.stats.processed, 200)
        self.assertEqual(out.stats.errors + inc.stats.errors, 0)
        for sink in Sink:
            self.assertLessEqual(
                engine.playback.buffer(sink).snapshot()["pending_frames"],
                engine.config.limits.max_seconds * SR)


if __name__ == "__main__":
    unittest.main()

